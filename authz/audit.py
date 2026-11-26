"""Append-only audit with a hash chain.

The chain detects edits and deletions inside the log. Someone who can rewrite the whole file can
also rebuild the chain, so `anchor()` must be copied elsewhere; `verify(anchor)` then catches it.
Personal values and SQL text are not stored, only a hash of the SQL.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

DDL = """CREATE TABLE IF NOT EXISTS audit_event(
  seq INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, purpose TEXT,
  decision TEXT NOT NULL, reason TEXT NOT NULL, sql_hash TEXT, tables TEXT, snapshot TEXT,
  est_bytes INTEGER, actual_bytes INTEGER, rows_out INTEGER, prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_event
  BEGIN SELECT RAISE(ABORT, 'append only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_event
  BEGIN SELECT RAISE(ABORT, 'append only'); END;"""
FIELDS = ("at", "actor", "purpose", "decision", "reason", "sql_hash", "tables", "snapshot",
          "est_bytes", "actual_bytes", "rows_out")
ZERO = "0" * 64


def _digest(prev: str, seq: int, row: tuple) -> str:
    return hashlib.sha256(json.dumps([prev, seq, *row]).encode()).hexdigest()


class Audit:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._db() as db:
            db.executescript(DDL)

    def _db(self):
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def write(self, actor: str, decision: str, reason: str, **kw) -> int:
        if set(kw) - set(FIELDS):
            raise ValueError("unknown audit field")
        for k in ("tables", "snapshot"):
            if kw.get(k) is not None:
                kw[k] = json.dumps(kw[k], sort_keys=True)
        vals = {"at": datetime.now(UTC).isoformat(), "actor": actor, "decision": decision,
                "reason": reason, **kw}
        row = tuple(vals.get(f) for f in FIELDS)
        db = self._db()
        try:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT seq, hash FROM audit_event ORDER BY seq DESC LIMIT 1"
                              ).fetchone() or (0, ZERO)
            seq = last[0] + 1
            db.execute(f"INSERT INTO audit_event VALUES ({','.join('?' * 14)})",
                       (seq, *row, last[1], _digest(last[1], seq, row)))
            db.execute("COMMIT")
        finally:
            db.close()
        return seq

    def anchor(self) -> tuple[int, str]:
        db = self._db()
        try:
            return db.execute("SELECT seq, hash FROM audit_event ORDER BY seq DESC LIMIT 1"
                              ).fetchone() or (0, ZERO)
        finally:
            db.close()

    def verify(self, anchor: tuple[int, str] | None = None) -> bool:
        db = self._db()
        try:
            rows = db.execute("SELECT * FROM audit_event ORDER BY seq").fetchall()
        finally:
            db.close()
        prev = ZERO
        for i, r in enumerate(rows, 1):
            if r[0] != i or r[12] != prev or r[13] != _digest(prev, i, tuple(r[1:12])):
                return False
            prev = r[13]
        if anchor and anchor[0]:
            return len(rows) >= anchor[0] and rows[anchor[0] - 1][13] == anchor[1]
        return True

    def page(self, after: int = 0, limit: int = 50) -> list[dict]:
        db = self._db()
        try:
            cur = db.execute("SELECT * FROM audit_event WHERE seq > ? ORDER BY seq LIMIT ?",
                             (after, min(max(limit, 1), 200)))
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r)) for r in cur]
        finally:
            db.close()
