"""Quality rules in six dimensions. Each returns a score, compared with a frozen limit.

Row rules give (score, offending row positions); their limit is 0. Statistical rules get a limit
from clean development months (quality/limits.json) and are warnings, not blockers.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

LIMITS = Path(__file__).parent / "limits.json"
NUMBER = re.compile(r"-?\d+(\.\d+)?", re.ASCII)
MOJIBAKE = re.compile("[ÃÂÆ]|áº|á»|Ä|�|[\x80-\x9f]")


@dataclass
class Context:
    columns: list[str]
    refs: set[str]
    courses: set[str]
    start: pd.Timestamp
    end: pd.Timestamp  # inclusive day
    base: dict = field(default_factory=dict)  # from clean development months


def num(df: pd.DataFrame) -> pd.Series:
    return pd.to_numeric(df["duration_s"], errors="coerce")


def _hit(mask) -> tuple[float, list[int]]:
    pos = np.flatnonzero(np.asarray(mask))
    return float(len(pos)), pos[:20].tolist()


def _daily(df, ctx):
    d = df["occurred_at"].dt.normalize()
    inside = d[(d >= ctx.start) & (d <= ctx.end)]
    return inside.value_counts().reindex(pd.date_range(ctx.start, ctx.end), fill_value=0)


def schema_columns(df, c):
    return float(len(set(df.columns) ^ set(c.columns))), []


def column_order(df, c):
    common = [x for x in c.columns if x in df.columns]
    return float([x for x in df.columns if x in common] != common), []


def type_(df, c):
    t = df["duration_s"].astype(str)
    return _hit(~t.str.fullmatch(NUMBER) & ~t.str.fullmatch(r"-?\d+,\d+"))


def decimal_comma(df, c):
    return _hit(df["duration_s"].astype(str).str.fullmatch(r"-?\d+,\d+"))


def encoding(df, c):
    return _hit(df["title"].astype(str).str.contains(MOJIBAKE))


def null_rate(df, c):
    return float(df["device"].isna().mean()), []


def blank(df, c):
    return _hit(df["device"].astype(object).map(lambda x: isinstance(x, str) and not x.strip()))


def exact_duplicate(df, c):
    return _hit(df.duplicated(keep="first"))


def near_duplicate(df, c):
    """Same student, course, title, duration within 10 min under another id. v1 used 5 s and
    missed every held-out case (results.md); see results_v2.md for the fresh test."""
    d = df.assign(_n=df["duration_s"].astype(str)).sort_values("occurred_at", kind="stable")
    g = d.groupby(["student_ref", "course", "title", "_n"], dropna=False, sort=False)
    near = g["occurred_at"].diff().dt.total_seconds().le(600) & (
        g["event_id"].shift() != d["event_id"])
    return _hit(near.reindex(df.index))


def key_conflict(df, c):
    d = df.drop_duplicates()
    bad = set(d.loc[d["event_id"].duplicated(keep=False), "event_id"])
    return _hit(df["event_id"].isin(bad))


def reference(df, c):
    looks_swapped = df["student_ref"].isin(c.courses)
    return _hit(~df["student_ref"].isin(c.refs) & ~looks_swapped)


def swapped(df, c):
    return _hit(df["student_ref"].isin(c.courses) & df["course"].isin(c.refs))


def category(df, c):
    return _hit(~df["course"].isin(c.courses) & ~df["course"].isin(c.refs))


def range_(df, c):
    n = num(df)
    return _hit((n < 0) | (n > 86_400))


def unit(df, c):
    """Largest day-to-baseline gap of the median, in log scale."""
    n = num(df)
    m = n[n > 0].groupby(df["occurred_at"].dt.normalize()).median()
    return float(np.abs(np.log(m / c.base["median"])).max()) if len(m) else 0.0, []


def mean_level(df, c):
    n = num(df)
    return float(abs(np.log(n[n > 0].mean() / c.base["mean"]))), []


def hour_profile(df, c):
    """Worst day's share of night events (23:00-06:00)."""
    h = df["occurred_at"].dt.hour
    night = ((h >= 23) | (h < 6)).groupby(df["occurred_at"].dt.normalize()).mean()
    return float(night.max()), []


def future(df, c):
    return _hit(df["occurred_at"] > df["arrived_at"])


def partition_missing(df, c):
    return float((_daily(df, c) == 0).sum()), []


def partition_extra(df, c):
    d = df["occurred_at"].dt.normalize()
    return _hit((d < c.start) | (d > c.end))


def lateness(df, c):
    lag = (df["arrived_at"] - df["occurred_at"]).dt.total_seconds()
    return float((lag > 86_400).mean()), []


def volume(df, c):
    """Lowest day relative to the month's typical day of that weekday."""
    d = _daily(df, c)
    d = d[d > 0]
    typical = d.median() * pd.Series(d.index.dayofweek, index=d.index).map(
        lambda k: c.base["weekday"][k])
    return float(1 - (d / typical).min()), []


def mix(df, c):
    """Population stability index of course shares, known courses only."""
    p = df["course"].value_counts(normalize=True)
    q = pd.Series(c.base["mix"])
    p = p.reindex(q.index).fillna(0).clip(lower=1e-4)
    return float(((p - q) * np.log(p / q)).sum()), []


# name -> (dimension, severity, function, uses a fitted limit)
RULES = {
    "schema_columns": ("consistency", "block", schema_columns, False),
    "column_order": ("consistency", "warn", column_order, False),
    "type": ("validity", "block", type_, False),
    "decimal_comma": ("validity", "block", decimal_comma, False),
    "encoding": ("validity", "warn", encoding, False),
    "range": ("validity", "block", range_, False),
    "category": ("validity", "warn", category, False),
    "null_rate": ("completeness", "warn", null_rate, True),
    "blank": ("completeness", "warn", blank, False),
    "partition_missing": ("completeness", "block", partition_missing, False),
    "volume": ("completeness", "warn", volume, True),
    "exact_duplicate": ("uniqueness", "warn", exact_duplicate, False),
    "near_duplicate": ("uniqueness", "warn", near_duplicate, False),
    "key_conflict": ("uniqueness", "block", key_conflict, False),
    "reference": ("accuracy", "warn", reference, False),
    "swapped": ("accuracy", "block", swapped, False),
    "unit": ("accuracy", "warn", unit, True),
    "mean_level": ("accuracy", "warn", mean_level, True),
    "mix": ("consistency", "warn", mix, True),
    "hour_profile": ("consistency", "warn", hour_profile, True),
    "future": ("timeliness", "block", future, False),
    "partition_extra": ("timeliness", "warn", partition_extra, False),
    "lateness": ("timeliness", "warn", lateness, True),
}
NEEDS = {"title": ["encoding", "near_duplicate"], "device": ["null_rate", "blank"],
         "arrived_at": ["future", "lateness"]}


def baseline(months: list[pd.DataFrame], ctx: Context) -> dict:
    n = pd.concat([num(m) for m in months])
    week = pd.concat([_daily(m, ctx) / _daily(m, ctx).median() for m in months])
    mix_ = pd.concat([m["course"] for m in months]).value_counts(normalize=True)
    return {"median": float(n.median()), "mean": float(n.mean()), "mix": mix_.to_dict(),
            "weekday": week.groupby(week.index.dayofweek).median().to_dict()}


def check(df: pd.DataFrame, ctx: Context, limits: dict[str, float],
          only: set[str] | None = None) -> list[dict]:
    """Every rule's outcome. A rule that cannot run is reported, never skipped in silence."""
    missing = set(ctx.columns) - set(df.columns)
    out = []
    for name, (dim, sev, fn, fitted) in RULES.items():
        unfit = only is not None and name not in only
        if unfit or any(name in NEEDS.get(m, []) for m in missing):
            out.append({"rule": name, "dimension": dim, "severity": sev, "status": "not_run",
                        "score": None, "limit": None, "sample": []})
            continue
        score, sample = fn(df, ctx)
        limit = limits[name] if fitted else 0.0
        out.append({"rule": name, "dimension": dim, "severity": sev, "score": score,
                    "limit": limit, "sample": sample,
                    "status": "fail" if score > limit else "pass"})
    return out


def load_limits() -> dict:
    d = json.loads(LIMITS.read_text())
    d["base"]["weekday"] = {int(k): v for k, v in d["base"]["weekday"].items()}
    return d
