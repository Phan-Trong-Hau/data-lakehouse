"""Dagster assets. Each asset does one thing; all real work is in lakehouse/.

UI:  DAGSTER_HOME=$PWD/data/dagster LAKE_HOME=$PWD/data \
     uv run dagster dev -m orchestration.definitions -h 127.0.0.1 -p 9120
"""

import json
import os
import time
from pathlib import Path

import dagster as dg

from lakehouse import backfill, warehouse
from lakehouse.ingest import Ingestor

YEAR = os.environ.get("LAKE_YEAR", "2024")
DAYS = dg.DailyPartitionsDefinition(start_date=f"{YEAR}-01-01", end_date=f"{int(YEAR) + 1}-01-01")
MONTHS = dg.MonthlyPartitionsDefinition(start_date=f"{YEAR}-01-01",
                                        end_date=f"{int(YEAR) + 1}-01-01")
TERMS = dg.StaticPartitionsDefinition([f"{YEAR}-1", f"{YEAR}-2"])
REGISTRY = ["crm.student", "lms.account", "lms.enrollment", "lms.assessment", "finance.account",
            "finance.payment"]


class LakeHome(dg.ConfigurableResource):
    home: str

    @property
    def landing(self) -> Path:
        return Path(self.home) / "landing"

    @property
    def warehouse(self) -> Path:
        return Path(self.home) / "wh/warehouse.duckdb"

    def ingestor(self) -> Ingestor:
        return Ingestor(Path(self.home) / "lake")

    def sha(self, name: str) -> str:
        manifest = json.loads((self.landing / "manifest.json").read_text())
        return manifest["files"][name]["sha256"]


def _ingest(context, lake: LakeHome, dataset: str, name: str) -> dict:
    rel = f"{dataset}/{name}"
    r = lake.ingestor().ingest(dataset, lake.landing / rel, lake.sha(rel))
    context.log.info("batch %s reused=%s", r["batch"][:12], r["reused"])
    return r


@dg.asset(partitions_def=DAYS, group_name="bronze", pool="bronze",
          retry_policy=dg.RetryPolicy(max_retries=2, delay=1, backoff=dg.Backoff.EXPONENTIAL))
def bronze_activity(context: dg.AssetExecutionContext, lake: LakeHome) -> dg.MaterializeResult:
    """One day's LMS file. Safe to repeat: the batch id is the file content."""
    if os.environ.get("TEST_HOLD_PARTITION") == context.partition_key:  # kill test only
        print("holding", flush=True)
        time.sleep(600)
    r = _ingest(context, lake, "lms.activity", f"{context.partition_key}.csv")
    return dg.MaterializeResult(metadata={k: r[k] for k in ("rows_in", "rows_ok", "rows_bad")})


def _registry_asset(dataset: str):
    @dg.asset(name=f"bronze_{dataset.replace('.', '_')}", group_name="bronze", pool="bronze")
    def load(context: dg.AssetExecutionContext, lake: LakeHome) -> dg.MaterializeResult:
        rs = [_ingest(context, lake, dataset, p.name)
              for p in sorted((lake.landing / dataset).glob("*.csv"))]
        return dg.MaterializeResult(metadata={"rows_in": sum(r["rows_in"] for r in rs)})

    return load


registry = [_registry_asset(d) for d in REGISTRY]


@dg.asset(deps=[bronze_activity, *registry], group_name="silver_gold", pool="warehouse")
def warehouse_tables(lake: LakeHome) -> dg.MaterializeResult:
    """dbt build and publish; fails before publishing when a data test fails."""
    versions = warehouse.build(lake.ingestor().lake, lake.warehouse)
    return dg.MaterializeResult(metadata={"tables": len(versions)})


@dg.asset(deps=[warehouse_tables], partitions_def=MONTHS, group_name="serving", pool="serving")
def activity_daily(context: dg.AssetExecutionContext, lake: LakeHome) -> None:
    """Replace one served month atomically."""
    backfill.daily(lake.ingestor().lake, context.partition_key[:7], f"dagster-{context.run_id}")


@dg.asset(deps=[warehouse_tables], partitions_def=TERMS, group_name="serving", pool="warehouse")
def term_payments(context: dg.AssetExecutionContext, lake: LakeHome) -> dg.MaterializeResult:
    con = warehouse.connect(lake.warehouse)
    try:
        n, total = con.execute("SELECT count(*), coalesce(sum(amount_vnd), 0)::BIGINT"
                               " FROM gold.fact_payment WHERE term = ?",
                               [context.partition_key]).fetchone()
    finally:
        con.close()
    return dg.MaterializeResult(metadata={"payments": n, "vnd": total})


@dg.sensor(target=[bronze_activity], minimum_interval_seconds=60,
           default_status=dg.DefaultSensorStatus.STOPPED)
def new_activity_files(lake: LakeHome):
    """One run per new file content; the run key makes a repeated tick harmless."""
    manifest = lake.landing / "manifest.json"
    if not manifest.exists():
        yield dg.SkipReason("no manifest yet")
        return
    for name, info in json.loads(manifest.read_text())["files"].items():
        dataset, file = name.split("/")
        day = file.removesuffix(".csv")
        if dataset == "lms.activity" and DAYS.has_partition_key(day):
            yield dg.RunRequest(run_key=f"{name}:{info['sha256']}", partition_key=day)


ASSETS = [bronze_activity, *registry, warehouse_tables, activity_daily, term_payments]
defs = dg.Definitions(assets=ASSETS, sensors=[new_activity_files], resources={
    "lake": LakeHome(home=os.environ.get("LAKE_HOME", "data"))})
