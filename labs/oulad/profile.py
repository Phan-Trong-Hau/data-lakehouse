"""Profile OULAD (week 2). Run: uv run python -m labs.oulad.profile [raw_dir]

All columns are read as text ('?' = missing) so typing problems are found, not hidden.
Hypotheses were written with a predicted answer before the first run; misses are kept.
"""

import sys
from pathlib import Path

import duckdb

KEYS = {
    "courses": ["code_module,code_presentation"],
    "assessments": ["id_assessment"],
    "vle": ["id_site"],
    "studentInfo": ["id_student", "code_module,code_presentation,id_student"],
    "studentRegistration": ["id_student", "code_module,code_presentation,id_student"],
    "studentAssessment": ["id_student", "id_assessment,id_student"],
    "studentVle": ["code_module,code_presentation,id_student,id_site,date"],
}
CMP = "a.code_module=b.code_module AND a.code_presentation=b.code_presentation"
ORPHANS = [
    ("studentInfo", "courses", CMP),
    ("studentRegistration", "studentInfo", CMP + " AND a.id_student=b.id_student"),
    ("studentInfo", "studentRegistration", CMP + " AND a.id_student=b.id_student"),
    ("studentAssessment", "assessments", "a.id_assessment=b.id_assessment"),
    ("studentVle", "studentInfo", CMP + " AND a.id_student=b.id_student"),
    ("studentVle", "vle", "a.id_site=b.id_site"),
    ("assessments", "courses", CMP),
    ("vle", "courses", CMP),
]
# (hypothesis, predicted to hold?, SQL counting violating rows)
N = "try_cast({} AS DOUBLE)".format
HYPOTHESES = [
    ("id_student là khoá của studentInfo", False,
     "SELECT count(*)-count(DISTINCT id_student) FROM studentInfo"),
    ("Mọi score nằm trong 0..100", True,
     f"SELECT count(*) FROM studentAssessment WHERE {N('score')} NOT BETWEEN 0 AND 100"),
    ("Không có score thiếu", False, "SELECT count(*) FROM studentAssessment WHERE score='?'"),
    ("sum_click luôn > 0", True, f"SELECT count(*) FROM studentVle WHERE {N('sum_click')} <= 0"),
    ("studentVle không trùng hoàn toàn", True,
     ("SELECT (SELECT count(*) FROM studentVle)-(SELECT count(*) FROM"
     " (SELECT DISTINCT * FROM studentVle))")),
    ("Không có click trước ngày khai giảng (date<0)", False,
     f"SELECT count(*) FROM studentVle WHERE {N('date')} < 0"),
    ("Ngày click không vượt độ dài khoá", True,
     (f"SELECT count(*) FROM studentVle a JOIN courses b ON {CMP} WHERE {N('a.date')} >"
     f" {N('b.module_presentation_length')}")),
    ("Mọi bài thi (Exam) có ngày", False,
     "SELECT count(*) FROM assessments WHERE assessment_type='Exam' AND date='?'"),
    ("Tổng trọng số TMA+CMA mỗi khoá = 100", False,
     (f"SELECT count(*) FROM (SELECT sum({N('weight')}) w FROM assessments WHERE"
     " assessment_type<>'Exam' GROUP BY code_module,code_presentation) WHERE w<>100")),
    ("Người Withdrawn luôn có ngày huỷ", True,
     (f"SELECT count(*) FROM studentInfo a JOIN studentRegistration b ON {CMP} AND"
     " a.id_student=b.id_student WHERE final_result='Withdrawn' AND date_unregistration='?'")),
    ("Chỉ người Withdrawn có ngày huỷ", True,
     (f"SELECT count(*) FROM studentInfo a JOIN studentRegistration b ON {CMP} AND"
     " a.id_student=b.id_student WHERE final_result<>'Withdrawn' AND date_unregistration<>'?'")),
    ("Không có click sau ngày huỷ", False,
     (f"SELECT count(*) FROM studentVle a JOIN studentRegistration b ON {CMP} AND"
     f" a.id_student=b.id_student WHERE {N('a.date')} > {N('b.date_unregistration')}")),
    ("imd_band không thiếu", False, "SELECT count(*) FROM studentInfo WHERE imd_band='?'"),
    ("imd_band cùng một định dạng (đều có %)", True,
     "SELECT count(*) FROM studentInfo WHERE imd_band<>'?' AND imd_band NOT LIKE '%\\%' ESCAPE '\\'"),
    ("Đăng ký luôn trước khi huỷ", True,
     (f"SELECT count(*) FROM studentRegistration WHERE {N('date_registration')} >"
     f" {N('date_unregistration')}")),
]


def connect(raw: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(config={"memory_limit": "1500MB", "threads": 4,
                                 "temp_directory": str(raw.parent / "tmp")})
    for t in KEYS:
        con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_csv(?, header=true,"
                    " all_varchar=true, quote='\"')", [str(raw / f"{t}.csv")])
    return con


def main(raw: Path) -> str:
    con = connect(raw)
    one = lambda sql: con.execute(sql).fetchone()[0]
    out = ["## Khoá ứng viên", "",
           "| Bảng | Dòng | Cột ứng viên | Null/`?` | Dòng trùng khoá |", "|---|--:|---|--:|--:|"]
    for t, keys in KEYS.items():
        n = one(f"SELECT count(*) FROM {t}")
        for k in keys:
            cols = k.split(",")
            nul = one(f"SELECT count(*) FROM {t} WHERE "
                      + " OR ".join(f"{c} IS NULL OR {c} IN ('?','')" for c in cols))
            dup = n - one(f"SELECT count(*) FROM (SELECT DISTINCT {k} FROM {t})")
            out.append(f"| {t} | {n:,} | {k} | {nul:,} | {dup:,} |")
    out += ["", "## Dòng mồ côi", "", "| Con | Cha | Dòng con không có cha |", "|---|---|--:|"]
    for a, b, on in ORPHANS:
        x = one(f"SELECT count(*) FROM {a} a WHERE NOT EXISTS (SELECT 1 FROM {b} b WHERE {on})")
        out.append(f"| {a} | {b} | {x:,} |")
    out += ["", "## Cột", "", "| Bảng | Cột | Phân biệt | `?` | Không phải số | Min | Max |",
            "|---|---|--:|--:|--:|---|---|"]
    for t in KEYS:
        for (c,) in con.execute("SELECT column_name FROM information_schema.columns WHERE"
                                " table_name=? ORDER BY ordinal_position", [t]).fetchall():
            d, q, nn, lo, hi = con.execute(
                f"SELECT approx_count_distinct({c}), count(*) FILTER ({c}='?'), count(*) FILTER"
                f" (try_cast({c} AS DOUBLE) IS NULL), min(try_cast({c} AS DOUBLE)),"
                f" max(try_cast({c} AS DOUBLE)) FROM {t}").fetchone()
            out.append(f"| {t} | {c} | ~{d:,} | {q:,} | {nn:,} | {lo} | {hi} |")
    out += ["", "## 15 giả thuyết", "", "| # | Giả thuyết | Đoán | Dòng vi phạm | Thực tế | |",
            "|--:|---|---|--:|---|---|"]
    for i, (text, guess, sql) in enumerate(HYPOTHESES, 1):
        bad = one(sql)
        real = bad == 0
        out.append(f"| {i} | {text} | {'đúng' if guess else 'sai'} | {bad:,} |"
                   f" {'đúng' if real else 'sai'} | {'' if real == guess else 'đoán trật'} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    here = Path(__file__).parent
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parents[1] / "data/oulad/raw"
    (here / "profile.md").write_text(
        "# Profiling OULAD (máy sinh, không sửa tay)\n\n" + main(raw), encoding="utf-8")
