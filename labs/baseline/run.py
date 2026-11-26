"""Baseline (week 13): whole pipeline from an empty folder, timed. Nothing is tuned for it.

  uv run python -m labs.baseline.run <events per day> <name>
"""

import json
import resource
import shutil
import statistics
import sys
import time
from pathlib import Path

import yaml

from generator.sources import generate
from lakehouse.ingest import Ingestor
from lakehouse.load import load_folder
from lakehouse.warehouse import connect, dbt, load_bronze, publish

ROOT = Path(__file__).resolve().parents[2]


def size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def main(per_day: int, name: str) -> None:
    root = ROOT / "data/labs/baseline"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    cfg = yaml.safe_load((ROOT / "generator/scenario.yaml").read_text())
    cfg |= {"activity_per_day": per_day}
    out: dict = {"name": name, "events_per_day": per_day}

    def step(label, f):
        t = time.perf_counter()
        r = f()
        out[label + "_s"] = round(time.perf_counter() - t, 1)
        print(label, out[label + "_s"], flush=True)
        return r

    step("generate", lambda: generate(root / "landing", root / "truth", cfg))
    ing = Ingestor(root / "lake")
    total = step("ingest", lambda: load_folder(ing, root / "landing"))
    out |= {k: total[k] for k in ("files", "rows_in", "rows_ok", "rows_bad")}
    wh = root / "wh/w.duckdb"
    step("load_bronze", lambda: load_bronze(ing.lake, wh))
    step("dbt_build", lambda: dbt(wh, "build"))
    step("publish", lambda: publish(ing.lake, wh))
    step("noop_rerun_ingest", lambda: load_folder(ing, root / "landing"))
    out["unexplained"] = sum(b["unexplained"] for d in ("lms.activity", "crm.student")
                             for b in ing.reconcile(d))
    con, times = connect(wh), []
    for q in sorted((ROOT / "queries").glob("q*.sql")):
        sql, runs = q.read_text(), []
        for _ in range(5):
            t = time.perf_counter()
            con.execute(sql).fetchall()
            runs.append((time.perf_counter() - t) * 1000)
        times.append(statistics.median(runs))
    con.close()
    out["query_p50_ms"] = round(statistics.median(times), 1)
    out["query_p95_ms"] = round(sorted(times)[18], 1)
    out["query_max_ms"] = round(max(times), 1)
    for d in ("landing", "lake/bronze", "lake/silver", "lake/gold"):
        out[f"mb_{d.replace('/', '_')}"] = round(size(root / d) / 1e6, 1)
    out["peak_rss_mb_this_process"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    out["peak_rss_mb_children"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
    (Path(__file__).parent / f"{name}.json").write_text(json.dumps(out, indent=1))
    shutil.rmtree(root)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
