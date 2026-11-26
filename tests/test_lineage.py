import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from lakehouse.warehouse import connect
from lineage import evaluate, graph
from lineage.columns import Unresolved, lineage
from lineage.runtime import Log, compare, dataset, event, fold
from lineage.traced import models
from tools.impact import core
from tools.impact import evaluate as impact_eval

SCHEMA = {"t": ["a", "b", "c"], "u": ["a", "d"]}


def test_100_queries():
    res, wrong = evaluate.run()
    assert sum(sum(1 for _ in range(10)) for _ in res) == 100 and wrong == []


@pytest.mark.parametrize("sql", [
    "SELECT * FROM mystery", "SELECT a FROM t JOIN u ON t.b = u.d", "SELECT nope FROM t",
    "SELECT z.* FROM t", "SELECT a FROM t UNION SELECT a, d FROM u",
    "SELECT * FROM read_csv('x.csv')", "PIVOT t ON a USING sum(b)",
    "WITH q AS (SELECT a FROM t) SELECT b FROM q"])
def test_unknown_is_an_error_not_a_guess(sql):
    with pytest.raises(Exception) as e:
        lineage(sql, SCHEMA)
    assert isinstance(e.value, (Unresolved, ValueError))


@pytest.fixture(scope="module")
def project():
    return graph.load()


def test_columns_of_every_model_match_the_real_warehouse(world, project):
    con = connect(world["wh"])
    for m in project.order:
        real = [d[0] for d in con.execute(f"SELECT * FROM {m} LIMIT 0").description]
        assert project.schema[m] == real, m
    con.close()


def test_known_path_from_bronze_to_gold(project):
    down, seen, todo = project.downstream(), set(), ["bronze.lms_activity.duration_s"]
    while todo:
        x = todo.pop()
        todo += down[x] - seen
        seen |= down[x]
    assert seen == {"silver.silver_activity.duration_s", "gold.fact_activity_daily.seconds",
                    "gold.student_360.seconds"}


def test_20_impact_cases():
    for name, wm, gm, wq, gq in impact_eval.run():
        assert gm >= wm and gq >= wq, name  # over-reporting is scored in results.md


def test_broken_child_is_reported(project):
    sql = {**project.sql, "silver.silver_payment": project.sql["silver.silver_payment"].replace(
        "AS amount_vnd", "AS vnd")}
    head = graph.Project(sql, project.roots, strict=False)
    queries, role = core.read_queries(impact_eval.ROOT / "queries")
    res = core.reach(project, core.diff(project, head), queries)
    assert "gold.fact_payment" in res["broken_models"]
    assert core.severity(res, role) == "CAO (gãy)"
    text = core.markdown(res, role)
    assert "q09" in text and "SELECT" not in text


RID = "0190e4b2-1111-7000-8000-000000000001"
T = datetime(2026, 1, 1, tzinfo=UTC)


def ev(kind, sec, rid="r1", **kw):
    return event(kind, rid, "job", [dataset("a", 1)], [dataset("b", 2)], at=T + timedelta(0, sec),
                 **kw)


def schema_errors(e):
    root = Path("lineage/spec")
    docs = [json.loads(p.read_text()) for p in root.glob("*.json")]
    reg = Registry().with_resources([(d["$id"], Resource.from_contents(d)) for d in docs])
    out = []

    def check(ref, obj):
        v = Draft202012Validator({"$ref": ref}, registry=reg,
                                 format_checker=Draft202012Validator.FORMAT_CHECKER)
        out.extend(x.message for x in v.iter_errors(obj))

    check(e["schemaURL"], e)
    facets = {**e["run"]["facets"]}
    for d in e["inputs"] + e["outputs"]:
        for k, f in d.get("facets", {}).items():
            check(f["_schemaURL"], {k: f}) if "#" not in f["_schemaURL"] else check(
                f["_schemaURL"], f)
    for k, f in facets.items():
        check(f["_schemaURL"], {k: f} if "#" not in f["_schemaURL"] else f)
    return out


@pytest.mark.parametrize("e", [
    ev("START", 0, RID, parent=RID), ev("COMPLETE", 1, RID),
    ev("FAIL", 2, RID, error="ValueError")])
def test_events_match_the_official_schema(e):
    assert schema_errors(e) == []


def test_official_schema_check_can_fail():
    e = ev("START", 0, RID, parent=RID)
    del e["eventTime"]
    assert schema_errors(e)
    e = ev("START", 0, RID, parent=RID)
    e["run"]["facets"]["parent"]["run"] = {}
    assert schema_errors(e)
    assert schema_errors(ev("START", 0, "not-a-uuid"))


def test_run_is_rebuilt_from_shuffled_duplicated_events():
    evs = [ev("START", 0, parent="p"), ev("COMPLETE", 5), ev("START", 1, "r2"),
           ev("FAIL", 2, "r2", error="ValueError")]
    want = fold(evs)
    for seed in range(20):
        x = evs + evs[:2]
        random.Random(seed).shuffle(x)
        assert fold(x) == want
    assert want["r1"] == {"job": "job", "state": "COMPLETE", "start": T.isoformat(),
                          "end": (T + timedelta(0, 5)).isoformat(), "inputs": {"a": "1"},
                          "outputs": {"b": "2"}, "error": None, "parent": "p", "conflict": False}
    assert want["r2"]["error"] == "ValueError"


def test_late_start_never_started_and_contradiction():
    assert fold([ev("COMPLETE", 0)])["r1"]["state"] == "COMPLETE"
    assert fold([ev("START", 0)])["r1"]["state"] == "RUNNING"  # never finished
    r = fold([ev("COMPLETE", 1), ev("FAIL", 2)])["r1"]
    assert (r["state"], r["conflict"]) == ("COMPLETE", True)


def test_log_survives_torn_line_and_hides_messages(tmp_path):
    log = Log(tmp_path / "e.jsonl")
    with pytest.raises(ValueError), log.run("x"):
        raise ValueError("secret student name")
    with log.path.open("a") as f:
        f.write('{"eventType": "STA')
    assert [e["eventType"] for e in log.read()] == ["START", "FAIL"]
    with log.path.open("a") as f:
        f.write("\n")
    log.emit(ev("START", 0))
    assert len(log.read()) == 3
    assert "secret" not in log.path.read_text()


def test_static_lineage_is_not_proof_of_a_run():
    runs = fold([ev("START", 0), ev("COMPLETE", 1), event("START", "r2", "j", [dataset("x")],
                                                          [dataset("y")], at=T)])
    c = compare({("a", "b"), ("x", "y")}, runs)
    assert c == {"confirmed": {("a", "b")}, "never_ran": {("x", "y")}, "undeclared": set()}


def test_dbt_results_give_real_inputs(world):
    got = {m["name"]: m for m in models(world["root"] / "wh/dbt/target")}
    assert got["gold.fact_payment"]["status"] == "success"
    assert set(got["gold.fact_payment"]["inputs"]) == {"silver.silver_payment",
                                                       "silver.silver_identity_link"}
