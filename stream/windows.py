"""Event-time daily windows with a watermark, and corrections instead of silent drops.

The watermark is (largest event time seen) - lateness. A window is published when the watermark
passes its end. An event for a published window is late: it is applied and a correction (retract
old, add new) is emitted. Final state therefore does not depend on arrival order; only the number
of corrections does. Duplicated event ids are ignored.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


@dataclass
class Windows:
    lateness: timedelta
    seen: dict[str, tuple] = field(default_factory=dict)
    total: dict[date, list] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))
    published: dict[date, tuple] = field(default_factory=dict)
    out: list[tuple] = field(default_factory=list)  # (kind, day, count, seconds)
    max_time: datetime | None = None
    late: int = 0

    def add(self, event_id: str, at: datetime, seconds: int) -> None:
        if event_id in self.seen:
            return
        self.seen[event_id] = (at, seconds)
        day = at.date()
        self.total[day][0] += 1
        self.total[day][1] += seconds
        if day in self.published:
            self.late += 1
            self._publish(day)
        if self.max_time is None or at > self.max_time:
            self.max_time = at
            for d in sorted(self.total):
                if d not in self.published and self._closed(d):
                    self._publish(d)

    def _closed(self, d: date) -> bool:
        end = datetime.combine(d + timedelta(1), datetime.min.time())
        return self.max_time - self.lateness >= end

    def _publish(self, d: date) -> None:
        new = tuple(self.total[d])
        if d in self.published:
            self.out.append(("retract", d, *self.published[d]))
        self.out.append(("add", d, *new))
        self.published[d] = new

    def close(self) -> dict[date, tuple]:
        for d in sorted(self.total):
            if d not in self.published:
                self._publish(d)
        return self.published


def replay(out: list[tuple]) -> dict[date, tuple]:
    """What a downstream table holds after applying the stream of corrections."""
    state: dict[date, tuple] = {}
    for kind, d, *v in out:
        if kind == "retract":
            assert state.pop(d) == tuple(v)
        else:
            assert d not in state
            state[d] = tuple(v)
    return state
