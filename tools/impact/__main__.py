"""uv run python -m tools.impact <base checkout> <head checkout>   -> Markdown for the PR"""

import sys
from pathlib import Path

from lakehouse import contracts
from lineage.graph import Project, compile_project, roots
from tools.impact.core import diff, markdown, reach, read_queries

base, head = Path(sys.argv[1]), Path(sys.argv[2])


def project(root: Path, strict: bool) -> Project:
    r = roots()
    for ds, doc in contracts.load_all(root / "contracts").items():
        key = f"bronze.{ds.replace('.', '_')}"
        meta = [c for c in r[key] if c.startswith("_")]
        r[key] = [*doc["columns"], *meta]
    return Project(compile_project(root / "dbt"), r, strict=strict)


a, b = project(base, True), project(head, False)
queries, role = read_queries(base / "queries")
print(markdown(reach(a, diff(a, b), queries), role))
