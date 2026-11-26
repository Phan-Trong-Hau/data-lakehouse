"""What is wrong with this lake right now? Uses only what the system itself stores.

Each finding is (code, detail). An empty list means no check failed, not that nothing is wrong.
"""

import json
from pathlib import Path

import duckdb
import pyarrow as pa

from identity.ledger import Ledger
from labs.linkage.fs import normalise
from lakehouse import backfill, contracts
from lakehouse.ingest import Ingestor

Finding = tuple[str, str]


def diagnose(ing: Ingestor, landing: Path, ledger: Ledger | None = None,
             records: list[dict] | None = None) -> list[Finding]:
    out: list[Finding] = []
    manifest = json.loads((landing / "manifest.json").read_text())["files"]
    done = {(s, h): (b, st, r) for b, s, h, st, r in ing.meta.execute(
        "SELECT batch_id, source, sha256, status, reason FROM ingest_batch")}
    blocked = set(ing.meta.execute("SELECT source, sha256 FROM ingest_block"))
    broken = {ds for ds in contracts.load_all() if _missing_files(ing, ds, out)}
    # a later good delivery of the same table does not clear a failed file: someone must decide
    out += [("file_rejected", f"{s} {r}") for (s, _), (_, st, r) in done.items() if st == "failed"]
    for ds in contracts.load_all():
        if ds in broken or not ing.lake.exists(f"bronze/{ds}"):
            continue
        rec = ing.reconcile(ds)
        out += [("not_reconciled", f"{ds} {b['batch'][:12]} {b['unexplained']}")
                for b in rec if b["unexplained"]]
        known = {b["batch"] for b in rec}
        seen = set(ing.lake.delta(f"bronze/{ds}").to_pyarrow_table(
            columns=["_batch_id"])["_batch_id"].to_pylist())
        if seen - known:
            out.append(("metadata_lost", f"{ds} {len(seen - known)} batches"))
            broken.add(ds)  # cannot tell which files are missing without the metadata
    for name, info in manifest.items():
        ds = name.split("/")[0]
        known = (ds, info["sha256"]) in done or (ds, info["sha256"]) in blocked
        if ds not in broken and not known:
            out.append(("file_not_ingested", name))
    if "lms.activity" not in broken:
        out += _unit(ing)
    out += _served(ing)
    if ledger and records:
        out += _bad_links(ledger, records)
    return out


def _missing_files(ing: Ingestor, ds: str, out: list[Finding]) -> bool:
    name = f"bronze/{ds}"
    if ing.lake.s3 or not ing.lake.exists(name):
        return False
    root = Path(ing.lake.uri(name))
    acts = pa.table(ing.lake.delta(name).get_add_actions(flatten=True))
    gone = [p for p in acts["path"].to_pylist() if not (root / p).exists()]
    if gone:
        out.append(("data_file_missing", f"{ds} {len(gone)}"))
    return bool(gone)


def _unit(ing: Ingestor) -> list[Finding]:
    con = duckdb.connect()
    con.register("b", ing.lake.delta("bronze/lms.activity").to_pyarrow_dataset())
    rows = con.execute(
        "WITH d AS (SELECT _batch_id, median(duration_s::DOUBLE) AS m, count(*) AS n FROM b"
        " GROUP BY 1) SELECT _batch_id, m / (SELECT median(m) FROM d) FROM d"
        " WHERE n >= 8 AND (m < 0.2 * (SELECT median(m) FROM d)"
        " OR m > 5 * (SELECT median(m) FROM d))").fetchall()
    con.close()
    return [("unit_suspect", f"{b} {r:.4f}") for b, r in rows]


def _served(ing: Ingestor) -> list[Finding]:
    if not ing.lake.exists(backfill.TARGET):
        return []
    con = duckdb.connect()
    con.register("s", ing.lake.delta("silver/silver_activity").to_pyarrow_dataset())
    con.register("g", ing.lake.delta(backfill.TARGET).to_pyarrow_dataset())
    rows = con.execute(
        "SELECT month FROM (SELECT month, sum(events) e, sum(seconds) x FROM g GROUP BY 1)"
        " JOIN (SELECT strftime(local_date, '%Y-%m') AS month, count(*) e2, sum(duration_s) x2"
        " FROM s GROUP BY 1) USING (month) WHERE e <> e2 OR x <> x2 ORDER BY 1").fetchall()
    con.close()
    return [("served_differs_from_silver", m) for (m,) in rows]


def _bad_links(ledger: Ledger, records: list[dict]) -> list[Finding]:
    """Entities whose members agree on nothing."""
    norm = {(r["system"], r["ref"]): normalise(r) for r in records}
    groups: dict[str, list] = {}
    for s, r, e in ledger.entity_links():
        groups.setdefault(e, []).append(norm[s, r])
    out = []
    for e, members in groups.items():
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                agree = any(a[f] and a[f] == b[f] for f in ("dob", "phone", "email", "name"))
                if not agree:
                    out.append(("identity_disagrees", (f"{a['system']}:{a['ref']}"
                                                      f" {b['system']}:{b['ref']}")))
    return out
