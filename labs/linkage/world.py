"""Linkage worlds from the generator: three sources, plus the answer key for scoring only."""

import csv
import json
import random
import tempfile
from pathlib import Path

import yaml

from generator.sources import generate

SCENARIO = Path(__file__).resolve().parents[2] / "generator/scenario.yaml"
SPEC = {"crm": ("crm.student", "student_id"), "lms": ("lms.account", "lms_ref"),
        "finance": ("finance.account", "payer_ref")}


def make(seed: int, persons: int = 1500) -> tuple[list[dict], dict[tuple[str, str], str]]:
    cfg = yaml.safe_load(SCENARIO.read_text())
    cfg |= {"seed": seed, "persons": persons, "activity_per_day": 1}
    with tempfile.TemporaryDirectory() as d:
        land, key = Path(d) / "l", Path(d) / "k"
        generate(land, key, cfg)
        recs = {}
        for system, (ds, col) in SPEC.items():
            for p in sorted((land / ds).glob("*.csv")):
                with p.open(encoding="utf-8") as f:
                    for r in csv.DictReader(f):
                        recs[system, r[col]] = {**r, "system": system, "ref": r[col]}
        truth = {(s, x[s]): x["person_id"] for x in json.loads((key / "identity.json").read_text())
                 for s in SPEC if x[s]}
    return list(recs.values()), truth


def harden(recs: list[dict], seed: int, p: float = 0.4) -> list[dict]:
    """Stress variant: blank date, phone and email independently with probability p."""
    rng = random.Random(seed)
    return [{k: ("" if k in ("dob", "phone", "email") and rng.random() < p else v)
             for k, v in r.items()} for r in recs]
