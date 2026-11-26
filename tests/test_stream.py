import json
import random
from datetime import datetime, timedelta

import pyarrow as pa
import pytest
from deltalake.exceptions import CommitFailedError
from hypothesis import given, settings
from hypothesis import strategies as st

from lakehouse.storage import Lake
from stream.consumer import Message, Sink, batches
from stream.windows import Windows, replay

TOPIC = "src.crm.student"


def env(op, key, lsn, city="HN", **extra):
    row = {"student_id": key, "full_name": "An", "city": city, "status": "active",
           "updated_at": "2024-01-01T00:00:00Z", **extra}
    return json.dumps({"op": op, "before": row if op == "d" else None,
                       "after": None if op == "d" else row, "source": {"lsn": lsn}, "ts_ms": 1})


def log(seed=0, n=200, keys=15):
    """A source history and the truth it must end in."""
    rng, state, msgs = random.Random(seed), {}, []
    for i in range(n):
        k, lsn = f"k{rng.randrange(keys)}", 1000 + i * 8
        if k in state and rng.random() < 0.25:
            msgs.append(Message(TOPIC, 0, len(msgs), k, env("d", k, lsn, state.pop(k))))
            msgs.append(Message(TOPIC, 0, len(msgs), k, None))  # Kafka tombstone
        else:
            op = "u" if k in state else "c"
            state[k] = rng.choice(["HN", "DN", "HUE", "CT"])
            msgs.append(Message(TOPIC, 0, len(msgs), k, env(op, k, lsn, state[k])))
    return msgs, state


def result(sink):
    return {r["student_id"]: r["city"] for r in sink.rows()}


def sink(tmp_path, **kw):
    return Sink(Lake(tmp_path / "lh"), "stream/student", TOPIC, **kw)


def test_whole_log_and_redelivery(tmp_path):
    msgs, truth = log()
    s = sink(tmp_path)
    for b in batches(msgs, 30):
        s.apply(b)
    assert result(s) == truth and s.position(0) == len(msgs)
    v = s.lake.delta(s.name).version()
    s.apply(msgs[:50])  # redelivered: nothing may change
    assert result(s) == truth and s.position(0) == len(msgs)
    assert s.lake.delta(s.name).version() >= v


def test_100_random_crashes_lose_and_duplicate_nothing(tmp_path):
    """Crash = exception at a random point, then a brand-new consumer. SIGKILL on a real broker:
    stream/kill_lab.py."""
    msgs, truth = log(3, 400)
    rng, crashes, s = random.Random(1), 0, sink(tmp_path)
    while s.position(0) < len(msgs):
        doomed = crashes < 100
        point = rng.choice(["decoded", "committed", None]) if doomed else None

        def fail(p, point=point):
            if p == point:
                raise KeyboardInterrupt

        s = sink(tmp_path, fail=fail)
        start = s.position(0)
        try:
            s.apply(msgs[start:start + rng.randrange(1, 9)])
        except KeyboardInterrupt:
            crashes += 1
    assert crashes >= 60
    assert result(s) == truth
    t = s.lake.read(s.name)
    assert t.num_rows == len(set(t["student_id"].to_pylist()))


def test_old_event_cannot_revive_deleted_row(tmp_path):
    s = sink(tmp_path)
    s.apply([Message(TOPIC, 0, 0, "k", env("c", "k", 10)),
             Message(TOPIC, 0, 1, "k", env("d", "k", 20))])
    s.apply([Message(TOPIC, 0, 2, "k", env("u", "k", 15, "X"))])
    assert s.rows() == [] and s.lake.read(s.name).num_rows == 1


@settings(max_examples=15, deadline=None)
@given(st.randoms(use_true_random=False))
def test_any_order_of_batches_gives_same_state(tmp_path_factory, rnd):
    """Partitions only order per key; here even that is broken, LSN must be enough."""
    msgs, truth = log(5, 60, 6)
    body = [m for m in msgs if m.value]
    rnd.shuffle(body)
    s = sink(tmp_path_factory.mktemp("x"))
    for b in batches([Message(TOPIC, 0, i, m.key, m.value) for i, m in enumerate(body)], 11):
        s.apply(b)
    assert result(s) == truth


def test_bad_messages_are_kept_and_do_not_stop_the_stream(tmp_path):
    vals = ["{", "[]", '{"op":"x","source":{"lsn":1},"after":{}}', env("c", "", 5),
            env("c", "k", 6, newcol=1), env("c", "k", "7"), env("c", "k", 8, city=5)]
    msgs = [Message(TOPIC, 0, i, None, v) for i, v in enumerate([*vals, env("c", "ok", 9)])]
    boom = [True]

    def fail(p):
        if p == "dead_lettered" and boom.pop():
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        sink(tmp_path, fail=fail).apply(msgs)
    s = sink(tmp_path)
    s.apply(msgs)
    assert result(s) == {"ok": "HN"}
    d = s.lake.read("stream/student_dlq").to_pylist()
    assert sorted(x["offset"] for x in d) == list(range(7))  # once each despite the crash
    assert {x["reason"].split(":")[0] for x in d} == {
        "not_an_envelope", "unknown_op", "no_key_or_lsn", "unknown_column", "type"}


def test_added_optional_column_then_replay_of_dead_letters(tmp_path):
    s = sink(tmp_path)
    s.apply([Message(TOPIC, 0, 0, "a", env("c", "a", 1)),
             Message(TOPIC, 0, 1, "b", env("c", "b", 2, email="e"))])
    assert set(result(s)) == {"a"}
    s2 = sink(tmp_path, optional={"email": pa.string()})
    s2.apply([Message(TOPIC, 0, 2, "c", env("c", "c", 3, email="x"))])
    dead = s2.lake.read("stream/student_dlq").to_pylist()
    s2.topic = "dlq-replay-1"  # its own position; LSN keeps it safe against newer rows
    s2.apply([Message("dlq-replay-1", 0, i, None, d["value"]) for i, d in enumerate(dead)])
    assert {r["student_id"]: r["email"] for r in s2.rows()} == {"a": None, "b": "e", "c": "x"}


def test_two_consumers_cannot_both_commit(tmp_path):
    a = sink(tmp_path)

    def rival(p):
        if p == "decoded":
            sink(tmp_path).apply([Message(TOPIC, 0, 0, "k", env("c", "k", 1, "A"))])

    b = sink(tmp_path, fail=rival)
    with pytest.raises(CommitFailedError):
        b.apply([Message(TOPIC, 0, 0, "k", env("c", "k", 1, "A"))])
    assert a.position(0) == 1 and result(a) == {"k": "A"}


EVENTS = [(f"e{i}", datetime(2024, 1, 1) + timedelta(hours=i * 5 % 96, minutes=i), i)
          for i in range(60)]


@settings(max_examples=100, deadline=None)
@given(st.permutations(EVENTS), st.integers(0, 48))
def test_windows_final_state_independent_of_order(evs, hours):
    w = Windows(timedelta(hours=hours))
    for e in evs + evs[:5]:
        w.add(*e)
    w.close()
    ref = Windows(timedelta(days=99))
    for e in EVENTS:
        ref.add(*e)
    assert w.published == ref.close() == replay(w.out)


def test_late_event_is_corrected_not_dropped():
    w = Windows(timedelta(hours=1))
    w.add("a", datetime(2024, 1, 1, 10), 5)
    w.add("b", datetime(2024, 1, 2, 2), 5)
    assert list(w.published) == [datetime(2024, 1, 1).date()]
    w.add("c", datetime(2024, 1, 1, 23), 7)
    d = datetime(2024, 1, 1).date()
    assert w.out == [("add", d, 1, 5), ("retract", d, 1, 5), ("add", d, 2, 12)] and w.late == 1
