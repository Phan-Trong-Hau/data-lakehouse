"""Bronze -> Silver (typed, deduplicated with a total order) -> Gold daily fact."""

from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

SILVER = """
SELECT event_id, student_ref, course, occurred_at::TIMESTAMP AS occurred_at,
       duration_s::DOUBLE AS duration_s
FROM bronze
QUALIFY row_number() OVER (PARTITION BY event_id
  ORDER BY occurred_at::TIMESTAMP DESC, _batch_id, student_ref, course, duration_s) = 1
ORDER BY event_id"""
GOLD = """
SELECT student_ref, course, occurred_at::DATE AS day, count(*) AS events,
       sum(duration_s) AS seconds
FROM silver GROUP BY ALL ORDER BY ALL"""


def build(root: Path) -> dict[str, pa.Table]:
    con = duckdb.connect()
    con.register("bronze", DeltaTable(str(root / "bronze/lms.activity")).to_pyarrow_table())
    silver = con.execute(SILVER).to_arrow_table()
    con.register("silver", silver)
    gold = con.execute(GOLD).to_arrow_table()
    if sum(gold["events"].to_pylist()) != silver.num_rows:
        raise RuntimeError("reconciliation failed: gold events != silver rows")
    for name, t in (("silver", silver), ("gold", gold)):
        write_deltalake(str(root / name), t, mode="overwrite", schema_mode="overwrite")
    return {"silver": silver, "gold": gold}
