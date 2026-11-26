"""HTTP API. Binds to 127.0.0.1 only; every route except the page itself needs a bearer token.

  LAKE_HOME=data uv run python -m gateway.api [port]
Responses never contain exception text. Unknown routes and methods get the same short body.
"""

import json
import logging
import os
import re
import sys
import uuid
from pathlib import Path

import pyarrow as pa
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from agent.ask import Asker
from authz.audit import Audit
from authz.pdp import key
from authz.store import Store
from gateway.service import Gateway, Rejected
from identity.ledger import Ledger, Refused
from lakehouse.storage import Lake

log = logging.getLogger("gateway")
STATUS = {"UNAUTHENTICATED": 401, "NO_PERMISSION": 403, "BAD_REQUEST": 400, "UNAVAILABLE": 503}
UI = Path(__file__).resolve().parent.parent / "ui"
MAX_BODY = 20_000
HEADERS = {"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
           "Cache-Control": "no-store"}
HOSTS = {"127.0.0.1", "localhost"}


def _json(body: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(json.loads(json.dumps(body, default=str)), status, headers=HEADERS)


class Api:
    def __init__(self, gw: Gateway, home: Path, asker: Asker | None = None):
        self.gw, self.home, self.asker = gw, home, asker

    def token(self, request: Request) -> str | None:
        kind, _, value = request.headers.get("authorization", "").partition(" ")
        return value if kind == "Bearer" else None

    async def body(self, request: Request) -> dict:
        data = b""
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_BODY:
                raise Rejected("BAD_REQUEST")
        try:
            doc = json.loads(data)
        except (ValueError, RecursionError):
            raise Rejected("BAD_REQUEST") from None
        if not isinstance(doc, dict):
            raise Rejected("BAD_REQUEST")
        return doc

    def route(self, handler, needs_body: bool = False):
        async def endpoint(request: Request) -> Response:
            # Host check stops DNS rebinding from a web page in the user's browser
            if (request.url.hostname or "") not in HOSTS:
                return _json({"code": "BAD_REQUEST"}, 400)
            try:
                user = await run_in_threadpool(self.gw.user, self.token(request))
                if user is None:
                    raise Rejected("UNAUTHENTICATED")
                args = [await self.body(request)] if needs_body else []
                return _json(*await run_in_threadpool(self._call, handler, user, request, args))
            except Rejected as e:
                return _json({"code": e.code}, STATUS.get(e.code, 422))
            except Exception as e:  # noqa: BLE001 - nothing internal may reach the client
                ref = uuid.uuid4().hex[:12]
                log.error("request %s failed: %s", ref, type(e).__name__)
                return _json({"code": "UNAVAILABLE", "ref": ref}, 503)

        return endpoint

    @staticmethod
    def _call(handler, user, request, args):
        r = handler(user, request, *args)
        return r if isinstance(r, tuple) else (r,)

    # -- handlers -------------------------------------------------------
    def query(self, user, _, b):
        purpose = b.get("purpose")
        if purpose is not None and (not isinstance(purpose, str) or len(purpose) > 200):
            raise Rejected("BAD_REQUEST")
        if isinstance(b.get("sql"), str) and "metrics" not in b:
            r = self.gw.sql(user, b["sql"], purpose)
        else:
            r = self.gw.metric(user, {k: v for k, v in b.items() if k != "purpose"}, purpose)
        return {"query_id": r.query_id, "columns": r.columns, "rows": r.rows,
                "snapshot": r.snapshot, "est_bytes": r.est_bytes, "sql": r.sql}

    def ask(self, user, _, b):
        self.gw.require(user, "ask")
        q = b.get("question")
        if self.asker is None:
            raise Rejected("UNAVAILABLE")
        if not isinstance(q, str) or not 0 < len(q) <= 500:
            raise Rejected("BAD_REQUEST")
        return self.asker.ask(user, q)

    def lineage(self, user, request):
        from lineage.graph import load

        self.gw.require(user, "lineage")
        col = request.path_params["column"].lower()
        if not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+\.[a-z0-9_]+", col):
            raise Rejected("BAD_REQUEST")
        try:
            depth = int(request.query_params.get("depth", "10"))
        except ValueError:
            raise Rejected("BAD_REQUEST") from None
        if not 1 <= depth <= 10:
            raise Rejected("BAD_REQUEST")
        up = request.query_params.get("direction", "down") == "up"
        if not hasattr(self, "_project"):
            self._project = load()
        down = self._project.downstream()
        edges = [(a, b) for a, bs in down.items() for b in bs]
        seen, todo, out = {col}, [col], []
        for _ in range(depth):
            step = sorted({(a, b) for a, b in edges if (b if up else a) in todo})
            out += step
            todo = [x for x in {a if up else b for a, b in step} if x not in seen]
            seen |= set(todo)
        return {"column": col, "edges": out}

    def catalog(self, user, _):
        self.gw.require(user, "catalog")
        tables = []
        for layer in ("silver", "gold"):
            for p in sorted((self.home / "lake" / layer).glob("*/_delta_log")):
                t = self.gw.lake.delta(f"{layer}/{p.parent.name}")
                acts = pa.table(t.get_add_actions(flatten=True)).to_pylist()
                tables.append({
                    "table": f"{layer}.{p.parent.name}", "version": t.version(),
                    "rows": sum(a["num_records"] or 0 for a in acts),
                    "bytes": sum(a["size_bytes"] for a in acts),
                    "columns": [f.name for f in t.schema().fields],
                    "updated_ms": next(iter(t.history(1)))["timestamp"]})
        return {"tables": tables}

    def quality(self, user, _):
        self.gw.require(user, "quality")
        if not self.gw.lake.exists("ops/dq_result"):
            return {"results": []}
        rows = self.gw.lake.read("ops/dq_result").to_pylist()
        rows.sort(key=lambda r: r["at"], reverse=True)
        keep = ("at", "dataset", "partition", "rule", "dimension", "severity", "status", "score")
        return {"results": [{k: r[k] for k in keep} for r in rows[:200]]}

    def profile(self, user, request):
        """360 of one student, through the gate with the user's own row filter."""
        d = self.gw.require(user, "profile")
        ent = request.path_params["entity"]
        k = key(ent)
        sql = (f"SELECT d.entity_id, d.full_name, d.city, d.program, d.status, (SELECT"
               f" sum(seconds) FROM fact_activity_daily a WHERE a.student_key = '{k}') AS seconds,"
               f" (SELECT round(avg(score), 2) FROM fact_assessment s WHERE s.student_key = '{k}')"
               f" AS avg_score FROM dim_student d WHERE d.student_key = '{k}'")  # k is a hex digest
        r = self.gw._run(user, self.gw._narrow(user, d), sql, "profile")
        if not r.rows:
            return {"code": "NO_PERMISSION"}, 403  # same answer for absent and not yours
        return {"query_id": r.query_id, "snapshot": r.snapshot,
                "profile": dict(zip(r.columns, r.rows[0]))}

    def unmerge(self, user, request, b):
        self.gw.require(user, "unmerge")
        reason, ref = b.get("reason"), request.path_params["ref"]
        system, _, rid = ref.partition(":")
        if not isinstance(reason, str) or not reason.strip() or not rid:
            raise Rejected("BAD_REQUEST")
        self.gw.audit.write(user.name, "allow", "unmerge", purpose=reason[:200])
        try:
            others = Ledger(self.home / "identity.db").unmerge((system, rid), user.name, reason)
        except Refused:
            raise Rejected("BAD_REQUEST") from None
        return {"separated_from": len(others), "note": "Gold đổi sau lần dựng kế tiếp"}

    def erasure(self, user, _, b):
        """Recorded for the operator; the erasure itself runs with writers stopped."""
        self.gw.require(user, "erase")
        if not isinstance(b.get("entity"), str) or not str(b.get("reason") or "").strip():
            raise Rejected("BAD_REQUEST")
        job = uuid.uuid4().hex
        self.gw.audit.write(user.name, "allow", "erasure_requested", purpose=f"job {job}")
        box = self.home / "requests"
        box.mkdir(exist_ok=True)
        fd = os.open(box / f"erase-{job}.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"entity": b["entity"], "reason": b["reason"], "actor": user.name}, f)
        return {"job_id": job}, 202

    def audit_page(self, user, request):
        self.gw.require(user, "audit")
        try:
            after = int(request.query_params.get("after", "0"))
        except ValueError:
            raise Rejected("BAD_REQUEST") from None
        rows = self.gw.audit.page(after)
        return {"events": rows, "next": rows[-1]["seq"] if rows else None,
                "chain_ok": self.gw.audit.verify()}

    def me(self, user, _):
        from authz.pdp import ACTIONS

        return {"name": user.name, "role": user.role,
                "actions": sorted(a for a, r in ACTIONS.items() if user.role in r)}

    def app(self) -> Starlette:
        async def page(request: Request):
            name = request.path_params.get("file", "index.html")
            if name not in ("index.html", "app.js", "style.css"):
                return _json({"code": "BAD_REQUEST"}, 404)
            return FileResponse(UI / name, headers=HEADERS)

        async def missing(request, exc):
            return _json({"code": "BAD_REQUEST"}, exc.status_code)

        return Starlette(routes=[
            Route("/", page), Route("/{file}", page),
            Route("/v1/me", self.route(self.me)),
            Route("/v1/query", self.route(self.query, True), methods=["POST"]),
            Route("/v1/ask", self.route(self.ask, True), methods=["POST"]),
            Route("/v1/lineage/{column}", self.route(self.lineage)),
            Route("/v1/catalog", self.route(self.catalog)),
            Route("/v1/quality", self.route(self.quality)),
            Route("/v1/student/{entity}", self.route(self.profile)),
            Route("/v1/identity/{ref}/unmerge", self.route(self.unmerge, True), methods=["POST"]),
            Route("/v1/privacy/erasure", self.route(self.erasure, True), methods=["POST"]),
            Route("/v1/audit", self.route(self.audit_page)),
        ], exception_handlers={404: missing, 405: missing})


def create(home: Path) -> Starlette:
    pepper = os.environ.get("LAKE_PEPPER", "")
    if len(pepper) < 16:
        raise SystemExit("LAKE_PEPPER must be set (make env)")
    gw = Gateway(Lake(home / "lake"), Store(home / "auth.db"), Audit(home / "audit.db"),
                 pepper.encode())
    return Api(gw, home, Asker(gw)).app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create(Path(os.environ.get("LAKE_HOME", "data")).resolve()), host="127.0.0.1",
                port=int(sys.argv[1]) if len(sys.argv) > 1 else 9130, access_log=False,
                log_level="warning", server_header=False)
