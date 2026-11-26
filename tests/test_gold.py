import json
import math
from pathlib import Path

import pytest

from lakehouse.warehouse import connect
from tests.oracle import answers

QUERIES = Path(__file__).parent.parent / "queries"


def same(x, y):
    if isinstance(x, float) or isinstance(y, float):
        return math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-5)
    return x == y


@pytest.fixture(scope="module")
def expected(world):
    return answers(world["landing"])


@pytest.mark.parametrize("n", range(1, 21))
def test_question_matches_independent_oracle(world, expected, n):
    con = connect(world["wh"])
    got = con.execute((QUERIES / f"q{n:02}.sql").read_text()).fetchall()
    con.close()
    want = expected[n]
    assert want, "an empty expectation proves nothing"
    assert len(got) == len(want)
    assert all(len(g) == len(w) and all(map(same, g, w)) for g, w in zip(got, want)), (got, want)


def test_quarantine_matches_answer_key_and_every_batch_reconciles(world):
    truth = json.loads((world["truth"] / "errors.json").read_text())
    want = {(e["key"], e["error"]) for e in truth
            if e["error"] in ("missing_student", "bad_duration", "bad_time")}
    rows = world["lake"].read("quarantine/lms.activity").to_pylist()
    got = {(dict(json.loads(r["raw"]))["event_id"], r["reason"]) for r in rows}
    assert got == want
    for ds in ("lms.activity", "crm.student", "finance.payment"):
        assert all(b["unexplained"] == 0 for b in world["ing"].reconcile(ds))


def test_answer_key_never_reaches_the_lake(world):
    assert not any("truth" in str(p) or "errors.json" in p.name
                   for p in (world["root"] / "lake").rglob("*"))
    refs = json.loads((world["truth"] / "identity.json").read_text())
    blob = b"".join(p.read_bytes() for p in world["landing"].rglob("*.csv"))
    assert not any(x["person_id"].encode() in blob for x in refs)


def test_star_joins_do_not_multiply_rows(world):
    con = connect(world["wh"])
    for fact in ("fact_activity_daily", "fact_enrollment_snapshot"):
        a, b = con.execute(
            f"SELECT (SELECT count(*) FROM gold.{fact}), (SELECT count(*) FROM gold.{fact}"
            " JOIN gold.dim_student USING (student_key) JOIN gold.dim_course USING (course_key)"
            " JOIN gold.dim_date USING (date_key))").fetchone()
        assert a == b > 0
    con.close()
