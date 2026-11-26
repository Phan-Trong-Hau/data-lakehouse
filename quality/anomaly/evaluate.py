"""fit: choose each threshold on 2023 of development series, freeze.  score: 2024, other series.

uv run python -m quality.anomaly.evaluate fit|score
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from quality.anomaly.detect import DETECTORS, group
from quality.anomaly.series import KINDS, make

HERE = Path(__file__).parent
FROZEN = HERE / "thresholds.json"
TRAIN_END = pd.Timestamp("2022-12-31")


def incidents(s: pd.DataFrame) -> list[tuple[str, int, int]]:
    out, lab = [], s["label"].to_numpy()
    for i, k in enumerate(lab):
        if k and (i == 0 or lab[i - 1] != k):
            j = i
            while j + 1 < len(lab) and lab[j + 1] == k:
                j += 1
            out.append((k, i, j))
    return out


def evaluate(series, det, thr, year) -> dict:
    """Incident recall by kind, alert precision (an alert counts if it overlaps an incident)."""
    hit, total, good, alerts, delay = dict.fromkeys(KINDS, 0), dict.fromkeys(KINDS, 0), 0, 0, []
    for s in series:
        score = DETECTORS[det](s, TRAIN_END)
        inc = [x for x in incidents(s) if s["day"][x[1]].year == year]
        idx = [i for i in np.flatnonzero(score > thr) if s["day"][i].year == year]
        al = group([s["day"][i].date() for i in idx], [score[i] for i in idx], "x")
        pos = {d.date(): i for i, d in enumerate(s["day"])}
        spans = [(pos[a.first], pos[a.last]) for a in al]
        alerts += len(spans)
        good += sum(any(a <= j and b >= i for _, i, j in inc) for a, b in spans)
        for k, i, j in inc:
            total[k] += 1
            got = [x for x in idx if i <= x <= j]
            if got:
                hit[k] += 1
                delay.append(got[0] - i)
    p = good / alerts if alerts else 0.0
    r = sum(hit.values()) / sum(total.values())
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "alerts_per_series_year": alerts / len(series), "hit": hit, "total": total,
            "mean_delay_days": float(np.mean(delay)) if delay else None}


def fit() -> None:
    if FROZEN.exists():
        raise SystemExit("thresholds are frozen")
    dev = [make(s) for s in range(12)]
    grid = [1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 8, 10]
    best = {d: max(grid, key=lambda t, d=d: evaluate(dev, d, t, 2023)["f1"]) for d in DETECTORS}
    FROZEN.write_text(json.dumps({"thresholds": best, "chosen_on": "seeds 0-11, year 2023, F1",
                                  "grid": grid}, indent=1))
    print(best)


def score() -> str:
    thr = json.loads(FROZEN.read_text())["thresholds"]
    held = [make(s) for s in range(500, 530)]
    out = [(f"thresholds.json sha256 {hashlib.sha256(FROZEN.read_bytes()).hexdigest()[:12]}. Giữ"
           " riêng: 30 chuỗi mới, năm 2024."), "",
           "| Bộ dò | Ngưỡng | Precision | Recall | F1 | Cảnh báo/chuỗi/năm | Trễ TB (ngày) | "
           + " | ".join(KINDS) + " |", "|---|--:|--:|--:|--:|--:|--:|" + "--:|" * len(KINDS)]
    for d, t in thr.items():
        e = evaluate(held, d, t, 2024)
        out.append(f"| {d} | {t} | {e['precision']:.2f} | {e['recall']:.2f} | {e['f1']:.2f} |"
                   f" {e['alerts_per_series_year']:.1f} | {e['mean_delay_days']:.1f} | "
                   + " | ".join(f"{e['hit'][k]}/{e['total'][k]}" for k in KINDS) + " |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if sys.argv[1] == "fit":
        fit()
    else:
        t = score()
        (HERE / "results.md").write_text("# Bất thường theo mùa (máy sinh)\n\n" + t)
        print(t)
