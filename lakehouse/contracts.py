"""Versioned data contracts: row validation at ingest and compatibility checks in CI."""

import math
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent / "contracts"
TYPES = {"string", "int", "bigint", "float", "double", "date", "timestamp", "boolean"}
COLUMN_KEYS = {
    "type", "required", "unique", "label", "classification", "unit", "meaning", "timezone",
    "min", "max", "enum", "description",
}
TOP_KEYS = {"dataset", "version", "owner", "grain", "freshness", "compatibility", "columns"}
# Types that can hold every old value. Still "review": each consumer must be checked.
WIDER = {("int", "bigint"), ("float", "double"), ("int", "double")}


class ContractError(ValueError):
    pass


def validate(doc: dict) -> dict:
    """Refuse unknown keys: a misspelled rule must not silently disable itself."""
    if unknown := set(doc) - TOP_KEYS:
        raise ContractError(f"unknown keys {sorted(unknown)}")
    if missing := {"dataset", "version", "owner", "grain", "columns"} - set(doc):
        raise ContractError(f"missing keys {sorted(missing)}")
    if not isinstance(doc["version"], int) or doc["version"] < 1:
        raise ContractError("version must be a positive integer")
    for name, spec in doc["columns"].items():
        if unknown := set(spec) - COLUMN_KEYS:
            raise ContractError(f"{name}: unknown keys {sorted(unknown)}")
        if spec.get("type") not in TYPES:
            raise ContractError(f"{name}: unknown type {spec.get('type')!r}")
    if not doc["grain"] or set(doc["grain"]) - set(doc["columns"]):
        raise ContractError("grain must name existing columns")
    return doc


def load(dataset: str, root: Path = ROOT) -> dict:
    doc = validate(yaml.safe_load((root / f"{dataset}.yaml").read_text(encoding="utf-8")))
    if doc["dataset"] != dataset:
        raise ContractError("file name and dataset differ")
    return doc


def load_all(root: Path = ROOT) -> dict[str, dict]:
    return {p.stem: load(p.stem, root) for p in sorted(root.glob("*.*.yaml"))}


# Stricter than Python's own parsers: DuckDB must be able to cast whatever passes.
PATTERN = {k: re.compile(v, re.ASCII) for k, v in {
    "int": r"-?\d{1,18}", "float": r"-?\d+(\.\d+)?([eE][+-]?\d+)?", "date": r"\d{4}-\d\d-\d\d",
    "timestamp": r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d{1,6})?(Z|[+-]\d\d:\d\d)?"}.items()}
PATTERN |= {"bigint": PATTERN["int"], "double": PATTERN["float"]}


def _parse(kind: str, text: str):
    if kind in PATTERN and not PATTERN[kind].fullmatch(text):
        raise ValueError("format")
    if kind == "string":
        return text
    if kind in ("int", "bigint"):
        return int(text)
    if kind in ("float", "double"):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("not finite")
        return value
    if kind == "date":
        return date.fromisoformat(text)
    if kind == "timestamp":
        return datetime.fromisoformat(text)
    if text not in ("true", "false"):
        raise ValueError("not boolean")
    return text == "true"


def check_row(doc: dict, row: dict) -> str | None:
    """Return the first violated rule, or None. `row` holds raw strings."""
    cols = doc["columns"]
    if None in row or any(row.get(c) is None for c in cols):
        return "wrong_column_count"
    for name, spec in cols.items():
        text, label = row[name], spec.get("label", name)
        if text.strip() == "":
            if spec.get("required"):
                return f"missing_{label}"
            continue
        try:
            value = _parse(spec["type"], text)
        except (ValueError, OverflowError):
            return f"bad_{label}"
        if "enum" in spec and value not in spec["enum"]:
            return f"bad_{label}"
        if "min" in spec and value < spec["min"] or "max" in spec and value > spec["max"]:
            return f"bad_{label}"
    return None


@dataclass(frozen=True)
class Change:
    dataset: str
    change: str
    level: str  # compatible | review | breaking


ORDER = {"compatible": 0, "review": 1, "breaking": 2}


def diff(old: dict, new: dict) -> list[Change]:
    out: list[Change] = []

    def add(change: str, level: str) -> None:
        out.append(Change(old["dataset"], change, level))

    if old["dataset"] != new["dataset"]:
        add("dataset renamed", "breaking")
    if old["grain"] != new["grain"]:
        add("grain changed", "breaking")
    if old.get("freshness") != new.get("freshness"):
        add("freshness changed", "review")
    if old.get("compatibility") != new.get("compatibility"):
        add("compatibility mode changed", "review")
    if old["owner"] != new["owner"]:
        add("owner changed", "compatible")
    a, b = old["columns"], new["columns"]
    for c in a.keys() - b.keys():
        add(f"{c}: removed", "breaking")
    for c in b.keys() - a.keys():
        add(f"{c}: added", "breaking" if b[c].get("required") else "compatible")
    for c in a.keys() & b.keys():
        _diff_column(c, a[c], b[c], add)
    if out and max(ORDER[x.level] for x in out) > 0 and new["version"] <= old["version"]:
        add("version not bumped", "breaking")
    if new["version"] < old["version"]:
        add("version decreased", "breaking")
    return sorted(out, key=lambda x: (-ORDER[x.level], x.change))


def _diff_column(c: str, x: dict, y: dict, add) -> None:
    if x["type"] != y["type"]:
        wide = (x["type"], y["type"]) in WIDER
        add(f"{c}: type {x['type']} to {y['type']}", "review" if wide else "breaking")
    if bool(x.get("required")) != bool(y.get("required")):
        add(f"{c}: required {'added' if y.get('required') else 'dropped'}",
            "breaking" if y.get("required") else "review")
    if bool(x.get("unique")) != bool(y.get("unique")):
        add(f"{c}: unique changed", "review" if y.get("unique") else "breaking")
    for key in ("unit", "meaning", "timezone"):
        if x.get(key) != y.get(key):
            add(f"{c}: {key} changed", "review" if x.get(key) is None else "breaking")
    if x.get("classification") != y.get("classification"):
        add(f"{c}: classification changed",
            "breaking" if x.get("classification") == "personal" else "review")
    for key in ("min", "max", "enum", "label"):
        if x.get(key) != y.get(key):
            add(f"{c}: {key} changed", "review")
    if x.get("description") != y.get("description"):
        add(f"{c}: description changed", "compatible")


def blocked(changes: list[Change], exceptions: list[dict], today: date) -> list[Change]:
    """Breaking changes not covered by a complete, unexpired exception."""
    live = {
        (e["dataset"], e["change"])
        for e in exceptions
        if e.get("reason") and e.get("approved_by")
        and date.fromisoformat(str(e["expires"])) >= today
    }
    return [c for c in changes if c.level == "breaking" and (c.dataset, c.change) not in live]


def ci(old_root: Path, new_root: Path, today: date) -> int:
    old, new = load_all(old_root), load_all(new_root)
    changes = [Change(d, "dataset removed", "breaking") for d in old.keys() - new.keys()]
    for d in old.keys() & new.keys():
        changes += diff(old[d], new[d])
    exc = yaml.safe_load((new_root / "exceptions.yaml").read_text())["exceptions"]
    stop = blocked(changes, exc, today)
    for c in changes:
        print(f"{'BLOCK' if c in stop else 'ok':5} {c.level:10} {c.dataset} {c.change}")
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(ci(Path(sys.argv[1]), Path(sys.argv[2]), date.today()))
