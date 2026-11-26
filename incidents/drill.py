"""Automated incident drill: 8 scenarios, random order and targets, answer key kept aside.

  uv run python -m incidents.drill [seed]

Honest scope: one author wrote both the faults and the checks, so this measures that detection
and recovery WORK and how long the machine takes. It is not the human MTTD/MTTR of week 26.
"""

import csv
import io
import json
import random
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path

import yaml

from generator.sources import generate
from identity.ledger import Ledger
from identity.pipeline import silver_records
from lakehouse import backfill
from lakehouse.health import diagnose
from lakehouse.ingest import ContractViolation, Ingestor
from lakehouse.load import load_folder
from lakehouse.warehouse import build, connect

MONTHS = [f"2024-{m:02}" for m in range(1, 13)]
ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = sorted((ROOT / "queries").glob("q*.sql"))


class World:
    def __init__(self, root: Path):
        self.root, self.landing = root, root / "landing"
        self.wh, self.ledger = root / "wh/w.duckdb", Ledger(root / "id.db")

    @property
    def ing(self) -> Ingestor:
        return Ingestor(self.root / "lake")

    def findings(self):
        return diagnose(self.ing, self.landing, self.ledger, silver_records(self.wh))

    def rebuild(self):
        build(self.ing.lake, self.wh, full_refresh=True)

    def state(self):
        """Everything a user can see: 20 answers and the served table."""
        con = connect(self.wh)
        ans = [con.execute(q.read_text()).fetchall() for q in QUESTIONS]
        con.close()
        t = self.ing.lake.read(backfill.TARGET).drop(["_run"]).to_pylist()
        return ans, sorted(map(repr, t))


# ---- faults. Each returns the expected finding code (None = must be absorbed).

def duplicate_delivery(w: World, rng):
    src = rng.choice(sorted((w.landing / "lms.activity").glob("*.csv")))
    copy = w.root / "resend.csv"
    shutil.copy(src, copy)
    w.ing.ingest("lms.activity", copy)


def unit_change(w, rng):
    rows = [[f"u{i}", "s00001", "AAA", f"2024-12-31T{i % 24:02}:00:00", rng.randrange(1, 120) / 60]
            for i in range(60)]
    buf = io.StringIO()
    csv.writer(buf).writerows([["event_id", "student_ref", "course", "occurred_at", "duration_s"],
                               *rows])
    (w.root / "unit.csv").write_text(buf.getvalue())
    w.ing.ingest("lms.activity", w.root / "unit.csv")
    return "unit_suspect"


def lost_metadata(w, rng):
    (w.root / "lake/meta.db").unlink()
    return "metadata_lost"


def wrong_merge(w, rng):
    recs = [r for r in silver_records(w.wh) if r["system"] != "finance"]
    linked = {(s, r) for s, r, _ in w.ledger.entity_links()}
    crm, lms = ([r for r in recs if r["system"] == s and (s, r["ref"]) not in linked]
                for s in ("crm", "lms"))
    while True:
        a, b = rng.choice(crm), rng.choice(lms)
        if a["dob"] != b["dob"] and a["full_name"].split()[-1] != b["full_name"].split()[-1]:
            break
    w.ledger.link(("crm", a["ref"]), ("lms", b["ref"]), "operator", "manual", None)
    return "identity_disagrees"


def served_tampered(w, rng):
    import pyarrow.compute as pc

    m = rng.choice(MONTHS)
    t = w.ing.lake.read(backfill.TARGET)
    t = t.filter(pc.field("month") == m)
    i = t.schema.get_field_index("events")
    backfill.replace(w.ing.lake, [m], t.set_column(i, "events", pc.add(t["events"], 1)), "oops")
    return "served_differs_from_silver"


def missing_day(w, rng):
    day = rng.choice(sorted((w.landing / "lms.activity").glob("*.csv")))
    new = w.landing / "lms.activity/extra.csv"
    text = day.read_text().splitlines()
    new.write_text("\n".join([text[0], "x1,s00001,AAA,2024-06-01T10:00:00,60"]) + "\n")
    import hashlib

    man = json.loads((w.landing / "manifest.json").read_text())
    man["files"]["lms.activity/extra.csv"] = {
        "sha256": hashlib.sha256(new.read_bytes()).hexdigest(), "rows": 1}
    (w.landing / "manifest.json").write_text(json.dumps(man))
    return "file_not_ingested"


def corrupt_file(w, rng):
    bad = w.root / "bad.csv"
    bad.write_bytes(bytes(rng.randrange(256) for _ in range(300)))
    try:
        w.ing.ingest("finance.payment", bad)
    except ContractViolation:
        pass
    return "file_rejected"


def bronze_file_deleted(w, rng):
    rng.choice(sorted((w.root / "lake/bronze/lms.activity").glob("*.parquet"))).unlink()
    return "data_file_missing"


# ---- recoveries, chosen by finding code only (they never see the fault)

WHOLE = {"metadata_lost", "file_not_ingested", "file_rejected"}


def recover(w: World, code: str, detail: str):
    if code in ("metadata_lost", "file_not_ingested"):
        load_folder(w.ing, w.landing)
        w.rebuild()
        backfill.backfill(w.ing.lake, MONTHS, secrets.token_hex(8))
    elif code == "unit_suspect":
        # Bronze is immutable: move the whole suspect batch out by rebuilding without it
        _rebuild_bronze(w, "lms.activity", skip=detail.split()[0])
    elif code == "identity_disagrees":
        a, _ = detail.split()
        w.ledger.unmerge(tuple(a.split(":")), "steward", "members agree on nothing")
    elif code == "served_differs_from_silver":
        backfill.backfill(w.ing.lake, [detail], secrets.token_hex(8))
    elif code == "file_rejected":
        # nothing entered the lake; acknowledge after asking the source for a new file
        w.ing.meta.execute("DELETE FROM ingest_batch WHERE status='failed'")
    elif code == "data_file_missing":
        _rebuild_bronze(w, detail.split()[0])


def _rebuild_bronze(w: World, ds: str, skip: str = ""):
    """Landing keeps every byte received, so Bronze can always be rebuilt from it."""
    ing = w.ing
    old = ing.meta.execute("SELECT batch_id, object_uri, sha256 FROM ingest_batch WHERE source=? AND"
                           " status='committed' ORDER BY started_at, batch_id", (ds,))
    aside = w.root / "aside" / secrets.token_hex(4)
    for layer in ("bronze", "quarantine"):
        if (w.root / f"lake/{layer}/{ds}").exists():
            shutil.move(w.root / f"lake/{layer}/{ds}", aside / layer)
    ing.meta.execute("DELETE FROM ingest_batch WHERE source=?", (ds,))
    for batch, uri, sha in old:
        if batch == skip:
            ing.block(ds, sha, "steward", "suspect batch removed from Bronze")
        else:
            ing.ingest(ds, Path(uri))
    w.wh.unlink(missing_ok=True)
    w.rebuild()
    backfill.backfill(w.ing.lake, MONTHS, secrets.token_hex(8))


FAULTS = [duplicate_delivery, unit_change, lost_metadata, wrong_merge, served_tampered,
          missing_day, corrupt_file, bronze_file_deleted]


def _total(state) -> tuple:
    """(events, seconds) over all answers of questions 4 and 2."""
    return sum(r[1] for r in state[0][3]), sum(r[1] for r in state[0][1])


def run(seed: int, faults=FAULTS) -> list[dict]:
    cfg = yaml.safe_load((ROOT / "generator/scenario.yaml").read_text())
    cfg |= {"persons": 80, "activity_per_day": 14}
    rng, out = random.Random(seed), []
    with tempfile.TemporaryDirectory() as d:
        w = World(Path(d))
        generate(w.landing, w.root / "truth", cfg)
        load_folder(w.ing, w.landing)
        w.rebuild()
        backfill.backfill(w.ing.lake, MONTHS, "first")
        assert w.findings() == [], w.findings()
        for fault in rng.sample(faults, len(faults)):
            good = w.state()
            want = fault(w, rng)
            t = time.perf_counter()
            found = w.findings()
            mttd = time.perf_counter() - t
            codes = sorted({c for c, _ in found})
            t = time.perf_counter()
            once = set()
            for c, detail in found:
                if c in WHOLE and c in once:
                    continue  # one reload fixes every finding of this kind
                once.add(c)
                recover(w, c, detail)
            clean = w.findings()
            mttr = time.perf_counter() - t
            now = w.state()
            same = now == good
            if fault is missing_day:  # the recovered file holds exactly one new 60 s event
                same = _total(now) == (_total(good)[0] + 1, _total(good)[1] + 60)
            out.append({"fault": fault.__name__, "expected": want, "found": codes,
                        "diagnosed": codes == ([want] if want else []), "mttd_s": mttd,
                        "mttr_s": mttr, "clean_after": clean == [], "state_restored": same})
    return out


def main(seed: int) -> None:
    rows = run(seed)
    text = [f"# Diễn tập sự cố tự động (máy sinh, seed {seed})", "",
            "Thời gian máy, không phải thời gian người. Người viết lỗi cũng viết bộ dò.", "",
            "| Sự cố | Mong đợi | Phát hiện | Đúng | MTTD s | MTTR s | Sạch sau | Số liệu đúng sau khôi phục |",
            "|---|---|---|---|--:|--:|---|---|"]
    for r in rows:
        text.append(f"| {r['fault']} | {r['expected'] or '(tự hấp thụ)'} |"
                    f" {', '.join(r['found']) or '-'} | {r['diagnosed']} | {r['mttd_s']:.1f} |"
                    f" {r['mttr_s']:.1f} | {r['clean_after']} | {r['state_restored']} |")
    (Path(__file__).parent / "results.md").write_text("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else secrets.randbelow(10**6))
