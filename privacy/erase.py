"""Erase one person from everything under a data home, then prove it by reading every byte.

Scope: landing/ (inbox and the lake's own copy), Bronze, quarantine, Silver, Gold, serving, staging,
ops, stream tables, DuckDB warehouse and dbt files, identity ledger, backups, lineage events.
Out of scope, stated in docs/PRIVACY.md: the source systems, Kafka topics and Postgres WAL (bounded
by their own retention), object-store versions, the test answer key, quarantined rows whose
reference was missing so nobody can tell whose they are.

Why tables are rebuilt and not just DELETE + VACUUM: the Delta log keeps per-file minimum and
maximum values, so identifiers survive in JSON after the data files are gone.
"""

import csv
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from deltalake import CommitProperties, DeltaTable, Transaction, write_deltalake

from authz.audit import Audit
from authz.pdp import key
from identity.ledger import DDL
from lakehouse import backfill, contracts
from lakehouse.ingest import Ingestor
from lakehouse.storage import Lake
from lakehouse.warehouse import build, load_bronze, set_links

SUBJECT = {"student_ref", "lms_ref", "student_id", "payer_ref"}


class Register:
    """Who was erased, as keyed hashes only, so that later deliveries and restores skip them."""

    def __init__(self, path: Path, pepper: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.pepper = path, pepper
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS erased(h TEXT PRIMARY KEY, at TEXT NOT NULL)")
            self.hashes = {r[0] for r in db.execute("SELECT h FROM erased")}

    def _h(self, ref: str) -> str:
        return hmac.new(self.pepper, ref.encode(), hashlib.sha256).hexdigest()

    def add(self, refs: Iterable[str]) -> None:
        with sqlite3.connect(self.path) as db:
            for r in refs:
                db.execute("INSERT OR IGNORE INTO erased VALUES (?,?)",
                           (self._h(r), datetime.now(UTC).isoformat()))
                self.hashes.add(self._h(r))

    def has(self, ref: str) -> bool:
        return self._h(ref) in self.hashes

    def redact(self, source: str, data: bytes) -> bytes:
        """Drop rows about erased people. A file that cannot be parsed is dropped whole when any
        token in it belongs to an erased person."""
        tokens = set(re.findall(rb"[A-Za-z0-9_]+", data))
        if not any(self.has(t.decode()) for t in tokens):
            return data
        try:
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
            rows = list(reader)
            names = reader.fieldnames or []
            if any(None in r or None in r.values() for r in rows):
                raise csv.Error("ragged")
        except (csv.Error, UnicodeDecodeError):
            return b""
        buf = io.StringIO()
        w = csv.DictWriter(buf, names, lineterminator="\n")
        w.writeheader()
        w.writerows(r for r in rows if not any(
            self.has(t) for v in r.values() for t in re.findall(r"[A-Za-z0-9_]+", v)))
        return buf.getvalue().encode()


def identifiers(home: Path, entity: str) -> tuple[list[tuple[str, str]], set[str]]:
    """The person's source refs, and every string that would reveal them."""
    con = duckdb.connect(str(home / "wh/warehouse.duckdb"), read_only=True)
    try:
        refs = con.execute("SELECT system, ref FROM identity.link WHERE entity_id = ?",
                           [entity]).fetchall()
        if not refs:
            raise LookupError("no such entity")
        ids = {r for _, r in refs}
        out = {*ids, entity, key(entity)}
        marks = ",".join("?" * len(ids))
        for t, idc, refc in (("lms_activity", "event_id", "student_ref"),
                             ("lms_assessment", "submission_id", "student_ref"),
                             ("lms_enrollment", "enrollment_id", "student_ref"),
                             ("finance_payment", "payment_id", "payer_ref")):
            out |= {r[0] for r in con.execute(f"SELECT DISTINCT {idc} FROM bronze.{t} WHERE {refc}"
                                              f" IN ({marks})", list(ids)).fetchall()}
        # names, mails and phones count only when nobody else shares them
        for t, refc, cols in (("crm_student", "student_id", ("email", "phone", "full_name")),
                              ("lms_account", "lms_ref", ("email", "full_name")),
                              ("finance_account", "payer_ref", ("phone", "full_name"))):
            for c in cols:
                out |= {r[0] for r in con.execute(
                    f"SELECT DISTINCT {c} FROM bronze.{t} WHERE {refc} IN ({marks}) AND {c} <> ''",
                    list(ids)).fetchall() if _unique(con, r[0], ids)}
    finally:
        con.close()
    return refs, {x for x in out if len(x) >= 5}


def _unique(con, value: str, ids: set[str]) -> bool:
    marks = ",".join("?" * len(ids))
    n = 0
    for t, refc, cols in (("crm_student", "student_id", ("email", "phone", "full_name")),
                          ("lms_account", "lms_ref", ("email", "full_name")),
                          ("finance_account", "payer_ref", ("phone", "full_name"))):
        cond = " OR ".join(f"contains({c}, ?)" for c in cols)
        n += con.execute(f"SELECT count(*) FROM bronze.{t} WHERE ({cond}) AND {refc} NOT IN"
                         f" ({marks})", [value] * len(cols) + list(ids)).fetchone()[0]
    return n == 0


def scan(home: Path, needles: set[str], skip: tuple[str, ...] = ("truth",)) -> dict[str, int]:
    """Hits per area. Raw bytes of every file, plus decoded values of Parquet and DuckDB files
    (compression hides them from a byte search)."""
    raw = re.compile(b"|".join(sorted((re.escape(n.encode()) for n in needles), key=len,
                                      reverse=True)))
    hits: dict[str, int] = {}
    for p in sorted(home.rglob("*")):
        rel = p.relative_to(home)
        if not p.is_file() or rel.parts[0] in skip:
            continue
        blob = p.read_bytes()
        texts = [blob]
        if p.suffix == ".parquet":
            texts += _parquet(p)
        elif p.suffix in (".duckdb", ".db") and blob[8:12] == b"DUCK":
            texts += _duckdb(p)
        n = sum(len(raw.findall(t)) for t in texts) + len(raw.findall(str(rel).encode()))
        if n:
            area = "/".join(rel.parts[:2]) if rel.parts[0] == "lake" else rel.parts[0]
            kind = "log" if "_delta_log" in rel.parts else "data"
            hits[f"{area} ({kind})"] = hits.get(f"{area} ({kind})", 0) + n
    return hits


def _parquet(p: Path) -> list[bytes]:
    return [json.dumps(b.to_pylist(), default=str, ensure_ascii=False).encode()
            for b in pq.ParquetFile(p).iter_batches(50_000)]


def _duckdb(p: Path) -> list[bytes]:
    con = duckdb.connect(str(p), read_only=True)
    try:
        out = []
        for s, t in con.execute("SELECT schema_name, table_name FROM duckdb_tables()").fetchall():
            out += [json.dumps([str(v) for v in r], ensure_ascii=False).encode()
                    for r in con.execute(f'SELECT * FROM "{s}"."{t}"').fetchall()]
        return out
    finally:
        con.close()


def rewrite_table(path: Path, keep) -> None:
    """New table from the rows `keep(table)` returns; positions and tokens are carried over, the
    old directory (log, statistics, every version) is removed."""
    old = DeltaTable(str(path))
    tokens = _tokens(path)
    rows = keep(old.to_pyarrow_table())
    part = old.metadata().partition_columns
    new = path.with_name(path.name + ".rewrite")
    shutil.rmtree(new, ignore_errors=True)
    write_deltalake(str(new), rows, partition_by=part or None, commit_properties=CommitProperties(
        app_transactions=[Transaction(a, v) for a, v in tokens.items()]))
    aside = path.with_name(path.name + ".old")
    os.replace(path, aside)
    os.replace(new, path)
    shutil.rmtree(aside)


def _tokens(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for f in sorted((path / "_delta_log").glob("*.checkpoint.parquet")):
        for r in pq.read_table(f, columns=["txn"])["txn"].to_pylist():
            if r:
                out[r["appId"]] = r["version"]
    for f in sorted((path / "_delta_log").glob("*.json")):
        for line in f.read_text().splitlines():
            t = json.loads(line).get("txn")
            if t:
                out[t["appId"]] = t["version"]
    return out


def erase(home: Path, entity: str, actor: str, reason: str, register: Register,
          audit: Audit) -> dict:
    """Run only while nothing else writes. Interrupted: run again with the same arguments; the
    register is written first, so nothing erased can come back through a later ingest."""
    if not reason.strip():
        raise ValueError("a reason is required")
    refs, needles = identifiers(home, entity)
    ids = {r for _, r in refs}
    audit.write(actor, "allow", "erasure_started", purpose=reason[:200])
    register.add(ids)
    lake = home / "lake"
    _inbox(home / "landing", register)
    ing = Ingestor(Lake(lake), redact=register.redact)
    for ds in contracts.load_all():
        _rebuild_bronze(home, ing, ds, register)
    links = _links(home, ids)
    for d in ("wh", "lake/silver", "lake/gold", "lake/staging", "backups"):
        shutil.rmtree(home / d, ignore_errors=True)
    served = lake / backfill.TARGET
    months = []
    if served.exists():
        months = sorted(set(DeltaTable(str(served)).to_pyarrow_table(columns=["month"])["month"]
                            .to_pylist()))
        shutil.rmtree(served)
    (home / "wh").mkdir()
    wh = home / "wh/warehouse.duckdb"
    load_bronze(ing.lake, wh)
    set_links(wh, links)
    build(ing.lake, wh)
    if months:
        backfill.backfill(ing.lake, months, f"erasure-{audit.anchor()[0]}")
    dq = lake / "ops/dq_result"
    if dq.exists():
        rewrite_table(dq, lambda t: _drop_keys(t, needles))
    for t in (p.parent for p in (lake / "stream").glob("*/_delta_log")):
        rewrite_table(t, lambda t_: _drop_refs(t_, register))
    _ledger(home / "identity.db", ids)
    left = scan(home, needles)
    audit.write(actor, "allow", "erasure_verified" if not left else "erasure_incomplete",
                purpose=reason[:200], rows_out=sum(left.values()))
    return {"refs": len(refs), "identifiers": len(needles), "remaining": left,
            "needles": needles}


def _inbox(inbox: Path, register: Register) -> None:
    manifest = inbox / "manifest.json"
    if not manifest.exists():
        return
    doc = json.loads(manifest.read_text())
    for name, info in doc["files"].items():
        p = inbox / name
        data = p.read_bytes()
        new = register.redact(name.split("/")[0], data)
        if new != data:
            p.write_bytes(new)
            info["sha256"] = hashlib.sha256(new).hexdigest()
            info["rows"] = max(new.count(b"\n") - 1, 0)
    manifest.write_text(json.dumps(doc, indent=1))


def _rebuild_bronze(home: Path, ing: Ingestor, ds: str, register: Register) -> None:
    """Replay every received file, redacted, into a fresh table. The old token of a redacted file
    disappears with its table; redelivery of the original is redacted to the same new identity."""
    folder = home / "lake/landing" / ds
    if not folder.exists():
        return
    order = ing.meta.execute("SELECT sha256 FROM ingest_batch WHERE source=? AND status="
                             "'committed' ORDER BY started_at, batch_id", (ds,))
    files = [(folder / f"{s}.csv").read_bytes() for (s,) in order]
    shutil.rmtree(folder)
    for layer in ("bronze", "quarantine"):
        shutil.rmtree(home / "lake" / layer / ds, ignore_errors=True)
    ing.meta.execute("DELETE FROM ingest_batch WHERE source=?", (ds,))
    for data in files:
        tmp = home / "lake/.erase.csv"
        tmp.write_bytes(register.redact(ds, data))
        if tmp.read_bytes():
            ing.ingest(ds, tmp)
        tmp.unlink()


def _links(home: Path, ids: set[str]) -> list[tuple[str, str, str]]:
    con = duckdb.connect(str(home / "wh/warehouse.duckdb"), read_only=True)
    try:
        return [tuple(r) for r in con.execute("SELECT system, ref, entity_id FROM identity.link")
                .fetchall() if r[1] not in ids]
    finally:
        con.close()


def _drop_keys(t: pa.Table, needles: set[str]) -> pa.Table:
    col = [json.dumps([k for k in json.loads(s) if k not in needles]) if s else s
           for s in t["sample_keys"].to_pylist()]
    return t.set_column(t.schema.get_field_index("sample_keys"), "sample_keys",
                        pa.array(col, pa.string()))


def _drop_refs(t: pa.Table, register: Register) -> pa.Table:
    mask = [not any(register.has(x) for v in r.values() if isinstance(v, str)
                    for x in re.findall(r"[A-Za-z0-9_]+", v)) for r in t.to_pylist()]
    return t.filter(pc.equal(pa.array(mask, pa.bool_()), True))


def _ledger(path: Path, ids: set[str]) -> None:
    """The ledger is append-only for everyone else; erasure writes a new file without the person."""
    if not path.exists():
        return
    tmp = path.with_suffix(".rewrite")
    tmp.unlink(missing_ok=True)
    src, dst = sqlite3.connect(path), sqlite3.connect(tmp)
    dst.executescript(DDL)
    rows = [r for r in src.execute("SELECT * FROM identity_event ORDER BY seq")
            if r[5] not in ids and r[7] not in ids]
    dst.executemany(f"INSERT INTO identity_event VALUES ({','.join('?' * 10)})", rows)
    dst.commit()
    src.close()
    dst.close()
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    os.replace(tmp, path)
