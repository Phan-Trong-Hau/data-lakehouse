import csv
import shutil

import jinja2
import pytest

from lakehouse.ingest import Ingestor
from lakehouse.storage import Lake
from lakehouse.warehouse import DBT, connect, dbt, load_bronze
from tools.dbt_ci import run, table_diff

SKIP = shutil.ignore_patterns("target", "logs")


def edit(tmp_path, file, old, new):
    head = tmp_path / "head"
    shutil.copytree(DBT, head, ignore=SKIP)
    p = head / "models" / file
    assert old in p.read_text()
    p.write_text(p.read_text().replace(old, new))
    return head


def test_unchanged_project_builds_nothing(world, tmp_path):
    head = tmp_path / "head"
    shutil.copytree(DBT, head, ignore=SKIP)
    assert run(DBT, head, world["lake"], tmp_path / "w") == {"built": [], "diff": []}


def test_changed_model_builds_only_downstream(world, tmp_path):
    head = edit(tmp_path, "gold/fact_assessment.sql", "s.score\n", "round(s.score) AS score\n")
    r = run(DBT, head, world["lake"], tmp_path / "w")
    assert r["built"] == ["fact_assessment", "student_360"]
    assert {d["table"] for d in r["diff"]} == {"gold.fact_assessment", "gold.student_360"}


def test_changed_macro_package_reaches_its_users(world, tmp_path):
    head = tmp_path / "head"
    shutil.copytree(DBT, head, ignore=SKIP)
    for p in head.rglob("utils.sql"):
        p.write_text(p.read_text().replace("upper(trim(", "lower(trim("))
    if (head / "dbt_packages").exists():
        shutil.rmtree(head / "dbt_packages")
    r = run(DBT, head, world["lake"], tmp_path / "w")
    assert "silver_activity" in r["built"] and "silver_fin_account" not in r["built"]


def write(path, rows):
    with path.open("w", newline="") as f:
        csv.writer(f).writerows([["event_id", "student_ref", "course", "occurred_at",
                                  "duration_s"], *rows])


def test_incremental_with_late_and_corrected_rows_equals_full_refresh(tmp_path):
    ing = Ingestor(tmp_path / "lh")
    a, b, c = (tmp_path / f"{n}.csv" for n in "abc")
    write(a, [["e1", "s1", "AAA", "2024-05-01T10:00:00", 10],
              ["e2", "s1", "AAA", "2024-05-02T10:00:00", 10]])
    # late event, correction of e1, exact duplicate of e2
    write(b, [["e0", "s1", "AAA", "2024-01-01T10:00:00", 7],
              ["e1", "s1", "BBB", "2024-05-01T11:00:00", 99],
              ["e2", "s1", "AAA", "2024-05-02T10:00:00", 10]])
    write(c, [["e1", "s1", "CCC", "2024-05-01T09:00:00", 1]])  # older than the winner: no effect
    inc, full = tmp_path / "wi/w.duckdb", tmp_path / "wf/w.duckdb"
    for p in (a, b, c):
        ing.ingest("lms.activity", p)
        load_bronze(ing.lake, inc)
        dbt(inc, "run", "--select", "silver_activity")
    load_bronze(Lake(tmp_path / "lh"), full)
    dbt(full, "run", "--select", "silver_activity", "--full-refresh")
    assert table_diff(inc, full) == []
    con = connect(inc)
    rows = con.execute("SELECT event_id, course, duration_s FROM silver.silver_activity"
                       " ORDER BY 1").fetchall()
    con.close()
    assert rows == [("e0", "AAA", 7.0), ("e1", "BBB", 99.0), ("e2", "AAA", 10.0)]


@pytest.mark.parametrize("seed", [1, 2])
def test_input_order_does_not_change_silver(world, tmp_path, seed):
    import random

    ing, rng = Ingestor(tmp_path / "lh"), random.Random(seed)
    files = sorted(world["landing"].rglob("*.csv"))
    files = [f for f in files if f.parent.name != "lms.activity" or f.stem.startswith("2024-03")]
    ref, rng_files = tmp_path / "ref", files[:]
    rng.shuffle(rng_files)
    ing0 = Ingestor(ref)
    for f in files:
        ing0.ingest(f.parent.name, f)
    for f in rng_files:  # files shuffled and rows shuffled
        head, *body = f.read_text().splitlines()
        rng.shuffle(body)
        g = tmp_path / "x.csv"
        g.write_text("\n".join([head, *body]) + "\n")
        ing.ingest(f.parent.name, g)
    for name, root in (("a", ref), ("b", tmp_path / "lh")):
        wh = tmp_path / name / "w.duckdb"
        load_bronze(Lake(root), wh)
        dbt(wh, "seed")
        dbt(wh, "run")
    diff = table_diff(tmp_path / "a/w.duckdb", tmp_path / "b/w.duckdb")
    stg = {"silver.stg_student_change", "silver.stg_enrollment_change"}  # carry batch ids
    diff = [d for d in diff if d["table"] not in stg]
    assert [d for d in diff if d["table"] != "silver.silver_activity"] == []
    con = connect(tmp_path / "a/w.duckdb")
    con.execute(f"ATTACH '{tmp_path}/b/w.duckdb' AS b")
    q = ("SELECT * EXCLUDE (_batch_id, _load_seq) FROM {}silver.silver_activity")
    assert con.execute(f"{q.format('')} EXCEPT ALL {q.format('b.')}").fetchall() == []
    con.close()


def test_text_time_and_code_cleaning(tmp_path):
    con = connect(tmp_path / "x.duckdb")
    macro = (DBT / "packages_local/lake_utils/macros/utils.sql").read_text()
    mod = jinja2.Template(macro).module
    utc, clean, day = mod.to_utc, mod.clean_text, mod.local_date
    one = lambda e, v: con.execute(f"SELECT {e} FROM (SELECT ?::VARCHAR AS c)", [v]).fetchone()[0]
    assert str(one(utc("c"), "2024-01-01T00:30:00")) == "2023-12-31 17:30:00"
    assert str(one(utc("c"), "2024-01-01T00:30:00+07:00")) == "2023-12-31 17:30:00"
    assert str(one(utc("c"), "2024-01-01T00:30:00Z")) == "2024-01-01 00:30:00"
    assert str(one(day(utc("c")), "2024-01-01T00:30:00")) == "2024-01-01"
    assert one(clean("c"), "  Huế   city ") == "Huế city"
    assert one(clean("c"), "   ") is None
    con.close()
