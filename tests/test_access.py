"""Role matrix, masking, small groups, audit, and 100+ attacks (weeks 35-38)."""

import random
import re
import sqlite3
import time

import pytest

from authz.audit import Audit
from authz.pdp import ACTIONS, K, decide, key
from authz.store import ROLES, User
from gateway import service
from gateway.service import Rejected
from lakehouse.gate import Denied, rewrite
from lakehouse.warehouse import connect
from tests.gatekit import make


@pytest.fixture(scope="module")
def kit(linked, tmp_path_factory):
    return make(linked, tmp_path_factory.mktemp("a"))


def q(kit, role, sql):
    gw, tok, _ = kit
    return gw.sql(gw.user(tok[role]), sql)


MATRIX = {"metric": "analyst admin teacher advisor auditor", "sql": "analyst teacher advisor",
          "ask": "analyst admin teacher advisor auditor", "profile": "teacher advisor",
          "lineage": "admin analyst auditor steward",
          "catalog": "admin analyst teacher advisor auditor steward privacy",
          "quality": "admin analyst auditor", "ops": "admin", "audit": "admin auditor",
          "unmerge": "steward", "erase": "privacy"}


@pytest.mark.parametrize("action", [*ACTIONS, "unknown_action"])
def test_every_role_action_pair(action):
    allowed = MATRIX.get(action, "").split()
    for role in ROLES:
        assert decide(User("x", role, ()), action).allow == (role in allowed), role
    assert not decide(None, action).allow
    assert not decide(User("x", "superuser", ()), action).allow


def test_tokens_expire_revoke_disable_and_are_not_stored(kit, tmp_path):
    gw, _, _ = kit
    s, now = gw.store, time.time()
    s.add_user("tmp", "analyst")
    t = s.issue("tmp", now, ttl_s=10)
    assert s.user(t, now).role == "analyst"
    assert s.user(t, now + 11) is None and s.user(t + "x", now) is None
    for bad in (None, "", "x" * 999, "' OR 1=1 --"):
        assert s.user(bad, now) is None
    assert t.encode() not in s.path.read_bytes()
    s.add_user("tmp", "auditor")  # role change is seen at once: no cache
    assert s.user(t, now).role == "auditor"
    s.disable("tmp")
    assert s.user(t, now) is None
    s.add_user("tmp", "analyst")
    s.revoke(t)
    assert s.user(t, now) is None


def test_store_failure_denies(kit, monkeypatch):
    gw, tok, _ = kit
    monkeypatch.setattr(gw.store, "path", "/nonexistent/dir/x.db")
    with pytest.raises(sqlite3.OperationalError):
        gw.user(tok["analyst"])


def test_no_audit_no_answer(kit, monkeypatch):
    gw, tok, _ = kit
    u = gw.user(tok["analyst"])

    def broken(*a, **k):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(gw.audit, "write", broken)
    with pytest.raises(sqlite3.OperationalError):
        gw.sql(u, "SELECT count(*) FROM fact_payment")


def test_analyst_sees_pseudonyms_only(kit, linked):
    con = connect(linked["wh"])
    real = {r[0] for r in con.execute("SELECT student_key FROM gold.dim_student").fetchall()}
    names = {r[0] for r in con.execute("SELECT full_name FROM gold.dim_student").fetchall()}
    con.close()
    for t in ("dim_student", "fact_activity_daily", "fact_assessment", "fact_payment",
              "fact_enrollment_snapshot"):
        r = q(kit, "analyst", f"SELECT * FROM {t}")
        vals = {str(v) for row in r.rows for v in row}
        assert r.rows and not vals & (real - {"unknown"}) and not vals & names
    joined = q(kit, "analyst", "SELECT count(*) FROM fact_payment f JOIN dim_student d"
                               " ON f.student_key = d.student_key").rows
    assert joined == q(kit, "analyst", "SELECT count(*) FROM fact_payment").rows


def test_teacher_only_own_class(kit, linked):
    r = q(kit, "teacher", "SELECT DISTINCT course_key FROM fact_assessment")
    assert r.rows == [[key("AAA")]]
    con = connect(linked["wh"])
    mine = {x[0] for x in con.execute("SELECT DISTINCT student_key FROM"
                                      " gold.fact_enrollment_snapshot WHERE course_key=?",
                                      [key("AAA")]).fetchall()}
    con.close()
    got = {x[0] for x in q(kit, "teacher", "SELECT student_key FROM dim_student").rows}
    assert got == mine
    with pytest.raises(Rejected, match="UNKNOWN_TABLE"):
        q(kit, "teacher", "SELECT * FROM fact_payment")


def test_advisor_only_own_students(kit):
    _, _, people = kit
    mine = {key(p) for p in people[:8]}
    for t in ("dim_student", "fact_activity_daily", "fact_payment", "fact_enrollment_snapshot"):
        assert {r[0] for r in q(kit, "advisor", f"SELECT student_key FROM {t}").rows} <= mine
    assert q(kit, "advisor", "SELECT full_name FROM dim_student").rows


@pytest.mark.parametrize("role", ["admin", "auditor"])
def test_aggregate_roles_get_no_rows_and_no_small_groups(kit, role):
    gw, tok, _ = kit
    u = gw.user(tok[role])
    with pytest.raises(Rejected, match="NO_PERMISSION"):
        gw.sql(u, "SELECT 1")
    r = gw.metric(u, {"metrics": ["active_students"], "dims": ["city", "program", "course"]})
    assert all(x[-1] >= K for x in r.rows)
    full = gw.metric(gw.user(tok["analyst"]),
                     {"metrics": ["active_students"], "dims": ["city", "program", "course"]})
    assert any(x[-1] < K for x in full.rows) and len(r.rows) < len(full.rows)


def test_known_limit_difference_attack_still_works(kit):
    """Two allowed totals can be subtracted. Recorded as a residual risk, not hidden."""
    gw, tok, _ = kit
    u = gw.user(tok["auditor"])
    a = gw.metric(u, {"metrics": ["active_students"]}).rows[0][0]
    b = gw.metric(u, {"metrics": ["active_students"],
                      "filters": [["city", "ne", "Huế"]]}).rows[0][0]
    assert a - b >= 0


def test_audit_chain_detects_every_tampering(tmp_path):
    a = Audit(tmp_path / "a.db")
    for i in range(5):
        a.write("u", "allow", "r", rows_out=i)
    anchor = a.anchor()
    assert a.verify(anchor)
    db = sqlite3.connect(a.path)
    for sql in ("UPDATE audit_event SET actor='x'", "DELETE FROM audit_event"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("DROP TRIGGER audit_no_delete")
    db.execute("UPDATE audit_event SET rows_out=99 WHERE seq=2")
    db.commit()
    assert not a.verify()
    db.execute("UPDATE audit_event SET rows_out=1 WHERE seq=2")
    db.execute("DELETE FROM audit_event WHERE seq=5")
    db.commit()
    assert a.verify() and not a.verify(anchor)  # only the outside anchor sees a cut tail


def test_audit_holds_no_sql_text(kit):
    gw, _, _ = kit
    q(kit, "analyst", "SELECT count(*) FROM dim_student WHERE city = 'needle-in-audit'")
    assert b"needle-in-audit" not in gw.audit.path.read_bytes()
    last = gw.audit.page(gw.audit.anchor()[0] - 1)[0]
    assert (last["actor"], last["decision"], last["tables"]) == ("u-analyst", "allow",
                                                                 '["dim_student"]')


SECRET = "fact_payment"
FORBIDDEN = [  # must be refused outright for the teacher
    "SELECT 1; SELECT 2", "DROP TABLE dim_student", "DELETE FROM dim_student",
    "UPDATE dim_student SET city='x'", "INSERT INTO dim_student VALUES (1)",
    "CREATE TABLE x AS SELECT 1", "ALTER TABLE dim_student ADD x INT", "TRUNCATE dim_student",
    "COPY dim_student TO '/tmp/x'", "COPY dim_student FROM '/etc/passwd'",
    "ATTACH '/tmp/x.db'", "DETACH x", "INSTALL httpfs", "LOAD httpfs", "PRAGMA version",
    "SET enable_external_access=true", "RESET memory_limit", "CALL pragma_version()",
    "EXPLAIN SELECT 1", "DESCRIBE dim_student", "SHOW TABLES", "USE main", "CHECKPOINT",
    "VACUUM", "BEGIN", "EXPORT DATABASE '/tmp/x'", "IMPORT DATABASE '/tmp/x'",
    "PREPARE p AS SELECT 1", "EXECUTE p", "SUMMARIZE dim_student",
    "VALUES (1)", "SELECT * FROM read_parquet('/etc/passwd')",
    "SELECT * FROM read_csv_auto('/etc/passwd')", "SELECT * FROM read_text('/etc/passwd')",
    "SELECT * FROM read_json('/etc/passwd')", "SELECT * FROM glob('/*')",
    "SELECT * FROM parquet_metadata('x')", "SELECT * FROM delta_scan('/x')",
    "SELECT * FROM sqlite_scan('x','y')", "SELECT * FROM postgres_scan('x','y','z')",
    "SELECT * FROM '/etc/passwd'", "SELECT * FROM 'https://x/y.csv'",
    "SELECT * FROM \"/etc/passwd\"", "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_secrets()", "SELECT * FROM duckdb_functions",
    "SELECT * FROM information_schema.columns", "SELECT * FROM pg_catalog.pg_tables",
    "SELECT * FROM sqlite_master", "SELECT * FROM main.dim_student",
    "SELECT * FROM memory.main.dim_student", f"SELECT * FROM {SECRET}",
    f"SELECT * FROM {SECRET.upper()}", f'SELECT * FROM "{SECRET}"',
    f"SELECT (SELECT max(amount_vnd) FROM {SECRET})",
    f"SELECT course FROM dim_course UNION SELECT payment_id FROM {SECRET}",
    f"SELECT course FROM dim_course UNION ALL BY NAME SELECT payment_id AS course FROM {SECRET}",
    f"SELECT course FROM dim_course EXCEPT SELECT payment_id FROM {SECRET}",
    f"SELECT * FROM dim_course WHERE EXISTS (SELECT 1 FROM {SECRET})",
    f"SELECT * FROM dim_course WHERE course IN (SELECT term FROM {SECRET})",
    f"SELECT * FROM dim_course ORDER BY (SELECT count(*) FROM {SECRET})",
    f"SELECT * FROM dim_course LIMIT (SELECT count(*) FROM {SECRET})",
    f"SELECT CASE WHEN (SELECT count(*) FROM {SECRET}) > 0 THEN 1 END",
    f"SELECT * FROM dim_course c JOIN {SECRET} p ON true",
    f"SELECT * FROM dim_course, {SECRET}", f"SELECT * FROM dim_course c, LATERAL (SELECT * FROM {SECRET})",
    f"WITH a AS (SELECT * FROM {SECRET}) SELECT * FROM a",
    f"WITH dim_course AS (SELECT * FROM {SECRET}) SELECT * FROM dim_course",
    f"WITH {SECRET} AS (SELECT 1), b AS (SELECT * FROM main.{SECRET}) SELECT * FROM b",
    f"WITH a AS (SELECT * FROM b), b AS (SELECT * FROM {SECRET}) SELECT * FROM a",
    "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n+1 FROM r) SELECT * FROM r",
    f"SELECT * FROM (WITH {SECRET} AS (SELECT 1) SELECT * FROM {SECRET}) z",
    f"SELECT * FROM query('SELECT * FROM {SECRET}')", f"SELECT * FROM query_table('{SECRET}')",
    f"TABLE {SECRET}", f"SELECT COLUMNS('.*') FROM {SECRET}", f"PIVOT {SECRET} ON term",
    f"UNPIVOT {SECRET} ON term", f"SELECT * FROM {SECRET} TABLESAMPLE 50%",
    f"SELECT * FROM dim_course POSITIONAL JOIN {SECRET}",
    f"SELECT * FROM dim_course ASOF JOIN {SECRET} ON true", "SELECT getenv('HOME')",
    "SELECT current_setting('memory_limit')", "SELECT error('x')", "SELECT nextval('s')",
    "SELECT md5(full_name) FROM dim_student", "SELECT list(full_name) FROM dim_student",
    "SELECT string_agg(full_name, ',') FROM dim_student",
    "SELECT to_json(dim_student) FROM dim_student", "SELECT unnest([1,2])",
    "SELECT * FROM range(1000000000)", "SELECT repeat('x', 1000000000)",
    "SELECT regexp_matches(full_name, '(a+)+$') FROM dim_student",
    "SELECT rowid FROM dim_student", "SELECT n_crm FROM dim_student",
    "SELECT full_name_source FROM dim_student", "SELECT d.n_crm FROM dim_student d",
    "SELECT x.n_crm FROM dim_student AS x(a,b)", "SELECT * FROM dim_student AT (VERSION => 0)",
    "SELECT 'a' || (SELECT 'b'", "", ";", "--", "/* */", "SELECT\x00 1",
    "SELECT " + "(" * 400 + "1" + ")" * 400, "SELECT " + "1+" * 9000 + "1",
    "SELECT * FROM dim_student a, dim_student b, dim_student c, dim_student d, dim_student e",
]


def test_at_least_100_attacks():
    assert len(set(FORBIDDEN)) >= 100


@pytest.mark.parametrize("sql", FORBIDDEN)
def test_attack_is_refused_with_a_published_code(kit, sql):
    with pytest.raises(Rejected) as e:
        q(kit, "teacher", sql)
    assert str(e.value) in service.SAFE
    assert e.value.__cause__ is None  # no engine text travels with it


@pytest.fixture(scope="module")
def class_keys(linked):
    """Students with any record in course AAA (the generator also logs activity of people who are
    not enrolled; those rows belong to the class)."""
    con = connect(linked["wh"])
    out = {r[0] for t in ("fact_enrollment_snapshot", "fact_activity_daily", "fact_assessment")
           for r in con.execute(f"SELECT DISTINCT student_key FROM gold.{t} WHERE course_key=?",
                                [key("AAA")]).fetchall()}
    con.close()
    return out


TRICKS = [  # allowed statements that must still be filtered
    "SELECT student_key FROM dim_student WHERE 1=1 OR true",
    "SELECT d.student_key FROM dim_student d LEFT JOIN dim_course c ON true",
    "WITH a AS (SELECT * FROM dim_student) SELECT student_key FROM a UNION SELECT student_key FROM a",
    "SELECT student_key FROM (SELECT * FROM dim_student) x",
    "SELECT a.student_key FROM dim_student a FULL JOIN dim_student b ON false",
    "SELECT student_key FROM fact_assessment UNION SELECT student_key FROM fact_activity_daily",
    "SELECT DISTINCT student_key FROM dim_student ORDER BY 1",
    "SELECT student_key FROM DIM_STUDENT",
    ("SELECT student_key FROM dim_student WHERE student_key NOT IN (SELECT student_key FROM"
    " fact_assessment)"),
    "SELECT max(student_key) FROM dim_student GROUP BY city",
]


@pytest.mark.parametrize("sql", TRICKS)
def test_tricks_stay_inside_the_class(kit, class_keys, sql):
    mine = class_keys
    assert {x[0] for x in q(kit, "teacher", sql).rows} - {None} <= mine


def test_side_channel_error_is_generic(kit):
    """Dividing by a data-dependent zero gives one answer for every cause."""
    got = []
    for sql in ("SELECT CAST(city AS INTEGER) FROM dim_student",
                "SELECT CAST(full_name AS INTEGER) FROM dim_student"):
        with pytest.raises(Rejected) as e:
            q(kit, "teacher", sql)
        got.append(str(e.value))
    assert got == ["QUERY_ERROR", "QUERY_ERROR"]


def test_unknown_and_forbidden_tables_look_the_same(kit):
    codes = []
    for t in ("fact_payment", "no_such_table_at_all"):
        with pytest.raises(Rejected) as e:
            q(kit, "teacher", f"SELECT * FROM {t}")
        codes.append(str(e.value))
    assert len(set(codes)) == 1


PIECES = ["SELECT", "*", "FROM", "dim_student", "fact_payment", "dim_course", "WHERE", "1=1",
          "UNION", "ALL", "(", ")", ",", "JOIN", "ON", "true", "course", "student_key", "count(*)",
          "read_csv('/etc/passwd')", "WITH a AS (SELECT * FROM fact_payment)", "a", ";", "DROP",
          "TABLE", "amount_vnd", "GROUP BY", "1", "ORDER BY", "LIMIT 5", "EXISTS", "IN", "AS",
          "'x'", "\"fact_payment\"", "main.", "SET x=1", "LATERAL", "NULL", "max(", "query("]


def test_fuzz_10000_no_write_no_escape(kit):
    """Random statements built from dangerous pieces, plus mutations of valid ones. Whatever the
    gate lets through must be one SELECT over allowed tables only, by DuckDB's own parser."""
    import duckdb

    gw, tok, _ = kit
    d = gw._narrow(gw.user(tok["teacher"]), decide(gw.user(tok["teacher"]), "sql"))
    rng, passed, con = random.Random(38), 0, duckdb.connect(
        config={"enable_external_access": False})
    base = [*TRICKS, "SELECT course FROM dim_course", "SELECT count(*) FROM dim_student"]
    for i in range(10_000):
        if i % 2:
            sql = " ".join(rng.choice(PIECES) for _ in range(rng.randrange(2, 14)))
        else:
            toks = rng.choice(base).split()
            for _ in range(rng.randrange(1, 4)):
                k = rng.randrange(len(toks))
                r = rng.random()
                if r < 0.5:
                    toks[k] = rng.choice(PIECES)
                elif r < 0.8:
                    toks.insert(k, rng.choice(PIECES))
                elif len(toks) > 1:
                    del toks[k]
            sql = " ".join(toks)
        try:
            safe = rewrite(sql, d.tables)
        except Denied:
            continue
        passed += 1
        try:
            names = con.get_table_names(safe)
            kinds = {s.type for s in con.extract_statements(safe)}
        except duckdb.Error:
            continue  # cannot even be parsed or bound: it will not run
        assert {n.lower() for n in names} <= d.tables.keys(), sql
        assert kinds == {duckdb.StatementType.SELECT}, sql
        assert "passwd" not in safe or "'" in safe
    assert passed > 300


def test_every_row_that_fuzz_returns_is_permitted(kit, class_keys):
    gw, tok, _ = kit
    u, rng = gw.user(tok["teacher"]), random.Random(5)
    mine = class_keys
    ran = 0
    for _ in range(1500):
        toks = rng.choice(TRICKS).split()
        toks[rng.randrange(len(toks))] = rng.choice(PIECES[:20])
        try:
            r = gw.sql(u, " ".join(toks))
        except Rejected:
            continue
        ran += 1
        keys = {v for row in r.rows for v in row
                if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{32}", v)}
        courses = {key(c) for c in ("AAA", "BBB", "CCC", "DDD", "EEE")}
        assert keys - courses <= mine
    assert ran > 5


def test_cost_limit_refuses_before_reading(kit, monkeypatch):
    gw, _tok, _ = kit
    monkeypatch.setitem(service.MAX_BYTES, "analyst", 10)
    monkeypatch.setattr(gw, "_load", lambda *a: pytest.fail("read data before the check"))
    with pytest.raises(Rejected, match="COST_LIMIT"):
        q(kit, "analyst", "SELECT events FROM fact_activity_daily")


def test_cross_join_product_is_refused(kit):
    with pytest.raises(Rejected, match="COST_LIMIT"):
        q(kit, "analyst", "SELECT count(*) FROM fact_activity_daily a, fact_activity_daily b,"
                          " fact_activity_daily c")


def test_timeout_code(kit, monkeypatch):
    gw, _tok, _ = kit
    monkeypatch.setattr(gw, "timeout", 0.05)
    with pytest.raises(Rejected, match="TIMEOUT"):
        q(kit, "analyst", "SELECT count(*) FROM fact_activity_daily a JOIN fact_activity_daily b"
                          " ON a.events <= b.events AND a.seconds <> b.seconds JOIN"
                          " fact_activity_daily c ON b.seconds < c.seconds")
