"""OpenLineage-shaped run events: emit, store, fold back into runs, compare with the static graph.

Events follow the OpenLineage 2-0-2 RunEvent shape; no Marquez server is used. Delivery is
at-least-once and unordered, so folding is a pure function of the SET of events.
"""

import json
import os
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

PRODUCER = "https://example.invalid/data-lakehouse"
SPEC = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent"
NS = "lakehouse"
TERMINAL = ("COMPLETE", "FAIL", "ABORT")


def dataset(name: str, version: int | None = None) -> dict:
    d: dict = {"namespace": NS, "name": name}
    if version is not None:
        d["facets"] = {"version": {
            "_producer": PRODUCER, "datasetVersion": str(version),
            "_schemaURL": "https://openlineage.io/spec/facets/1-0-1/DatasetVersionDatasetFacet.json"
        }}
    return d


def event(kind: str, run_id: str, job: str, inputs=(), outputs=(), error: str | None = None,
          at: datetime | None = None, parent: str | None = None) -> dict:
    facets: dict = {}
    if error:  # type only: messages may contain data
        facets["errorMessage"] = {"_producer": PRODUCER, "message": error,
                                  "programmingLanguage": "python", "_schemaURL":
                                  "https://openlineage.io/spec/facets/1-0-1/"
                                  "ErrorMessageRunFacet.json"}
    if parent:
        facets["parent"] = {"_producer": PRODUCER, "run": {"runId": parent},
                            "job": {"namespace": NS, "name": "build"}, "_schemaURL":
                            "https://openlineage.io/spec/facets/1-0-1/ParentRunFacet.json"}
    return {"eventType": kind, "eventTime": (at or datetime.now(UTC)).isoformat(),
            "producer": PRODUCER, "schemaURL": SPEC, "run": {"runId": run_id, "facets": facets},
            "job": {"namespace": NS, "name": job}, "inputs": list(inputs),
            "outputs": list(outputs)}


class Log:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, e: dict) -> None:
        line = (json.dumps(e, sort_keys=True) + "\n").encode()
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text().split("\n")[:-1]:  # a torn last line has no newline
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # torn write followed by a later append
        return out

    @contextmanager
    def run(self, job: str, inputs=(), parent: str | None = None):
        rid, outs = str(uuid.uuid4()), []
        self.emit(event("START", rid, job, inputs, parent=parent))
        try:
            yield rid, outs
        except BaseException as e:
            self.emit(event("FAIL", rid, job, inputs, outs, type(e).__name__, parent=parent))
            raise
        self.emit(event("COMPLETE", rid, job, inputs, outs, parent=parent))


def fold(events: list[dict]) -> dict[str, dict]:
    """run id -> state. Duplicates, any order and missing START are fine."""
    uniq = {json.dumps(e, sort_keys=True): e for e in events}.values()
    runs: dict[str, dict] = {}
    for e in sorted(uniq, key=lambda e: (datetime.fromisoformat(e["eventTime"]),
                                         json.dumps(e, sort_keys=True))):
        r = runs.setdefault(e["run"]["runId"], {
            "job": e["job"]["name"], "state": "UNKNOWN", "start": None, "end": None,
            "inputs": {}, "outputs": {}, "error": None, "parent": None, "conflict": False})
        for side in ("inputs", "outputs"):
            for d in e[side]:
                v = d.get("facets", {}).get("version", {}).get("datasetVersion")
                r[side][d["name"]] = v if v is not None else r[side].get(d["name"])
        facets = e["run"]["facets"]
        r["parent"] = facets.get("parent", {}).get("run", {}).get("runId") or r["parent"]
        kind = e["eventType"]
        if kind == "START":
            r["start"] = r["start"] or e["eventTime"]
            if r["state"] == "UNKNOWN":
                r["state"] = "RUNNING"
        elif kind in TERMINAL:
            # first terminal event wins; a different later one is a producer bug worth seeing
            if r["state"] in TERMINAL:
                r["conflict"] |= r["state"] != kind
            else:
                r["state"], r["end"] = kind, e["eventTime"]
                r["error"] = facets.get("errorMessage", {}).get("message")
    return runs


def compare(static: set[tuple[str, str]], runs: dict[str, dict]) -> dict[str, set]:
    """Table edges (input, output). Static lineage alone is not proof that anything ran."""
    seen = {(i, o) for r in runs.values() if r["state"] == "COMPLETE"
            for i in r["inputs"] for o in r["outputs"]}
    return {"confirmed": static & seen, "never_ran": static - seen, "undeclared": seen - static}
