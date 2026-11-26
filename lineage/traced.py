"""A build that leaves lineage events: one parent run, one child per dbt model, versions on output.

  uv run python -m lineage.traced
"""

import json
import uuid
from datetime import datetime
from pathlib import Path

from lakehouse.storage import Lake
from lakehouse.warehouse import dbt, load_bronze, publish
from lineage.runtime import Log, compare, dataset, event, fold


def models(target: Path) -> list[dict]:
    """Each model's status, timing and inputs as dbt reported them, not as we expected."""
    manifest = json.loads((target / "manifest.json").read_text())
    nodes = {**manifest["nodes"], **manifest["sources"]}
    name = lambda n: f"{n['schema']}.{n.get('identifier') or n['name']}"
    out = []
    for r in json.loads((target / "run_results.json").read_text())["results"]:
        n = nodes.get(r["unique_id"], None)
        if not n or n["resource_type"] not in ("model", "seed", "snapshot"):
            continue
        t = [x for x in r["timing"] if x["name"] == "execute"]
        out.append({"name": name(n), "status": r["status"],
                    "inputs": [name(nodes[d]) for d in n["depends_on"].get("nodes", [])],
                    "start": t[0]["started_at"] if t else None,
                    "end": t[0]["completed_at"] if t else None})
    return out


def build(lake: Lake, wh: Path, log: Log) -> str:
    load_bronze(lake, wh)
    with log.run("build") as (parent, _):
        res = dbt(wh, "build", check=False)
        done = models(wh.parent / "dbt/target")
        ok = res.returncode == 0
        versions = publish(lake, wh) if ok else {}
        for m in done:
            rid, bad = str(uuid.uuid4()), m["status"] not in ("success", "pass")
            if m["status"] == "skipped":
                continue
            ins = [dataset(i) for i in m["inputs"]]
            at = [datetime.fromisoformat(m[k]) if m[k] else None
                  for k in ("start", "end")]
            log.emit(event("START", rid, m["name"], ins, at=at[0], parent=parent))
            log.emit(event("FAIL" if bad else "COMPLETE", rid, m["name"], ins,
                           [dataset(m["name"], versions.get(m["name"]))],
                           "DbtError" if bad else None, at[1], parent))
        if not ok:
            raise RuntimeError("build failed")
    return parent


def static_edges() -> set[tuple[str, str]]:
    from lineage.graph import load, tables

    p = load()
    return {(t, m) for m, s in p.sql.items() for t in tables(s)}


if __name__ == "__main__":
    data = Path(__file__).resolve().parent.parent / "data"
    log = Log(data / "lineage/events.jsonl")
    rid = build(Lake(data / "lake"), data / "wh/warehouse.duckdb", log)
    runs = fold(log.read())
    print(runs[rid]["state"], sum(r["parent"] == rid for r in runs.values()), "models")
    c = compare(static_edges(), {k: r for k, r in runs.items() if r["parent"] == rid})
    print({k: len(v) for k, v in c.items()}, sorted(c["never_ran"]), sorted(c["undeclared"]))
