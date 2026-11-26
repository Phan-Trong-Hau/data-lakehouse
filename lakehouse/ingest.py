"""Idempotent batch ingest: CSV -> Bronze Delta + quarantine.

Delta and the metadata DB cannot commit atomically together, so the batch id is stored inside the
Delta commit and recovery looks it up there. One lease per source serialises its ingests.
Reconciliation per batch: rows_in = bronze rows + quarantined rows not yet replayed.
"""

import csv
import hashlib
import io
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc

from lakehouse import contracts
from lakehouse.storage import Lake, SqliteMeta

META = [("_source", pa.string()), ("_batch_id", pa.string()), ("_row_no", pa.int64()),
        ("_ingested_at", pa.timestamp("us", tz="UTC")), ("_checksum", pa.string()),
        ("_op", pa.string()), ("_lsn", pa.int64())]
BAD_SCHEMA = pa.schema([("raw", pa.string()), ("reason", pa.string()), ("_source", pa.string()),
                        ("_batch_id", pa.string()), ("_row_no", pa.int64()),
                        ("_quarantined_at", pa.timestamp("us", tz="UTC"))])


class ContractViolation(ValueError):
    """The whole file is refused; the bytes stay in landing/ and the batch is marked failed."""


def schema(doc: dict) -> pa.Schema:
    return pa.schema([(c, pa.string()) for c in doc["columns"]] + META)


def parse(data: bytes, doc: dict) -> list[dict]:
    if not data:
        raise ContractViolation("empty_file")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ContractViolation("bad_encoding") from e
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    try:
        names = reader.fieldnames or []
        if len(set(names)) != len(names) or set(names) != set(doc["columns"]):
            raise ContractViolation(f"columns {names}")
        return list(reader)
    except csv.Error as e:
        raise ContractViolation("malformed_csv") from e


class Ingestor:
    def __init__(self, root: Path | Lake, failpoint: Callable[[str], None] = lambda _: None,
                 meta=None, contract_root: Path = contracts.ROOT,
                 redact: Callable[[str, bytes], bytes] | None = None):
        self.lake = root if isinstance(root, Lake) else Lake(root)
        self.meta = meta or SqliteMeta(Path(self.lake.root))
        self.fail, self.contract_root, self.redact = failpoint, contract_root, redact

    def ingest(self, source: str, path: Path, expected_sha256: str | None = None) -> dict:
        doc = contracts.load(source, self.contract_root)
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if expected_sha256 is not None and sha != expected_sha256:
            # Nothing is stored: a truncated copy must not claim the identity of the real file.
            raise ContractViolation("checksum_mismatch")
        if self.meta.execute("SELECT 1 FROM ingest_block WHERE source=? AND sha256=?",
                             (source, sha)):
            raise ContractViolation("blocked_batch")
        if self.redact:  # rows of erased people never reach storage, not even landing/
            data = self.redact(source, data)
            sha = hashlib.sha256(data).hexdigest()
        # Identity is source + bytes; a renamed copy is the same batch.
        batch = hashlib.sha256(source.encode() + b"\0" + data).hexdigest()
        with self.meta.lease(source):
            return self._ingest(source, doc, batch, sha, data)

    def _ingest(self, source: str, doc: dict, batch: str, sha: str, data: bytes) -> dict:
        old = self.meta.execute(
            "SELECT rows_in, rows_ok, rows_bad FROM ingest_batch"
            " WHERE batch_id=? AND status='committed'", (batch,))
        if old:
            return dict(zip(("rows_in", "rows_ok", "rows_bad"), old[0]), batch=batch, reused=True)
        uri = self.lake.put(f"landing/{source}/{sha}.csv", data)
        self.meta.execute(
            "INSERT INTO ingest_batch(batch_id,source,object_uri,sha256,contract_version,status,"
            "started_at) VALUES (?,?,?,?,?,'received',?) ON CONFLICT (batch_id) DO UPDATE SET"
            " status='received', reason=NULL, contract_version=excluded.contract_version",
            (batch, source, uri, sha, doc["version"], _now().isoformat()))
        try:
            rows = parse(data, doc)
        except ContractViolation as e:
            self.meta.execute("UPDATE ingest_batch SET status='failed', reason=?, finished_at=?"
                              " WHERE batch_id=?", (str(e)[:200], _now().isoformat(), batch))
            raise
        now = _now()
        reasons = [contracts.check_row(doc, row) for row in rows]
        good = [_bronze_row(r, source, batch, i, now)
                for i, (r, why) in enumerate(zip(rows, reasons)) if why is None]
        self._status(batch, "staged")
        self.fail("before_bronze")
        fresh = self._append(f"bronze/{source}", batch, good, schema(doc))
        self.fail("after_bronze")
        # After a crash the Bronze commit may come from an earlier contract version. Quarantine
        # whatever it left out, so every row lands in exactly one of the two tables.
        kept = ({r["_row_no"] for r in good} if fresh
                else self._row_numbers(f"bronze/{source}", batch))
        bad = [{"raw": json.dumps(list(r.items()), ensure_ascii=False),
                "reason": why or "rejected_by_earlier_contract", "_source": source,
                "_batch_id": batch, "_row_no": i, "_quarantined_at": now}
               for i, (r, why) in enumerate(zip(rows, reasons)) if i not in kept]
        fresh = not bad or self._append(f"quarantine/{source}", batch, bad, BAD_SCHEMA)
        self.fail("before_meta")
        n_ok = len(kept)
        n_bad = len(bad) if fresh else len(self._row_numbers(f"quarantine/{source}", batch))
        if n_ok + n_bad != len(rows):
            raise RuntimeError("reconciliation failed: rows_in != rows_ok + rows_bad")
        self.meta.execute(
            "UPDATE ingest_batch SET status='committed', rows_in=?, rows_ok=?, rows_bad=?,"
            " table_version=?, finished_at=? WHERE batch_id=?",
            (len(rows), n_ok, n_bad, self.lake.delta(f"bronze/{source}").version(),
             _now().isoformat(), batch))
        return {"rows_in": len(rows), "rows_ok": n_ok, "rows_bad": n_bad, "batch": batch,
                "reused": False}

    def _status(self, batch: str, status: str) -> None:
        self.meta.execute("UPDATE ingest_batch SET status=? WHERE batch_id=?", (status, batch))

    def _append(self, name: str, token: str, rows: list[dict], sch: pa.Schema) -> bool:
        return self.lake.append_once(name, token, pa.Table.from_pylist(rows, schema=sch))

    def _row_numbers(self, name: str, batch: str) -> set[int]:
        ds = self.lake.delta(name).to_pyarrow_dataset()
        col = ds.to_table(columns=["_row_no"], filter=pc.field("_batch_id") == batch)
        return set(col["_row_no"].to_pylist())

    def open_quarantine(self, source: str) -> list[dict]:
        """Quarantined rows with no bronze row. Bronze itself is the record of what was replayed,
        so there is no second 'resolved' flag that could disagree after a crash."""
        if not self.lake.exists(f"quarantine/{source}"):
            return []
        done = self.lake.delta(f"bronze/{source}").to_pyarrow_table(
            columns=["_batch_id", "_row_no"]).to_pylist()
        seen = {(r["_batch_id"], r["_row_no"]) for r in done}
        rows = self.lake.read(f"quarantine/{source}").to_pylist()
        return [r for r in rows if (r["_batch_id"], r["_row_no"]) not in seen]

    def replay(self, source: str) -> dict:
        """Re-check open quarantine rows under the current contract and load those that pass."""
        doc = contracts.load(source, self.contract_root)
        with self.meta.lease(source):
            rows, now = self.open_quarantine(source), _now()
            good = []
            for q in rows:
                row = dict(json.loads(q["raw"]))
                if contracts.check_row(doc, row) is None:
                    good.append(_bronze_row(row, source, q["_batch_id"], q["_row_no"], now))
            if good:
                keys = sorted((r["_batch_id"], r["_row_no"]) for r in good)
                token = "replay:" + hashlib.sha256(repr(keys).encode()).hexdigest()
                self._append(f"bronze/{source}", token, good, schema(doc))
                self.fail("after_replay")
            return {"checked": len(rows), "replayed": len(good), "open": len(rows) - len(good)}

    def block(self, source: str, sha: str, actor: str, reason: str) -> None:
        """Refuse these bytes from now on. Data already loaded is removed by a rebuild."""
        self.meta.execute("INSERT INTO ingest_block VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                          (source, sha, actor, reason, _now().isoformat()))

    def reconcile(self, source: str) -> list[dict]:
        """One line per committed batch; `unexplained` must be 0."""
        bronze = self.lake.delta(f"bronze/{source}").to_pyarrow_table(columns=["_batch_id"])
        counts = {v["values"]: v["counts"] for v in
                  bronze["_batch_id"].value_counts().to_pylist()}
        still: dict[str, int] = {}
        for q in self.open_quarantine(source):
            still[q["_batch_id"]] = still.get(q["_batch_id"], 0) + 1
        return [
            {"batch": b, "rows_in": n, "bronze": counts.get(b, 0), "open_bad": still.get(b, 0),
             "unexplained": n - counts.get(b, 0) - still.get(b, 0)}
            for b, n in self.meta.execute(
                "SELECT batch_id, rows_in FROM ingest_batch WHERE source=? AND"
                " status='committed' ORDER BY batch_id", (source,))
        ]


def _now() -> datetime:
    return datetime.now(UTC)


def _bronze_row(row: dict, source: str, batch: str, i: int, now: datetime) -> dict:
    digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
    return {**row, "_source": source, "_batch_id": batch, "_row_no": i, "_ingested_at": now,
            "_checksum": digest, "_op": "c", "_lsn": None}
