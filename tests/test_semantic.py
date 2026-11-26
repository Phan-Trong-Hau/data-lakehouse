"""50 metric queries: compiler through the gate, against pandas written without the compiler."""

import math
from itertools import product
from pathlib import Path

import pandas as pd
import pytest

from lakehouse.warehouse import connect
from semantic.compiler import Query, Refused, compile_query
from tests.gatekit import make

DIM = {"city": ("dim_student", "student_key", "city"),
       "program": ("dim_student", "student_key", "program"),
       "course": ("dim_course", "course_key", "course"),
       "month": ("dim_date", "date_key", "month"),
       "weekday": ("dim_date", "date_key", "weekday"),
       "calendar_term": ("dim_date", "date_key", "term")}
FACT = {"events": "fact_activity_daily", "seconds": "fact_activity_daily",
        "active_students": "fact_activity_daily", "seconds_per_active": "fact_activity_daily",
        "submissions": "fact_assessment", "avg_score": "fact_assessment",
        "fail_rate": "fact_assessment", "revenue": "fact_payment", "payments": "fact_payment",
        "revenue_per_payment": "fact_payment"}
CALC = {
    "events": lambda g: g["events"].sum(), "seconds": lambda g: g["seconds"].astype(float).sum(),
    "active_students": lambda g: g["student_key"].nunique(),
    "seconds_per_active": lambda g: g["seconds"].astype(float).sum() / g["student_key"].nunique(),
    "submissions": len, "avg_score": lambda g: g["score"].astype(float).mean(),
    "fail_rate": lambda g: (g["score"].astype(float) < 50).sum() / len(g),
    "revenue": lambda g: g["amount_vnd"].sum(), "payments": len,
    "revenue_per_payment": lambda g: g["amount_vnd"].sum() / len(g),
}
DIMS = [(), ("course",), ("month",), ("city",), ("calendar_term", "course"), ("program", "weekday")]
CASES = [(m, d) for m, d in product(CALC, DIMS) if not (
    FACT[m] == "fact_payment" and "course" in d)]


@pytest.fixture(scope="module")
def frames(linked):
    con = connect(linked["wh"])
    out = {t: con.execute(f"SELECT * FROM gold.{t}").df() for t in
           {*FACT.values(), "dim_student", "dim_course", "dim_date"}}
    con.close()
    return out


@pytest.fixture(scope="module")
def kit(linked, tmp_path_factory):
    return make(linked, tmp_path_factory.mktemp("g"))


def norm(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return None
    return v if isinstance(v, str) else float(v)


def test_there_are_at_least_50():
    assert len(CASES) >= 50


@pytest.mark.parametrize("metric,dims", CASES)
def test_metric_matches_pandas(kit, frames, metric, dims):
    f = frames[FACT[metric]]
    for d in dims:
        t, k, c = DIM[d]
        f = f.merge(frames[t][[k, c]].rename(columns={c: f"d_{d}"}), on=k, validate="m:1")
    keys = [f"d_{d}" for d in dims]
    groups = f.groupby(keys, dropna=False) if keys else [((), f)]
    want = {tuple(map(norm, k if isinstance(k, tuple) else (k,))): CALC[metric](g)
            for k, g in groups}
    gw, tok, _ = kit
    r = gw.metric(gw.user(tok["analyst"]), {"metrics": [metric], "dims": list(dims)})
    got = {tuple(map(norm, x[:len(dims)])): float(x[-1]) for x in r.rows}
    assert got.keys() == want.keys() and want
    assert all(math.isclose(got[k], float(want[k]), rel_tol=1e-9) for k in want)


def test_three_places_agree(kit, linked):
    """Compiled metric, hand-written SQL of the business questions, pandas-free CSV oracle."""
    from tests.oracle import answers

    gw, tok, _ = kit
    u, oracle = gw.user(tok["analyst"]), answers(linked["landing"])
    con = connect(linked["wh"])
    for q, body in ((2, {"metrics": ["seconds"], "dims": ["course"]}),
                    (4, {"metrics": ["events"], "dims": ["weekday"]}),
                    (1, {"metrics": ["active_students"], "dims": ["month"]})):
        hand = con.execute((QDIR / f"q{q:02}.sql").read_text()).fetchall()
        got = [tuple(map(norm, r)) for r in gw.metric(u, body).rows]
        assert got == [tuple(map(norm, r)) for r in hand] == [tuple(map(norm, r))
                                                              for r in oracle[q]]
    con.close()


def test_two_facts_do_not_fan_out(kit, frames):
    gw, tok, _ = kit
    r = gw.metric(gw.user(tok["analyst"]), {
        "metrics": ["revenue", "events", "submissions"], "dims": ["city"]})
    tot = [int(sum(x[i] or 0 for x in r.rows)) for i in (1, 2, 3)]
    assert tot == [int(frames["fact_payment"]["amount_vnd"].sum()),
                   int(frames["fact_activity_daily"]["events"].sum()),
                   len(frames["fact_assessment"])]
    naive = frames["fact_payment"].merge(frames["fact_activity_daily"], on="student_key")
    assert naive["amount_vnd"].sum() > 10 * tot[0]  # what a direct join would have reported


def test_ratio_of_total_is_not_mean_of_ratios(kit):
    gw, tok, _ = kit
    u = gw.user(tok["analyst"])
    total = gw.metric(u, {"metrics": ["fail_rate"]}).rows[0][0]
    per = [x[1] for x in gw.metric(u, {"metrics": ["fail_rate"], "dims": ["program"]}).rows]
    assert abs(total - sum(per) / len(per)) > 1e-6


@pytest.mark.parametrize("body", [
    {"metrics": ["revenue"], "dims": ["course"]}, {"metrics": ["enrolled"]},
    {"metrics": ["nope"]}, {"metrics": []}, {"metrics": ["events"], "dims": ["full_name"]},
    {"metrics": ["events"], "filters": [["city", "like", "x"]]}, {"metrics": ["events"],
                                                                  "limit": "1; DROP"},
    {"metrics": ["events"], "order_by": "1; DROP TABLE x"}, {"metrics": ["events"], "x": 1},
    {"metrics": ["events"], "filters": [["city", "eq", {"a": 1}]]}, {"metrics": "events; x"},
    {"metrics": [["events"]]}, {"metrics": ["events"], "dims": [{}]}])
def test_refused(body):
    with pytest.raises((Refused, TypeError)):
        compile_query(Query.parse(body))


def test_semi_additive_with_one_day_and_values_are_literals():
    sql = compile_query(Query.parse({"metrics": ["enrolled"], "filters": [
        ["day", "eq", "2024-04-01"], ["city", "eq", "x' OR '1'='1"]]}))
    assert "x'' OR ''1''=''1" in sql
QDIR = Path(__file__).parent.parent / "queries"
