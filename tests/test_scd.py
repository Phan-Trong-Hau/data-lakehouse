import itertools
from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from lakehouse.scd import END, Change, History, rebuild
from lakehouse.warehouse import connect

T0 = datetime(2024, 1, 1)
changes = st.lists(st.builds(
    Change, st.integers(0, 6).map(lambda d: T0 + timedelta(days=d)), st.integers(0, 3),
    st.tuples(st.sampled_from("abc")), st.integers(0, 2)), max_size=12)


@settings(max_examples=400, deadline=None)
@given(changes, st.randoms(use_true_random=False))
def test_incremental_equals_rebuild_in_any_order(cs, rnd):
    h, shuffled = History(), cs[:]
    rnd.shuffle(shuffled)
    for c in shuffled:
        h.apply(c)
    assert h.rows() == rebuild(cs)
    rows = h.rows()
    assert all(f < t for f, t, _ in rows)
    assert all(a[1] == b[0] and a[2] != b[2] for a, b in itertools.pairwise(rows))
    assert not rows or rows[-1][1] == END


def test_late_change_splits_interval():
    h = History()
    h.apply(Change(T0, 1, ("HN",)))
    h.apply(Change(T0 + timedelta(10), 2, ("DN",)))
    h.apply(Change(T0 + timedelta(5), 3, ("HUE",)))
    assert [a for _, _, a in h.rows()] == [("HN",), ("HUE",), ("DN",)]
    assert h.as_of(T0 + timedelta(5)) == ("HUE",)
    assert h.as_of(T0 + timedelta(5) - timedelta(microseconds=1)) == ("HN",)
    assert h.as_of(T0 - timedelta(1)) is None


@pytest.mark.parametrize("stg,hist,key,attrs", [
    ("stg_student_change", "silver_student_history", "student_id",
     ["full_name", "dob", "phone", "email", "city", "program", "status"]),
    ("stg_enrollment_change", "silver_enrollment_history", "enrollment_id",
     ["student_ref", "course", "term", "status"])])
def test_sql_history_equals_python_history(world, stg, hist, key, attrs):
    con = connect(world["wh"])
    cols = ", ".join(attrs)
    by: dict = {}
    for k, at, seq, *a in con.execute(
            f"SELECT {key}, effective_at, change_seq, {cols} FROM silver.{stg}").fetchall():
        by.setdefault(k, []).append(Change(at, seq, tuple(a)))
    want = {(k, *r[:2], *r[2]) for k, cs in by.items() for r in rebuild(cs)}
    got = {tuple(r) for r in con.execute(
        f"SELECT {key}, valid_from, valid_to, {cols} FROM silver.{hist}").fetchall()}
    con.close()
    assert got == want and len(got) > len(by)
