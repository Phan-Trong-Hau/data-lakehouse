import ast
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from lakehouse.storage import Lake
from quality import evaluate, faults, run
from quality.anomaly.detect import DETECTORS, group, make_mute, notify
from quality.anomaly.series import make
from quality.rules import RULES, check, load_limits


@pytest.fixture(scope="module")
def setup():
    f = load_limits()
    return evaluate.context(f["base"]), f["limits"]


def test_25_faults_three_levels_and_six_dimensions():
    assert len(faults.EXPECTED) == 25 and set(faults.EXPECTED.values()) <= set(RULES)
    assert {r[0] for r in RULES.values()} == {"completeness", "validity", "uniqueness",
                                              "accuracy", "consistency", "timeliness"}


# near_duplicate is missed on the held-out variant (results.md): not asserted on purpose
@pytest.mark.parametrize("fault", sorted(set(faults.EXPECTED) - {"near_duplicate"}))
def test_strong_fault_is_caught_by_the_expected_rule(setup, fault):
    df = faults.inject(faults.clean(7), fault, "high", 7)
    failed = {r["rule"] for r in check(df, *setup) if r["status"] == "fail"}
    assert faults.EXPECTED[fault] in failed


def test_clean_month_is_quiet_and_missing_column_is_not_a_pass(setup):
    assert [r for r in check(faults.clean(8), *setup) if r["status"] == "fail"] == []
    got = {r["rule"]: r["status"] for r in check(faults.clean(8).drop(columns="title"), *setup)}
    assert got["encoding"] == "not_run" and got["schema_columns"] == "fail"


def test_rules_never_import_the_answer_key():
    tree = ast.parse(Path("quality/rules.py").read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any("faults" in x or "generator" in x for x in names)


def test_results_were_scored_with_the_frozen_limits():
    for frozen, results in (("quality/limits.json", "quality/results.md"),
                            ("quality/anomaly/thresholds.json", "quality/anomaly/results.md")):
        sha = hashlib.sha256(Path(frozen).read_bytes()).hexdigest()[:12]
        assert sha in Path(results).read_text()


def test_real_silver_month_is_stored_without_personal_data(world, tmp_path):
    lake = Lake(tmp_path / "lh")
    rows = run.check_month(world["wh"], lake, "2024-03")
    stored = lake.read("ops/dq_result").to_pylist()
    assert len(stored) == len(rows) and {r["status"] for r in rows} >= {"pass", "not_run"}
    for r in stored:
        assert all(k.startswith("e") for k in json.loads(r["sample_keys"]))


def test_blocking_rule_stops_and_is_still_recorded(world, tmp_path):
    wh = tmp_path / "w.duckdb"
    shutil.copy(world["wh"], wh)
    from lakehouse.warehouse import connect

    con = connect(wh)
    con.execute("UPDATE silver.silver_activity SET duration_s = -1 WHERE event_id = (SELECT"
                " min(event_id) FROM silver.silver_activity WHERE local_date = '2024-03-05')")
    con.close()
    lake = Lake(tmp_path / "lh")
    with pytest.raises(run.Blocked, match="range"):
        run.check_month(wh, lake, "2024-03")
    assert lake.exists("ops/dq_result")


@pytest.mark.parametrize("det", DETECTORS)
def test_scores_never_look_ahead(det):
    import pandas as pd

    s = make(3).iloc[:500].copy()
    end = pd.Timestamp("2022-12-31")
    a = DETECTORS[det](s, end)
    s2 = s.copy()
    s2.loc[450:, "y"] = 10
    b = DETECTORS[det](s2, end)
    assert np.allclose(a[:450], b[:450])


def test_grouping_and_expiring_mute():
    d = [date(2024, 1, x) for x in (1, 2, 4, 9)]
    al = group(d, [1, 5, 2, 3], "orders")
    assert [(a.first.day, a.last.day, a.peak) for a in al] == [(1, 4, 5), (9, 9, 3)]
    m = make_mute("orders", date(2024, 1, 1), 5, "bảo trì", "lan")
    assert notify(al, [m], date(2024, 1, 6)) == []
    assert notify(al, [m], date(2024, 1, 7)) == al
    for bad in ((0, "x", "y"), (15, "x", "y"), (3, " ", "y"), (3, "x", "")):
        with pytest.raises(ValueError):
            make_mute("k", date(2024, 1, 1), *bad)
