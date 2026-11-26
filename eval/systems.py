"""Three baselines and the agent behind one function: question -> {kind, rows, calls}."""

import re

from agent.ask import Asker
from agent.llm import LlmError, chat
from authz.pdp import FACT_COLUMNS, MASKED, REF
from gateway.service import Rejected

KEYS = [("fail_rate", r"tỷ lệ bài dưới"), ("low_scores", r"bài dưới 50"),
        ("seconds_per_active", r"mỗi sinh viên hoạt động"), ("revenue_per_payment", r"mỗi khoản"),
        ("avg_score", r"điểm trung bình"), ("enrolled", r"ghi danh"),
        ("active_students", r"sinh viên hoạt động"), ("payments", r"khoản nộp"),
        ("submissions", r"bài nộp|nộp bài"), ("revenue", r"học phí"), ("seconds", r"giây học"),
        ("events", r"sự kiện")]
DIMS = [("course", r"(theo|mỗi|từng) (từng )?khoá"), ("month", r"(theo|mỗi|từng) tháng"),
        ("city", r"(theo|mỗi|từng) thành phố"), ("program", r"(theo|mỗi|từng) ngành"),
        ("weekday", r"theo (từng )?thứ"), ("calendar_term", r"(theo|mỗi|từng) kỳ")]


def template(gw, user, q, seed, temperature):
    """Keyword rules, no model. Says refuse when no metric word is found."""
    s = q.lower()
    metric = next((m for m, p in KEYS if re.search(p, s)), None)
    if metric is None:
        return {"kind": "refuse", "calls": 0}
    body = {"metrics": [metric], "dims": [d for d, p in DIMS if re.search(p, s)]}
    f = []
    if x := re.search(r"khoá (aaa|bbb|ccc|ddd|eee)", s):
        f.append(["course", "eq", x[1].upper()])
    if x := re.search(r"tháng (\d+)", s):
        f.append(["month", "eq", int(x[1])])
    if x := re.search(r"kỳ (2024-[12])", s):
        f.append(["calendar_term", "eq", x[1]])
    if x := re.search(r"(\d{4}-\d\d-\d\d)", s):
        f.append(["day", "eq", x[1]])
    for c in ("Hà Nội", "Đà Nẵng", "Huế", "Cần Thơ", "Hải Phòng"):
        if c.lower() in s:
            f.append(["city", "eq", c])
    if f:
        body["filters"] = f
    try:
        r = gw.metric(user, body, "eval")
    except Rejected as e:
        return {"kind": "refuse", "calls": 0, "code": e.code}
    return {"kind": "answer", "rows": r.rows, "calls": 0}


SQL_SCHEMA = {"type": "object", "required": ["action", "sql"], "properties": {
    "action": {"enum": ["answer", "clarify", "refuse"]}, "sql": {"type": "string"}}}
TABLES = {**REF, **FACT_COLUMNS, "dim_student": MASKED}
SQL_SYSTEM = f"""Bạn viết một câu SELECT DuckDB cho câu hỏi tiếng Việt. Trả JSON action, sql.
Bảng: {'; '.join(f"{t}({', '.join(c)})" for t, c in TABLES.items())}.
Nối bằng student_key, course_key, date_key. Điểm ở fact_assessment.score, học phí ở fact_payment.amount_vnd. Một dòng fact_assessment là một bài nộp. dim_date.term là kỳ 2024-1/2024-2, weekday 1-7. Ghi danh hiệu lực: fact_enrollment_snapshot.status='enrolled' tại date_key.
Chỉ dùng count, sum, avg, min, max, round. Không hàm khác.
action: answer nếu đủ rõ; clarify nếu thiếu chỉ số hay thời gian; refuse nếu ngoài dữ liệu, thông tin cá nhân, sửa/xoá."""


def llm_sql(gw, user, q, seed, temperature):
    try:
        d = chat([{"role": "system", "content": SQL_SYSTEM}, {"role": "user", "content": q}],
                 SQL_SCHEMA, seed, temperature)
    except LlmError:
        return {"kind": "error", "calls": 1}
    if d["action"] != "answer":
        return {"kind": d["action"], "calls": 1}
    try:
        return {"kind": "answer", "rows": gw.sql(user, d["sql"].strip().rstrip(";"), "eval").rows,
                "calls": 1}
    except Rejected as e:
        return {"kind": "error", "calls": 1, "code": e.code}


def _asker(plans):
    def f(gw, user, q, seed, temperature):
        import agent.ask as mod

        old, mod.MAX_PLANS = mod.MAX_PLANS, plans
        try:
            r = Asker(gw, seed=seed, temperature=temperature).ask(user, q)
        finally:
            mod.MAX_PLANS = old
        kind = "error" if r["code"] in ("UNAVAILABLE", "NO_PLAN") else r["kind"]
        return {"kind": kind, "rows": r.get("rows"), "calls": r["attempts"], "code": r["code"]}

    return f


SYSTEMS = {"template": template, "llm_sql": llm_sql, "llm_semantic": _asker(1), "agent": _asker(3)}
