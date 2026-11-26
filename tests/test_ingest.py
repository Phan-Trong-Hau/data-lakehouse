"""Week 8-9: every bad delivery has a known end state, and nothing disappears."""

import csv
import json
import multiprocessing as mp
import os
import shutil
import signal
import uuid

import pytest

from generator import sources
from lakehouse import contracts, generate
from lakehouse.ingest import ContractViolation, Ingestor
from lakehouse.storage import Lake, PostgresMeta

DS = "lms.activity"
HEAD = "event_id,student_ref,course,occurred_at,duration_s\n"
GOOD = "e1,s1,AAA,2024-01-01T00:00:00,5\n"


def status(ing, reason=True):
    return ing.meta.execute("SELECT status, reason FROM ingest_batch")


def put(tmp_path, data, name="x.csv"):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p


FILE_FAULTS = {
    "empty_file": b"",
    "bad_encoding": (HEAD + "e1,s\xe9,AAA,2024-01-01T00:00:00,5\n").encode("latin-1"),
    "columns": b"event_id,course\ne1,AAA\n",
    "columns extra": (HEAD.strip() + ",x\n").encode(),
    "malformed_csv": (HEAD + 'e1,"s1,AAA,2024-01-01T00:00:00,5\n').encode(),
}


@pytest.mark.parametrize("name", FILE_FAULTS)
def test_file_fault_is_refused_recorded_and_kept(tmp_path, name):
    ing = Ingestor(tmp_path / "lh")
    path = put(tmp_path, FILE_FAULTS[name])
    for _ in range(2):
        with pytest.raises(ContractViolation, match=name.split()[0]):
            ing.ingest(DS, path)
    [(st, reason)] = status(ing)
    assert st == "failed" and reason.startswith(name.split()[0])
    [kept] = (tmp_path / f"lh/landing/{DS}").iterdir()
    assert kept.read_bytes() == FILE_FAULTS[name]
    assert not ing.lake.exists(f"bronze/{DS}")


ROW_FAULTS = {
    "wrong_column_count": "e1,s1,AAA\n",
    "missing_event_id": ",s1,AAA,2024-01-01T00:00:00,5\n",
    "missing_student": "e1, ,AAA,2024-01-01T00:00:00,5\n",
    "bad_time": "e1,s1,AAA,2024-13-01T00:00:00,5\n",
    "bad_duration": "e1,s1,AAA,2024-01-01T00:00:00,86401\n",
}


@pytest.mark.parametrize("reason", ROW_FAULTS)
def test_row_fault_is_quarantined_verbatim(tmp_path, reason):
    ing = Ingestor(tmp_path / "lh")
    r = ing.ingest(DS, put(tmp_path, HEAD + GOOD.replace("e1", "e0") + ROW_FAULTS[reason]))
    assert (r["rows_in"], r["rows_ok"], r["rows_bad"]) == (2, 1, 1)
    [q] = ing.open_quarantine(DS)
    assert q["reason"] == reason and q["_row_no"] == 1
    cells = [str(v) for k, v in json.loads(q["raw"]) if v is not None]
    assert cells == ROW_FAULTS[reason].strip("\n").split(",")
    assert [b["unexplained"] for b in ing.reconcile(DS)] == [0]


def test_truncated_copy_is_refused_by_checksum_and_real_file_still_loads(tmp_path):
    ing, good = Ingestor(tmp_path / "lh"), put(tmp_path, HEAD + GOOD)
    import hashlib
    sha = hashlib.sha256(good.read_bytes()).hexdigest()
    cut = put(tmp_path, HEAD + GOOD[:-3], "cut.csv")
    with pytest.raises(ContractViolation, match="checksum"):
        ing.ingest(DS, cut, expected_sha256=sha)
    assert ing.ingest(DS, good, expected_sha256=sha)["rows_ok"] == 1


def test_same_bytes_under_another_name_is_the_same_batch(tmp_path):
    ing = Ingestor(tmp_path / "lh")
    ing.ingest(DS, put(tmp_path, HEAD + GOOD))
    assert ing.ingest(DS, put(tmp_path, HEAD + GOOD, "renamed.csv"))["reused"]
    assert ing.lake.read(f"bronze/{DS}").num_rows == 1


def test_bom_and_reordered_columns_are_accepted(tmp_path):
    ing = Ingestor(tmp_path / "lh")
    text = "﻿course,event_id,student_ref,duration_s,occurred_at\n" \
           "AAA,e1,s1,5,2024-01-01T00:00:00\n"
    assert ing.ingest(DS, put(tmp_path, text))["rows_ok"] == 1
    assert ing.lake.read(f"bronze/{DS}").to_pylist()[0]["event_id"] == "e1"


@pytest.mark.parametrize("value", ["１２", "1_000", " 5", "+5", "1e400", "0x10", "inf", ""])
def test_numbers_the_warehouse_cannot_cast_do_not_pass(value):
    row = dict(zip(contracts.load(DS)["columns"],
                   ["e1", "s1", "AAA", "2024-01-01T00:00:00", value]))
    assert contracts.check_row(contracts.load(DS), row) is not None


@pytest.fixture
def relaxed(tmp_path):
    """Contract copy where the duration ceiling is doubled."""
    root = tmp_path / "contracts"
    shutil.copytree(contracts.ROOT, root)
    p = root / f"{DS}.yaml"
    p.write_text(p.read_text().replace("max: 86400", "max: 172800"))
    return root


def test_replay_after_rule_fix(tmp_path, relaxed):
    lh = tmp_path / "lh"
    path = put(tmp_path, HEAD + GOOD + ROW_FAULTS["bad_duration"] + ROW_FAULTS["bad_time"])
    Ingestor(lh).ingest(DS, path)
    assert Ingestor(lh).replay(DS) == {"checked": 2, "replayed": 0, "open": 2}
    fixed = Ingestor(lh, contract_root=relaxed)
    assert fixed.replay(DS) == {"checked": 2, "replayed": 1, "open": 1}
    assert fixed.replay(DS) == {"checked": 1, "replayed": 0, "open": 1}
    [b] = fixed.reconcile(DS)
    assert (b["rows_in"], b["bronze"], b["open_bad"], b["unexplained"]) == (3, 2, 1, 0)


def test_crash_during_replay_then_rules_change_again(tmp_path, relaxed):
    lh = tmp_path / "lh"
    Ingestor(lh).ingest(DS, put(tmp_path, HEAD + ROW_FAULTS["bad_duration"]
                                + ROW_FAULTS["bad_duration"].replace("86401", "90000")))

    def crash(p):
        if p == "after_replay":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        Ingestor(lh, crash, contract_root=relaxed).replay(DS)
    assert Ingestor(lh, contract_root=relaxed).replay(DS)["replayed"] == 0
    assert Ingestor(lh).lake.read(f"bronze/{DS}").num_rows == 2


def test_crash_then_retry_under_newer_contract_keeps_every_row(tmp_path, relaxed):
    lh, path = tmp_path / "lh", put(tmp_path, HEAD + GOOD + ROW_FAULTS["bad_duration"])

    def crash(p):
        if p == "after_bronze":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        Ingestor(lh, crash).ingest(DS, path)
    ing = Ingestor(lh, contract_root=relaxed)
    r = ing.ingest(DS, path)
    assert (r["rows_ok"], r["rows_bad"]) == (1, 1)
    assert ing.open_quarantine(DS)[0]["reason"] == "rejected_by_earlier_contract"
    assert ing.replay(DS)["replayed"] == 1


def test_token_survives_log_cleanup(tmp_path):
    """History is deleted by log cleanup; the txn action is carried in checkpoints."""
    lh, path = tmp_path / "lh", put(tmp_path, HEAD + GOOD)
    ing = Ingestor(lh)
    ing.ingest(DS, path)
    (lh / "meta.db").unlink()  # the worst case: metadata lost as well
    t = ing.lake.delta(f"bronze/{DS}")
    t.create_checkpoint()
    for f in (lh / f"bronze/{DS}/_delta_log").glob("*.json"):
        f.unlink()
    Ingestor(lh).ingest(DS, path)
    assert ing.lake.read(f"bronze/{DS}").num_rows == 1


def _ingest_files(root, files):
    for f in files:
        Ingestor(root).ingest(DS, f)


def test_parallel_processes_same_files(tmp_path):
    files = []
    for i in range(4):
        files.append(tmp_path / f"{i}.csv")
        generate.activity(files[-1], 200, seed=i)
    ctx = mp.get_context("spawn")
    ps = [ctx.Process(target=_ingest_files, args=(tmp_path / "lh", files[::d])) for d in (1, -1, 1)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(120)
    assert [p.exitcode for p in ps] == [0, 0, 0]
    ing = Ingestor(tmp_path / "lh")
    rec = ing.reconcile(DS)
    assert len(rec) == 4 and all(b["unexplained"] == 0 for b in rec)
    assert sum(b["bronze"] + b["open_bad"] for b in rec) == 800


def _die_at(root, path, point):
    def die(p):
        if p == point:
            os.kill(os.getpid(), signal.SIGKILL)

    Ingestor(root, die).ingest(DS, path)


@pytest.mark.parametrize("point", ["before_bronze", "after_bronze", "before_meta"])
def test_real_sigkill_then_three_reruns(tmp_path, point):
    generate.activity(tmp_path / "x.csv", 300)
    p = mp.get_context("spawn").Process(target=_die_at,
                                        args=(tmp_path / "lh", tmp_path / "x.csv", point))
    p.start()
    p.join(60)
    assert p.exitcode == -signal.SIGKILL
    runs = [Ingestor(tmp_path / "lh").ingest(DS, tmp_path / "x.csv") for _ in range(3)]
    assert [r["reused"] for r in runs] == [False, True, True]
    ing = Ingestor(tmp_path / "lh")
    assert ing.lake.read(f"bronze/{DS}").num_rows == runs[0]["rows_ok"]
    assert ing.reconcile(DS)[0]["unexplained"] == 0


def test_generator_same_seed_same_bytes_and_key_kept_apart(tmp_path):
    cfg = {"persons": 30, "activity_per_day": 3}
    import yaml
    base = yaml.safe_load((contracts.ROOT.parent / "generator/scenario.yaml").read_text())
    a = sources.generate(tmp_path / "a", tmp_path / "ta", {**base, **cfg})
    b = sources.generate(tmp_path / "b", tmp_path / "tb", {**base, **cfg})
    c = sources.generate(tmp_path / "c", tmp_path / "tc", {**base, **cfg, "seed": 1})
    assert a == b != c
    with pytest.raises(ValueError):
        sources.generate(tmp_path / "a", tmp_path / "a" / "truth", {**base, **cfg})
    with (tmp_path / "a/crm.student/h1.csv").open() as f:
        assert next(csv.reader(f)) == list(contracts.load("crm.student")["columns"])


@pytest.mark.integration
@pytest.mark.skipif(not os.environ.get("LAKE_S3_ENDPOINT"), reason="needs `make up`")
@pytest.mark.parametrize("point", [None, "before_bronze", "after_bronze", "before_meta"])
def test_minio_and_postgres_crash_recovery(tmp_path, point):
    lake = Lake(f"s3://lake/test/{uuid.uuid4().hex}")
    meta = PostgresMeta(os.environ["LAKE_PG_DSN"])
    path = tmp_path / "x.csv"
    path.write_text(HEAD + f"{uuid.uuid4().hex},s1,AAA,2024-01-01T00:00:00,5\n"
                    + ROW_FAULTS["bad_time"])

    def crash(p):
        if p == point:
            raise KeyboardInterrupt

    if point:
        with pytest.raises(KeyboardInterrupt):
            Ingestor(lake, crash, meta).ingest(DS, path)
    ing = Ingestor(lake, meta=meta)
    r = [ing.ingest(DS, path) for _ in range(3)]
    assert [x["reused"] for x in r] == [False, True, True]
    assert (r[0]["rows_ok"], r[0]["rows_bad"]) == (1, 1)
    assert lake.read(f"bronze/{DS}").num_rows == 1


def test_blocked_batch_is_refused_on_redelivery(tmp_path):
    import hashlib

    ing, path = Ingestor(tmp_path / "lh"), put(tmp_path, HEAD + GOOD)
    ing.block(DS, hashlib.sha256(path.read_bytes()).hexdigest(), "lan", "wrong unit")
    for name in ("x.csv", "renamed.csv"):
        with pytest.raises(ContractViolation, match="blocked"):
            ing.ingest(DS, put(tmp_path, HEAD + GOOD, name))
    assert ing.ingest(DS, put(tmp_path, HEAD + GOOD.replace("e1", "e2")))["rows_ok"] == 1
