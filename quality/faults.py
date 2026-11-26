"""One clean month of LMS events, and the 25 faults of SPEC section 7 at three intensities.

Held-out variants (variant=1) differ from the ones used while writing the rules (variant=0):
other sentinel values, other units, other directions. Never imported by rules.py.
"""

import numpy as np
import pandas as pd

COLS = ["event_id", "student_ref", "course", "title", "device", "occurred_at", "duration_s",
        "arrived_at"]
COURSES = ["AAA", "BBB", "CCC", "DDD", "EEE"]
TITLES = ["Bài giảng", "Thảo luận nhóm", "Kiểm tra giữa kỳ", "Tài liệu tham khảo"]
DAYS = pd.date_range("2024-03-01", "2024-03-28")
REFS = [f"s{i:04d}" for i in range(400)]
HOURS = np.array([1, 1, 1, 1, 1, 1, 3, 8, 12, 14, 12, 9, 7, 9, 12, 13, 12, 9, 8, 11, 13, 10, 5, 2])
LEVELS = ("low", "mid", "high")
FRAC = dict(zip(LEVELS, (0.005, 0.03, 0.15)))
NDAYS = dict(zip(LEVELS, (1, 4, 14)))


def clean(seed: int) -> pd.DataFrame:
    """Realistic, not sterile: weekday pattern, heavy users, nulls, noise between months."""
    g = np.random.Generator(np.random.PCG64(seed))
    wk = np.array([1.2, 1.1, 1.1, 1.0, 0.9, 0.5, 0.6])
    level = 200 * g.normal(1, 0.05)
    n = [max(1, int(level * wk[d.dayofweek] * g.normal(1, 0.08))) for d in DAYS]
    day = np.repeat(DAYS.values, n)
    m = len(day)
    users = g.permutation(1 / np.arange(1, 401) ** 0.5)
    hours = g.choice(24, m, p=HOURS / HOURS.sum())
    at = pd.Series(day) + pd.to_timedelta(hours, "h") + pd.to_timedelta(g.integers(0, 3600, m), "s")
    lag = pd.to_timedelta((g.exponential(2, m) * 3600).astype(int), "s")
    return pd.DataFrame({
        "event_id": [f"e{seed}-{i}" for i in range(m)],
        "student_ref": g.choice(REFS, m, p=users / users.sum()),
        "course": g.choice(COURSES, m, p=g.dirichlet(np.array([30, 25, 20, 15, 10]) * 20)),
        "title": g.choice(TITLES, m),
        "device": np.where(g.random(m) < g.normal(0.08, 0.01), None, g.choice(["web", "app"], m)),
        "occurred_at": at.astype("datetime64[us]"),
        "duration_s": g.integers(5, 7200, m).astype(object),
        "arrived_at": (at + lag).astype("datetime64[us]"),
    })


def _rows(g, df, level):
    k = max(1, round(len(df) * FRAC[level]))
    return g.choice(len(df), k, replace=False)


def _days(g, level):
    return g.choice(DAYS, NDAYS[level], replace=False)


def inject(df: pd.DataFrame, fault: str, level: str, seed: int, variant: int = 0) -> pd.DataFrame:
    g = np.random.Generator(np.random.PCG64([seed, 99]))
    df = df.copy()
    r = _rows(g, df, level)
    on_days = df["occurred_at"].dt.normalize().isin(_days(g, level)).to_numpy()
    col = {c: df.columns.get_loc(c) for c in df.columns}

    if variant == 2:
        return _random_variant(df, fault, level, g, r, on_days)

    def setv(rows, c, v):
        df.iloc[rows, col[c]] = v

    match fault:
        case "missing_column":
            df = df.drop(columns=["device" if variant else "title"])
        case "extra_column":
            df["debug" if variant else "note"] = "x"
        case "type_change":
            fmt = "{}s" if variant else "PT{}S"
            setv(r, "duration_s", [fmt.format(x) for x in df["duration_s"].iloc[r]])
        case "column_order":
            df = df[list(g.permutation(df.columns))]
        case "bad_encoding":
            enc = "latin-1" if variant else "cp1252"
            setv(r, "title", [t.encode().decode(enc, "replace") for t in df["title"].iloc[r]])
        case "null_rise":
            setv(r, "device", None)
        case "empty_for_null":
            setv(r, "device", " " if variant else "")
        case "odd_default":
            setv(r, "student_ref", "TEST_USER" if variant else "N/A")
        case "exact_duplicate":
            df = pd.concat([df, df.iloc[r]], ignore_index=True)
        case "near_duplicate":
            d = df.iloc[r].copy()
            d["event_id"] = [f"x{i}" for i in r]
            d["occurred_at"] += pd.to_timedelta(20 if variant else 1, "s")
            df = pd.concat([df, d], ignore_index=True)
        case "reused_key":
            d = df.iloc[r].copy()
            d["duration_s"] = [x + 1 for x in d["duration_s"]]
            d["occurred_at"] += pd.to_timedelta(3, "h")
            d["arrived_at"] += pd.to_timedelta(3, "h")
            df = pd.concat([df, d], ignore_index=True)
        case "orphan":
            setv(r, "student_ref", [f"s{9000 + i % 50}" for i in r])
        case "swapped_relation":
            a, b = df["student_ref"].iloc[r].tolist(), df["course"].iloc[r].tolist()
            setv(r, "student_ref", b)
            setv(r, "course", a)
        case "out_of_domain":
            setv(r, "duration_s", 90_000 if variant else -5)
        case "unit_change":
            f = (lambda x: x * 1000) if variant else (lambda x: max(1, x // 60))
            idx = np.flatnonzero(on_days)
            setv(idx, "duration_s", [f(x) for x in df["duration_s"].iloc[idx]])
        case "decimal_comma":
            setv(r, "duration_s", [f"{x},5" for x in df["duration_s"].iloc[r]])
        case "timezone":
            idx = np.flatnonzero(on_days)
            setv(idx, "occurred_at", df["occurred_at"].iloc[idx]
                 + pd.to_timedelta(-7 if variant else 7, "h"))
            setv(idx, "arrived_at", df["arrived_at"].iloc[idx]
                 + pd.to_timedelta(0 if variant else 7, "h"))
        case "future_date":
            setv(r, "occurred_at", df["arrived_at"].iloc[r]
                 + pd.to_timedelta(2 if variant else 400, "D"))
        case "missing_partition":
            df = df[~on_days]
        case "extra_partition":
            d = df.iloc[r].copy()
            d["event_id"] = [f"x{i}" for i in r]
            shift = pd.to_timedelta(40 if variant else -60, "D")
            d["occurred_at"] += shift
            d["arrived_at"] += shift
            df = pd.concat([df, d], ignore_index=True)
        case "late":
            setv(r, "arrived_at", df["arrived_at"].iloc[r] + pd.to_timedelta(3, "D"))
        case "volume_drop":
            keep = g.random(len(df)) > dict(zip(LEVELS, (0.2, 0.5, 0.9)))[level]
            hit = df["occurred_at"].dt.normalize().isin(g.choice(DAYS, 2, replace=False))
            df = df[keep | ~hit.to_numpy()]
        case "skew":
            share = dict(zip(LEVELS, (0.03, 0.15, 0.5)))[level]
            hit = np.flatnonzero(g.random(len(df)) < share)
            setv(hit, "course", "DDD" if variant else "AAA")
        case "new_category":
            setv(r, "course", "aaa" if variant else "ZZZ")
        case "metric_redefined":
            f = dict(zip(LEVELS, (0.97, 0.85, 0.5)))[level]
            f = 1 / f if variant else f
            df["duration_s"] = [int(x * f) for x in df["duration_s"]]
        case _:
            raise ValueError(fault)
    return df.reset_index(drop=True)


def _random_variant(df, fault, level, g, r, on_days):
    """Third set, written after results.md was opened: parameters are drawn, not chosen. Used once
    (results_v2.md)."""
    def setv(rows, c, v):
        df.iloc[rows, df.columns.get_loc(c)] = v

    def extra(d):
        return pd.concat([df, d], ignore_index=True)

    def fresh(d):
        d["event_id"] = [f"x{i}" for i in r]
        return d

    idx = np.flatnonzero(on_days)
    hours = pd.to_timedelta(int(g.integers(1, 13)) * int(g.choice([-1, 1])), "h")
    match fault:
        case "missing_column":
            return df.drop(columns=[g.choice(["title", "device"])])
        case "extra_column":
            return df.assign(**{f"c{g.integers(99)}": 1})
        case "type_change":
            fmt = g.choice(["{} giay", "~{}", "{}/1"])
            setv(r, "duration_s", [fmt.format(x) for x in df["duration_s"].iloc[r]])
        case "column_order":
            return df[list(g.permutation(df.columns))]
        case "bad_encoding":
            enc = str(g.choice(["mac_roman", "cp437", "cp1250"]))
            setv(r, "title", [t.encode().decode(enc, "replace") for t in df["title"].iloc[r]])
        case "null_rise":
            setv(r, "device", None)
        case "empty_for_null":
            setv(r, "device", str(g.choice(["", "\t", "\u00a0"])))
        case "odd_default":
            setv(r, "student_ref", str(g.choice(["0", "unknown", "NULL", "s0000000"])))
        case "exact_duplicate":
            return extra(df.iloc[r])
        case "near_duplicate":
            d = fresh(df.iloc[r].copy())
            d["occurred_at"] += pd.to_timedelta(int(np.exp(g.uniform(0, np.log(3600)))), "s")
            return extra(d)
        case "reused_key":
            d = df.iloc[r].copy()
            d["course"] = str(g.choice(COURSES))
            d["duration_s"] = [x + 1 for x in d["duration_s"]]
            return extra(d)
        case "orphan":
            setv(r, "student_ref", [f"s{g.integers(400, 10**6)}" for _ in r])
        case "swapped_relation":
            a, b = df["student_ref"].iloc[r].tolist(), df["course"].iloc[r].tolist()
            setv(r, "student_ref", b)
            setv(r, "course", a)
        case "out_of_domain":
            setv(r, "duration_s", int(g.choice([-1, 86_401, 10**9])))
        case "unit_change":
            f = float(g.choice([1 / 3600, 1 / 60, 60, 0.001]))
            setv(idx, "duration_s", [max(1, int(x * f)) for x in df["duration_s"].iloc[idx]])
        case "decimal_comma":
            setv(r, "duration_s", [f"{x},{g.integers(1, 99)}" for x in df["duration_s"].iloc[r]])
        case "timezone":
            for c in ("occurred_at", "arrived_at"):
                setv(idx, c, df[c].iloc[idx] + hours)
        case "future_date":
            setv(r, "occurred_at", df["arrived_at"].iloc[r]
                 + pd.to_timedelta(int(g.integers(1, 48)), "h"))
        case "missing_partition":
            return df[~on_days].reset_index(drop=True)
        case "extra_partition":
            d = fresh(df.iloc[r].copy())
            for c in ("occurred_at", "arrived_at"):
                d[c] += pd.to_timedelta(int(g.choice([-90, -35, 35, 90])), "D")
            return extra(d)
        case "late":
            setv(r, "arrived_at", df["arrived_at"].iloc[r]
                 + pd.to_timedelta(int(g.integers(30, 240)), "h"))
        case "volume_drop":
            lost = dict(zip(LEVELS, (0.2, 0.5, 0.9)))[level]
            hit = df["occurred_at"].dt.normalize().isin(g.choice(DAYS, 3, replace=False))
            return df[(g.random(len(df)) > lost) | ~hit.to_numpy()].reset_index(drop=True)
        case "skew":
            hit = np.flatnonzero(g.random(len(df)) < dict(zip(LEVELS, (0.03, 0.15, 0.5)))[level])
            setv(hit, "course", str(g.choice(COURSES)))
        case "new_category":
            setv(r, "course", str(g.choice(["AAB", "FFF", "aAA"])))
        case "metric_redefined":
            f = dict(zip(LEVELS, (0.97, 0.85, 0.5)))[level] ** float(g.choice([-1, 1]))
            df["duration_s"] = [int(x * f) for x in df["duration_s"]]
    return df.reset_index(drop=True)


# fault -> rule that should report it
EXPECTED = {
    "missing_column": "schema_columns", "extra_column": "schema_columns",
    "type_change": "type", "column_order": "column_order", "bad_encoding": "encoding",
    "null_rise": "null_rate", "empty_for_null": "blank", "odd_default": "reference",
    "exact_duplicate": "exact_duplicate", "near_duplicate": "near_duplicate",
    "reused_key": "key_conflict", "orphan": "reference", "swapped_relation": "swapped",
    "out_of_domain": "range", "unit_change": "unit", "decimal_comma": "decimal_comma",
    "timezone": "hour_profile", "future_date": "future", "missing_partition": "partition_missing",
    "extra_partition": "partition_extra", "late": "lateness", "volume_drop": "volume",
    "skew": "mix", "new_category": "category", "metric_redefined": "mean_level",
}
