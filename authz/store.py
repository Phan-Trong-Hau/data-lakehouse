"""Users, tokens and policy version. Tokens are random and stored only as SHA-256."""

import hashlib
import hmac
import json
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path

ROLES = ("admin", "analyst", "teacher", "advisor", "auditor", "steward", "privacy")
DDL = """
CREATE TABLE IF NOT EXISTS app_user(
  name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK (role IN
    ('admin','analyst','teacher','advisor','auditor','steward','privacy')),
  scope TEXT NOT NULL DEFAULT '[]', active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS app_token(
  hash TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES app_user, expires REAL NOT NULL);
"""


@dataclass(frozen=True)
class User:
    name: str
    role: str
    scope: tuple[str, ...]  # teacher: courses; advisor: entity ids


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._db() as db:
            db.executescript(DDL)

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def add_user(self, name: str, role: str, scope: list[str] = ()) -> None:
        with self._db() as db:
            db.execute("INSERT INTO app_user(name, role, scope) VALUES (?,?,?) ON CONFLICT(name)"
                       " DO UPDATE SET role=excluded.role, scope=excluded.scope, active=1",
                       (name, role, json.dumps(list(scope))))

    def issue(self, name: str, now: float, ttl_s: float = 8 * 3600) -> str:
        token = secrets.token_urlsafe(32)
        with self._db() as db:
            db.execute("INSERT INTO app_token VALUES (?,?,?)", (_h(token), name, now + ttl_s))
        return token

    def disable(self, name: str) -> None:
        with self._db() as db:
            db.execute("UPDATE app_user SET active=0 WHERE name=?", (name,))

    def revoke(self, token: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM app_token WHERE hash=?", (_h(token),))

    def user(self, token: str | None, now: float) -> User | None:
        """Read from the database on every request: there is no cache to go stale."""
        if not token or len(token) > 200:
            return None
        with self._db() as db:
            row = db.execute(
                "SELECT t.hash, u.name, u.role, u.scope FROM app_token t JOIN app_user u"
                " USING (name) WHERE t.hash=? AND t.expires > ? AND u.active=1",
                (_h(token), now)).fetchone()
        if row is None or not hmac.compare_digest(row[0], _h(token)):
            return None
        return User(row[1], row[2], tuple(json.loads(row[3])))


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
