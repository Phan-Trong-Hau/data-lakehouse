"""A tiny table with a JSON transaction log, to understand what Delta does.

A commit is the file `_log/<version>.json`. It must appear complete and only once:
  local: write a private temp file, fsync, then os.link(temp, target). link() fails if the target
         exists and never shows a partial file. rename() would silently overwrite a rival commit.
  S3:    no rename and no link. Use PUT with `If-None-Match: *` (tests/test_minidelta.py proves it on MinIO).
Conflicts: appends always rebase; a remove conflicts if the file was already removed.
"""

import json
import os
import uuid
from collections.abc import Callable
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


class Conflict(Exception):
    pass


class LocalLog:
    def __init__(self, folder: Path, fail: Callable[[str], None] = lambda _: None):
        self.folder, self.fail = folder, fail
        folder.mkdir(parents=True, exist_ok=True)

    def versions(self) -> list[int]:
        return sorted(int(p.stem) for p in self.folder.glob("*.json"))

    def read(self, v: int) -> list[dict]:
        return json.loads((self.folder / f"{v:020}.json").read_text())

    def put_if_absent(self, v: int, actions: list[dict]) -> bool:
        tmp = self.folder / f".{uuid.uuid4().hex}.tmp"
        with tmp.open("w") as f:
            f.write(json.dumps(actions))
            f.flush()
            os.fsync(f.fileno())
        self.fail("before_commit")
        try:
            os.link(tmp, self.folder / f"{v:020}.json")
        except FileExistsError:
            return False
        finally:
            tmp.unlink(missing_ok=True)
        self._fsync_dir()
        return True

    def _fsync_dir(self) -> None:
        fd = os.open(self.folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class MiniTable:
    def __init__(self, root: Path, fail: Callable[[str], None] = lambda _: None, log=None):
        self.root, self.fail = root, fail
        root.mkdir(parents=True, exist_ok=True)
        self.log = log or LocalLog(root / "_log", fail)

    def snapshot(self, version: int | None = None) -> tuple[int, dict[str, dict]]:
        """(version, live files). -1 is the empty table. A gap in the log is an error."""
        have = self.log.versions()
        top = (have[-1] if have else -1) if version is None else version
        live: dict[str, dict] = {}
        for v in range(top + 1):
            for a in self.log.read(v):
                if a["op"] == "add":
                    live[a["path"]] = a
                else:
                    live.pop(a["path"], None)
        return top, live

    def read(self, version: int | None = None) -> pa.Table | None:
        _, live = self.snapshot(version)
        parts = [pq.read_table(self.root / p, partitioning=None) for p in sorted(live)]
        return pa.concat_tables(parts) if parts else None

    def _write_file(self, rows: pa.Table) -> dict:
        name = f"{uuid.uuid4().hex}.parquet"
        self.fail("before_data")
        pq.write_table(rows, self.root / name)
        fd = os.open(self.root / name, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        self.fail("after_data")
        return {"op": "add", "path": name, "rows": rows.num_rows}

    def _commit(self, base: int, actions: list[dict], retries: int = 1000) -> int:
        removes = {a["path"] for a in actions if a["op"] == "remove"}
        for _ in range(retries):
            if self.log.put_if_absent(base + 1, actions):
                self.fail("after_commit")
                return base + 1
            base, live = self.snapshot()
            if removes - live.keys():
                raise Conflict("a file to remove is already gone")
        raise Conflict("too much contention")

    def append(self, rows: pa.Table) -> int:
        base, _ = self.snapshot()
        return self._commit(base, [self._write_file(rows)])

    def overwrite(self, rows: pa.Table) -> int:
        """Replace exactly the snapshot read here. A concurrent append is refused, not lost."""
        base, live = self.snapshot()
        add = self._write_file(rows)
        actions = [{"op": "remove", "path": p} for p in live] + [add]
        if not self.log.put_if_absent(base + 1, actions):
            raise Conflict("table changed since it was read")
        self.fail("after_commit")
        return base + 1

    def orphans(self) -> set[str]:
        """Data files no log entry mentions. Deleting one races a writer that has not committed
        yet, so vacuum must also wait longer than any writer may run."""
        known = {a["path"] for v in self.log.versions() for a in self.log.read(v)}
        return {p.name for p in self.root.glob("*.parquet")} - known
