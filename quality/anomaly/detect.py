"""Detectors, alert grouping and time-boxed mutes. Scores use only past days (no peeking)."""

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd


def _robust(value: float, past: np.ndarray) -> float:
    med = np.median(past)
    mad = np.median(np.abs(past - med)) * 1.4826
    return abs(value - med) / max(mad, 0.02 * max(med, 1))


def static(s: pd.DataFrame, train_end: pd.Timestamp) -> np.ndarray:
    """Distance from the first year's mean in standard deviations: the fixed-range rule."""
    t = s.loc[s["day"] <= train_end, "y"]
    return np.abs((s["y"] - t.mean()) / t.std()).to_numpy()


def robust_z(s: pd.DataFrame, train_end=None, window: int = 28) -> np.ndarray:
    y = s["y"].to_numpy()
    return np.array([0 if i < window else _robust(y[i], y[i - window:i]) for i in range(len(y))])


def seasonal(s: pd.DataFrame, train_end=None, weeks: int = 8) -> np.ndarray:
    """Compare log(today / same weekday last weeks), after removing the level of the last 7 days
    against the same 7 days one week earlier, so a term change is followed within days."""
    y = np.log1p(s["y"].to_numpy())
    known = s["known"].to_numpy()
    out = np.zeros(len(y))
    for i in range(7 * weeks + 7, len(y)):
        if known[i]:
            continue  # announced holiday
        resid = [y[i - 7 * k] - np.median(y[i - 7 * k - 6:i - 7 * k + 1])
                 for k in range(1, weeks + 1)]
        # level: median of the last 3 weekday-adjusted days
        adj = [y[i - k] - np.median([y[i - k - 7 * j] for j in range(1, 4)]) for k in (1, 2, 3)]
        base = np.median([y[i - 7 * j] for j in range(1, 4)]) + np.median(adj)
        spread = max(np.median(np.abs(resid - np.median(resid))) * 1.4826, 0.06)
        out[i] = abs(y[i] - base) / spread
    return out


DETECTORS = {"static": static, "robust_z": robust_z, "seasonal": seasonal}


@dataclass(frozen=True)
class Alert:
    key: str
    first: date
    last: date
    peak: float


def group(days: list[date], scores: list[float], key: str, gap: int = 2) -> list[Alert]:
    """One alert per incident: days at most `gap` apart belong together."""
    out: list[Alert] = []
    for d, s in sorted(zip(days, scores)):
        if out and (d - out[-1].last).days <= gap:
            a = out.pop()
            out.append(Alert(key, a.first, d, max(a.peak, s)))
        else:
            out.append(Alert(key, d, d, s))
    return out


@dataclass(frozen=True)
class Mute:
    key: str
    until: date
    reason: str
    by: str

    def __post_init__(self):
        if not self.reason.strip() or not self.by.strip():
            raise ValueError("a mute needs a reason and an owner")


def make_mute(key: str, today: date, days: int, reason: str, by: str) -> Mute:
    if not 1 <= days <= 14:
        raise ValueError("a mute lasts 1 to 14 days")
    return Mute(key, today + timedelta(days=days), reason, by)


def notify(alerts: list[Alert], mutes: list[Mute], today: date) -> list[Alert]:
    live = {m.key for m in mutes if today <= m.until}
    return [a for a in alerts if a.key not in live]
