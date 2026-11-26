"""Metric queries -> SQL. Output is plain SELECT text meant to go through the gate like any other.

Fan-out: every fact is aggregated alone to the requested dimensions, then results are joined on
those dimensions. A metric is never computed on a join of two facts. Ratios divide two finished
aggregates; they are never averaged or summed. Semi-additive facts need exactly one snapshot day.
"""

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from sqlglot import exp

MODEL = yaml.safe_load((Path(__file__).parent / "model.yaml").read_text(encoding="utf-8"))
OPS = {"eq": exp.EQ, "ne": exp.NEQ, "lt": exp.LT, "le": exp.LTE, "gt": exp.GT, "ge": exp.GTE}


class Refused(ValueError):
    pass


@dataclass(frozen=True)
class Query:
    metrics: tuple[str, ...]
    dims: tuple[str, ...] = ()
    filters: tuple[tuple, ...] = ()  # (dim, op, value) or (dim, "in", (values...))
    order_by: str | None = None
    descending: bool = True
    limit: int | None = None
    min_group: int = 0  # hide groups with fewer distinct students

    @staticmethod
    def parse(d: dict, min_group: int = 0) -> "Query":
        if not isinstance(d, dict) or set(d) - {"metrics", "dims", "filters", "order_by",
                                                "descending", "limit"}:
            raise Refused("unknown field")
        try:
            return Query(tuple(d["metrics"]), tuple(d.get("dims") or ()),
                         tuple((f[0], f[1], tuple(f[2]) if isinstance(f[2], list) else f[2])
                               for f in d.get("filters") or ()),
                         d.get("order_by"), bool(d.get("descending", True)), d.get("limit"),
                         min_group)
        except (KeyError, TypeError, IndexError) as e:
            raise Refused("bad query") from e


@dataclass
class _Fact:
    name: str
    measures: dict[str, dict] = field(default_factory=dict)


def _dim_of(column: str) -> tuple[str, dict]:
    for name, d in MODEL["dims"].items():
        if column in d["columns"]:
            return name, d
    raise Refused(f"unknown dimension {column}")


def _lit(v):
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        raise Refused("bad value")
    return exp.Literal.string(v) if isinstance(v, str) else exp.Literal.number(v)


def compile_query(q: Query) -> str:
    if not q.metrics or len(set(q.metrics)) != len(q.metrics) or len(set(q.dims)) != len(q.dims):
        raise Refused("metrics")
    facts: dict[str, _Fact] = {}
    for m in q.metrics:
        spec = MODEL["metrics"].get(m) if isinstance(m, str) else None
        if spec is None:
            raise Refused("unknown metric")
        for part in spec.get("ratio", [m]):
            s = MODEL["metrics"][part]
            facts.setdefault(s["fact"], _Fact(s["fact"])).measures[part] = s
    subs = [_fact_sql(f, q) for f in facts.values()]
    names = [f"f{i}" for i in range(len(subs))]
    cols = []
    for d in q.dims:
        c: exp.Expression = exp.column(d, names[0])
        for n in names[1:]:
            c = exp.Coalesce(this=c, expressions=[exp.column(d, n)])
        cols.append(exp.alias_(c, d))
    where = {m: n for n, f in zip(names, facts.values()) for m in f.measures}
    for m in q.metrics:
        r = MODEL["metrics"][m].get("ratio")
        if r:
            a, b = (exp.column(x, where[x]) for x in r)
            e = exp.Case(ifs=[exp.If(this=exp.NEQ(this=b.copy(), expression=exp.Literal.number(0)),
                                     true=exp.Div(this=exp.cast(a, "DOUBLE"), expression=b))])
        else:
            e = exp.column(m, where[m])
        cols.append(exp.alias_(e, m))
    sel = exp.select(*cols).from_(subs[0].subquery(names[0]))
    for i, s in enumerate(subs[1:], 1):
        # each key is matched null-safely against the coalesced keys of all earlier facts
        conds = []
        for d in q.dims:
            left: exp.Expression = exp.column(d, names[0])
            for n in names[1:i]:
                left = exp.Coalesce(this=left, expressions=[exp.column(d, n)])
            right = exp.column(d, names[i])
            conds.append(exp.paren(exp.or_(
                exp.EQ(this=left, expression=right),
                exp.and_(exp.Is(this=left.copy(), expression=exp.Null()),
                         exp.Is(this=right.copy(), expression=exp.Null())))))
        sel = (sel.join(s.subquery(names[i]), on=exp.and_(*conds), join_type="full") if conds
               else sel.join(s.subquery(names[i]), join_type="cross"))
    if q.order_by is not None and q.order_by not in (*q.metrics, *q.dims):
        raise Refused("order_by")
    keys = []
    if q.order_by:
        keys.append(exp.Ordered(this=exp.column(q.order_by), desc=q.descending, nulls_first=False))
    keys += [exp.Ordered(this=exp.column(d), desc=False, nulls_first=False)
             for d in q.dims if d != q.order_by]
    if keys:
        sel = sel.order_by(*keys)
    if q.limit is not None:
        if isinstance(q.limit, bool) or not isinstance(q.limit, int) or not 1 <= q.limit <= 1000:
            raise Refused("limit")
        sel = sel.limit(q.limit)
    return sel.sql(dialect="duckdb")


def _fact_sql(f: _Fact, q: Query) -> exp.Select:
    spec = MODEL["facts"][f.name]
    needed = {d: _dim_of(d) for d in (*q.dims, *(x[0] for x in q.filters))}
    if spec.get("semi_additive"):
        days = [x for x in q.filters if x[0] == "day" and x[1] == "eq"]
        if len(days) != 1 and "day" not in q.dims:
            raise Refused(f"{f.name} cannot be added over time: choose one day")
    joins = {}
    for col, (name, d) in needed.items():
        if d["key"] not in spec["keys"]:
            raise Refused(f"{f.name} has no {col}")
        joins[name] = d

    def col(c):
        name, d = needed[c]
        return exp.column(d["columns"][c], name)

    out = [exp.alias_(col(d), d) for d in q.dims]
    for m, s in f.measures.items():
        out.append(exp.alias_(_agg(s), m))
    sel = exp.select(*out).from_(exp.to_table(spec["table"]).as_("f"))
    for name, d in joins.items():
        sel = sel.join(exp.to_table(d["table"]).as_(name),
                       on=exp.EQ(this=exp.column(d["key"], "f"),
                                 expression=exp.column(d["key"], name)))
    for c, op, v in q.filters:
        left = col(c)
        if c == "day":
            left = exp.cast(left, "VARCHAR")
        if op == "in":
            if not isinstance(v, tuple) or not v:
                raise Refused("in")
            sel = sel.where(exp.In(this=left, expressions=[_lit(x) for x in v]))
        elif op in OPS:
            sel = sel.where(OPS[op](this=left, expression=_lit(v)))
        else:
            raise Refused("operator")
    if q.dims:
        sel = sel.group_by(*[col(d) for d in q.dims])
    if q.min_group:
        people = exp.Count(this=exp.Distinct(expressions=[exp.column("student_key", "f")]))
        sel = sel.having(exp.GTE(this=people, expression=exp.Literal.number(q.min_group)))
    return sel


def _agg(s: dict) -> exp.Expression:
    c: exp.Expression = exp.column(s["column"], "f")
    if "where" in s:
        w, op, v = s["where"]
        c = exp.Case(ifs=[exp.If(this=OPS[op](this=exp.column(w, "f"), expression=_lit(v)),
                                 true=c)])
    match s["agg"]:
        case "sum":
            return exp.Sum(this=c)
        case "avg":
            return exp.Avg(this=c)
        case "count":
            return exp.Count(this=c)
        case "count_distinct":
            return exp.Count(this=exp.Distinct(expressions=[c]))
    raise Refused("aggregate")
