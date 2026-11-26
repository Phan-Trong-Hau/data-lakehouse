"""SCD2 maintained one change at a time, including late ones (SPEC section 4).

`apply` splits the interval that contains effective_at and recomputes only its neighbours.
`rebuild` recomputes from all changes; a property test holds the two equal.
Half-open intervals [valid_from, valid_to). Same instant: higher (seq, lsn) wins.
"""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime

END = datetime(9999, 12, 31)


@dataclass(frozen=True)
class Change:
    at: datetime
    seq: int
    attrs: tuple
    lsn: int = 0

    @property
    def rank(self):
        # attrs last makes the order total when a source reuses a sequence number
        return (self.seq, self.lsn, repr(self.attrs))


class History:
    """All winning versions of one key. `rows` hides versions that change nothing."""

    def __init__(self):
        self._v: list[Change] = []

    def apply(self, c: Change) -> None:
        i = bisect_left([v.at for v in self._v], c.at)
        if i < len(self._v) and self._v[i].at == c.at:
            if c.rank > self._v[i].rank:
                self._v[i] = c
        else:
            self._v.insert(i, c)

    def rows(self) -> list[tuple[datetime, datetime, tuple]]:
        kept = [v for i, v in enumerate(self._v) if i == 0 or v.attrs != self._v[i - 1].attrs]
        ends = [v.at for v in kept[1:]] + [END]
        return [(v.at, e, v.attrs) for v, e in zip(kept, ends)]

    def as_of(self, t: datetime) -> tuple | None:
        return next((a for f, e, a in self.rows() if f <= t < e), None)


def rebuild(changes: list[Change]) -> list[tuple[datetime, datetime, tuple]]:
    best: dict[datetime, Change] = {}
    for c in changes:
        if c.at not in best or c.rank > best[c.at].rank:
            best[c.at] = c
    out: list[list] = []
    for at in sorted(best):
        if out and out[-1][2] == best[at].attrs:
            continue
        if out:
            out[-1][1] = at
        out.append([at, END, best[at].attrs])
    return [tuple(r) for r in out]
