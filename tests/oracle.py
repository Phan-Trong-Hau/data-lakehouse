"""Second implementation of the 20 business questions: plain Python over the source CSV files.

Shares no code with Bronze, dbt or the generator. Only valid with default identity links.
"""

import csv
import math
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from statistics import mean

COURSES = {"AAA", "BBB", "CCC", "DDD", "EEE"}


def _rows(landing: Path, ds: str) -> list[dict]:
    out = []
    for p in sorted((landing / ds).glob("*.csv")):
        with p.open(encoding="utf-8", newline="") as f:
            out += csv.DictReader(f)
    return out


def _ok_activity(r: dict) -> bool:
    try:
        d = float(r["duration_s"])
        datetime.strptime(r["occurred_at"], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return False
    return bool(r["student_ref"]) and math.isfinite(d) and 0 <= d <= 86400


def _versions(rows, key, attrs):
    """key -> [(from, to, attrs)] in local time; same instant: highest change_seq."""
    by = defaultdict(dict)
    for r in sorted(rows, key=lambda r: int(r["change_seq"])):
        by[r[key]][datetime.fromisoformat(r["effective_at"])] = tuple(r[a] for a in attrs)
    out = {}
    for k, d in by.items():
        v = []
        for t in sorted(d):
            if v and v[-1][2] == d[t]:
                continue
            if v:
                v[-1] = (v[-1][0], t, v[-1][2])
            v.append((t, datetime.max, d[t]))
        out[k] = v
    return out


def _at(versions, t):
    return {k: a for k, v in versions.items() for f, e, a in v if f <= t < e}


def _count(items):
    d = defaultdict(int)
    for x in items:
        d[x] += 1
    return sorted(d.items())


def answers(landing: Path) -> dict[int, list[tuple]]:
    ev = {}
    for r in _rows(landing, "lms.activity"):
        if _ok_activity(r):
            c = r["course"].strip().upper()
            ev[r["event_id"]] = (r["student_ref"], c if c in COURSES else "UNKNOWN",
                                 datetime.fromisoformat(r["occurred_at"]),
                                 float(r["duration_s"]), c)
    E = list(ev.values())
    known = {r["lms_ref"] for r in _rows(landing, "lms.account")}
    assert all(e[0] in known for e in E)
    enr = _versions(_rows(landing, "lms.enrollment"), "enrollment_id",
                    ["student_ref", "course", "term", "status"])
    last = [v[-1][2] for v in enr.values()]
    crm_rows = _rows(landing, "crm.student")
    crm = _versions(crm_rows, "student_id", ["full_name", "dob", "phone", "email", "city",
                                             "program", "status"])
    sub, pay = _rows(landing, "lms.assessment"), _rows(landing, "finance.payment")

    def group(items, f):
        d = defaultdict(list)
        for k, v in items:
            d[k].append(v)
        return [(*(k if isinstance(k, tuple) else (k,)), f(v)) for k, v in sorted(d.items())]

    a = {}
    a[1] = group([(e[2].month, e[0]) for e in E], lambda v: len(set(v)))
    a[2] = group([(e[1], e[3]) for e in E], sum)
    secs = group([("lms:" + e[0], e[3]) for e in E], sum)
    a[3] = sorted(secs, key=lambda x: (-x[1], x[0]))[:10]
    a[4] = _count(e[2].isoweekday() for e in E)
    lo, hi = date(2024, 5, 18), date(2024, 5, 31)
    recent = {e[0] for e in E if lo <= e[2].date() <= hi}
    now = _at(enr, datetime(2024, 5, 31))
    a[5] = _count(x[1] for x in now.values() if x[3] == "enrolled" and x[0] not in recent)
    a[6] = group([((x[1], x[2]), x[3] == "withdrawn") for x in last],
                 lambda v: round(sum(v) / len(v), 6))
    a[7] = group([((r["course"], r["assessment"]), float(r["score"])) for r in sub],
                 lambda v: round(mean(v), 6))
    per = group([((r["course"], r["student_ref"]), float(r["score"])) for r in sub], mean)
    a[8] = _count(c for c, _, m in per if m < 50)
    a[9] = group([(r["term"], int(r["amount"])) for r in pay], sum)
    paid2 = {r["payer_ref"] for r in pay if r["term"] == "2024-2"}
    a[10] = [(sum(r["payer_ref"] not in paid2 for r in _rows(landing, "finance.account")),)]
    for q, t in ((11, datetime(2024, 3, 15)), (17, datetime(2024, 4, 1))):
        a[q] = _count(x[1] for x in _at(enr, t).values() if x[3] == "enrolled")
    a[12] = _count(x[4] for x in _at(crm, datetime(2024, 6, 30)).values() if x[6] == "active")
    a[13] = _count(f.month for v in crm.values() for f, _, _ in v[1:])
    a[14] = [(sum(v[-1][2][6] == "leave" for v in crm.values()),)]
    by_sc = defaultdict(float)
    for e in E:
        by_sc[e[0], e[4]] += e[3]
    a[15] = group([(x[3], by_sc[x[0], x[1]]) for x in last], lambda v: round(mean(v), 4))
    a[16] = [(sum(e[1] == "UNKNOWN" for e in E),)]
    a[18] = [(round(len(sub) / len({r["student_ref"] for r in sub}), 6),)]
    a[19] = [(t, min(v), max(v)) for t, v in
             group([(r["term"], int(r["amount"])) for r in pay], lambda v: v)]
    m = [{e[0] for e in E if e[2].month == k} for k in (1, 5)]
    a[20] = [(len(m[0] & m[1]),)]
    return a


