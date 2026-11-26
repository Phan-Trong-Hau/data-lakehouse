"""CDC consumer: log -> Delta, with the read position inside the same Delta commit.

Contract:
- Position of each partition is a `txn` action `cdc:<topic>:<partition>` = next offset to read.
  It is committed with the rows, so after a crash we restart exactly where the table is.
  The broker's own committed offset is informational and written after.
- Rows are merged only when event.lsn > row.lsn; deletes stay as tombstones (`_deleted`), so an
  old event cannot bring a row back. Within a batch only the newest event per key is kept.
- Bad messages go to a dead-letter table keyed by (topic, partition, offset), before the merge;
  writing them twice is harmless because readers and `dlq_append` use that key.
- Two consumers on one table: commits carry no retry, the slower one fails and must restart.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import pyarrow as pa
from deltalake import CommitProperties, Transaction, write_deltalake

from lakehouse.storage import Lake

KEY = "student_id"
BASE = {"student_id": pa.string(), "full_name": pa.string(), "city": pa.string(),
        "status": pa.string(), "updated_at": pa.string()}
META = [("_lsn", pa.int64()), ("_offset", pa.int64()), ("_deleted", pa.bool_()),
        ("_ts_ms", pa.int64())]
DLQ = pa.schema([("topic", pa.string()), ("partition", pa.int32()), ("offset", pa.int64()),
                 ("reason", pa.string()), ("value", pa.string())])


@dataclass(frozen=True)
class Message:
    topic: str
    partition: int
    offset: int
    key: str | None
    value: str | None


class Bad(ValueError):
    pass


def decode(m: Message, optional: dict[str, pa.DataType]) -> dict | None:
    """Debezium envelope -> row, None for the Kafka tombstone that follows a delete."""
    if m.value is None:
        return None
    try:
        e = json.loads(m.value)
        op, lsn = e["op"], e["source"]["lsn"]
        row = e["before"] if op == "d" else e["after"]
        ts = e.get("ts_ms")
    except (ValueError, KeyError, TypeError) as x:
        raise Bad("not_an_envelope") from x
    if op not in ("c", "u", "d", "r"):
        raise Bad("unknown_op")
    if not isinstance(lsn, int) or not isinstance(row, dict) or not row.get(KEY):
        raise Bad("no_key_or_lsn")
    known = {**BASE, **optional}
    if unknown := set(row) - set(known):
        raise Bad("unknown_column:" + ",".join(sorted(unknown))[:80])
    for c, t in known.items():
        v = row.get(c)
        good = v is None or (isinstance(v, str) if t == pa.string()
                             else isinstance(v, int) and not isinstance(v, bool))
        if not good:
            raise Bad(f"type:{c}")
    return {**{c: row.get(c) for c in known}, "_lsn": lsn, "_offset": m.offset,
            "_deleted": op == "d", "_ts_ms": ts}


class Sink:
    def __init__(self, lake: Lake, name: str, topic: str,
                 optional: dict[str, pa.DataType] | None = None,
                 fail: Callable[[str], None] = lambda _: None,
                 erased: Callable[[str], bool] = lambda _: False):
        self.lake, self.name, self.topic, self.fail = lake, name, topic, fail
        self.optional, self.erased = optional or {}, erased
        fields = [*BASE.items(), *self.optional.items(), *META]
        self.schema = pa.schema(fields)
        if not lake.exists(name):
            write_deltalake(lake.uri(name), self.schema.empty_table(), mode="ignore",
                            storage_options=lake.options)

    def position(self, partition: int) -> int:
        v = self.lake.delta(self.name).transaction_version(f"cdc:{self.topic}:{partition}")
        return 0 if v is None else v

    def apply(self, batch: list[Message]) -> int:
        """Commit one batch. Messages below the stored position are skipped (redelivery)."""
        table = self.lake.delta(self.name)
        pos: dict[int, int] = {}
        best: dict[str, dict] = {}
        bad: list[dict] = []
        for m in batch:
            if m.partition not in pos:
                v = table.transaction_version(f"cdc:{self.topic}:{m.partition}")
                pos[m.partition] = 0 if v is None else v
            if m.offset < pos[m.partition]:
                continue
            pos[m.partition] = m.offset + 1
            if self._about_erased(m):
                continue
            try:
                row = decode(m, self.optional)
            except Bad as e:
                bad.append({"topic": m.topic, "partition": m.partition, "offset": m.offset,
                            "reason": str(e), "value": m.value})
                continue
            if row:
                old = best.get(row[KEY])
                if old is None or (row["_lsn"], row["_offset"]) > (old["_lsn"], old["_offset"]):
                    best[row[KEY]] = row
        self.fail("decoded")
        if bad:
            self._dead(bad)
            self.fail("dead_lettered")
        props = CommitProperties(
            max_commit_retries=0,
            app_transactions=[Transaction(f"cdc:{self.topic}:{p}", o) for p, o in pos.items()])
        rows = pa.Table.from_pylist(list(best.values()), schema=self.schema)
        if not rows.num_rows:
            # tombstones only: still move the position, in a commit of its own
            write_deltalake(table, rows, mode="append", schema_mode="merge",
                            commit_properties=props)
        else:
            (table.merge(rows, f"t.{KEY} = s.{KEY}", source_alias="s", target_alias="t",
                         merge_schema=True, commit_properties=props)
             .when_matched_update_all("s._lsn > t._lsn OR (s._lsn = t._lsn AND"
                                      " s._offset > t._offset)")
             .when_not_matched_insert_all().execute())
        self.fail("committed")
        return len(best)

    def _about_erased(self, m: Message) -> bool:
        """Checked before decoding so that a malformed message cannot end in the dead letters."""
        ids = {m.key or ""}
        for text in (m.key, m.value):
            try:
                e = json.loads(text) if text else {}
            except ValueError:
                continue
            for part in (e, e.get("before"), e.get("after")) if isinstance(e, dict) else ():
                if isinstance(part, dict) and isinstance(part.get(KEY), str):
                    ids.add(part[KEY])
        return any(self.erased(i) for i in ids)

    def _dead(self, bad: list[dict]) -> None:
        name = f"{self.name}_dlq"
        t = pa.Table.from_pylist(bad, schema=DLQ)
        if not self.lake.exists(name):
            write_deltalake(self.lake.uri(name), DLQ.empty_table(), mode="ignore",
                            storage_options=self.lake.options)
        (self.lake.delta(name).merge(
            t, "t.topic = s.topic AND t.partition = s.partition AND t.offset = s.offset",
            source_alias="s", target_alias="t").when_not_matched_insert_all().execute())

    def rows(self) -> list[dict]:
        t = self.lake.read(self.name).to_pylist()
        return sorted((r for r in t if not r["_deleted"]), key=lambda r: r[KEY])


def batches(messages: Iterable[Message], size: int) -> Iterable[list[Message]]:
    buf: list[Message] = []
    for m in messages:
        buf.append(m)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf
