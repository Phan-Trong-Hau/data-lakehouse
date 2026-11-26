"""Query lab (week 32): predict first, then measure. Data: OULAD, 10.6M clicks.

  uv run python -W ignore -m labs.query.run
Predictions below were written before the first run and are not edited afterwards.
"""

import os
import re
import statistics
import tempfile
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/oulad/raw"
J = "code_module, code_presentation, id_student"
# (name, A, B, predicted faster: A | B | same, reason)
PAIRS = [
    ("lọc rồi gộp hay gộp rồi lọc",
     "SELECT id_student, sum(sum_click) FROM v WHERE date=100 GROUP BY 1",
     ("SELECT id_student, sum(s) FROM (SELECT id_student, date, sum(sum_click) s FROM v GROUP BY"
     " ALL) WHERE date=100 GROUP BY 1"), "same", "optimizer đẩy bộ lọc qua GROUP BY có cột lọc"),
    ("đọc 1 cột hay mọi cột", "SELECT sum(sum_click) FROM v",
     "SELECT sum(sum_click), max(id_site), max(date), max(id_student), max(code_module) FROM v",
     "A", "columnar chỉ đọc cột cần"),
    ("join nhỏ-lớn và lớn-nhỏ", f"SELECT count(*) FROM i JOIN v USING ({J})",
     f"SELECT count(*) FROM v JOIN i USING ({J})", "same", "optimizer chọn bên build"),
    ("gộp trước join", (f"SELECT region, sum(s) FROM (SELECT {J}, sum(sum_click) s FROM v GROUP BY"
     f" ALL) JOIN i USING ({J}) GROUP BY 1"),
     f"SELECT region, sum(sum_click) FROM v JOIN i USING ({J}) GROUP BY 1", "B",
     "gộp trước tạo nhiều nhóm, tốn hơn join trực tiếp với bảng nhỏ"),
    ("count distinct đúng hay xấp xỉ", "SELECT count(DISTINCT id_student) FROM v",
     "SELECT approx_count_distinct(id_student) FROM v", "B", "HLL không giữ tập"),
    ("top 10 hay sort hết", "SELECT * FROM v ORDER BY sum_click DESC, id_student LIMIT 10",
     ("SELECT * FROM (SELECT *, row_number() OVER (ORDER BY sum_click DESC, id_student) n FROM v)"
     " WHERE n<=10"), "A", "Top-N giữ heap nhỏ"),
    ("semi join hay join + distinct", ("SELECT count(*) FROM i WHERE EXISTS (SELECT 1 FROM v WHERE"
     " v.id_student=i.id_student)"), ("SELECT count(*) FROM (SELECT DISTINCT i.* FROM i JOIN v ON"
     " v.id_student=i.id_student)"), "A", "join nhân dòng rồi mới bỏ trùng"),
    ("chuỗi hay số làm khoá nhóm", "SELECT code_module, sum(sum_click) FROM v GROUP BY 1",
     "SELECT code_module||code_presentation, sum(sum_click) FROM v GROUP BY 1", "A",
     "nối chuỗi từng dòng mất từ điển"),
    ("window hay tự join max", ("SELECT count(*) FROM (SELECT *, max(date) OVER (PARTITION BY"
     " id_student) m FROM v) WHERE date=m"), ("SELECT count(*) FROM v JOIN (SELECT id_student,"
     " max(date) m FROM v GROUP BY 1) x ON x.id_student=v.id_student AND v.date=x.m"), "B",
     "window phải phân vùng và giữ mọi dòng"),
    ("OR hay UNION", "SELECT count(*) FROM v WHERE date=1 OR id_site=546652",
     ("SELECT count(*) FROM (SELECT rowid FROM v WHERE date=1 UNION SELECT rowid FROM v WHERE"
     " id_site=546652)"), "A", "một lượt quét"),
]


def main():
    tmp = tempfile.TemporaryDirectory()
    con = duckdb.connect(f"{tmp.name}/q.db", config={"threads": 2, "memory_limit": "1200MB",
                                                     "temp_directory": f"{tmp.name}/t"})
    for n, f in (("v", "studentVle"), ("i", "studentInfo")):
        con.execute(f"CREATE TABLE {n} AS SELECT * FROM read_csv('{RAW / f}.csv', header=true,"
                    " quote='\"', nullstr='?')")

    def med(sql):
        ts = []
        for _ in range(5):
            t = time.perf_counter()
            r = con.execute(sql).fetchall()
            ts.append((time.perf_counter() - t) * 1000)
        return statistics.median(ts), r

    out = ["# Query lab (máy sinh)", "", (f"DuckDB 2 luồng, 1,2 GB, 5 lần nóng, tải máy"
           f" {os.getloadavg()[0]:.1f}. 'same' = chênh dưới 15%."), "",
           "| # | So sánh | Đoán nhanh hơn | A ms | B ms | Thực tế | |", "|--:|---|---|--:|--:|---|---|"]
    right = 0
    for k, (name, a, b, guess, why) in enumerate(PAIRS, 1):
        (ta, _ra), (tb, _rb) = med(a), med(b)
        real = "same" if max(ta, tb) / max(min(ta, tb), 0.01) < 1.15 else "A" if ta < tb else "B"
        right += real == guess
        out.append(f"| {k} | {name}: {why} | {guess} | {ta:.0f} | {tb:.0f} | {real} |"
                   f" {'' if real == guess else 'đoán sai'} |")
    out += ["", f"Đoán đúng {right}/{len(PAIRS)}.", "", "## EXPLAIN 10 câu (toán tử, gốc trước)",
            "", "| # | A | B |", "|--:|---|---|"]
    for k, (_, a, b, *_) in enumerate(PAIRS, 1):
        ops = [" → ".join(re.findall(r"[╭┬┴─]─ ([A-Z][A-Za-z -]+?) [─┴┬╮]",
                                     con.execute("EXPLAIN " + q).fetchall()[0][1]))
               for q in (a, b)]
        out.append(f"| {k} | {ops[0]} | {ops[1]} |")
    out += ["", "## Ép spill", "", "| memory_limit | ms | Ghi tạm MB | Kết quả |", "|---|--:|--:|---|"]
    ref = None
    for lim in ("1200MB", "300MB", "120MB", "40MB"):
        con.execute(f"SET memory_limit='{lim}'")
        peak, t = 0, time.perf_counter()
        try:
            r = con.execute("SELECT count(*), sum(n) FROM (SELECT id_student, id_site, date,"
                            " count(*) n FROM v GROUP BY ALL)").fetchall()
            peak = con.execute("SELECT coalesce(sum(size),0) FROM duckdb_temporary_files()"
                               ).fetchone()[0]
            ref = ref or r
            res = "đúng" if r == ref else "SAI"
        except duckdb.Error as e:
            res = type(e).__name__
        out.append(f"| {lim} | {(time.perf_counter() - t) * 1000:.0f} | {peak / 1e6:.0f} (sau khi"
                   f" xong) | {res} |")
    con.close()
    tmp.cleanup()
    text = "\n".join(out) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
