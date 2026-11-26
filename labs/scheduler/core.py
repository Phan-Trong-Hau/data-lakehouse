"""A small DAG scheduler whose state and locks live in Postgres.

Run:  uv run python -m labs.scheduler.core <dag> <tick>     (several at once is safe)
A task is leased to one worker with a fencing token. Expired leases are taken over with a larger
token; anything the old worker does afterwards through `finish` or `effect` is refused. Only
effects written in that transaction are exactly-once: an external side effect can still run twice.
"""

import os
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import psycopg

DDL = """
CREATE TABLE IF NOT EXISTS sched_run(
  run_id text PRIMARY KEY, dag text NOT NULL, tick text NOT NULL, UNIQUE (dag, tick));
CREATE TABLE IF NOT EXISTS sched_task(
  run_id text REFERENCES sched_run ON DELETE CASCADE, task text, upstream text[] NOT NULL,
  status text NOT NULL DEFAULT 'waiting'
    CHECK (status IN ('waiting','running','success','failed','upstream_failed')),
  attempts int NOT NULL DEFAULT 0, max_attempts int NOT NULL, backoff_s float NOT NULL,
  not_before timestamptz NOT NULL DEFAULT now(), owner text, fence bigint NOT NULL DEFAULT 0,
  lease_until timestamptz, error_type text, PRIMARY KEY (run_id, task));
CREATE TABLE IF NOT EXISTS sched_effect(
  run_id text, task text, fence bigint, at timestamptz DEFAULT now(), PRIMARY KEY (run_id, task));
"""


class CycleError(ValueError):
    pass


class LostLease(Exception):
    pass


@dataclass
class Task:
    fn: Callable[["Context"], None]
    after: list[str] = field(default_factory=list)
    retries: int = 2
    backoff_s: float = 0.2
    timeout_s: float = 3600


def order(dag: dict[str, Task]) -> list[str]:
    """Topological order; names the cycle if there is one."""
    for name, t in dag.items():
        if missing := set(t.after) - dag.keys():
            raise ValueError(f"{name} depends on unknown {sorted(missing)}")
    out, state = [], {}

    def visit(n: str, path: list[str]) -> None:
        if state.get(n) == 1:
            raise CycleError(" -> ".join([*path[path.index(n):], n]))
        if n in state:
            return
        state[n] = 1
        for u in dag[n].after:
            visit(u, [*path, n])
        state[n] = 2
        out.append(n)

    for n in dag:
        visit(n, [])
    return out


@dataclass
class Context:
    con: "psycopg.Connection"
    run_id: str
    task: str
    fence: int

    def effect(self) -> None:
        """Do durable work only if the lease is still ours (row locked until commit)."""
        with self.con.transaction():
            row = self.con.execute(
                "SELECT 1 FROM sched_task WHERE run_id=%s AND task=%s AND fence=%s"
                " AND status='running' FOR UPDATE", (self.run_id, self.task, self.fence)).fetchone()
            if not row:
                raise LostLease(self.task)
            self.con.execute("INSERT INTO sched_effect VALUES (%s,%s,%s)"
                             " ON CONFLICT DO NOTHING", (self.run_id, self.task, self.fence))


class Scheduler:
    def __init__(self, dsn: str, lease_s: float = 2.0):
        self.dsn, self.lease, self.me = dsn, lease_s, uuid.uuid4().hex
        self.con = psycopg.connect(dsn, autocommit=True)
        with self.con.transaction():  # concurrent CREATE IF NOT EXISTS can clash
            self.con.execute("SELECT pg_advisory_xact_lock(4711)")
            self.con.execute(DDL)

    def create_run(self, dag_name: str, dag: dict[str, Task], tick: str) -> str:
        order(dag)
        with self.con.transaction():
            run = f"{dag_name}@{tick}"
            made = self.con.execute("INSERT INTO sched_run VALUES (%s,%s,%s) ON CONFLICT DO NOTHING"
                                    " RETURNING 1", (run, dag_name, tick)).fetchone()
            if made:
                for n, t in dag.items():
                    self.con.execute(
                        "INSERT INTO sched_task(run_id,task,upstream,max_attempts,backoff_s)"
                        " VALUES (%s,%s,%s,%s,%s)", (run, n, t.after, t.retries + 1, t.backoff_s))
        return run

    def claim(self, run: str) -> tuple[str, int] | None:
        with self.con.transaction():
            # a dead worker's last allowed attempt ends as failed
            self.con.execute(
                "UPDATE sched_task SET status='failed', error_type='LeaseExpired' WHERE run_id=%s"
                " AND status='running' AND lease_until < now() AND attempts >= max_attempts",
                (run,))
            self.con.execute(
                "UPDATE sched_task t SET status='upstream_failed' WHERE run_id=%s AND"
                " status='waiting' AND EXISTS (SELECT 1 FROM sched_task u WHERE u.run_id=t.run_id"
                " AND u.task = ANY(t.upstream) AND u.status IN ('failed','upstream_failed'))",
                (run,))
            return self.con.execute(
                "UPDATE sched_task SET status='running', attempts=attempts+1, fence=fence+1,"
                " owner=%s, lease_until=now() + make_interval(secs => %s)"
                " WHERE (run_id, task) = (SELECT run_id, task FROM sched_task t WHERE run_id=%s AND"
                "  ((status='waiting' AND not_before <= now()) OR"
                "   (status='running' AND lease_until < now() AND attempts < max_attempts))"
                "  AND NOT EXISTS (SELECT 1 FROM sched_task u WHERE u.run_id=t.run_id AND"
                "    u.task = ANY(t.upstream) AND u.status <> 'success')"
                "  ORDER BY task LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING task, fence",
                (self.me, self.lease, run)).fetchone()

    def heartbeat(self, run: str, task: str, fence: int, stop: threading.Event) -> None:
        with psycopg.connect(self.dsn, autocommit=True) as con:
            while not stop.wait(self.lease / 3):
                n = con.execute(
                    "UPDATE sched_task SET lease_until=now() + make_interval(secs => %s) WHERE"
                    " run_id=%s AND task=%s AND fence=%s AND status='running'"
                    " AND lease_until >= now()", (self.lease, run, task, fence)).rowcount
                if n == 0:
                    return

    def finish(self, run: str, task: str, fence: int, error: str | None) -> bool:
        return bool(self.con.execute(
            "UPDATE sched_task SET error_type=%(e)s, lease_until=NULL, owner=NULL,"
            " not_before=now() + make_interval(secs => backoff_s * power(2, attempts - 1)),"
            " status=CASE WHEN %(e)s::text IS NULL THEN 'success' WHEN attempts < max_attempts"
            " THEN 'waiting' ELSE 'failed' END"
            " WHERE run_id=%(r)s AND task=%(t)s AND fence=%(f)s AND status='running'",
            {"e": error, "r": run, "t": task, "f": fence}).rowcount)

    def done(self, run: str) -> bool:
        return not self.con.execute("SELECT 1 FROM sched_task WHERE run_id=%s AND status IN"
                                    " ('waiting','running') LIMIT 1", (run,)).fetchone()

    def work(self, run: str, dag: dict[str, Task], timeout_s: float = 60) -> None:
        end = time.monotonic() + timeout_s
        while not self.done(run):
            if time.monotonic() > end:
                raise TimeoutError(run)
            got = self.claim(run)
            if not got:
                time.sleep(0.05)
                continue
            task, fence = got
            stop = threading.Event()
            hb = threading.Thread(target=self.heartbeat, args=(run, task, fence, stop),
                                  daemon=True)
            hb.start()
            try:
                error = self._execute(dag[task], run, task, fence)
            finally:
                stop.set()
                hb.join()
            self.finish(run, task, fence, error)

    def _execute(self, t: Task, run: str, task: str, fence: int) -> str | None:
        """Error type or None. A hung task is abandoned: Python cannot kill a thread, but `finish`
        ends its lease, so whatever it does later through `effect` is refused."""
        box: list[str | None] = []

        def target() -> None:
            try:
                with psycopg.connect(self.dsn, autocommit=True) as con:
                    t.fn(Context(con, run, task, fence))
                box.append(None)
            except BaseException as e:  # noqa: BLE001 - a task may raise anything; record it
                box.append(type(e).__name__)

        th = threading.Thread(target=target, daemon=True)
        th.start()
        th.join(t.timeout_s)
        return box[0] if box else "TaskTimeout"

    def states(self, run: str) -> dict[str, tuple[str, int]]:
        return {t: (s, a) for t, s, a in self.con.execute(
            "SELECT task, status, attempts FROM sched_task WHERE run_id=%s", (run,))}


def demo(hang: str = "") -> dict[str, Task]:
    """a -> (b, c) -> d. With HANG=<task> the process that first runs it blocks (to be killed)."""
    def fn(ctx: Context) -> None:
        if ctx.task == hang and ctx.fence == 1:
            print("hanging", flush=True)
            time.sleep(float(os.environ.get("HANG_S", "600")))
        ctx.effect()
        time.sleep(0.02)

    return {"a": Task(fn), "b": Task(fn, ["a"]), "c": Task(fn, ["a"]), "d": Task(fn, ["b", "c"])}


if __name__ == "__main__":
    s, d = Scheduler(os.environ["LAKE_PG_DSN"]), demo(os.environ.get("HANG", ""))
    rid = s.create_run(sys.argv[1], d, sys.argv[2])
    s.work(rid, d)
