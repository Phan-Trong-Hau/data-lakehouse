"""Bronze Delta -> DuckDB working copy -> dbt -> Silver/Gold published back to Delta."""

import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import CommitProperties, write_deltalake

from lakehouse import contracts
from lakehouse.ingest import schema
from lakehouse.storage import Lake

DBT = Path(__file__).resolve().parent.parent / "dbt"
PUBLISH = ("silver", "gold")


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(path), config={
        "memory_limit": os.environ.get("LAKE_DUCKDB_MEMORY", "1GB"), "threads": 2,
        "TimeZone": "UTC"})


def load_bronze(lake: Lake, path: Path) -> dict[str, int]:
    """Copy rows not loaded before. _load_seq grows with every call; it is the watermark for
    incremental models because ingest timestamps are not ordered by commit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    added, con = {}, connect(path)
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS bronze; CREATE SCHEMA IF NOT EXISTS identity;"
                    "CREATE SCHEMA IF NOT EXISTS ops;"
                    "CREATE TABLE IF NOT EXISTS ops.load_seq(seq BIGINT);"
                    "CREATE TABLE IF NOT EXISTS identity.link(system VARCHAR, ref VARCHAR,"
                    " entity_id VARCHAR)")
        con.execute("BEGIN")
        seq = con.execute("SELECT coalesce(max(seq), 0) + 1 FROM ops.load_seq").fetchone()[0]
        con.execute("INSERT INTO ops.load_seq VALUES (?)", [seq])
        for ds, doc in contracts.load_all().items():
            table = f"bronze.{ds.replace('.', '_')}"
            src = (lake.delta(f"bronze/{ds}").to_pyarrow_dataset()
                   if lake.exists(f"bronze/{ds}") else schema(doc).empty_table())
            con.register("_src", src)
            con.execute(f"CREATE TABLE IF NOT EXISTS {table} AS"
                        f" SELECT *, 0::BIGINT AS _load_seq FROM _src LIMIT 0")
            n = con.execute(
                f"INSERT INTO {table} BY NAME SELECT s.*, {seq}::BIGINT AS _load_seq FROM _src s"
                f" ANTI JOIN {table} t ON s._batch_id = t._batch_id AND s._row_no = t._row_no"
            ).fetchone()[0]
            con.unregister("_src")
            added[ds] = n
        _default_links(con)
        con.execute("COMMIT")
    finally:
        con.close()
    return added


REFS = {"lms": ("lms_account", "lms_ref"), "crm": ("crm_student", "student_id"),
        "finance": ("finance_account", "payer_ref")}


def _default_links(con) -> None:
    """A ref that nobody has linked is its own entity. Existing links are left alone."""
    for system, (table, col) in REFS.items():
        con.execute(f"INSERT INTO identity.link SELECT DISTINCT '{system}', {col},"
                    f" '{system}:' || {col} FROM bronze.{table}"
                    f" WHERE {col} NOT IN (SELECT ref FROM identity.link WHERE system='{system}')")


def set_links(path: Path, links: list[tuple[str, str, str]]) -> None:
    """Replace the whole link table (system, ref, entity_id) and refill defaults."""
    con = connect(path)
    try:
        con.execute("BEGIN")
        con.execute("DELETE FROM identity.link")
        if links:
            t = pa.table(dict(zip(("system", "ref", "entity_id"), map(list, zip(*links)))))
            con.register("_l", t)
            con.execute("INSERT INTO identity.link SELECT * FROM _l")
            con.unregister("_l")
        _default_links(con)
        con.execute("COMMIT")
    finally:
        con.close()


def dbt(path: Path, *args: str, project: Path = DBT, check: bool = True, **env: str):
    """Run dbt in its own process: it keeps global state and a DuckDB file lock."""
    exe = Path(sys.executable).with_name("dbt")
    work = path.parent / "dbt"
    cmd = [str(exe), args[0], "--project-dir", str(project), "--profiles-dir", str(project),
           *args[1:]]
    if args[0] != "deps":
        # 'deps' writes the only shared state, everything else goes next to the warehouse
        cmd += ["--target-path", str(work / "target")]
    cmd += ["--log-path", str(work / "logs")]
    if not (project / "dbt_packages").exists() and args[0] != "deps":
        dbt(path, "deps", project=project)
    res = subprocess.run(cmd, check=False, capture_output=True, text=True, env={
        **os.environ, "LAKE_WAREHOUSE": str(path), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
        "DO_NOT_TRACK": "1", **env})
    if check and res.returncode:
        raise RuntimeError(f"dbt {args[0]} failed:\n{res.stdout[-3000:]}")
    return res


def publish(lake: Lake, path: Path) -> dict[str, int]:
    """Write each Silver/Gold table as one Delta commit. Readers see old or new, never a mix of
    one table; tables are committed one by one, so cross-table consistency is not promised."""
    con, out = connect(path), {}
    try:
        tables = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema"
            " IN ('silver','gold') AND table_type='BASE TABLE' ORDER BY 1, 2").fetchall()
        for sch, name in tables:
            rel = con.table(f"{sch}.{name}").to_arrow_reader(100_000)
            write_deltalake(
                lake.uri(f"{sch}/{name}"), rel, mode="overwrite", schema_mode="overwrite",
                storage_options=lake.options,
                commit_properties=CommitProperties(custom_metadata={"producer": "publish"}))
            out[f"{sch}.{name}"] = lake.delta(f"{sch}/{name}").version()
    finally:
        con.close()
    return out


def build(lake: Lake, path: Path, full_refresh: bool = False) -> dict[str, int]:
    load_bronze(lake, path)
    dbt(path, "build", *(["--full-refresh"] if full_refresh else []))
    return publish(lake, path)  # only reached when every data test passed
