"""Maintenance lab (week 31): small files, compaction beside a writer, clustering, vacuum beside a
long reader.  uv run python -W ignore -m jobs.lab"""

import os
import shutil
import statistics
import threading
import time
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
from deltalake import write_deltalake
from deltalake.exceptions import CommitFailedError

from jobs.maintenance import compact, vacuum
from lakehouse.storage import Lake

ROOT = Path(__file__).resolve().parents[1]


def rows(i, n=2000):
    ids = [(i * 7919 + k * 104729) % 1_000_000 for k in range(n)]
    return pa.table({"student": pa.array(ids, pa.int64()), "day": [f"d{i % 60:02}"] * n,
                     "secs": pa.array([k % 5000 for k in range(n)], pa.int64())})


def measure(lake, name):
    """Files, bytes and point-lookup time. Hot cache; p95 of 20."""
    t = lake.delta(name)
    acts = pa.table(t.get_add_actions(flatten=True)).to_pylist()
    con, ts = duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}), []
    ds = lake.delta(name).to_pyarrow_dataset()
    hit = len(list(ds.get_fragments(filter=pc.field("student") == 4242)))
    for _ in range(20):
        s = time.perf_counter()
        con.register("t", lake.delta(name).to_pyarrow_dataset())
        con.execute("SELECT sum(secs) FROM t WHERE student BETWEEN 4242 AND 4300").fetchall()
        ts.append((time.perf_counter() - s) * 1000)
    ts.sort()
    return (f"{len(acts)} | {sum(a['size_bytes'] for a in acts) / 1e6:.1f} | {hit} |"
            f" {statistics.median(ts):.0f} | {ts[18]:.0f}")


def main():
    root = ROOT / "data/labs/maintenance"
    shutil.rmtree(root, ignore_errors=True)
    lake, name = Lake(root), "t"
    for i in range(300):
        write_deltalake(lake.uri(name), rows(i), mode="append")
    out = ["# Bảo trì bảng (máy sinh)", "", (f"600k dòng, 300 commit. Tải máy {os.getloadavg()[0]:.1f};"
           " p95 chỉ để so tương đối."), "",
           "| Trạng thái | File | MB | File chứa 1 sinh viên | p50 ms | p95 ms |",
           "|---|--:|--:|--:|--:|--:|", f"| File nhỏ | {measure(lake, name)} |"]
    long_reader = lake.delta(name).to_pyarrow_dataset()
    stop, wrote, lost = threading.Event(), [0], [0]

    def writer():
        while not stop.is_set():
            try:
                write_deltalake(lake.uri(name), rows(1000 + wrote[0], 100), mode="append")
                wrote[0] += 1
            except CommitFailedError:
                lost[0] += 1

    th = threading.Thread(target=writer)
    th.start()
    c = compact(lake, name)
    time.sleep(0.3)
    stop.set()
    th.join()
    n = lake.delta(name).to_pyarrow_dataset().count_rows()
    good = n == 600_000 + wrote[0] * 100
    out += [f"| Gộp (có writer) | {measure(lake, name)} |"]
    compact(lake, name, ["student"])
    out += [f"| Z-order theo student | {measure(lake, name)} |", "",
            (f"Gộp cạnh writer: {c['removed']} → {c['added']} file; writer commit {wrote[0]} lần, lỗi"
            f" {lost[0]}; đủ dòng: **{good}**.")]
    try:
        vacuum(lake, name, 0)
    except ValueError as e:
        out.append(f"Vacuum 0 giờ qua job: bị từ chối ({e}).")
    assert long_reader.count_rows() == 600_000
    lake.delta(name).vacuum(retention_hours=0, dry_run=False, enforce_retention_duration=False)
    try:
        assert long_reader.to_table().num_rows >= 0
        out.append("Vacuum 0 giờ (cố tình bỏ qua job): reader dài vẫn đọc được (?)")
    except (FileNotFoundError, OSError) as e:
        out.append("Vacuum 0 giờ (cố tình bỏ qua job): reader mở trước đó **gãy**"
                   f" ({type(e).__name__}); đó là lý do có sàn giữ file.")
    text = "\n".join(out) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)
    shutil.rmtree(root)
    if not good:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
