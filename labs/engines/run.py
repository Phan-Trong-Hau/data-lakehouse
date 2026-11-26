"""Same five queries on DuckDB and DataFusion (inside deltalake), OULAD clicks, one Delta table.

  uv run python -W ignore -m labs.engines.run
Trino and Spark were NOT RUN: a JVM cluster does not fit beside the other work in ~3 GB of RAM and
renting one is outside this project's rules. 100M rows (M) was NOT RUN either.
"""

import os
import shutil
import statistics
import time
from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, QueryBuilder, write_deltalake

ROOT = Path(__file__).resolve().parents[2]
Q = {
    "tổng": "SELECT sum(sum_click) AS s FROM v",
    "lọc": "SELECT count(*) AS n FROM v WHERE date BETWEEN 100 AND 102",
    "nhóm ít": "SELECT code_module, sum(sum_click) AS s FROM v GROUP BY code_module ORDER BY 1",
    "nhóm nhiều": "SELECT count(*) AS n FROM (SELECT id_student, id_site, sum(sum_click) AS s FROM v"
                  " GROUP BY id_student, id_site) x",
    "distinct": "SELECT count(DISTINCT id_student) AS n FROM v",
}


def med(f):
    ts = []
    for _ in range(5):
        t = time.perf_counter()
        r = f()
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), r


def main():
    path = ROOT / "data/labs/engines"
    shutil.rmtree(path, ignore_errors=True)
    con = duckdb.connect(config={"threads": 2, "memory_limit": "1GB"})
    con.execute("CREATE VIEW c AS SELECT code_module, id_student, id_site, date, sum_click FROM"
                f" read_csv('{ROOT}/data/oulad/raw/studentVle.csv', header=true, quote='\"')")
    write_deltalake(str(path), con.execute("SELECT * FROM c").to_arrow_reader(200_000))
    t = DeltaTable(str(path))
    out = ["# DuckDB và DataFusion (máy sinh)", "", (f"10,66 triệu dòng, DuckDB 2 luồng/1 GB,"
           f" DataFusion mặc định (8 luồng); 5 lần nóng; tải máy {os.getloadavg()[0]:.1f}."), "",
           "| Câu | DuckDB ms | DataFusion ms | Cùng kết quả |", "|---|--:|--:|---|"]
    con.register("v", t.to_pyarrow_dataset())
    for name, sql in Q.items():
        a, ra = med(lambda s=sql: con.execute(s).fetchall())
        b, rb = med(lambda s=sql: pa.table(
            QueryBuilder().register("v", t).execute(s).read_all()).to_pylist())
        same = [tuple(r) for r in ra] == [tuple(r.values()) for r in rb]
        out.append(f"| {name} | {a:.0f} | {b:.0f} | {same} |")
    out += ["", ("Không công bằng: số luồng khác nhau và DuckDB đọc qua PyArrow dataset. Trino/Spark và"
            " quy mô M: **NOT RUN** (RAM, không thuê máy). Giá mỗi query: không có, không thuê.")]
    text = "\n".join(out) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)
    shutil.rmtree(path)


if __name__ == "__main__":
    main()
