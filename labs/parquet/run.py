"""Parquet lab (week 4). Run: uv run python -m labs.parquet.run

Each measurement is a fresh process, 5 cold then 5 hot runs. Cold = fsync + POSIX_FADV_DONTNEED on
the file; that is advisory, so the bytes the kernel really fetched from disk (/proc/self/io
read_bytes) are reported to prove it. Data: OULAD studentVle (10.6M rows, CC BY 4.0).
"""

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/labs/parquet"
CSV = ROOT / "data/oulad/raw/studentVle.csv"
SQL = "SELECT sum(sum_click) FROM read_parquet(?) WHERE date BETWEEN 100 AND 102"


def child(path: str, cold: bool) -> None:
    con = duckdb.connect(config={"threads": 1, "memory_limit": "1GB"})
    con.execute("SELECT 1 FROM range(10)").fetchall()
    with open(path, "rb") as f:
        if cold:
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        else:
            while f.read(1 << 20):
                pass

    def io():
        return {a: int(b) for a, b in
                (x.split(": ") for x in open("/proc/self/io").read().split("\n") if x)}

    a, t = io(), time.perf_counter()
    res = con.execute(SQL, [path]).fetchone()[0]
    dt, b = time.perf_counter() - t, io()
    print(json.dumps({"ms": dt * 1000, "disk": b["read_bytes"] - a["read_bytes"],
                      "asked": b["rchar"] - a["rchar"], "res": res}))


def measure(path: Path, cold: bool) -> dict:
    runs = []
    for _ in range(5):
        cmd = [sys.executable, "-m", "labs.parquet.run", str(path), "cold" if cold else "hot"]
        runs.append(json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True,
                                              cwd=ROOT).stdout))
    assert len({r["res"] for r in runs}) == 1
    return {"med": statistics.median(r["ms"] for r in runs), "max": max(r["ms"] for r in runs),
            "disk": statistics.median(r["disk"] for r in runs),
            "asked": statistics.median(r["asked"] for r in runs), "res": runs[0]["res"]}


def skipped(path: Path) -> tuple[int, int]:
    """Row groups whose footer min/max for `date` excludes 100..102."""
    md = pq.ParquetFile(path).metadata
    col = md.schema.to_arrow_schema().get_field_index("date")
    s = [md.row_group(i).column(col).statistics for i in range(md.num_row_groups)]
    return sum(x.max < 100 or x.min > 102 for x in s), md.num_row_groups


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(config={"memory_limit": "1500MB", "threads": 2,
                                 "temp_directory": str(OUT / "tmp")})
    con.execute(f"CREATE VIEW raw AS SELECT * FROM read_csv('{CSV}', header=true, quote='\"')")
    files = {}

    def write(name, row_group, comp, order, dictionary=True):
        path = OUT / f"{name}.parquet"
        reader = con.execute(f"SELECT * FROM raw {order}").to_arrow_reader(100_000)
        with pq.ParquetWriter(path, reader.schema, compression=comp,
                              use_dictionary=dictionary) as w:
            buf, n = [], 0
            import pyarrow as pa
            for b in reader:
                buf.append(b)
                n += b.num_rows
                while n >= row_group:
                    t = pa.Table.from_batches(buf)
                    w.write_table(t.slice(0, row_group), row_group_size=row_group)
                    buf, n = t.slice(row_group).to_batches(), n - row_group
            if n:
                w.write_table(pa.Table.from_batches(buf), row_group_size=row_group)
        files[name] = path

    for rg in (10_000, 100_000, 1_000_000, 5_000_000):
        write(f"rg{rg}", rg, "snappy", "ORDER BY date, id_student")
    write("unsorted_snappy", 100_000, "snappy", "")
    for comp in ("none", "zstd"):
        write(f"sorted_{comp}", 100_000, comp, "ORDER BY date, id_student")
    write("sorted_snappy_nodict", 100_000, "snappy", "ORDER BY date, id_student", False)
    write("unsorted_zstd", 100_000, "zstd", "")
    lines = [("| File | MB | Row group bỏ/tổng | Lạnh p50 ms | Lạnh max | Nóng p50 ms |"
             " KB đọc đĩa (lạnh) | KB engine đọc |"), "|---|--:|--:|--:|--:|--:|--:|--:|"]
    answers = set()
    for name, path in files.items():
        c, h = measure(path, True), measure(path, False)
        answers |= {c["res"], h["res"]}
        sk, n = skipped(path)
        lines.append(f"| {name} | {path.stat().st_size / 1e6:.1f} | {sk}/{n} | {c['med']:.1f} |"
                     f" {c['max']:.1f} | {h['med']:.1f} | {c['disk'] / 1024:,.0f} |"
                     f" {h['asked'] / 1024:,.0f} |")
    assert len(answers) == 1, answers
    (Path(__file__).parent / "results.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    child(sys.argv[1], sys.argv[2] == "cold") if len(sys.argv) > 1 else main()
