"""What does a change reach? Column by column where possible, so that not everything is affected.

A change to an output column's expression follows value edges, plus any place where a child uses
that column to pick or match rows (then the child's rows change). A change to FROM, WHERE, joins,
grouping or a CTE changes rows: every column of the model, and every model that reads it.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import sqlglot
from sqlglot import exp

from lineage.columns import lineage
from lineage.graph import Project, tables

LEVEL = {"Kiểm toán": 3, "Giảng viên": 2, "Cố vấn": 2, "Analyst": 2, "Data Admin": 1}
ROWS = "*"


@dataclass
class Change:
    columns: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # model -> cols
    removed: set[str] = field(default_factory=set)  # "model.col" that consumers may still read
    broken_models: dict[str, str] = field(default_factory=dict)

    def merge_rows(self, model: str) -> None:
        self.columns[model].add(ROWS)


def _tree(sql: str) -> exp.Expression:
    return sqlglot.parse_one(sql, read="duckdb")


def _norm(e) -> str:
    return e.sql(dialect="duckdb", comments=False, normalize=True) if e is not None else ""


def _arms(t: exp.Expression) -> list[exp.Select]:
    """Branches of a UNION ALL tree; any other shape is one branch."""
    if isinstance(t, exp.Union) and not t.args.get("distinct"):
        return _arms(t.this) + _arms(t.expression)
    return [t]


def _skeleton(sql: str) -> str:
    """Everything except the outermost projection lists."""
    out = []
    root = _tree(sql)
    for t in _arms(root):
        if isinstance(t, exp.Select):
            g, keys = t.args.get("group"), ""
            if g is not None and g.args.get("all"):  # GROUP BY ALL depends on the projection
                keys = ",".join(sorted(_norm(e) for e in t.expressions if not e.find(exp.AggFunc)))
            t = t.copy()
            t.set("expressions", [])
            out.append(_norm(t) + "|" + keys)
        else:
            out.append(_norm(t))
    with_ = root.args.get("with_") or root.args.get("with")
    by_name = [bool(u.args.get("by_name")) for u in root.find_all(exp.Union)]
    return f"{out}{_norm(with_)}{by_name}"


def _columns(sql: str, schema) -> dict[str, str]:
    """Output column -> normalised expressions of every branch; '' when it comes from a star."""
    root = _tree(sql)
    names = list(lineage(sql, schema))
    out = dict.fromkeys(names, "")
    by_name = any(u.args.get("by_name") for u in root.find_all(exp.Union))
    for t in _arms(root):
        if not isinstance(t, exp.Select):
            continue
        for i, e in enumerate(t.expressions):
            name = (e.alias_or_name or _norm(e)).lower()
            if t is not _arms(root)[0] and not by_name and i < len(names):
                name = names[i]
            if name in out:
                out[name] += _norm(e.this if isinstance(e, exp.Alias) else e) + ";"
    return out


def diff(base: Project, head: Project) -> Change:
    c = Change()
    for t in base.roots.keys() | head.roots.keys():
        a, b = set(base.roots.get(t, [])), set(head.roots.get(t, []))
        c.removed |= {f"{t}.{x}" for x in a - b}
        if a - b:
            c.columns[t] |= a - b
    for m in base.sql.keys() | head.sql.keys():
        if m not in head.sql:
            c.removed |= {f"{m}.{x}" for x in base.schema[m]}
            c.merge_rows(m)
        elif m in head.errors:
            # changed here, or broken by a parent; only the first is a change of this model
            if _norm(_tree(base.sql[m])) != _norm(_tree(head.sql[m])):
                c.merge_rows(m)
            c.broken_models[m] = head.errors[m]
        elif m not in base.sql:
            c.columns[m]  # new model: nothing depended on it
        else:
            a, b = _columns(base.sql[m], base.schema), _columns(head.sql[m], head.schema)
            c.removed |= {f"{m}.{x}" for x in a.keys() - b.keys()}
            c.columns[m] |= {x for x in a.keys() & b.keys() if a[x] != b[x]} | (a.keys() - b.keys())
            if _skeleton(base.sql[m]) != _skeleton(head.sql[m]):
                c.merge_rows(m)
            if not c.columns[m]:
                del c.columns[m]
    return c


def uses(sql: str, parent_cols: dict[str, set[str]]) -> dict[str, set[str]]:
    """Columns of each parent used outside projections (join, filter, group, order, window).
    Matching is by name, so it can only over-report. A projection inside a CTE is followed as a
    value, not counted as a use."""
    out = defaultdict(set)
    for col in _tree(sql).find_all(exp.Column):
        node, parent, use = col, col.parent, False
        while parent is not None and not isinstance(parent, exp.Select):
            if isinstance(parent, (exp.Where, exp.Join, exp.Group, exp.Having, exp.Order,
                                   exp.Qualify, exp.Window, exp.Distinct)):
                use = True
            node, parent = parent, parent.parent
        if parent is not None and node.arg_key != "expressions":
            use = True
        if use:
            for p, cols in parent_cols.items():
                if col.name.lower() in cols:
                    out[p].add(col.name.lower())
    tree = _tree(sql)
    for j in tree.find_all(exp.Join):
        for u in j.args.get("using") or []:
            for p, cols in parent_cols.items():
                if u.name.lower() in cols:
                    out[p].add(u.name.lower())
    for s in tree.find_all(exp.Select):  # GROUP BY ALL groups by plain projections
        g = s.args.get("group")
        if g is not None and g.args.get("all"):
            for e in s.expressions:
                if not e.find(exp.AggFunc):
                    for col in e.find_all(exp.Column):
                        for p, cols in parent_cols.items():
                            if col.name.lower() in cols:
                                out[p].add(col.name.lower())
    return out


def reach(p: Project, change: Change, queries: dict[str, str]) -> dict:
    """Affected columns per model and affected queries, walking `p` (the base project)."""
    hit: dict[str, set[str]] = {m: set(c) for m, c in change.columns.items()}

    def touched(name: str, sql: str) -> set[str]:
        parents = {t: set(p.schema[t]) for t in tables(sql) if t in p.schema}
        used, out = uses(sql, parents), set()
        for t in parents:
            bad = hit.get(t, set())
            if ROWS in bad or bad & used.get(t, set()):
                out.add(ROWS)
        for c, srcs in (p.edges[name] if name in p.edges else lineage(sql, p.schema)).items():
            if any(s.rsplit(".", 1)[1] in hit.get(s.rsplit(".", 1)[0], set()) for s in srcs):
                out.add(c)
        return out

    for m in p.order:
        new = touched(m, p.sql[m])
        if new:
            hit.setdefault(m, set()).update(new)
    bad_q = {q: touched(q, s) for q, s in queries.items()}
    broken = {}
    for q, s in queries.items():
        cols = {c for t in tables(s) if t in p.schema for c in p.schema[t]}
        names = {x.name.lower() for x in _tree(s).find_all(exp.Column)} & cols
        gone = {r for r in change.removed if r.rsplit(".", 1)[0] in tables(s)
                and r.rsplit(".", 1)[1] in names}
        if gone:
            broken[q] = sorted(gone)
    return {"models": {m: sorted(c) for m, c in sorted(hit.items())},
            "queries": {q: sorted(c) for q, c in bad_q.items() if c}, "broken": broken,
            "broken_models": change.broken_models}


def read_queries(folder: Path) -> tuple[dict[str, str], dict[str, str]]:
    sql, role = {}, {}
    for f in sorted(folder.glob("q*.sql")):
        sql[f.stem] = f.read_text(encoding="utf-8")
        role[f.stem] = re.match(r"-- ([^:]+):", sql[f.stem]).group(1)
    return sql, role


def severity(result: dict, role: dict[str, str]) -> str:
    """By who is affected: broken query > audit/teaching/advising numbers > operations > nobody."""
    if result["broken"] or result["broken_models"]:
        return "CAO (gãy)"
    top = max((LEVEL.get(role[q], 3) for q in result["queries"]), default=0)
    return {3: "CAO", 2: "VỪA", 1: "THẤP", 0: "KHÔNG CÓ NGƯỜI DÙNG"}[top]


def markdown(result: dict, role: dict[str, str]) -> str:
    """No SQL text and no data, only names: the comment is posted to a pull request."""
    out = [f"### Tác động: {severity(result, role)}", "", "| Bảng | Cột |", "|---|---|"]
    out += [f"| {m} | {'mọi dòng' if ROWS in c else ', '.join(c)} |"
            for m, c in result["models"].items()] or ["| (không) | |"]
    out += [f"| {m} | **không biên dịch được**: {e} |" for m, e in result["broken_models"].items()]
    out += ["", "| Câu hỏi | Vai trò | Trạng thái |", "|---|---|---|"]
    out += [f"| {q} | {role[q]} | {'GÃY: ' + ', '.join(result['broken'][q]) if q in result['broken'] else 'số có thể đổi'} |"
            for q in sorted({*result["queries"], *result["broken"]})] or ["| (không) | | |"]
    return "\n".join(out) + "\n"
