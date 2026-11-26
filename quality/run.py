"""Run the rules on one month of Silver activity and store the outcome in ops/dq_result.

  uv run python -m quality.run 2024-03
Only rules with a fixed limit run here: the fitted limits belong to the benchmark generator, and
rules whose columns do not exist in Silver are stored as not_run.
"""

import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa

from lakehouse.storage import Lake
from lakehouse.warehouse import connect
from quality.rules import RULES, Context, check

SCHEMA = pa.schema([("run_id", pa.string()), ("dataset", pa.string()), ("partition", pa.string()),
                    ("at", pa.timestamp("us", tz="UTC")), ("rule", pa.string()),
                    ("dimension", pa.string()), ("severity", pa.string()),
                    ("status", pa.string()), ("score", pa.float64()),
                    ("sample_keys", pa.string())])


RULES_FIXED = {n for n, x in RULES.items() if not x[3]}


class Blocked(RuntimeError):
    pass


def check_month(wh: Path, lake: Lake, month: str) -> list[dict]:
    con = connect(wh)
    try:
        df = con.execute(
            "SELECT event_id, student_ref, course, local_date, duration_s::DOUBLE AS duration_s,"
            " (occurred_at + INTERVAL 7 HOUR) AS occurred_at FROM silver.silver_activity"
            " WHERE strftime(local_date, '%Y-%m') = ?", [month]).df()
        refs = {r[0] for r in con.execute("SELECT lms_ref FROM silver.silver_account").fetchall()}
        courses = {r[0] for r in con.execute("SELECT course FROM silver.course").fetchall()}
    finally:
        con.close()
    start = pd.Timestamp(month + "-01")
    cols = ["event_id", "student_ref", "course", "title", "device", "occurred_at", "duration_s",
            "arrived_at"]
    ctx = Context(cols, refs, courses, start, start + pd.offsets.MonthEnd(0))
    skip = {"schema_columns", "column_order"}  # Silver has its own schema, tested by dbt
    res = [r for r in check(df.drop(columns=["local_date"]), ctx, {}, RULES_FIXED)
           if r["rule"] not in skip]
    run, now = uuid.uuid4().hex, datetime.now(UTC)
    rows = [{"run_id": run, "dataset": "silver.activity", "partition": month, "at": now,
             **{k: r[k] for k in ("rule", "dimension", "severity", "status", "score")},
             # keys only: whole rows would copy personal data into the results table
             "sample_keys": json.dumps([df["event_id"].iloc[i] for i in r["sample"]])}
            for r in res]
    lake.append_once("ops/dq_result", run, pa.Table.from_pylist(rows, schema=SCHEMA))
    bad = [r["rule"] for r in res if r["status"] == "fail" and r["severity"] == "block"]
    if bad:
        raise Blocked(f"{month}: {bad}")
    return rows


if __name__ == "__main__":
    data = Path(__file__).resolve().parent.parent / "data"
    for r in check_month(data / "wh/warehouse.duckdb", Lake(data / "lake"), sys.argv[1]):
        print(r["rule"], r["status"], r["score"], r["sample_keys"][:80])
