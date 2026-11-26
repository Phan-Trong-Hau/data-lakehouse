"""Timed DR drill on the demo home plus the Postgres catalog (week 48).

  make up && set -a && . ./.env && set +a && uv run python -W ignore -m backup.drill
"""

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import psycopg

from backup.core import backup, restore
from identity.ledger import Ledger
from identity.pipeline import rebuild_gold
from lakehouse.ingest import Ingestor
from lakehouse.warehouse import build, connect

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["sudo", "docker", "compose", "exec", "-T", "postgres"]


def answers(wh):
    con = connect(wh)
    out = [con.execute(q.read_text()).fetchall() for q in sorted((ROOT / "queries").glob("q*.sql"))]
    con.close()
    return out


def main():
    data, out = ROOT / "data", []
    tmp = Path(tempfile.mkdtemp(dir=data))

    def step(name, f):
        t = time.perf_counter()
        r = f()
        out.append((name, time.perf_counter() - t))
        return r

    try:
        good = answers(data / "wh/warehouse.duckdb")
        home = tmp / "home"
        home.mkdir()
        shutil.copytree(data / "lake", home / "lake")
        shutil.copy(data / "identity.db", home)
        step("sao lưu (meta trước, bảng sau)", lambda: backup(home, tmp / "b"))
        size = sum(f.stat().st_size for f in (tmp / "b").rglob("*") if f.is_file()) / 1e6
        # after the backup: one more file arrives and is lost with the machine
        f = tmp / "after.csv"
        f.write_text("event_id,student_ref,course,occurred_at,duration_s\n"
                     "after1,s00001,AAA,2024-06-06T10:00:00,60\n")
        Ingestor(home / "lake").ingest("lms.activity", f)
        shutil.rmtree(home)
        step("khôi phục + kiểm checksum", lambda: restore(tmp / "b", tmp / "new"))
        ing = Ingestor(tmp / "new/lake")
        wh = tmp / "new/wh/warehouse.duckdb"

        def rebuild():
            build(ing.lake, wh)
            rebuild_gold(wh, Ledger(tmp / "new/identity.db"), ing.lake)

        step("dựng lại kho và Gold", rebuild)
        same = step("đối chiếu 20 câu hỏi", lambda: answers(wh) == good)
        lost = "after1" not in ing.lake.read("bronze/lms.activity")["event_id"].to_pylist()
        back = step("nguồn gửi lại file sau bản sao lưu",
                    lambda: ing.ingest("lms.activity", f))["rows_ok"] == 1
        # catalog
        pw = os.environ["POSTGRES_PASSWORD"]
        dump = step("pg_dump", lambda: subprocess.run(
            [*COMPOSE, "pg_dump", "-U", "postgres", "-Fc", "lakehouse"], cwd=ROOT,
            capture_output=True, check=True).stdout)
        dsn = f"postgresql://postgres:{pw}@127.0.0.1:9110/"
        with psycopg.connect(dsn + "postgres", autocommit=True) as c:
            c.execute("DROP DATABASE IF EXISTS restore_test")
            c.execute("CREATE DATABASE restore_test")
        step("pg_restore", lambda: subprocess.run(
            [*COMPOSE, "pg_restore", "-U", "postgres", "-d", "restore_test"], cwd=ROOT, input=dump,
            check=True, capture_output=True))
        counts = []
        for db in ("lakehouse", "restore_test"):
            with psycopg.connect(dsn + db) as c:
                names = [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE"
                                                 " schemaname='app' ORDER BY 1")]
                counts.append({n: c.execute(f'SELECT count(*) FROM app."{n}"').fetchone()[0]
                               for n in names})
        with psycopg.connect(dsn + "postgres", autocommit=True) as c:
            c.execute("DROP DATABASE restore_test")
    finally:
        shutil.rmtree(tmp)
    rto = sum(t for n, t in out if n in ("khôi phục + kiểm checksum", "dựng lại kho và Gold",
                                         "đối chiếu 20 câu hỏi", "pg_restore"))
    text = ["# Diễn tập khôi phục (máy sinh)", "", (f"Dữ liệu demo (75 nghìn dòng), bản sao {size:.0f}"
            f" MB, cùng máy, cùng đĩa; tải máy {os.getloadavg()[0]:.1f}."), "", "| Bước | Giây |", "|---|--:|",
            *[f"| {n} | {t:.1f} |" for n, t in out], "",
            f"- 20 câu hỏi giống hệt trước sự cố: **{same}**.",
            (f"- Catalog Postgres khôi phục đủ dòng mọi bảng: **{counts[0] == counts[1]}**"
            f" ({len(counts[0])} bảng)."),
            (f"- Mất dữ liệu sau bản sao lưu: {lost} (RPO = khoảng cách hai bản sao; lịch mỗi ngày → ≤24"
            f" giờ, **lịch chưa được cài**). Nguồn gửi lại thì vào lại: {back}."),
            (f"- RTO máy đo: {rto:.0f} s ở quy mô demo; mục tiêu ≤2 giờ chưa chứng minh ở S/M và chưa có"
            " máy thứ hai.")]
    Path(__file__).with_name("results.md").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
