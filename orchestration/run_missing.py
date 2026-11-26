"""Materialize only the partitions that have no successful materialization.

DAGSTER_HOME=... LAKE_HOME=... uv run python -m orchestration.run_missing 2024-01-01 2024-01-10
"""

import sys

import dagster as dg

from orchestration.definitions import DAYS, bronze_activity, defs


def main(first: str, last: str) -> list[str]:
    with dg.DagsterInstance.get() as inst:
        have = inst.get_materialized_partitions(bronze_activity.key)
        todo = [k for k in DAYS.get_partition_keys() if first <= k <= last and k not in have]
        for key in todo:
            print("start", key, flush=True)
            dg.materialize([bronze_activity], partition_key=key, instance=inst,
                           resources=defs.resources)
    return todo


if __name__ == "__main__":
    main(*sys.argv[1:3])
