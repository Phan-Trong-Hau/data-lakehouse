"""Link Silver records, record decisions in the ledger, rebuild Gold from it.

  uv run python -m identity.pipeline
"""

import json
from pathlib import Path

from identity.ledger import Ledger, Refused
from identity.splink_model import predict
from lakehouse.storage import Lake
from lakehouse.warehouse import connect, dbt, publish, set_links

ZONES = Path(__file__).parent / "thresholds.json"


def silver_records(wh: Path) -> list[dict]:
    con = connect(wh)
    try:
        cur = con.execute(
            "SELECT 'crm' AS system, student_id AS ref, full_name, dob, phone, email FROM"
            " silver.silver_student UNION ALL SELECT 'lms', lms_ref, full_name, dob, NULL, email"
            " FROM silver.silver_account UNION ALL SELECT 'finance', payer_ref, full_name, dob,"
            " phone, NULL FROM silver.silver_fin_account ORDER BY 1, 2")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        con.close()


def link_all(wh: Path, ledger: Ledger) -> dict:
    """Accept, queue or ignore each pair. The review queue is returned, not decided."""
    z = json.loads(ZONES.read_text())
    before = ledger._state()[0]
    n = {"accepted": 0, "refused": 0, "review": []}
    for a, b, p in sorted(predict(silver_records(wh)), key=lambda x: (-x[2], x[0], x[1])):
        if p >= z["accept"]:
            if tuple(sorted((a, b))) in before:
                continue
            try:
                ledger.link(a, b, "splink", "auto", p)
                n["accepted"] += 1
            except Refused:
                n["refused"] += 1
        elif p >= z["review"]:
            n["review"].append((a, b, p))
    return n


def rebuild_gold(wh: Path, ledger: Ledger, lake: Lake | None = None) -> None:
    set_links(wh, ledger.entity_links())
    dbt(wh, "build", "--select", "silver_identity_link+")
    if lake:
        publish(lake, wh)


if __name__ == "__main__":
    data = Path(__file__).resolve().parent.parent / "data"
    led = Ledger(data / "identity.db")
    r = link_all(data / "wh/warehouse.duckdb", led)
    rebuild_gold(data / "wh/warehouse.duckdb", led, Lake(data / "lake"))
    print({**r, "review": len(r["review"])})
