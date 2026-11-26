"""Append-only merge decisions. The link table is always derived from the events, so any merge can
be undone and the undo survives the next automatic run (a 'cannot link' stays in force)."""

import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

Ref = tuple[str, str]  # (system, ref)
DDL = """CREATE TABLE IF NOT EXISTS identity_event(
  seq INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL CHECK (actor <> ''),
  action TEXT NOT NULL CHECK (action IN ('link','separate')),
  a_system TEXT NOT NULL, a_ref TEXT NOT NULL, b_system TEXT NOT NULL, b_ref TEXT NOT NULL,
  score REAL, reason TEXT NOT NULL CHECK (trim(reason) <> ''));
CREATE TRIGGER IF NOT EXISTS identity_no_update BEFORE UPDATE ON identity_event
  BEGIN SELECT RAISE(ABORT, 'append only'); END;
CREATE TRIGGER IF NOT EXISTS identity_no_delete BEFORE DELETE ON identity_event
  BEGIN SELECT RAISE(ABORT, 'append only'); END;"""


class Refused(ValueError):
    pass


class Ledger:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self.db.executescript(DDL)

    def _add(self, action, a: Ref, b: Ref, actor, reason, score=None):
        a, b = sorted((a, b))
        self.db.execute("INSERT INTO identity_event(at,actor,action,a_system,a_ref,b_system,b_ref,"
                        "score,reason) VALUES (?,?,?,?,?,?,?,?,?)",
                        (datetime.now(UTC).isoformat(), actor, action, *a, *b, score, reason))

    def _state(self) -> tuple[set, set]:
        """(active links, forbidden pairs); the last event of a pair decides."""
        links, apart = set(), set()
        for action, *x in self.db.execute("SELECT action, a_system, a_ref, b_system, b_ref FROM"
                                          " identity_event ORDER BY seq"):
            pair = ((x[0], x[1]), (x[2], x[3]))
            (links if action == "link" else apart).add(pair)
            (apart if action == "link" else links).discard(pair)
        return links, apart

    @staticmethod
    def _components(links) -> dict[Ref, set[Ref]]:
        comp: dict[Ref, set[Ref]] = {}
        for a, b in links:
            merged = comp.get(a, {a}) | comp.get(b, {b})
            for x in merged:
                comp[x] = merged
        return comp

    def link(self, a: Ref, b: Ref, actor: str, reason: str, score: float | None = None,
             override: bool = False) -> None:
        """Refused if it would join two refs a person separated, or two refs of one system.
        `override` lets a person revoke their own separation; it never allows the second."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            links, apart = self._state()
            comp = self._components(links)
            group = comp.get(a, {a}) | comp.get(b, {b})
            blocked = [(x, y) for x, y in apart if x in group and y in group]
            if blocked and not override:
                raise Refused("separated by a steward")
            if max(Counter(s for s, _ in group).values()) > 1:
                raise Refused("two records of one system")
            for x, y in blocked:
                self._add("link", x, y, actor, f"override: {reason}")
            self._add("link", a, b, actor, reason, score)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def unmerge(self, ref: Ref, actor: str, reason: str) -> set[Ref]:
        """Take one ref out of its entity; the others stay together when still connected."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            others = self._components(self._state()[0]).get(ref, {ref}) - {ref}
            for o in sorted(others):
                self._add("separate", ref, o, actor, reason)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return others

    def entity_links(self) -> list[tuple[str, str, str]]:
        """(system, ref, entity_id); the id is the smallest member, so it is reproducible."""
        return sorted((s, r, ":".join(min(group))) for (s, r), group in
                      self._components(self._state()[0]).items())

    def history(self) -> list[tuple]:
        return self.db.execute("SELECT * FROM identity_event ORDER BY seq").fetchall()


PRIORITY = {"full_name": ["crm", "lms", "finance"], "dob": ["crm", "lms", "finance"],
            "phone": ["crm", "finance"], "email": ["crm", "lms"]}


def golden(records: list[dict]) -> dict[str, tuple]:
    """Per attribute (value, source). Majority wins (dates of birth are typed wrongly often), then
    source priority. Empty values never win."""
    out = {}
    for attr, prio in PRIORITY.items():
        votes = defaultdict(list)
        for r in records:
            if r.get(attr) and r["system"] in prio:
                votes[r[attr]].append(r["system"])
        if votes:
            value, systems = min(votes.items(), key=lambda kv: (
                -len(kv[1]), min(prio.index(s) for s in kv[1]), str(kv[0])))
            out[attr] = (value, min(systems, key=prio.index))
        else:
            out[attr] = (None, None)
    return out
