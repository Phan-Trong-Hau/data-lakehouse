import shutil
import sqlite3

import pytest

from identity.ledger import Ledger, Refused, golden
from identity.pipeline import rebuild_gold
from labs.linkage.fs import cluster, evaluate, fold, normalise
from lakehouse.warehouse import connect
from tools.dbt_ci import table_diff

A, B, C, D = ("crm", "c1"), ("lms", "s1"), ("finance", "f1"), ("crm", "c2")


@pytest.fixture
def led(tmp_path):
    return Ledger(tmp_path / "x/id.db")


def test_link_then_unmerge_restores_and_sticks(led):
    led.link(A, B, "splink", "auto", 0.9)
    led.link(B, C, "splink", "auto", 0.8)
    assert {e for *_, e in led.entity_links()} == {"crm:c1"}
    led.unmerge(B, "lan", "sai người")
    assert led.entity_links() == []  # A-B and B-C are gone, A and C were only joined through B
    for pair in ((A, B), (C, B)):
        with pytest.raises(Refused, match="steward"):
            led.link(*pair, "splink", "auto", 0.99)
    led.link(A, C, "splink", "auto", 0.7)
    with pytest.raises(Refused):
        led.link(B, C, "splink", "auto", 0.99)
    led.link(B, C, "lan", "đã xác minh", override=True)
    assert len(led.entity_links()) == 3


def test_unmerge_keeps_the_rest_together(led):
    for x, y in ((A, B), (A, C), (B, C)):
        led.link(x, y, "splink", "auto")
    led.unmerge(C, "lan", "x")
    assert led.entity_links() == [("crm", "c1", "crm:c1"), ("lms", "s1", "crm:c1")]


def test_one_record_per_system_even_with_override(led):
    led.link(A, B, "splink", "auto")
    for override in (False, True):
        with pytest.raises(Refused, match="one system"):
            led.link(B, D, "lan", "x", override=override)


def test_ledger_is_append_only_and_needs_reason(led):
    led.link(A, B, "splink", "auto")
    for sql in ("DELETE FROM identity_event", "UPDATE identity_event SET actor='x'"):
        with pytest.raises(sqlite3.IntegrityError):
            led.db.execute(sql)
    for reason in ("", "  "):
        with pytest.raises(sqlite3.IntegrityError):
            led.unmerge(A, "lan", reason)
    assert len(led.history()) == 1  # the failed call rolled back


def test_wrong_merge_then_unmerge_restores_gold(world, tmp_path):
    wh, before = tmp_path / "w/w.duckdb", tmp_path / "before.duckdb"
    (tmp_path / "w").mkdir()
    shutil.copy(world["wh"], wh)
    led = Ledger(tmp_path / "id.db")
    con = connect(wh)
    crm = con.execute("SELECT min(student_id) FROM silver.silver_student").fetchone()[0]
    lms = con.execute("SELECT min(student_ref) FROM silver.silver_activity").fetchone()[0]
    con.close()
    rebuild_gold(wh, led)
    shutil.copy(wh, before)
    led.link(("crm", crm), ("lms", lms), "splink", "auto", 0.9)
    rebuild_gold(wh, led)
    assert {"gold.dim_student", "gold.fact_activity_daily"} <= {
        d["table"] for d in table_diff(before, wh)}
    led.unmerge(("lms", lms), "lan", "gộp nhầm")
    rebuild_gold(wh, led)
    assert table_diff(before, wh) == []


def test_golden_majority_then_priority():
    g = golden([{"system": "crm", "full_name": "An", "dob": "2001-02-03", "phone": ""},
                {"system": "lms", "full_name": "AN", "dob": "2001-03-02", "email": "e"},
                {"system": "finance", "full_name": "An B", "dob": "2001-03-02", "phone": "1"}])
    assert g == {"full_name": ("An", "crm"), "dob": ("2001-03-02", "lms"),
                 "phone": ("1", "finance"), "email": ("e", "lms")}


def test_normalise():
    assert fold("Đặng  THỊ-Huế") == "dang thi hue"
    r = normalise({"system": "x", "ref": "1", "full_name": "Huế Đặng", "phone": "+84 912 345678",
                   "email": "A@b", "dob": ""})
    assert (r["name"], r["phone"], r["email"], r["dob"]) == ("dang hue", "912345678", "a", None)


def test_pairs_lost_in_blocking_still_count_against_recall():
    ids = [("crm", "1"), ("lms", "1"), ("crm", "2"), ("lms", "2")]
    truth = dict(zip(ids, ["p", "p", "q", "q"]))
    e = evaluate(ids, truth, cluster(ids, [(0, 1, 9.0)], 0), {(0, 1)})
    assert e["recall"] == 0.5 and e["blocking_recall"] == 0.5 and e["precision"] == 1
    # one-per-system: the weaker edge that would add a second crm record is refused
    c = cluster(ids, [(0, 1, 9.0), (1, 2, 8.0)], 0)
    assert c[0] == c[1] != c[2]


def test_gold_uses_golden_names_and_sql_equals_python(world, tmp_path):
    from identity.pipeline import silver_records

    wh = tmp_path / "w/w.duckdb"
    (tmp_path / "w").mkdir()
    shutil.copy(world["wh"], wh)
    led = Ledger(tmp_path / "id.db")
    recs = silver_records(wh)
    by = {s: [r for r in recs if r["system"] == s] for s in ("crm", "lms", "finance")}
    for a, b, c in zip(by["crm"], by["lms"], by["finance"]):  # arbitrary triples on purpose
        led.link((a["system"], a["ref"]), (b["system"], b["ref"]), "t", "x")
        led.link((a["system"], a["ref"]), (c["system"], c["ref"]), "t", "x")
    rebuild_gold(wh, led)
    ent = {(s, r): e for s, r, e in led.entity_links()}
    groups: dict = {}
    for r in recs:
        key = (r["system"], r["ref"])
        r["dob"] = str(r["dob"]) if r["dob"] else None
        groups.setdefault(ent.get(key, ":".join(key)), []).append(r)
    con = connect(wh)
    got = {(e, a): (v, s) for e, a, v, s in con.execute(
        "SELECT entity_id, attr, value, source FROM silver.silver_golden").fetchall()}
    names = dict(con.execute("SELECT entity_id, full_name FROM gold.dim_student").fetchall())
    con.close()
    for e, rs in groups.items():
        for attr, (v, s) in golden(rs).items():
            assert got.get((e, attr), (None, None)) == (v, s), (e, attr)
        assert names[e] == golden(rs)["full_name"][0]
