import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from deltalake import DeltaTable, write_deltalake

from backup.core import Corrupt, backup, restore, verify
from lakehouse.ingest import Ingestor
from lakehouse.warehouse import build, connect, set_links
from observability import slo as o
from tests.test_gold import QUERIES

NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)
Q = o.Slo("query", 0.99)


def events(bad_share, hours, per_hour=60, start=0):
    out = []
    for i in range(int(hours * per_hour)):
        t = NOW - timedelta(hours=start) - timedelta(hours=i / per_hour)
        out.append((t, not (i % 100 < bad_share * 100)))
    return out


# ---- six incidents must reach the right simulated channel
def test_1_fast_burn_pages(tmp_path):
    al = o.burn_alerts(Q, events(0.5, 2), NOW)
    assert [a.channel for a in al] == ["page"]


def test_2_slow_burn_is_a_ticket():
    al = o.burn_alerts(Q, events(0.02, 80), NOW)
    assert [a.channel for a in al] == ["ticket"]


def test_3_stale_and_missing_dataset_page():
    seen = {d: NOW for d in o.contracts.load_all()}
    assert o.freshness(seen, NOW) == []
    seen["lms.activity"] = NOW - timedelta(days=3)
    seen["crm.student"] = NOW - timedelta(days=1, hours=1)
    del seen["finance.payment"]
    got = {(a.detail.split(":")[0], a.channel) for a in o.freshness(seen, NOW)}
    assert got == {("lms.activity", "page"), ("finance.payment", "page"),
                   ("crm.student", "ticket")}


def test_4_volume():
    h = [100, 90, 80, 70, 60, 20, 10] * 5
    assert o.volume(h, 100) == [] and o.volume(h, 0)[0].channel == "page"
    assert o.volume(h, 30)[0].channel == "ticket"
    assert o.volume([100] * 7, 5) == []  # too little history to judge


def test_5_quality_by_severity():
    r = [{"rule": "range", "severity": "block", "status": "fail"},
         {"rule": "mix", "severity": "warn", "status": "fail"},
         {"rule": "type", "severity": "block", "status": "pass"}]
    assert [(a.detail, a.channel) for a in o.quality(r)] == [("range", "page"), ("mix", "ticket")]


def test_6_cost():
    assert o.cost([10, 20], 25)[0].channel == "ticket" and o.cost([10], 25) == []


def test_healthy_recovered_and_single_failure_are_quiet():
    assert o.burn_alerts(Q, events(0.0, 80), NOW) == []
    assert o.burn_alerts(Q, [(NOW, False)], NOW) == []
    old = events(0.9, 0.8, start=0.2) + events(0.0, 0.2)  # over: the short window is clean
    assert not [a for a in o.burn_alerts(Q, old, NOW) if a.channel == "page"
                and "1:00:00" in a.detail]


def test_channels_route_and_do_not_repeat(tmp_path):
    c = o.Channels(tmp_path)
    a = [o.Alert("freshness", "page", "x: 1"), o.Alert("cost", "ticket", "y")]
    assert c.deliver(a, NOW) == 2 and c.deliver(a, NOW + timedelta(minutes=10)) == 0
    assert c.deliver(a, NOW + timedelta(hours=2)) == 2
    assert len((tmp_path / "page.jsonl").read_text().splitlines()) == 2
    assert json.loads((tmp_path / "ticket.jsonl").read_text().splitlines()[0])["slo"] == "cost"


def test_refusals_do_not_spend_the_error_budget(tmp_path):
    from authz.audit import Audit

    a = Audit(tmp_path / "a.db")
    for d, r in (("allow", "x"), ("deny", "NO_PERMISSION"), ("deny", "TIMEOUT")):
        a.write("u", d, r)
    assert [ok for _, ok in o.query_events(a.path)] == [True, False]


# ---- backup and restore
@pytest.fixture
def home(world, tmp_path):
    h = tmp_path / "home"
    shutil.copytree(world["root"] / "lake", h / "lake")
    return h


def answers(wh):
    con = connect(wh)
    out = [con.execute(q.read_text()).fetchall() for q in sorted(QUERIES.glob("q*.sql"))]
    con.close()
    return out


def test_restore_gives_the_same_answers(world, home, tmp_path):
    backup(home, tmp_path / "b")
    shutil.rmtree(home)
    restore(tmp_path / "b", tmp_path / "new")
    ing = Ingestor(tmp_path / "new/lake")
    build(ing.lake, tmp_path / "new/wh/w.duckdb")
    assert answers(tmp_path / "new/wh/w.duckdb") == answers(world["wh"])
    assert all(b["unexplained"] == 0 for b in ing.reconcile("lms.activity"))


def test_batch_committed_during_backup_is_neither_lost_nor_doubled(home, tmp_path):
    f = tmp_path / "late.csv"
    f.write_text("event_id,student_ref,course,occurred_at,duration_s\n"
                 "new1,s00001,AAA,2024-05-05T10:00:00,60\n")
    backup(home, tmp_path / "b", lambda: Ingestor(home / "lake").ingest("lms.activity", f))
    restore(tmp_path / "b", tmp_path / "new")
    ing = Ingestor(tmp_path / "new/lake")
    ing.ingest("lms.activity", f)  # the source sends it again after the restore
    ids = ing.lake.read("bronze/lms.activity")["event_id"].to_pylist()
    assert ids.count("new1") == 1


def test_writer_racing_the_copy_leaves_a_readable_backup(home, tmp_path):
    import pyarrow as pa

    def more():
        for i in range(120):  # enough to trigger a checkpoint beyond the pinned version
            write_deltalake(str(home / "lake/ops/x"), pa.table({"a": [i]}), mode="append")

    more()
    backup(home, tmp_path / "b")
    more()
    assert DeltaTable(str(tmp_path / "b/lake/ops/x")).to_pyarrow_table().num_rows == 120


def test_damaged_backup_is_refused(home, tmp_path):
    backup(home, tmp_path / "b")
    f = next((tmp_path / "b/lake/gold/dim_date").glob("*.parquet"))
    data = bytearray(f.read_bytes())
    data[100] ^= 1
    f.write_bytes(data)
    with pytest.raises(Corrupt):
        verify(tmp_path / "b")
    f.unlink()
    with pytest.raises(Corrupt):
        restore(tmp_path / "b", tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_restore_refuses_to_overwrite(home, tmp_path):
    backup(home, tmp_path / "b")
    with pytest.raises(ValueError):
        restore(tmp_path / "b", home)


def test_erased_person_does_not_return_with_an_old_backup(world, home, tmp_path):
    """Restore, then run erase() again for everyone in the newest register."""
    import secrets

    from authz.audit import Audit
    from privacy.erase import Register, erase, identifiers, scan

    wh = home / "wh/warehouse.duckdb"
    build(Ingestor(home / "lake").lake, wh)
    con = connect(wh)
    who = con.execute("SELECT 'lms:' || min(student_ref) FROM silver.silver_activity").fetchone()[0]
    con.close()
    set_links(wh, [])
    backup(home, tmp_path / "b")
    pepper = secrets.token_bytes(16)
    refs, needles = identifiers(home, who)
    reg = Register(tmp_path / "off/erasure.db", pepper)
    reg.add(r for _, r in refs)
    restore(tmp_path / "b", tmp_path / "new", reg.path)
    build(Ingestor(tmp_path / "new/lake").lake, tmp_path / "new/wh/warehouse.duckdb")
    reg2 = Register(tmp_path / "new/erasure.db", pepper)
    assert all(reg2.has(r) for _, r in refs)
    erase(tmp_path / "new", who, "dr", "tái áp sau khôi phục", reg2,
          Audit(tmp_path / "new/audit.db"))
    assert scan(tmp_path / "new", needles) == {}


def test_rollback_of_a_bad_publish(home):
    t = DeltaTable(str(home / "lake/gold/fact_payment"))
    good = t.to_pyarrow_table()
    write_deltalake(str(home / "lake/gold/fact_payment"), good.slice(0, 1), mode="overwrite")
    t = DeltaTable(str(home / "lake/gold/fact_payment"))
    t.restore(t.version() - 1)
    assert DeltaTable(str(home / "lake/gold/fact_payment")).to_pyarrow_table().num_rows == \
        good.num_rows


def test_older_metadata_schema_is_upgraded_in_place(tmp_path):
    """v0.1 had no ingest_block table; opening the folder with this code must just work."""
    ing = Ingestor(tmp_path / "lh")
    with sqlite3.connect(tmp_path / "lh/meta.db") as db:
        db.execute("DROP TABLE ingest_block")
    ing = Ingestor(tmp_path / "lh")
    assert ing.meta.execute("SELECT count(*) FROM ingest_block") == [(0,)]
