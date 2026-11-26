import json
import shutil
from pathlib import Path

import pytest
import yaml

from generator.sources import generate
from lakehouse.ingest import Ingestor
from lakehouse.load import load_folder
from lakehouse.storage import Lake
from lakehouse.warehouse import build, dbt, publish, set_links

SCENARIO = yaml.safe_load(
    (Path(__file__).parent.parent / "generator/scenario.yaml").read_text())
SMALL = {**SCENARIO, "persons": 120, "activity_per_day": 12}


@pytest.fixture(scope="session")
def world(tmp_path_factory):
    """A small university ingested and built once; tests must not change it."""
    root = tmp_path_factory.mktemp("world")
    generate(root / "landing", root / "truth", SMALL)
    ing = Ingestor(root / "lake")
    total = load_folder(ing, root / "landing")
    wh = root / "wh" / "warehouse.duckdb"
    build(ing.lake, wh)
    return {"root": root, "ing": ing, "lake": ing.lake, "wh": wh, "total": total,
            "landing": root / "landing", "truth": root / "truth"}


@pytest.fixture(scope="session")
def linked(world, tmp_path_factory):
    """The same university with identities joined. Links come from the answer key on purpose:
    these tests are about access and metrics, not about linkage quality."""
    root = tmp_path_factory.mktemp("linked")
    wh = root / "wh/w.duckdb"
    wh.parent.mkdir()
    shutil.copy(world["wh"], wh)
    people = json.loads((world["truth"] / "identity.json").read_text())
    set_links(wh, [(s, p[s], f"P{i:04}") for i, p in enumerate(people)
                   for s in ("crm", "lms", "finance") if p[s]])
    dbt(wh, "build", "--select", "silver_identity_link+")
    lake = Lake(root / "lake")
    publish(lake, wh)
    return {**world, "root": root, "lake": lake, "wh": wh}
