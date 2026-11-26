"""Three years of daily counts with weekly and term seasons, growth, holidays and anomalies.

Anomaly kinds are labelled. Public holidays are normal days that look odd: fixed ones are known to
the detectors, 'moving' ones (like Tet) are not, so they cause honest false alarms.
"""

import numpy as np
import pandas as pd

KINDS = ["drop", "spike", "outage", "shift", "slow_leak"]


def make(seed: int) -> pd.DataFrame:
    g = np.random.Generator(np.random.PCG64([seed, 7]))
    days = pd.date_range("2022-01-01", "2024-12-31")
    n = len(days)
    wk = np.array([1.2, 1.1, 1.1, 1.0, 0.9, 0.5, 0.6]) * g.normal(1, 0.03, 7)
    term = np.where(days.month.isin([1, 6, 7, 12]), 0.55, 1.0)
    level = g.uniform(300, 5000) * np.linspace(1, g.uniform(1.0, 1.5), n)
    noise = np.empty(n)
    noise[0] = 0
    for i in range(1, n):  # correlated noise: yesterday's luck carries over
        noise[i] = 0.5 * noise[i - 1] + g.normal(0, 0.05)
    y = level * wk[days.dayofweek] * term * np.exp(noise)
    md = days.strftime("%m-%d")
    known = np.isin(md, ["01-01", "04-30", "05-01", "09-02"])
    moving = np.zeros(n, bool)
    for year in (2022, 2023, 2024):
        s = np.flatnonzero(days == pd.Timestamp(year, 1, 22) + pd.Timedelta(
            days=int(g.integers(0, 20))))[0]
        moving[s:s + 5] = True
    y[known | moving] *= 0.25
    label = np.array([""] * n, dtype=object)
    for year in (2022, 2023, 2024):
        idx = np.flatnonzero(days.year == year)
        for kind in KINDS:
            for _ in range(2):
                i = int(g.integers(idx[0] + 30, idx[-1] - 15))
                if label[i - 8:i + 15].any() or (known | moving)[i:i + 10].any():
                    continue
                span = {"drop": 1, "spike": 1, "outage": 2, "shift": 7, "slow_leak": 10}[kind]
                f = {"drop": g.uniform(0.4, 0.75), "spike": g.uniform(1.35, 2.0),
                     "outage": g.uniform(0.0, 0.1), "shift": g.uniform(0.6, 0.8),
                     "slow_leak": None}[kind]
                for k in range(span):
                    y[i + k] *= (1 - 0.04 * (k + 1)) if kind == "slow_leak" else f
                label[i:i + span] = kind
    return pd.DataFrame({"day": days, "y": y.round(), "known": known, "label": label})
