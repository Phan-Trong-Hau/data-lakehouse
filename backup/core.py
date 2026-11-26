"""Backup and restore of a data home.

Order matters: metadata FIRST, tables second. A batch committed in between is then in the tables but
not in the metadata; loading its file again finds the token in Delta and adds nothing. The other
order could record a batch whose rows were not copied, and reloading would be skipped: data loss.
Delta tables are copied at one pinned version each: log up to it plus the files it references.
The DuckDB warehouse is not copied; it is rebuilt.
"""

import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from deltalake import DeltaTable

DATABASES = ("lake/meta.db", "auth.db", "audit.db", "identity.db", "erasure.db")


class Corrupt(RuntimeError):
    pass


def _sqlite(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    try:
        a.backup(b)  # consistent even while someone writes
    finally:
        a.close()
        b.close()


def backup(home: Path, dest: Path, during: Callable[[], None] = lambda: None) -> dict:
    tmp = dest.with_name(dest.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name in DATABASES:
        if (home / name).exists():
            _sqlite(home / name, tmp / name)
    during()
    for log in sorted((home / "lake").rglob("_delta_log")):
        table = log.parent
        rel = table.relative_to(home)
        if rel.parts[1] == "staging":
            continue
        t = DeltaTable(str(table))
        v = t.version()
        for uri in t.file_uris():
            f = Path(uri.removeprefix("file://"))
            out = tmp / rel / f.relative_to(table)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, out)
        (tmp / rel / "_delta_log").mkdir(parents=True, exist_ok=True)
        for f in sorted(log.glob("*")):
            if f.name[:20].isdigit() and int(f.name[:20]) <= v:
                shutil.copy2(f, tmp / rel / "_delta_log" / f.name)
        if (log / "_last_checkpoint").exists():
            # may point beyond v when someone checkpoints meanwhile; readers do without it
            last = json.loads((log / "_last_checkpoint").read_text())
            if last.get("version", v + 1) <= v:
                shutil.copy2(log / "_last_checkpoint", tmp / rel / "_delta_log")
    if (home / "lake/landing").exists():
        shutil.copytree(home / "lake/landing", tmp / "lake/landing",
                        ignore=shutil.ignore_patterns("*.tmp"))
    files = {str(p.relative_to(tmp)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(tmp.rglob("*")) if p.is_file()}
    manifest = {"at": datetime.now(UTC).isoformat(), "files": files}
    (tmp / "MANIFEST.json").write_text(json.dumps(manifest))
    os.replace(tmp, dest)
    return manifest


def verify(src: Path) -> dict:
    m = json.loads((src / "MANIFEST.json").read_text())
    have = {str(p.relative_to(src)) for p in src.rglob("*") if p.is_file()} - {"MANIFEST.json"}
    if have != set(m["files"]):
        raise Corrupt("file list differs")
    for name, sha in m["files"].items():
        if hashlib.sha256((src / name).read_bytes()).hexdigest() != sha:
            raise Corrupt(name)
    return m


def restore(src: Path, home: Path, erasure_register: Path | None = None) -> dict:
    """Into an EMPTY home only. `erasure_register` is the newest register (kept off the backup):
    without it people erased after the backup would come back, so the caller must pass it or state
    that there is none."""
    m = verify(src)
    if home.exists() and any(home.iterdir()):
        raise ValueError("restore target is not empty")
    home.mkdir(parents=True, exist_ok=True)
    for name in m["files"]:
        out = home / name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / name, out)
    if erasure_register is not None:
        shutil.copy2(erasure_register, home / "erasure.db")
    return m
