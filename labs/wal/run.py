"""WAL lab (week 27): what a logical slot shows, a long transaction, and a stuck slot with a cap.

  make up && set -a && . ./.env && set +a && uv run python -m labs.wal.run
Uses its own slots and table in the `source` database and removes them afterwards.
"""

import os
from pathlib import Path

import psycopg

DSN = f"postgresql://postgres:{os.environ['POSTGRES_PASSWORD']}@127.0.0.1:9110/source"


def one(con, sql, *a):
    return con.execute(sql, a).fetchone()


def changes(con, slot):
    return con.execute("SELECT lsn, xid, data FROM pg_logical_slot_get_changes(%s, NULL, NULL)",
                       (slot,)).fetchall()


def main():
    out = ["# WAL lab (máy sinh)", ""]
    with psycopg.connect(DSN, autocommit=True) as c, psycopg.connect(DSN) as long:
        for s in ("lab_a", "lab_stuck"):
            c.execute("SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots"
                      " WHERE slot_name=%s", (s,))
        c.execute("DROP TABLE IF EXISTS wal_lab; CREATE TABLE wal_lab(id int primary key, v text)")
        c.execute("SELECT pg_create_logical_replication_slot('lab_a', 'test_decoding')")
        c.execute("INSERT INTO wal_lab VALUES (1, 'a')")
        c.execute("UPDATE wal_lab SET v='b' WHERE id=1")
        c.execute("DELETE FROM wal_lab WHERE id=1")
        c.execute("BEGIN; INSERT INTO wal_lab VALUES (9, 'rolled back'); ROLLBACK")
        ev = changes(c, "lab_a")
        out += ["## Sự kiện", "", "| LSN | xid | Nội dung |", "|---|---|---|"]
        out += [f"| {x[0]} | {x[1]} | `{x[2]}` |" for x in ev]
        assert not any("rolled back" in x[2] for x in ev)
        assert sum(x[2].startswith("table") for x in ev) == 3
        # UPDATE/DELETE: replica identity
        c.execute("ALTER TABLE wal_lab REPLICA IDENTITY FULL")
        c.execute("INSERT INTO wal_lab VALUES (2, 'x')")
        c.execute("DELETE FROM wal_lab WHERE id=2")
        full = [x[2] for x in changes(c, "lab_a") if "DELETE" in x[2]]
        out += ["", f"Với REPLICA IDENTITY FULL, DELETE mang cả giá trị cũ: `{full[0]}`", ""]
        # long transaction: earlier write, later commit
        long.execute("INSERT INTO wal_lab VALUES (10, 'long')")
        c.execute("INSERT INTO wal_lab VALUES (11, 'short')")
        seen1 = [x for x in changes(c, "lab_a") if x[2].startswith("table")]
        long.commit()
        seen2 = [x for x in changes(c, "lab_a") if x[2].startswith("table")]
        assert "short" in seen1[0][2] and "long" in seen2[0][2]
        assert one(c, "SELECT %s::pg_lsn < %s::pg_lsn", seen2[0][0], seen1[0][0])[0]
        out += ["## Giao dịch dài", "", ("Ghi trước (id 10) nhưng commit sau: slot phát `short`"
                " trước, `long` sau. Thứ tự phát là thứ tự **commit**, không phải thứ tự ghi; LSN"
                " của bản ghi `long` nhỏ hơn của `short`."), ""]
        # stuck slot
        c.execute("SELECT pg_create_logical_replication_slot('lab_stuck', 'test_decoding')")
        out += ["## Slot treo, có trần", "", "| WAL sinh thêm | wal_status | MB giữ lại |",
                "|--:|---|--:|"]
        cap = one(c, "SHOW max_slot_wal_keep_size")[0]
        for i in range(8):
            c.execute("INSERT INTO wal_lab SELECT g, repeat(md5(g::text), 30) FROM"
                      " generate_series(%s::int, %s::int) g", (1000 + i * 20000, 1000 + i * 20000
                                                               + 19999))
            c.execute("SELECT pg_switch_wal()")
            c.execute("CHECKPOINT")
            st, kept = one(c, "SELECT wal_status, pg_wal_lsn_diff(pg_current_wal_lsn(),"
                              " restart_lsn) FROM pg_replication_slots WHERE"
                              " slot_name='lab_stuck'")
            out.append(f"| ~{(i + 1) * 25} MB | {st} | {float(kept or 0) / 1e6:.0f} |")
            if st == "lost":
                break
        size = one(c, "SELECT sum(size) FROM pg_ls_waldir()")[0]
        out += ["", (f"Trần `max_slot_wal_keep_size` = {cap}. Sau đó thư mục WAL còn"
                f" {float(size) / 1e6:.0f} MB: đĩa được cứu, nhưng slot `{st}` phải chụp lại từ"
                " đầu. Không có trần thì WAL lớn tới khi đầy đĩa và nguồn ngừng ghi.")]
        for s in ("lab_a", "lab_stuck"):
            c.execute("SELECT pg_drop_replication_slot(%s)", (s,))
        c.execute("DROP TABLE wal_lab")
    text = "\n".join(out) + "\n"
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
