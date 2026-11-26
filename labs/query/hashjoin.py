"""A small hash join with Grace partitioning, to understand what spill means."""

import pickle
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

MISS = object()


def _build_probe(build: Iterable[tuple], probe: Iterable[tuple]) -> Iterator[tuple]:
    table = defaultdict(list)
    for r in build:
        if r[0] is not None:  # NULL never equals NULL in a join
            table[r[0]].append(r)
    for p in probe:
        for b in table.get(p[0], ()) if p[0] is not None else ():
            yield (*b, *p)


def hash_join(build: list[tuple], probe: list[tuple], max_rows: int, parts: int = 8,
              depth: int = 0, stats: dict | None = None) -> Iterator[tuple]:
    """Join on the first field. When `build` exceeds max_rows, both sides are partitioned to disk
    by hash and each pair is joined alone. Recursion changes the hash; a single hot key cannot be
    split, so depth is bounded and that partition is joined in memory."""
    stats = stats if stats is not None else {}
    if len(build) <= max_rows or depth >= 3:
        if len(build) > max_rows:
            stats["oversized"] = stats.get("oversized", 0) + 1
        yield from _build_probe(build, probe)
        return
    with tempfile.TemporaryDirectory() as d:
        for side, rows in (("b", build), ("p", probe)):
            files = [(Path(d) / f"{side}{i}").open("wb") for i in range(parts)]
            for r in rows:
                if r[0] is not None:
                    pickle.dump(r, files[hash((depth, r[0])) % parts])
                    stats["spilled"] = stats.get("spilled", 0) + 1
            for f in files:
                f.close()
        for i in range(parts):
            b, p = (list(_load(Path(d) / f"{s}{i}")) for s in "bp")
            yield from hash_join(b, p, max_rows, parts, depth + 1, stats)


def _load(path: Path) -> Iterator[tuple]:
    with path.open("rb") as f:
        while True:
            try:
                yield pickle.load(f)  # our own temp file, written above
            except EOFError:
                return
