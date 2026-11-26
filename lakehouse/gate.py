"""SQL gate: allowlisted AST, row/column rewrite, locked-down execution. Fails closed."""

import threading
from dataclasses import dataclass

import duckdb
import pyarrow as pa
import sqlglot
from sqlglot import exp

NODES = {
    exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery, exp.With, exp.CTE,
    exp.TableAlias, exp.From, exp.Join, exp.Table, exp.Identifier, exp.Column, exp.Star,
    exp.Alias, exp.Literal, exp.Null, exp.Boolean, exp.Where, exp.Group, exp.Having, exp.Order,
    exp.Ordered, exp.Limit, exp.Offset, exp.Distinct, exp.And, exp.Or, exp.Not, exp.Paren,
    exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is, exp.In, exp.Between, exp.Like,
    exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Neg, exp.Case, exp.If, exp.Cast, exp.DataType,
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Round, exp.Coalesce, exp.Exists,
}


class Denied(Exception):
    pass


@dataclass(frozen=True)
class Access:
    """columns allowed on a table; optional row filter `column IN values`."""

    columns: tuple[str, ...]
    row_column: str | None = None
    row_values: tuple[str, ...] = ()


def rewrite(sql: str, policy: dict[str, Access], max_rows: int = 1000) -> str:
    if len(sql) > 10_000:
        raise Denied("TOO_LONG")
    try:
        stmts = sqlglot.parse(sql, read="duckdb")
    except Exception as e:
        raise Denied("PARSE") from e
    if len(stmts) != 1 or not isinstance(stmts[0], (exp.Select, exp.SetOperation)):
        raise Denied("NOT_SELECT")
    root = stmts[0]
    for node in root.walk():
        if type(node) not in NODES:
            raise Denied(f"FORBIDDEN_NODE:{type(node).__name__}")
        if isinstance(node, exp.With) and (node.parent is not root or node.args.get("recursive")):
            raise Denied("NESTED_OR_RECURSIVE_CTE")
    with_ = root.args.get("with_") or root.args.get("with")
    ctes = list(with_.expressions) if with_ else []
    names = [c.alias.lower() for c in ctes]
    if len(set(names)) != len(names) or set(names) & set(policy):
        raise Denied("CTE_NAME")
    for table in list(root.find_all(exp.Table)):
        if not isinstance(table.this, exp.Identifier) or table.args.get("db"):
            raise Denied("UNKNOWN_TABLE")
        # only these table args are understood; anything else (samples, time travel...) is refused
        if any(v for k, v in table.args.items() if k not in ("this", "alias")):
            raise Denied("TABLE_OPTION")
        name = table.name.lower()
        owner = table.find_ancestor(exp.CTE)
        visible = names if owner is None else names[: ctes.index(owner)]
        if name in visible:
            continue
        rule = policy.get(name)
        if rule is None or not rule.columns:
            raise Denied("UNKNOWN_TABLE")
        sub = exp.select(*[exp.column(c, quoted=True) for c in rule.columns]).from_(
            exp.to_table(name)
        )
        if rule.row_column:
            col = exp.column(rule.row_column, quoted=True)
            vals = [exp.Literal.string(v) for v in rule.row_values]
            sub = sub.where(exp.In(this=col, expressions=vals) if vals else exp.false())
        table.replace(sub.subquery(table.alias or name))
    body = root.sql(dialect="duckdb")
    return f"SELECT * FROM ({body}) AS q LIMIT {int(max_rows)}"


def run(sql: str, policy: dict[str, Access], tables: dict[str, pa.Table],
        timeout_s: float = 5) -> pa.Table:
    safe = rewrite(sql, policy)
    con = duckdb.connect(config={"memory_limit": "512MB", "threads": 2})
    try:
        for name, t in tables.items():
            con.register("_src", t)
            con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _src')
            con.unregister("_src")
        for s in ("python_enable_replacements=false", "enable_external_access=false",
                  "lock_configuration=true"):
            con.execute(f"SET {s}")
        timer = threading.Timer(timeout_s, con.interrupt)
        timer.start()
        try:
            return con.execute(safe).to_arrow_table()
        except duckdb.InterruptException as e:
            raise Denied("TIMEOUT") from e
        except duckdb.Error as e:
            raise Denied("QUERY_ERROR") from e  # engine text may reveal hidden data
        finally:
            timer.cancel()
    finally:
        con.close()
