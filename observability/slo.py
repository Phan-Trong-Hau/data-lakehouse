"""SLIs from what the system already records, multi-window burn-rate alerts, simulated channels.

Alerts are about users (stale, missing, wrong, refused, slow, expensive), never about CPU.
"""

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from lakehouse import contracts

UNITS = {"H": "hours", "D": "days", "M": "minutes"}


def duration(iso: str) -> timedelta:
    """PT1H, PT30M, P1D."""
    body = iso.removeprefix("P").removeprefix("T")
    return timedelta(**{UNITS[body[-1]]: int(body[:-1])})


@dataclass(frozen=True)
class Slo:
    name: str
    target: float  # share of good events
    window: timedelta = timedelta(days=28)

    @property
    def budget(self) -> float:
        return 1 - self.target


@dataclass(frozen=True)
class Alert:
    slo: str
    channel: str  # page | ticket
    detail: str


# (long window, short window, burn rate, channel): the short window makes the alert stop quickly
POLICY = [(timedelta(hours=1), timedelta(minutes=5), 14.4, "page"),
          (timedelta(hours=6), timedelta(minutes=30), 6.0, "page"),
          (timedelta(days=3), timedelta(hours=6), 1.0, "ticket")]
MIN_EVENTS = 10  # a single failure at night must not page


def burn(events: list[tuple[datetime, bool]], now: datetime, window: timedelta, slo: Slo
         ) -> tuple[float, int]:
    x = [ok for t, ok in events if now - window < t <= now]
    if not x:
        return 0.0, 0
    return (x.count(False) / len(x)) / slo.budget, len(x)


def burn_alerts(slo: Slo, events: list[tuple[datetime, bool]], now: datetime) -> list[Alert]:
    for long, short, rate, channel in POLICY:
        (a, n), (b, _) = burn(events, now, long, slo), burn(events, now, short, slo)
        if n >= MIN_EVENTS and a >= rate and b >= rate:
            return [Alert(slo.name, channel, f"burn {a:.1f}x trong {long}")]
    return []


def freshness(last_seen: dict[str, datetime], now: datetime) -> list[Alert]:
    """A dataset that never arrived is the stalest of all, so it alerts too."""
    out = []
    for ds, doc in contracts.load_all().items():
        f = doc["freshness"]
        age = now - last_seen[ds] if ds in last_seen else None
        if age is None or age > duration(f["breach"]):
            out.append(Alert("freshness", "page", f"{ds}: {age or 'chưa từng có'}"))
        elif age > duration(f["expected"]):
            out.append(Alert("freshness", "ticket", f"{ds}: {age}"))
    return out


def volume(history: list[int], today: int) -> list[Alert]:
    """Compared with the same weekday of earlier weeks (history: oldest first, daily)."""
    same = sorted(history[-7 * k] for k in range(1, 5) if len(history) >= 7 * k)
    if len(same) < 3:
        return []
    mid = same[len(same) // 2]
    if today == 0:
        return [Alert("volume", "page", "không có dòng nào")]
    if today < 0.5 * mid or today > 2 * mid:
        return [Alert("volume", "ticket", f"{today} so với {mid}")]
    return []


def quality(results: list[dict]) -> list[Alert]:
    bad = [r for r in results if r["status"] == "fail"]
    return [Alert("quality", "page" if r["severity"] == "block" else "ticket", r["rule"])
            for r in bad]


def cost(bytes_per_query: list[int], daily_limit: int) -> list[Alert]:
    total = sum(bytes_per_query)
    return [Alert("cost", "ticket", f"{total} byte")] if total > daily_limit else []


@dataclass
class Channels:
    """Simulated delivery: one file per channel. Repeats inside the quiet time are dropped."""

    folder: Path
    quiet: timedelta = timedelta(hours=1)
    sent: dict[tuple, datetime] = field(default_factory=dict)

    def deliver(self, alerts: list[Alert], now: datetime) -> int:
        self.folder.mkdir(parents=True, exist_ok=True)
        n = 0
        for a in alerts:
            k = (a.slo, a.channel, a.detail.split(":")[0])
            if k in self.sent and now - self.sent[k] < self.quiet:
                continue
            self.sent[k] = now
            with (self.folder / f"{a.channel}.jsonl").open("a") as f:
                f.write(json.dumps({"at": now.isoformat(), **a.__dict__}) + "\n")
            n += 1
        return n


def query_events(audit_db: Path) -> list[tuple[datetime, bool]]:
    """System failures spend the budget; refusing a forbidden query is correct behaviour."""
    db = sqlite3.connect(audit_db)
    try:
        rows = db.execute("SELECT at, decision, reason FROM audit_event WHERE decision='allow' OR"
                          " reason IN ('TIMEOUT','QUERY_ERROR','UNAVAILABLE')").fetchall()
    finally:
        db.close()
    return [(datetime.fromisoformat(a), d == "allow") for a, d, _ in rows]
