"""Deterministic synthetic LMS source. The injected-error answer key is returned separately."""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

COLUMNS = ["event_id", "student_ref", "course", "occurred_at", "duration_s"]


def activity(path: Path, rows: int = 1000, seed: int = 42) -> dict[str, str]:
    """Write the CSV; return {event_id: injected_error}."""
    rng = random.Random(seed)
    start = datetime(2024, 1, 1)
    truth: dict[str, str] = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for i in range(rows):
            row = [
                f"e{i:07d}",
                f"s{rng.randrange(200):04d}",
                rng.choice(["AAA", "BBB", "CCC"]),
                (start + timedelta(minutes=i)).isoformat(),
                str(rng.randrange(1, 7200)),
            ]
            kind = rng.choices(["", "missing_student", "bad_duration", "bad_time"], [94, 2, 2, 2])[0]
            if kind == "missing_student":
                row[1] = ""
            elif kind == "bad_duration":
                row[4] = "-5"
            elif kind == "bad_time":
                row[3] = "not-a-time"
            if kind:
                truth[row[0]] = kind
            w.writerow(row)
    return truth
