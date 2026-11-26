import json
import os
import signal
import subprocess
import sys

import dagster as dg
import pytest

from generator.sources import generate
from lakehouse.storage import Lake
from orchestration import definitions as d
from tests.conftest import SMALL


@pytest.fixture
def home(tmp_path):
    generate(tmp_path / "landing", tmp_path / "truth", {**SMALL, "persons": 40,
                                                        "activity_per_day": 4})
    return tmp_path


def lake(home):
    return {"lake": d.LakeHome(home=str(home))}


def run_missing(home, **env):
    (home / "dagster").mkdir(exist_ok=True)
    (home / "dagster/dagster.yaml").write_text("telemetry: {enabled: false}\n")
    return subprocess.Popen(
        [sys.executable, "-m", "orchestration.run_missing", "2024-01-01", "2024-01-06"],
        env={**os.environ, "DAGSTER_HOME": str(home / "dagster"), "LAKE_HOME": str(home), **env},
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)


def test_killed_run_resumes_at_the_right_partition(home):
    p = run_missing(home, TEST_HOLD_PARTITION="2024-01-04")
    for line in p.stdout:
        if line.strip() == "holding":
            break
    p.send_signal(signal.SIGKILL)
    p.wait()
    p = run_missing(home)
    out, _ = p.communicate(timeout=120)
    assert p.returncode == 0
    started = [x.split()[1] for x in out.splitlines() if x.startswith("start")]
    assert started == ["2024-01-04", "2024-01-05", "2024-01-06"]
    manifest = json.loads((home / "landing/manifest.json").read_text())["files"]
    want = sum(manifest[f"lms.activity/2024-01-{i:02}.csv"]["rows"] for i in range(1, 7))
    lk = Lake(home / "lake")
    bad = lk.read("quarantine/lms.activity").num_rows if lk.exists(
        "quarantine/lms.activity") else 0
    assert lk.read("bronze/lms.activity").num_rows + bad == want


def test_sensor_requests_one_run_per_file_content(home):
    def tick():
        with dg.build_sensor_context(resources=lake(home)) as ctx:
            return list(d.new_activity_files(ctx))

    a = tick()
    assert len(a) == 366 and len({r.run_key for r in a}) == 366
    assert {r.partition_key for r in a} >= {"2024-02-29", "2024-12-31"}
    assert [r.run_key for r in tick()] == [r.run_key for r in a]
    (home / "landing/manifest.json").unlink()
    assert isinstance(tick()[0], dg.SkipReason)


def test_whole_graph_day_month_and_term(home):
    with dg.DagsterInstance.ephemeral() as inst:
        def go(assets, key=None):
            r = dg.materialize(assets, partition_key=key, instance=inst, resources=lake(home),
                               selection=assets)
            assert r.success

        for day in ("2024-01-01", "2024-01-02"):
            go([d.bronze_activity], day)
        go(d.registry)
        go([d.warehouse_tables])
        go([d.activity_daily], "2024-01-01")
        go([d.term_payments], "2024-1")
    t = Lake(home / "lake").read("serving/activity_daily")
    assert set(t["month"].to_pylist()) == {"2024-01"} and t.num_rows > 0
