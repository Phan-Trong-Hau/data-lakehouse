import os
import shutil
import threading
import uuid

import pyarrow.compute as pc
import pytest

from lakehouse import backfill as bf
from lakehouse.storage import Lake, SqliteMeta
from lakehouse.warehouse import build, connect, publish

MONTHS = [f"2024-{m:02}" for m in range(1, 13)]


@pytest.fixture(params=["disk", pytest.param("minio", marks=pytest.mark.integration)])
def lake(world, tmp_path, request):
    if request.param == "disk":
        shutil.copytree(world["root"] / "lake/silver", tmp_path / "lh/silver")
        return Lake(tmp_path / "lh")
    if not os.environ.get("LAKE_S3_ENDPOINT"):
        pytest.skip("needs `make up`")
    lk = Lake(f"s3://lake/test/{uuid.uuid4().hex}")
    publish(lk, world["wh"])
    return lk


def served(lake):
    return lake.read(bf.TARGET)


def test_backfill_equals_daily_and_reruns_do_nothing(lake):
    for m in MONTHS:
        bf.daily(lake, m, f"daily-{m}")
    before = served(lake).drop(["_run"]).sort_by([(c, "ascending") for c in ("student_ref",
                                                                             "course", "day")])
    assert bf.backfill(lake, MONTHS, "bf1")["reused"] is False
    v = lake.delta(bf.TARGET).version()
    assert bf.backfill(lake, MONTHS, "bf1")["reused"] is True
    assert lake.delta(bf.TARGET).version() == v
    after = served(lake).drop(["_run"]).sort_by([(c, "ascending") for c in ("student_ref",
                                                                            "course", "day")])
    assert before.equals(after)


def test_crash_then_resume_skips_finished_months(lake):
    seen = []

    def crash(p):
        seen.append(p)
        if p == "month:2024-07":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        bf.backfill(lake, MONTHS, "bf", workers=1, fail=crash)
    assert served(lake).num_rows == 0  # nothing half-published
    done = lake.delta("staging/backfill/bf/rows").version() + 1
    assert 6 <= done < 12  # months already queued may finish, the rest are cancelled
    bf.backfill(lake, MONTHS, "bf", workers=2)
    assert lake.delta("staging/backfill/bf/rows").version() + 1 == 12
    assert set(served(lake)["month"].to_pylist()) == set(MONTHS)


def test_reader_never_sees_a_mix(lake):
    bf.backfill(lake, MONTHS, "run-0")
    stop, seen, errors = threading.Event(), set(), []

    def reader():
        while not stop.is_set():
            runs = set(pc.unique(served(lake)["_run"]).to_pylist())
            seen.update(runs)
            if len(runs) != 1:
                errors.append(runs)

    t = threading.Thread(target=reader)
    t.start()
    for i in range(1, 6):
        bf.backfill(lake, MONTHS, f"run-{i}")
    stop.set()
    t.join()
    assert not errors and len(seen) > 1


def test_daily_job_on_another_month_runs_alongside(lake):
    def meddle(p):
        if p == "before_swap":
            bf.daily(lake, "2024-12", "daily")

    bf.backfill(lake, MONTHS[:6], "bf", fail=meddle)
    assert set(served(lake)["month"].to_pylist()) == {*MONTHS[:6], "2024-12"}


@pytest.mark.parametrize("when", ["month:2024-03", "before_swap", "between_check_and_commit"])
def test_daily_job_on_a_covered_month_wins(lake, when):
    bf.backfill(lake, MONTHS, "old")

    def meddle(p):
        if p == when:
            bf.daily(lake, "2024-03", "daily")

    with pytest.raises(bf.Stale):
        bf.backfill(lake, MONTHS, "bf", fail=meddle)
    runs = set(served(lake).filter(pc.field("month") == "2024-03")["_run"].to_pylist())
    assert runs == {"daily"}
    assert bf.backfill(lake, MONTHS, "bf-again")["months"] == 12


def test_month_text_cannot_reach_the_predicate(lake):
    with pytest.raises(ValueError):
        bf.backfill(lake, ["2024-01') OR (1=1"], "x")


def test_concurrency_limit(lake):
    live, peak, lock = [0], [0], threading.Lock()
    real = bf.compute

    def slow(*a):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        try:
            return real(*a)
        finally:
            with lock:
                live[0] -= 1

    bf.compute = slow
    try:
        bf.backfill(lake, MONTHS, "bf", workers=3)
    finally:
        bf.compute = real
    assert 1 <= peak[0] <= 3


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("LAKE_S3_ENDPOINT"), reason="needs `make up`")
def test_whole_build_on_minio_equals_disk(world, tmp_path):
    from lakehouse.ingest import Ingestor

    ing = Ingestor(Lake(f"s3://lake/test/{uuid.uuid4().hex}"), meta=SqliteMeta(tmp_path / "m"))
    for p in sorted(world["landing"].rglob("*.csv")):
        if p.parent.name != "lms.activity" or p.stem < "2024-02":
            ing.ingest(p.parent.name, p)
    versions = build(ing.lake, tmp_path / "w/w.duckdb")
    con = connect(tmp_path / "w/w.duckdb")
    for name in versions:
        n = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        assert ing.lake.delta(name.replace(".", "/")).to_pyarrow_dataset().count_rows() == n
    a = con.execute("SELECT count(*) FROM gold.dim_student").fetchone()
    con.close()
    con = connect(world["wh"])
    assert con.execute("SELECT count(*) FROM gold.dim_student").fetchone() == a
    con.close()
