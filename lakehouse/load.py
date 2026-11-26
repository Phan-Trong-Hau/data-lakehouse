"""Ingest every file of a landing folder, in manifest order, checking its checksum."""

import json
from pathlib import Path

from lakehouse.ingest import ContractViolation, Ingestor


def load_folder(ing: Ingestor, landing: Path, datasets: set[str] | None = None) -> dict:
    manifest = json.loads((landing / "manifest.json").read_text())
    total = {"files": 0, "reused": 0, "rows_in": 0, "rows_ok": 0, "rows_bad": 0, "rejected": []}
    for name, info in manifest["files"].items():
        dataset = name.split("/")[0]
        if datasets and dataset not in datasets:
            continue
        try:
            r = ing.ingest(dataset, landing / name, expected_sha256=info["sha256"])
        except ContractViolation as e:
            total["rejected"].append((name, str(e)))
            continue
        total["files"] += 1
        total["reused"] += r["reused"]
        for k in ("rows_in", "rows_ok", "rows_bad"):
            total[k] += r[k]
    return total
