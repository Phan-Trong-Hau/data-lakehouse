import os
import signal
import subprocess
import sys
import time
import uuid

import pytest

from labs.scheduler.core import CycleError, Scheduler, Task, demo, order

DSN = os.environ.get("LAKE_PG_DSN")


def noop(_):
    pass


def test_order_and_cycle():
    d = demo()
    o = order(d)
    assert o.index("a") < o.index("b") < o.index("d") > o.index("c")
    with pytest.raises(CycleError, match="x -> y -> x"):
        order({"x": Task(noop, ["y"]), "y": Task(noop, ["x"])})
    with pytest.raises(CycleError):
        order({"x": Task(noop, ["x"])})
    with pytest.raises(ValueError, match="unknown"):
        order({"x": Task(noop, ["nope"])})


@pytest.fixture
def sched():
    s = Scheduler(DSN, lease_s=1.0)
    yield s
    s.con.close()


def spawn(dag, tick, **env):
    return subprocess.Popen([sys.executable, "-m", "labs.scheduler.core", dag, tick],
                            env={**os.environ, **env}, stdout=subprocess.PIPE, text=True)


def effects(s, run):
    return s.con.execute("SELECT task, fence FROM sched_effect WHERE run_id=%s ORDER BY task",
                         (run,)).fetchall()


@pytest.mark.integration
@pytest.mark.skipif(not DSN, reason="needs `make up`")
class TestPostgres:
    def test_retry_then_success_and_failure_propagates(self, sched):
        calls = []

        def flaky(_):
            calls.append(1)
            if len(calls) < 3:
                raise OSError

        def broken(_):
            raise ValueError

        d = {"ok": Task(flaky, backoff_s=0.05), "bad": Task(broken, retries=1, backoff_s=0.05),
             "down": Task(noop, ["ok", "bad"]), "downer": Task(noop, ["down"])}
        run = sched.create_run("t", d, uuid.uuid4().hex)
        sched.work(run, d)
        assert sched.states(run) == {"ok": ("success", 3), "bad": ("failed", 2),
                                     "down": ("upstream_failed", 0),
                                     "downer": ("upstream_failed", 0)}

    def test_five_racing_schedulers_run_each_task_once(self, sched):
        for _ in range(5):
            tick = uuid.uuid4().hex
            ps = [spawn("race", tick) for _ in range(5)]
            assert [p.wait(60) for p in ps] == [0] * 5
            run = f"race@{tick}"
            assert effects(sched, run) == [(t, 1) for t in "abcd"]
            assert set(sched.states(run).values()) == {("success", 1)}

    @pytest.mark.parametrize("hang", list("abcd"))
    def test_sigkill_worker_is_taken_over(self, sched, hang):
        tick = uuid.uuid4().hex
        p = spawn("kill", tick, HANG=hang)
        assert p.stdout.readline().strip() == "hanging"
        p.send_signal(signal.SIGKILL)
        p.wait()
        run = f"kill@{tick}"
        sched.work(run, demo())
        assert sched.states(run)[hang] == ("success", 2)
        assert effects(sched, run) == [(t, 2 if t == hang else 1) for t in "abcd"]

    def test_frozen_worker_that_wakes_up_is_fenced_off(self, sched):
        tick = uuid.uuid4().hex
        p = spawn("zombie", tick, HANG="b", HANG_S="0.5")
        assert p.stdout.readline().strip() == "hanging"
        p.send_signal(signal.SIGSTOP)  # heartbeat stops too
        time.sleep(2.5)
        run = f"zombie@{tick}"
        sched.work(run, demo())
        before = effects(sched, run)
        p.send_signal(signal.SIGCONT)
        assert p.wait(30) == 0
        assert effects(sched, run) == before
        assert dict(before)["b"] == 2
        assert sched.states(run)["b"] == ("success", 2)

    def test_hung_task_times_out_retries_and_is_fenced(self, sched):
        refused = []

        def hang(ctx):
            if ctx.fence == 1:
                time.sleep(1.5)
                try:
                    ctx.effect()
                except Exception as e:
                    refused.append(type(e).__name__)
                    raise
            else:
                ctx.effect()

        d = {"x": Task(hang, timeout_s=0.4, backoff_s=0.05), "y": Task(noop, ["x"])}
        run = sched.create_run("hang", d, uuid.uuid4().hex)
        sched.work(run, d)
        assert sched.states(run) == {"x": ("success", 2), "y": ("success", 1)}
        assert effects(sched, run) == [("x", 2)]
        time.sleep(1.5)
        assert refused == ["LostLease"] and effects(sched, run) == [("x", 2)]

    def test_stale_fence_cannot_finish(self, sched):
        d = {"x": Task(noop)}
        run = sched.create_run("f", d, uuid.uuid4().hex)
        _, fence = sched.claim(run)
        time.sleep(1.2)
        _, fence2 = sched.claim(run)
        assert fence2 == fence + 1
        assert not sched.finish(run, "x", fence, None)
        assert sched.finish(run, "x", fence2, None)
