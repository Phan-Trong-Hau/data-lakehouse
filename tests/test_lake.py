import json
import random

import pyarrow as pa
import pytest
from deltalake import DeltaTable

from lakehouse import generate
from lakehouse.gate import Access, Denied, rewrite, run
from lakehouse.ingest import Ingestor
from lakehouse.transform import build


def table(root, name):
    return DeltaTable(str(root / name)).to_pyarrow_table()


def test_generator_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert generate.activity(a) == generate.activity(b)
    assert a.read_bytes() == b.read_bytes()


def test_rerun_and_quarantine_match_truth(tmp_path):
    truth = generate.activity(tmp_path / "x.csv")
    ing = Ingestor(tmp_path / "lh")
    first = ing.ingest("lms.activity", tmp_path / "x.csv")
    for _ in range(2):
        assert ing.ingest("lms.activity", tmp_path / "x.csv")["reused"]
    assert first["rows_in"] == first["rows_ok"] + first["rows_bad"] == 1000
    bad = table(tmp_path / "lh", "quarantine/lms.activity").to_pylist()
    assert {dict(json.loads(r["raw"]))["event_id"]: r["reason"] for r in bad} == truth
    assert table(tmp_path / "lh", "bronze/lms.activity").num_rows == first["rows_ok"]


@pytest.mark.parametrize("point", ["before_bronze", "after_bronze", "before_meta"])
def test_crash_then_retry_never_duplicates(tmp_path, point):
    generate.activity(tmp_path / "x.csv")

    def crash(p):
        if p == point:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        Ingestor(tmp_path / "lh", crash).ingest("lms.activity", tmp_path / "x.csv")
    res = Ingestor(tmp_path / "lh").ingest("lms.activity", tmp_path / "x.csv")
    assert table(tmp_path / "lh", "bronze/lms.activity").num_rows == res["rows_ok"]
    assert table(tmp_path / "lh", "quarantine/lms.activity").num_rows == res["rows_bad"]


def test_contract_violation(tmp_path):
    (tmp_path / "x.csv").write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        Ingestor(tmp_path / "lh").ingest("lms.activity", tmp_path / "x.csv")


def test_build_independent_of_file_order(tmp_path):
    lines = None
    generate.activity(tmp_path / "x.csv", 300)
    lines = (tmp_path / "x.csv").read_text().splitlines()
    body = lines[1:]
    random.Random(1).shuffle(body)
    (tmp_path / "y.csv").write_text("\n".join([lines[0], *body]) + "\n")
    out = []
    for n in "xy":
        Ingestor(tmp_path / n).ingest("lms.activity", tmp_path / f"{n}.csv")
        out.append(build(tmp_path / n))
    assert out[0]["silver"].equals(out[1]["silver"])
    assert out[0]["gold"].equals(out[1]["gold"])


DATA = {
    "gold": pa.table({"student_ref": ["s1", "s2"], "course": ["AAA", "BBB"], "secret": [1, 2]}),
    "payroll": pa.table({"pay": [9]}),
}
POLICY = {"gold": Access(("student_ref", "course"), "course", ("AAA",))}


@pytest.mark.parametrize("sql", [
    "SELECT * FROM gold", "SELECT g.* FROM gold g", "SELECT * FROM GOLD",
    "WITH c AS (SELECT * FROM gold) SELECT * FROM c",
    "SELECT * FROM (SELECT * FROM gold) z",
    "SELECT * FROM gold UNION SELECT * FROM gold",
    "SELECT * FROM gold WHERE 1=1 OR course='BBB'",
    "SELECT a.* FROM gold a WHERE EXISTS (SELECT 1 FROM gold b WHERE b.course = a.course)",
])
def test_rows_and_columns_are_filtered(sql):
    rows = run(sql, POLICY, DATA).to_pylist()
    assert rows == [{"student_ref": "s1", "course": "AAA"}]


@pytest.mark.parametrize("sql", [
    "DROP TABLE gold", "SELECT 1; SELECT 2", "SELECT * FROM payroll", "SELECT secret FROM gold",
    "SELECT * FROM gold UNION SELECT pay, pay FROM payroll",
    "SELECT * FROM read_csv('/etc/passwd')", "SELECT * FROM '/etc/passwd'",
    "SELECT * FROM main.gold", "SELECT * FROM information_schema.tables",
    "SELECT * FROM duckdb_settings()", "SELECT * FROM duckdb_tables",
    "WITH gold AS (SELECT 1) SELECT * FROM gold",
    "SELECT * FROM (WITH payroll AS (SELECT 1) SELECT 1) a, payroll",
    "WITH a AS (SELECT * FROM payroll), payroll AS (SELECT 1) SELECT * FROM a",
    "WITH RECURSIVE a AS (SELECT 1 UNION ALL SELECT * FROM a) SELECT * FROM a",
    "SELECT getenv('HOME')", "SELECT * FROM gold, LATERAL (SELECT 1)",
    "COPY gold TO '/tmp/x'", "ATTACH 'x.db'", "INSTALL httpfs", "PRAGMA database_list",
    "SET lock_configuration=false", "SELECT * FROM gold TABLESAMPLE 10%", "FROM payroll",
    "SELECT * FROM query('select * from payroll')", "SELECT * FROM query_table('payroll')",
    "SELECT COLUMNS('.*') FROM payroll", "SELECT (SELECT pay FROM payroll)", "", "((",
])
def test_attacks_are_denied(sql):
    with pytest.raises(Denied):
        run(sql, POLICY, DATA)


def test_filter_value_cannot_inject():
    p = {"gold": Access(("course",), "course", ("x' OR '1'='1",))}
    assert run("SELECT * FROM gold", p, DATA).num_rows == 0


def test_empty_scope_sees_nothing():
    p = {"gold": Access(("course",), "course", ())}
    assert run("SELECT * FROM gold", p, DATA).num_rows == 0


def test_timeout():
    big = {"gold": pa.table({"course": ["AAA"] * 20000})}
    p = {"gold": Access(("course",))}
    with pytest.raises(Denied, match="TIMEOUT"):
        run("SELECT count(*) FROM gold a, gold b, gold c WHERE a.course < b.course "
            "OR b.course <= c.course", p, big, timeout_s=0.3)


def test_row_cap():
    assert rewrite("SELECT course FROM gold", POLICY, 7).endswith("LIMIT 7")
