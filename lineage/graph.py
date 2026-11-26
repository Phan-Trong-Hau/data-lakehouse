"""Static column graph of the dbt project, from compiled SQL."""

import json
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import sqlglot
from sqlglot import exp

from lakehouse import contracts
from lakehouse.ingest import META
from lakehouse.warehouse import DBT, dbt
from lineage.columns import lineage


@dataclass
class Project:
    sql: dict[str, str]  # "silver.silver_activity" -> compiled select
    roots: dict[str, list[str]]  # sources and seeds -> columns
    edges: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    schema: dict[str, list[str]] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    strict: bool = True  # False: keep going and record models that cannot be resolved
    errors: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        self.schema = dict(self.roots)
        todo = {m: tables(s) & self.sql.keys() for m, s in self.sql.items()}
        while todo:
            ready = sorted(m for m, d in todo.items() if d <= set(self.order))
            if not ready:
                raise ValueError("cycle or missing model")
            for m in ready:
                try:
                    self.edges[m] = lineage(self.sql[m], self.schema)
                except Exception as e:
                    if self.strict:
                        raise
                    self.errors[m], self.edges[m] = str(e), {}
                self.schema[m] = list(self.edges[m])
                self.order.append(m)
                del todo[m]

    def downstream(self) -> dict[str, set[str]]:
        out = defaultdict(set)
        for m, cols in self.edges.items():
            for c, srcs in cols.items():
                for s in srcs:
                    out[s].add(f"{m}.{c}")
        return out


def tables(sql: str) -> set[str]:
    tree = sqlglot.parse_one(sql, read="duckdb")
    return {f"{t.db.lower()}.{t.name.lower()}" for t in tree.find_all(exp.Table) if t.db}


def roots() -> dict[str, list[str]]:
    meta = [c for c, _ in META] + ["_load_seq"]
    out = {f"bronze.{d.replace('.', '_')}": [*doc["columns"], *meta]
           for d, doc in contracts.load_all().items()}
    out["identity.link"] = ["system", "ref", "entity_id"]
    for p in (DBT / "seeds").glob("*.csv"):
        out[f"silver.{p.stem}"] = p.read_text(encoding="utf-8").splitlines()[0].split(",")
    return out


def compile_project(project: Path = DBT) -> dict[str, str]:
    """dbt compile against an empty warehouse; nothing is built."""
    with tempfile.TemporaryDirectory() as d:
        dbt(Path(d) / "empty.duckdb", "compile", "--no-introspect", project=project)
        manifest = json.loads((Path(d) / "dbt/target/manifest.json").read_text())
    return {f"{n['schema']}.{n['name']}": n["compiled_code"] for n in manifest["nodes"].values()
            if n["resource_type"] == "model"}


def load(project: Path = DBT) -> Project:
    return Project(compile_project(project), roots())
