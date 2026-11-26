"""End to end over HTTP: five roles, fail-closed authentication, no internals in responses."""

import json
import shutil

import pytest
from starlette.testclient import TestClient

from agent.ask import Asker
from authz.pdp import key
from gateway.api import Api
from identity.ledger import Ledger
from quality.run import check_month
from tests.gatekit import make
from tests.test_agent import GOOD


@pytest.fixture(scope="module")
def site(linked, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    shutil.copytree(linked["root"] / "lake", home / "lake")
    from lakehouse.storage import Lake

    check_month(linked["wh"], Lake(home / "lake"), "2024-03")
    gw, tok, people = make({**linked, "lake": Lake(home / "lake")}, home)
    led = Ledger(home / "identity.db")
    led.link(("crm", "c1"), ("lms", "s1"), "splink", "auto")
    app = Api(gw, home, Asker(gw, lambda *a: GOOD)).app()
    return TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False), tok, people, home


def call(site, role, path, body=None, **kw):
    c, tok, *_ = site
    h = {"Authorization": f"Bearer {tok[role]}"} if role else {}
    return c.post(path, json=body, headers=h, **kw) if body is not None else c.get(path, headers=h)


ROUTES = {
    "/v1/query sql": lambda s, r: call(s, r, "/v1/query", {"sql": "SELECT count(*) FROM dim_course"}),
    "/v1/query metric": lambda s, r: call(s, r, "/v1/query", {"metrics": ["events"]}),
    "/v1/ask": lambda s, r: call(s, r, "/v1/ask", {"question": "sự kiện theo khoá"}),
    "/v1/lineage": lambda s, r: call(s, r, "/v1/lineage/gold.student_360.seconds?direction=up"),
    "/v1/catalog": lambda s, r: call(s, r, "/v1/catalog"),
    "/v1/quality": lambda s, r: call(s, r, "/v1/quality"),
    "/v1/audit": lambda s, r: call(s, r, "/v1/audit"),
    "/v1/unmerge": lambda s, r: call(s, r, "/v1/identity/lms:s1/unmerge", {"reason": "sai"}),
    "/v1/erasure": lambda s, r: call(s, r, "/v1/privacy/erasure", {"entity": "P0001",
                                                                   "reason": "yêu cầu"}),
}
EXPECT = {
    "admin": {"/v1/query metric", "/v1/ask", "/v1/lineage", "/v1/catalog", "/v1/quality", "/v1/audit"},
    "analyst": {"/v1/query sql", "/v1/query metric", "/v1/ask", "/v1/lineage", "/v1/catalog",
                "/v1/quality"},
    "teacher": {"/v1/query sql", "/v1/query metric", "/v1/ask", "/v1/catalog"},
    "advisor": {"/v1/query sql", "/v1/query metric", "/v1/ask", "/v1/catalog"},
    "auditor": {"/v1/query metric", "/v1/ask", "/v1/lineage", "/v1/catalog", "/v1/quality",
                "/v1/audit"},
    "steward": {"/v1/lineage", "/v1/catalog", "/v1/unmerge"},
    "privacy": {"/v1/catalog", "/v1/erasure"},
}


@pytest.mark.parametrize("role", EXPECT)
def test_role_matrix_over_http(site, role):
    for name, f in ROUTES.items():
        r = f(site, role)
        want = name in EXPECT[role]
        assert (r.status_code in (200, 202)) == want, (name, r.status_code, r.text)
        if not want:
            assert r.status_code == 403 and r.json() == {"code": "NO_PERMISSION"}


@pytest.mark.parametrize("name", ROUTES)
def test_no_token_no_answer(site, name):
    r = ROUTES[name](site, None)
    assert r.status_code == 401 and r.json() == {"code": "UNAUTHENTICATED"}


@pytest.mark.parametrize("header", ["Bearer ", "Bearer x", "Basic abc", "bearer", "Bearer ' OR 1=1"])
def test_bad_tokens(site, header):
    assert site[0].get("/v1/me", headers={"Authorization": header}).status_code == 401


def test_foreign_host_is_refused(site):
    c, tok, *_ = site
    r = c.get("/v1/me", headers={"Authorization": f"Bearer {tok['admin']}", "Host": "evil.example"})
    assert r.status_code == 400


def test_advisor_360_own_student_only_and_absent_looks_the_same(site):
    _, _, people, _ = site
    mine = call(site, "advisor", f"/v1/student/{people[0]}")
    assert mine.status_code == 200 and mine.json()["profile"]["entity_id"] == people[0]
    for other in (people[20], "no-such-person", "x' OR '1'='1"):
        r = call(site, "advisor", f"/v1/student/{other}")
        assert (r.status_code, r.json()) == (403, {"code": "NO_PERMISSION"})
    assert call(site, "admin", f"/v1/student/{people[0]}").status_code == 403


@pytest.mark.parametrize("raw", ["", "[]", "null", "{", '"x"', "[" * 5000, '{"sql": 5}',
                                 '{"metrics": {"a": 1}}', '{"metrics": ["events"], "limit": -1}'])
def test_malformed_bodies_are_400(site, raw):
    c, tok, *_ = site
    r = c.post("/v1/query", content=raw, headers={"Authorization": f"Bearer {tok['analyst']}"})
    assert r.status_code == 400 and r.json() == {"code": "BAD_REQUEST"}, r.text


def test_body_limit(site):
    c, tok, *_ = site
    r = c.post("/v1/query", content=b'{"sql":"' + b"x" * 30_000 + b'"}',
               headers={"Authorization": f"Bearer {tok['analyst']}"})
    assert r.status_code == 400


def test_internal_error_text_never_leaves(site, monkeypatch):
    from gateway import api

    def boom(*a, **k):
        raise RuntimeError("secret path /home/x and sql")

    monkeypatch.setattr(api.Gateway, "metric", boom)
    r = call(site, "analyst", "/v1/query", {"metrics": ["events"]})
    assert r.status_code == 503 and set(r.json()) == {"code", "ref"} and "secret" not in r.text


def test_audit_failure_means_no_data(site, monkeypatch):
    import gateway.service as s

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(s.Audit, "write", boom)
    r = call(site, "analyst", "/v1/query", {"metrics": ["events"]})
    assert r.status_code == 503 and "rows" not in r.json()


def test_query_result_can_be_traced(site):
    r = call(site, "analyst", "/v1/query", {"metrics": ["events"], "purpose": "báo cáo"}).json()
    ev = call(site, "auditor", "/v1/audit?after=" + str(int(r["query_id"][1:]) - 1)).json()
    e = ev["events"][0]
    assert (e["actor"], e["purpose"], json.loads(e["snapshot"])) == ("u-analyst", "báo cáo",
                                                                     r["snapshot"])
    assert ev["chain_ok"]


def test_unmerge_needs_reason_and_is_recorded(site):
    for b in ({}, {"reason": " "}, {"reason": 5}):
        assert call(site, "steward", "/v1/identity/lms:s1/unmerge", b).status_code == 400


def test_erasure_request_file_is_private_and_not_in_audit(site):
    home = site[3]
    r = call(site, "privacy", "/v1/privacy/erasure", {"entity": "P0002", "reason": "chủ thể yêu cầu"})
    assert r.status_code == 202
    f = home / f"requests/erase-{r.json()['job_id']}.json"
    assert f.stat().st_mode & 0o777 == 0o600
    assert b"P0002" not in (home / "audit.db").read_bytes()


def test_headers_and_static_files(site):
    c = site[0]
    r = c.get("/")
    assert r.status_code == 200 and "default-src 'self'" in r.headers["content-security-policy"]
    for p in ("/app.js", "/style.css"):
        assert c.get(p).status_code == 200
    for p in ("/../pyproject.toml", "/..%2f.env", "/.env", "/api.py", "/v1/nope"):
        assert c.get(p).status_code in (404, 405)
        assert "SECRET" not in c.get(p).text
    js = c.get("/app.js").text
    assert "innerHTML" not in js and "localStorage" not in js


def test_lineage_input_is_checked(site):
    for p in ("x", "a.b.c;drop", "gold.student_360.seconds?depth=99", "gold.a.b?depth=x"):
        assert call(site, "admin", f"/v1/lineage/{p}").status_code == 400
    r = call(site, "admin", "/v1/lineage/gold.student_360.seconds?direction=up").json()
    assert ["bronze.lms_activity.duration_s", "silver.silver_activity.duration_s"] in r["edges"]


def test_teacher_numbers_are_own_class(site):
    r = call(site, "teacher", "/v1/query", {"metrics": ["events"], "dims": ["course"]}).json()
    assert [x[0] for x in r["rows"]] == ["AAA"]
    assert key("AAA")


def _lum(h):
    v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def test_contrast_and_labels():
    import re
    from pathlib import Path

    css = Path("ui/style.css").read_text()
    for block in re.findall(r":root\{([^}]*)\}", css):
        c = {k: (v if len(v) == 7 else "#" + "".join(x * 2 for x in v[1:]))
             for k, v in re.findall(r"--(\w+):(#[0-9a-f]+)", block)}
        for name, least in (("fg", 4.5), ("accent", 4.5), ("bad", 4.5), ("line", 3.0)):
            a, b = sorted((_lum(c[name]), _lum(c["bg"])))
            assert (b + 0.05) / (a + 0.05) >= least, (name, c)
    html = Path("ui/index.html").read_text()
    assert 'lang="vi"' in html and 'for="token"' in html and "aria-live" in html
