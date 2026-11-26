"""Slim CI: build the base project, then only what the head changed, then diff the data.

Run: uv run python -m tools.dbt_ci <base dbt dir> <head dbt dir> <lake dir> <work dir>
"""

import json
import shutil
import sys
from pathlib import Path

from lakehouse.storage import Lake
from lakehouse.warehouse import connect, dbt, load_bronze


def table_diff(a: Path, b: Path) -> list[dict]:
    """Row differences of every Silver/Gold table present in either warehouse."""
    con = connect(b)
    con.execute(f"ATTACH '{a}' AS base (READ_ONLY)")
    listing = ("SELECT schema_name || '.' || table_name FROM duckdb_tables() WHERE"
               " database_name = {} AND schema_name IN ('silver', 'gold') ORDER BY 1")
    old = {r[0] for r in con.execute(listing.format("'base'")).fetchall()}
    new = {r[0] for r in con.execute(listing.format("current_database()")).fetchall()}
    out = []
    for t in sorted(old | new):
        if t not in new or t not in old:
            out.append({"table": t, "change": "added" if t in new else "removed"})
            continue
        ca, cb = (set(con.execute(f"SELECT * FROM {p}{t} LIMIT 0").to_arrow_table().schema.names)
                  for p in ("base.", ""))
        cols = ", ".join(f'"{c}"' for c in sorted(ca & cb)
                         if not c.startswith(("dbt_", "_load_seq")))
        q = "SELECT count(*) FROM (SELECT {c} FROM {x}{t} EXCEPT ALL SELECT {c} FROM {y}{t})"
        gone = con.execute(q.format(c=cols, t=t, x="base.", y="")).fetchone()[0]
        came = con.execute(q.format(c=cols, t=t, x="", y="base.")).fetchone()[0]
        if gone or came or ca != cb:
            out.append({"table": t, "change": "data", "rows_gone": gone, "rows_new": came,
                        "columns_changed": sorted(ca ^ cb)})
    con.close()
    return out


def run(base: Path, head: Path, lake: Lake, work: Path) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    wh_a, wh_b = work / "base.duckdb", work / "head.duckdb"
    load_bronze(lake, wh_a)
    dbt(wh_a, "build", project=base)
    state = work / "state"
    state.mkdir(exist_ok=True)
    shutil.copy(work / "dbt/target/manifest.json", state)
    shutil.copy(wh_a, wh_b)
    dbt(wh_b, "build", "--select", "state:modified+", "--state", str(state), project=head)
    results = json.loads((work / "dbt/target/run_results.json").read_text())["results"]
    built = sorted(r["unique_id"].split(".")[-1] for r in results
                   if r["unique_id"].startswith("model."))
    return {"built": built, "diff": table_diff(wh_a, wh_b)}


if __name__ == "__main__":
    a, b, root, w = map(Path, sys.argv[1:5])
    print(json.dumps(run(a, b, Lake(root), w), indent=1))
