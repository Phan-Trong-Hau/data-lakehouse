import json
import secrets
import shutil
import sqlite3

import pytest
from deltalake import DeltaTable

from authz.audit import Audit
from generator.sources import generate
from identity.ledger import Ledger
from lakehouse import backfill
from lakehouse.ingest import Ingestor
from lakehouse.load import load_folder
from lakehouse.storage import Lake
from lakehouse.warehouse import build, connect, set_links
from privacy.erase import Register, erase, identifiers, scan
from quality.run import check_month
from stream.consumer import Message, Sink
from tests.conftest import SMALL
from tests.test_stream import TOPIC, env


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("home")
    generate(h / "landing", h / "truth", {**SMALL, "persons": 40, "activity_per_day": 6})
    for p in sorted((h / "landing/lms.activity").glob("*.csv")):  # two months are enough
        if p.stem >= "2024-03":
            p.unlink()
    man = json.loads((h / "landing/manifest.json").read_text())
    man["files"] = {k: v for k, v in man["files"].items() if (h / "landing" / k).exists()}
    (h / "landing/manifest.json").write_text(json.dumps(man))
    ing = Ingestor(h / "lake")
    load_folder(ing, h / "landing")
    build(ing.lake, h / "wh/warehouse.duckdb")
    people = json.loads((h / "truth/identity.json").read_text())
    led = Ledger(h / "identity.db")
    for p in people:
        for s in ("lms", "finance"):
            if p["crm"] and p[s]:
                led.link(("crm", p["crm"]), (s, p[s]), "splink", "auto")
    set_links(h / "wh/warehouse.duckdb", led.entity_links())
    build(ing.lake, h / "wh/warehouse.duckdb")
    backfill.backfill(ing.lake, ["2024-01", "2024-02"], "first")
    check_month(h / "wh/warehouse.duckdb", ing.lake, "2024-01")
    sink = Sink(ing.lake, "stream/student", TOPIC)
    refs = [p["crm"] for p in people if p["crm"]]
    sink.apply([Message(TOPIC, 0, i, r, env("c", r, i + 1)) for i, r in enumerate(refs)])
    con = connect(h / "wh/warehouse.duckdb")
    who = con.execute("SELECT l.entity_id FROM identity.link l JOIN silver.silver_activity a ON"
                      " l.ref = a.student_ref WHERE l.entity_id IN (SELECT entity_id FROM"
                      " identity.link GROUP BY 1 HAVING count(*) = 3) GROUP BY 1 ORDER BY count(*)"
                      " DESC, 1 LIMIT 1").fetchone()[0]
    con.close()
    (h / "backups/b1").mkdir(parents=True)
    shutil.copy(h / "wh/warehouse.duckdb", h / "backups/b1/warehouse.duckdb")
    return h, who


def test_delete_plus_vacuum_alone_leaves_identifiers_in_the_log(home, tmp_path):
    """Why erase() rebuilds tables: this is the method it replaced."""
    h, who = home
    refs, _ = identifiers(h, who)
    ref = next(r for s, r in refs if s == "crm")
    shutil.copytree(h / "lake/bronze/crm.student", tmp_path / "x/lake/bronze/crm.student")
    t = DeltaTable(str(tmp_path / "x/lake/bronze/crm.student"))
    # one row per file, so the statistics hold the value itself
    t.delete(f"student_id <> '{ref}'")
    t.delete(f"student_id = '{ref}'")
    t.vacuum(retention_hours=0, dry_run=False, enforce_retention_duration=False)
    left = scan(tmp_path / "x", {ref})
    assert left.get("lake/bronze (log)", 0) > 0
    assert DeltaTable(str(tmp_path / "x/lake/bronze/crm.student")).to_pyarrow_table().num_rows == 0


def test_erasure_leaves_nothing_anywhere_and_stays_gone(home, tmp_path):
    h, who = home
    refs, needles = identifiers(h, who)
    before = scan(h, needles)
    areas = {a.split(" ")[0] for a in before}
    assert {"landing", "lake/landing", "lake/bronze", "lake/silver", "lake/gold", "lake/serving",
            "lake/stream", "wh", "identity.db", "backups"} <= areas, before
    assert any(a.endswith("(log)") for a in before)
    originals = {p: p.read_bytes() for p in (h / "landing").rglob("*.csv")}
    con = connect(h / "wh/warehouse.duckdb")
    others = con.execute("SELECT count(*), sum(seconds) FROM gold.student_360 WHERE entity_id <> ?",
                         [who]).fetchone()
    con.close()
    reg = Register(h / "erasure.db", secrets.token_bytes(32))
    audit = Audit(h / "audit.db")
    out = erase(h, who, "u-privacy", "yêu cầu của chủ thể", reg, audit)
    assert out["remaining"] == {}
    assert scan(h, needles) == {}
    # everyone else is untouched
    con = connect(h / "wh/warehouse.duckdb")
    assert con.execute("SELECT count(*), sum(seconds) FROM gold.student_360").fetchone() == others
    con.close()
    ing = Ingestor(h / "lake", redact=reg.redact)
    assert all(b["unexplained"] == 0 for b in ing.reconcile("lms.activity"))
    # the stream position survived, and a later event about the person is ignored
    sink = Sink(Lake(h / "lake"), "stream/student", TOPIC, erased=reg.has)
    pos = sink.position(0)
    assert pos > 0
    crm = next(r for s, r in refs if s == "crm")
    sink.apply([Message(TOPIC, 0, pos, crm, env("u", crm, 10**6)),
                Message(TOPIC, 0, pos + 1, json.dumps({"student_id": crm}), "{broken"),
                Message(TOPIC, 0, pos + 2, None, env("x", crm, 10**6))])
    # redelivery of the original files changes nothing
    n = ing.lake.read("bronze/lms.activity").num_rows
    for p, data in originals.items():
        f = tmp_path / "again.csv"
        f.write_bytes(data)
        assert ing.ingest(p.parent.name, f)["reused"]
    assert ing.lake.read("bronze/lms.activity").num_rows == n
    assert scan(h, needles) == {}
    # the register itself holds no identifiers, and the audit says what happened
    assert not any(x.encode() in reg.path.read_bytes() for x in needles)
    assert audit.page()[-1]["reason"] == "erasure_verified" and audit.verify()
    with pytest.raises(LookupError):
        identifiers(h, who)


def test_scanner_sees_compressed_values(tmp_path):
    import duckdb
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(pa.table({"a": ["needle-12345"] * 1000}), tmp_path / "x.parquet",
                   compression="zstd", write_statistics=False)
    con = duckdb.connect(str(tmp_path / "y.duckdb"))
    con.execute("CREATE TABLE t AS SELECT 'needle-' || 12345 AS a FROM range(5000)")
    con.close()
    db = sqlite3.connect(tmp_path / "z.db")
    db.execute("CREATE TABLE t(a)")
    db.execute("INSERT INTO t VALUES ('needle-12345')")
    db.commit()
    db.close()
    assert set(scan(tmp_path, {"needle-12345"})) == {"x.parquet (data)", "y.duckdb (data)",
                                                     "z.db (data)"}
