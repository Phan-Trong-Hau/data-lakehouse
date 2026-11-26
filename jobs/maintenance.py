"""Compaction and vacuum with a floor on retention.

Vacuum deletes files that old snapshots need. A reader that opened the table earlier keeps reading
those files, so retention must exceed the longest read. The floor here is refused, not warned.
"""

from lakehouse.storage import Lake

MAX_READ_HOURS = 168  # also the floor delta-rs enforces


def compact(lake: Lake, name: str, order: list[str] | None = None) -> dict:
    t = lake.delta(name)
    m = t.optimize.z_order(order) if order else t.optimize.compact()
    return {"removed": m["numFilesRemoved"], "added": m["numFilesAdded"],
            "version": lake.delta(name).version()}


def vacuum(lake: Lake, name: str, hours: int, dry_run: bool = True) -> list[str]:
    if hours < MAX_READ_HOURS:
        raise ValueError(f"retention must be at least {MAX_READ_HOURS} h (longest allowed read)")
    return lake.delta(name).vacuum(retention_hours=hours, dry_run=dry_run)
