"""Real chain: Postgres -> Debezium -> Redpanda (3 partitions) -> our consumer, SIGKILLed 100 times.

  make cdc-up && set -a && . ./.env && set +a && uv run python -m stream.kill_lab [kills]
"""

import itertools
import os
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

import psycopg
from confluent_kafka import Consumer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic

from lakehouse.storage import Lake
from stream.consumer import Bad, Message, Sink, decode
from stream.run import TABLE

TOPIC = "src.crm.student"
DSN = f"postgresql://postgres:{os.environ['POSTGRES_PASSWORD']}@127.0.0.1:9110/source"


def ensure_topic() -> None:
    a = AdminClient({"bootstrap.servers": os.environ["KAFKA"]})
    if TOPIC not in a.list_topics(timeout=20).topics:
        a.create_topics([NewTopic(TOPIC, 3, 1)])[TOPIC].result(20)


def writer(stop: threading.Event, n: list[int], seed: int) -> None:
    rng = random.Random(seed)
    with psycopg.connect(DSN) as c:
        while not stop.is_set():
            for _ in range(rng.randrange(1, 6)):
                k = f"k{rng.randrange(300):03}"
                r = rng.random()
                if r < 0.2:
                    c.execute("DELETE FROM crm.student WHERE student_id=%s", (k,))
                else:
                    c.execute("INSERT INTO crm.student VALUES (%s, %s, %s, 'active') ON CONFLICT"
                              " (student_id) DO UPDATE SET city=excluded.city, updated_at=now()",
                              (k, f"Tên {k}", rng.choice(["HN", "DN", "HUE"])))
                n[0] += 1
            if rng.random() < 0.1:
                c.rollback()
            else:
                c.commit()
            time.sleep(0.05)


def spawn(root: str, idle: float):
    return subprocess.Popen([sys.executable, "-W", "ignore", "-m", "stream.run", root, TOPIC,
                             str(idle)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def truth() -> dict[str, tuple]:
    with psycopg.connect(DSN) as c:
        return {k: (n, city) for k, n, city in
                c.execute("SELECT student_id, full_name, city FROM crm.student")}


def got(sink: Sink) -> dict[str, tuple]:
    return {r["student_id"]: (r["full_name"], r["city"]) for r in sink.rows()}


def wait_equal(sink: Sink, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got(sink) == truth():
            return True
        time.sleep(0.5)
    return False


def main(kills: int) -> None:
    ensure_topic()
    rng, out = random.Random(7), ["# CDC thật: giết consumer (máy sinh)", ""]
    with tempfile.TemporaryDirectory() as d:
        stop, n = threading.Event(), [0]
        th = threading.Thread(target=writer, args=(stop, n, 1))
        th.start()
        done = 0
        for _ in range(kills):
            p = spawn(d, 60)
            time.sleep(rng.uniform(1.0, 3.0))
            p.send_signal(signal.SIGKILL)
            p.wait()
            done += 1
        stop.set()
        th.join()
        sink = Sink(Lake(d), TABLE, TOPIC)
        at_kill = sink.lake.delta(TABLE).version()
        p = spawn(d, 10)
        same = wait_equal(sink, 90)
        p.wait(120)
        rows = sink.lake.read(TABLE)
        dup = rows.num_rows - len(set(rows["student_id"].to_pylist()))
        out += [(f"- {done} lần SIGKILL, {n[0]} lệnh ghi ở nguồn (có rollback), {at_kill} commit Delta"
                " lúc bị giết."), (f"- Bảng cuối bằng nguồn: **{same}** ({len(truth())} dòng sống);"
                f" khoá trùng: **{dup}**.")]
        # order per key as the broker stores it
        c = Consumer({"bootstrap.servers": os.environ["KAFKA"], "group.id": "check",
                      "enable.auto.commit": False})
        parts = c.list_topics(TOPIC).topics[TOPIC].partitions
        c.assign([TopicPartition(TOPIC, p, 0) for p in parts])
        per_key, where, lsns, quiet = defaultdict(list), defaultdict(set), [], 0
        while quiet < 10:
            ms = c.consume(500, 0.5)
            quiet = 0 if ms else quiet + 1
            for m in ms:
                k = m.key().decode()
                where[k].add(m.partition())
                try:
                    row = decode(Message(TOPIC, m.partition(), m.offset(), k, m.value().decode()
                                         if m.value() is not None else None), {})
                except Bad:  # left by an earlier run's schema change
                    continue
                if row:
                    per_key[k].append(row["_lsn"])
                    lsns.append((m.timestamp()[1], row["_lsn"]))
        c.close()
        ok = all(v == sorted(v) for v in per_key.values())
        one = all(len(x) == 1 for x in where.values())
        cross = sum(a[1] > b[1] for a, b in itertools.pairwise(lsns))
        out += [(f"- {len(per_key)} khoá, mỗi khoá một partition: {one}; LSN tăng trong từng khoá:"
                f" {ok}. Đọc gộp 3 partition có {cross} chỗ LSN giảm: không có thứ tự toàn cục.")]
        # schema change at the source
        with psycopg.connect(DSN) as c2:
            c2.execute("ALTER TABLE crm.student ADD COLUMN nick text")
            c2.execute("INSERT INTO crm.student(student_id,full_name,status,nick) VALUES"
                       " ('schema1','x','active','n') ON CONFLICT DO NOTHING")
        p = spawn(d, 6)
        p.wait(90)
        dead = [x["reason"] for x in sink.lake.read(f"{TABLE}_dlq").to_pylist()]
        out += [f"- Nguồn thêm cột: sự kiện vào DLQ với lý do {sorted(set(dead))}, luồng không dừng."]
        with psycopg.connect(DSN) as c2:
            c2.execute("ALTER TABLE crm.student DROP COLUMN nick")
            c2.execute("DELETE FROM crm.student WHERE student_id='schema1'")
    text = "\n".join(out) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)
    if not same or dup:
        raise SystemExit(1)


def latency(n: int = 40) -> None:
    """Commit at source -> visible in Delta. Every key is new, so seeing it proves arrival."""
    ensure_topic()
    run, lat = os.urandom(4).hex(), []
    with tempfile.TemporaryDirectory() as d:
        sink = Sink(Lake(d), TABLE, TOPIC)
        p = spawn(d, 60)
        wait_equal(sink, 60)
        for i in range(n):
            k = f"lat-{run}-{i}"
            with psycopg.connect(DSN) as c:
                c.execute("INSERT INTO crm.student VALUES (%s,'x','HN','active')", (k,))
            t = time.monotonic()
            while k not in got(sink):
                if time.monotonic() - t > 60:
                    raise SystemExit("event never arrived")
                time.sleep(0.05)
            lat.append(time.monotonic() - t)
        p.kill()
        p.wait()
    lat.sort()
    text = (f"- Độ trễ từ commit nguồn tới thấy trong Delta ({n} lần, khoá mới mỗi lần, gồm thời gian"
            f" dò đọc): p50 {lat[n // 2]:.2f} s, p95 {lat[int(n * .95)]:.2f} s, max {lat[-1]:.2f} s;"
            f" tải máy {os.getloadavg()[0]:.1f}.\n")
    (Path(__file__).parent / "latency.md").write_text(text)
    print(text)


if __name__ == "__main__":
    if sys.argv[1:] == ["latency"]:
        latency()
        raise SystemExit(0)
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
