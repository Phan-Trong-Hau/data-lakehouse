"""Safe backfill of a served table: pin inputs, build aside, validate, swap in one commit.

serving/activity_daily is partitioned by month. The daily job replaces one month. A backfill
replaces many months in a single Delta commit, so a reader sees all old or all new rows. If any
month it covers changed after it started, the swap is refused (the daily job wins; run again).
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
from deltalake import CommitProperties, Transaction, write_deltalake
from deltalake.exceptions import CommitFailedError

from lakehouse.storage import Lake

TARGET = "serving/activity_daily"
SCHEMA = pa.schema([("student_ref", pa.string()), ("course", pa.string()), ("day", pa.date32()),
                    ("events", pa.int64()), ("seconds", pa.decimal128(38, 3)), ("month", pa.string()),
                    ("_run", pa.string())])


class Stale(RuntimeError):
    """The served months moved while the backfill was computing."""


def compute(lake: Lake, month: str, run: str, silver_version: int) -> pa.Table:
    con = duckdb.connect(config={"memory_limit": "256MB", "threads": 1})
    try:
        con.register("s", lake.delta("silver/silver_activity", silver_version).to_pyarrow_dataset())
        return con.execute(
            "SELECT student_ref, course, local_date AS day, count(*)::BIGINT AS events,"
            " sum(duration_s) AS seconds, ? AS month, ? AS _run FROM s"
            " WHERE strftime(local_date, '%Y-%m') = ? GROUP BY 1, 2, 3 ORDER BY 1, 2, 3",
            [month, run, month]).to_arrow_table().cast(SCHEMA)
    finally:
        con.close()


def months_predicate(months: list[str]) -> str:
    for m in months:
        if len(m) != 7 or m[4] != "-" or not (m[:4] + m[5:]).isdigit():
            raise ValueError("month must be YYYY-MM")
    return "month IN (" + ", ".join(f"'{m}'" for m in months) + ")"


def replace(lake: Lake, months: list[str], rows: pa.Table, run: str, handle=None) -> None:
    write_deltalake(
        handle if handle is not None else lake.uri(TARGET), rows, mode="overwrite",
        predicate=months_predicate(months), storage_options=None if handle else lake.options,
        commit_properties=CommitProperties(custom_metadata={"run": run}, max_commit_retries=0,
                                           app_transactions=[Transaction(run, 1)]))


def create(lake: Lake) -> None:
    if not lake.exists(TARGET):
        write_deltalake(lake.uri(TARGET), SCHEMA.empty_table(), partition_by=["month"],
                        storage_options=lake.options)


def daily(lake: Lake, month: str, run: str) -> None:
    create(lake)
    v = lake.delta("silver/silver_activity").version()
    replace(lake, [month], compute(lake, month, run, v), run)


def versions_of(lake: Lake, months: list[str], table) -> dict[str, frozenset[str]]:
    """Files serving each month: equal sets mean the month did not change."""
    acts = pa.table(table.get_add_actions(flatten=True)).to_pylist()
    return {m: frozenset(a["path"] for a in acts if a["partition.month"] == m) for m in months}


def backfill(lake: Lake, months: list[str], run: str, workers: int = 2,
             fail: Callable[[str], None] = lambda _: None) -> dict:
    """Resumable: call again with the same `run`; finished months are not recomputed."""
    months = sorted(set(months))
    months_predicate(months)
    create(lake)
    handle = lake.delta(TARGET)
    if handle.transaction_version(run) is not None:
        return {"run": run, "reused": True}
    # Inputs are pinned by the first attempt so that a resumed run does not mix versions.
    pin_name = f"staging/backfill/{run}/pin"
    if lake.exists(pin_name):
        [pin] = lake.read(pin_name).to_pylist()
    else:
        pin = {"silver": lake.delta("silver/silver_activity").version(),
               "target": handle.version()}
        lake.append_once(pin_name, run, pa.Table.from_pylist([pin]))
    before = versions_of(lake, months, lake.delta(TARGET, pin["target"]))
    staging = f"staging/backfill/{run}/rows"

    def one(month: str) -> None:
        fail(f"month:{month}")
        token = f"{run}:{month}"
        if lake.exists(staging) and lake.delta(staging).transaction_version(token) is not None:
            return
        lake.append_once(staging, token, compute(lake, month, run, pin["silver"]))

    if not lake.exists(staging):
        one(months[0])  # creates the table once, before threads race to do it
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, months))
    rows = lake.read(staging).cast(SCHEMA)
    want = {m: n for m, n in _silver_counts(lake, pin["silver"]).items() if m in months}
    got: dict[str, int] = {}
    for r in rows.group_by("month").aggregate([("events", "sum")]).to_pylist():
        got[r["month"]] = r["events_sum"]
    if got != want:
        raise RuntimeError("backfill validation failed: staged events != silver events")
    fail("before_swap")
    handle = lake.delta(TARGET)
    if versions_of(lake, months, handle) != before:
        raise Stale(run)
    fail("between_check_and_commit")
    try:  # pinned handle + no retries: a commit landing after the check is a conflict
        replace(lake, months, rows, run, handle)
    except CommitFailedError as e:
        raise Stale(run) from e
    return {"run": run, "reused": False, "rows": rows.num_rows, "months": len(months)}


def _silver_counts(lake: Lake, version: int) -> dict[str, int]:
    t = lake.delta("silver/silver_activity", version).to_pyarrow_dataset().to_table(
        columns=["local_date"])
    m = pc.strftime(t["local_date"], "%Y-%m")
    return {x["values"]: x["counts"] for x in pc.value_counts(m).to_pylist()}
