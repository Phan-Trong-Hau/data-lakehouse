"""Error of the byte estimate (week 38): audit log has estimate and actual for every query.

  uv run python -W ignore -m labs.estimate
"""

import sqlite3
import tempfile
import time
from pathlib import Path

from authz.audit import Audit
from authz.store import Store
from eval.build_questions import build
from gateway.service import Gateway
from lakehouse.storage import Lake

ROOT = Path(__file__).resolve().parents[1]
SQLS = ["SELECT * FROM fact_activity_daily", "SELECT events FROM fact_activity_daily",
        "SELECT count(*) FROM fact_payment", "SELECT * FROM dim_student",
        ("SELECT a.events FROM fact_activity_daily a JOIN fact_activity_daily b ON"
        " a.student_key = b.student_key AND a.date_key = b.date_key")]


def main():
    tmp = Path(tempfile.mkdtemp())
    store = Store(tmp / "a.db")
    store.add_user("u", "analyst")
    gw = Gateway(Lake(ROOT / "data/lake"), store, Audit(tmp / "u.db"), b"x" * 16)
    user = gw.user(store.issue("u", time.time()))
    for s in SQLS:
        gw.sql(user, s)
    for q in build()["dev"]:
        if q["kind"] == "answer":
            gw.metric(user, q["gold"])
    rows = sqlite3.connect(tmp / "u.db").execute(
        "SELECT est_bytes, actual_bytes FROM audit_event WHERE decision='allow'").fetchall()
    r = sorted(e / a for e, a in rows)
    text = (f"# Sai số ước lượng byte (máy sinh)\n\n{len(r)} truy vấn (tập dev và {len(SQLS)} câu SQL"
            f"). Ước lượng / byte thật nạp vào engine: min {r[0]:.2f}, p50 {r[len(r) // 2]:.2f}, p95"
            f" {r[int(len(r) * .95)]:.2f}, max {r[-1]:.2f}. Ước lượng thấp hơn thật:"
            f" {sum(x < 1 for x in r)}/{len(r)}.\n\nBản đầu: p50 0,44, thấp hơn thật 59/61, vì cổng"
            " nạp mọi cột được phép còn ước lượng chỉ tính cột dùng. Đã sửa: chỉ nạp cột được nhắc tên."
            " Bộ lọc hàng (giảng viên, cố vấn) không được tính nên ước lượng cho họ dư.\n")
    (ROOT / "labs/estimate.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
