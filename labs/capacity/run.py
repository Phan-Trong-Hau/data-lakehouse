"""Load on the gateway (week 49): tables x1, x10, x40 of the demo Gold; 1-16 concurrent users.

  uv run python -W ignore -m labs.capacity.run
Gold is enlarged by copying fact rows under new keys, so this tests the gateway's path (read, mask,
copy into an isolated engine, run), not the ETL. M and L ETL were NOT RUN.
"""

import os
import resource
import shutil
import statistics
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow as pa
from deltalake import write_deltalake

from authz.audit import Audit
from authz.store import Store
from gateway.service import Gateway, Rejected
from lakehouse.storage import Lake

ROOT = Path(__file__).resolve().parents[2]
MIX = [{"metrics": ["events"], "dims": ["course"]}, {"metrics": ["avg_score"], "dims": ["program"]},
       {"metrics": ["revenue"], "dims": ["city"]},
       {"metrics": ["active_students"], "dims": ["month"]},
       {"metrics": ["seconds", "events"], "dims": ["course", "month"]}]
RSS_STOP_MB = 2200


def rss():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS"):
            return int(line.split()[1]) // 1024
    return 0


def main():
    out = ["# Dung lượng cổng truy vấn (máy sinh)", "", (f"Tải máy đầu phiên {os.getloadavg()[0]:.1f};"
           " có tiến trình khác, nên chỉ đọc tương đối. Mỗi ô 40 truy vấn trộn 5 loại (≥10 mỗi"
           " luồng)."), "", ("| Hệ số | Dòng fact_activity | Song song | p50 ms | p95 ms | Truy vấn/s |"
           " CPU s/1.000 truy vấn | RSS MB | Từ chối |"), "|--:|--:|--:|--:|--:|--:|--:|--:|--:|"]
    tmp = Path(tempfile.mkdtemp(dir=ROOT / "data"))
    stop = False
    try:
        for factor in (1, 10, 40):
            if stop:
                break
            shutil.rmtree(tmp / "lake", ignore_errors=True)
            src = Lake(ROOT / "data/lake")
            for p in (ROOT / "data/lake/gold").iterdir():
                t = src.read(f"gold/{p.name}")
                n = factor if p.name == "fact_activity_daily" else 1
                write_deltalake(str(tmp / "lake/gold" / p.name), pa.concat_tables([t] * n))
                if p.name == "fact_activity_daily":
                    big = t.num_rows * n
            store = Store(tmp / "a.db")
            store.add_user("u", "analyst")
            gw = Gateway(Lake(tmp / "lake"), store, Audit(tmp / f"u{factor}.db"), b"x" * 16, 20)
            user = gw.user(store.issue("u", time.time()))
            for users in (1, 2, 4, 8, 16):
                def one(i, gw=gw, user=user):
                    t = time.perf_counter()
                    try:
                        gw.metric(user, MIX[i % len(MIX)])
                        ok = True
                    except Rejected:
                        ok = False
                    return (time.perf_counter() - t) * 1000, ok

                n = max(40, users * 10)
                c0, t0 = resource.getrusage(resource.RUSAGE_SELF), time.perf_counter()
                with ThreadPoolExecutor(users) as pool:
                    res = list(pool.map(one, range(n)))
                wall, c1 = time.perf_counter() - t0, resource.getrusage(resource.RUSAGE_SELF)
                cpu = c1.ru_utime + c1.ru_stime - c0.ru_utime - c0.ru_stime
                ts = sorted(r[0] for r in res)
                out.append(f"| {factor} | {big:,} | {users} | {statistics.median(ts):.0f} |"
                           f" {ts[int(len(ts) * .95) - 1]:.0f} | {n / wall:.1f} |"
                           f" {cpu / n * 1000:.0f} | {rss()} | {sum(not r[1] for r in res)} |")
                print(out[-1], flush=True)
                if rss() > RSS_STOP_MB:
                    out.append(f"| {factor} | | | dừng: RSS vượt {RSS_STOP_MB} MB | | | | | |")
                    stop = True
                    break
    finally:
        shutil.rmtree(tmp)
    (Path(__file__).parent / "results.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
