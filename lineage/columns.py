"""Column lineage from SQL. sqlglot only parses; scopes are resolved here.

An edge out <- table.col means col's VALUE can flow into out. Filters, join conditions, grouping,
ordering and window partitioning influence which rows exist, not the value, so they are not edges.
CASE conditions and filter clauses inside an aggregate do shape the value and are edges.
Anything that cannot be resolved raises Unresolved; a guess would be worse than no answer.
"""

import sqlglot
from sqlglot import exp

Schema = dict[str, list[str]]  # table -> columns
Src = frozenset[str]  # {"table.col"}
Rel = dict[str, Src]  # ordered output columns


class Unresolved(ValueError):
    pass


def lineage(sql: str, schema: Schema) -> dict[str, set[str]]:
    tree = sqlglot.parse_one(sql, read="duckdb")
    if isinstance(tree, exp.Create):
        tree = tree.expression
    low = {t.lower(): [c.lower() for c in cols] for t, cols in schema.items()}
    return {c: set(s) for c, s in _Resolver(low).query(tree, {}, None).items()}


class Scope:
    """Visible relations by alias; `using` holds columns merged by a USING join."""

    def __init__(self, parent: "Scope | None"):
        self.rels: dict[str, Rel] = {}
        self.using: dict[str, Src] = {}
        self.lateral: Rel = {}  # select aliases usable later in the same select
        self.hidden: set[tuple[str, str]] = set()  # right side of USING, dropped from *
        self.parent = parent

    def find(self, name: str, table: str | None, strict: bool = True) -> Src:
        if table:
            if table in self.rels:
                if name not in self.rels[table]:
                    raise Unresolved(f"{table}.{name}")
                return self.rels[table][name]
        elif name in self.using:
            return self.using[name]
        else:
            hits = [r[name] for r in self.rels.values() if name in r]
            if len(hits) > 1:
                raise Unresolved(f"ambiguous {name}")
            if hits:
                return hits[0]
            if name in self.lateral:
                return self.lateral[name]
            if name in self.rels:  # whole-row reference, e.g. unnest alias
                return frozenset().union(*self.rels[name].values())
        if self.parent:
            return self.parent.find(name, table)
        raise Unresolved(f"{table + '.' if table else ''}{name}")


class _Resolver:
    def __init__(self, schema: Schema):
        self.schema = schema

    def query(self, q: exp.Expression, ctes: dict[str, Rel], outer: Scope | None) -> Rel:
        ctes = dict(ctes)
        with_ = q.args.get("with_") or q.args.get("with")
        if with_:
            for c in with_.expressions:
                ctes[c.alias.lower()] = self._cte(c, ctes, outer, bool(with_.args.get("recursive")))
        if isinstance(q, (exp.Subquery, exp.Paren)):
            return self.query(q.this, ctes, outer)
        if isinstance(q, exp.SetOperation):
            return self._set(q, ctes, outer)
        if isinstance(q, exp.Select):
            return self._select(q, ctes, outer)
        if isinstance(q, exp.Values):
            width = len(q.expressions[0].expressions)
            return {f"col{i}": frozenset() for i in range(width)}
        raise Unresolved(type(q).__name__)

    def _cte(self, c: exp.CTE, ctes, outer, recursive: bool) -> Rel:
        names = [x.name.lower() for x in (c.args["alias"].columns or [])]
        body, name = c.this, c.alias.lower()
        if recursive and isinstance(body, exp.Union):
            rel = _rename(self.query(body.this, ctes, outer), names)
            while True:  # sources only grow, so this stops
                step = self.query(body.expression, {**ctes, name: rel}, outer)
                new = {k: rel[k] | s for k, s in zip(rel, step.values())}
                if new == rel:
                    return rel
                rel = new
        return _rename(self.query(body, ctes, outer), names)

    def _set(self, q: exp.SetOperation, ctes, outer) -> Rel:
        left = self.query(q.this, ctes, outer)
        right = self.query(q.expression, ctes, outer)
        if q.args.get("by_name"):
            return {k: left.get(k, frozenset()) | right.get(k, frozenset())
                    for k in [*left, *(x for x in right if x not in left)]}
        if len(left) != len(right):
            raise Unresolved("set operation width")
        if isinstance(q, (exp.Except, exp.Intersect)):
            return left  # values come from the left side only
        return {k: a | b for (k, a), b in zip(left.items(), right.values())}

    def _select(self, q: exp.Select, ctes, outer) -> Rel:
        scope = Scope(outer)
        from_ = q.args.get("from_") or q.args.get("from")
        if from_:
            self._add(scope, from_.this, ctes)
        for j in q.args.get("joins") or []:
            self._join(scope, j, ctes)
        for lat in q.args.get("laterals") or []:
            self._add(scope, lat, ctes)
        out: list[tuple[str, Src]] = []
        for i, e in enumerate(q.expressions):
            star = _star(e)
            if star is not None:
                out += self._expand(scope, e, star, ctes)
                continue
            src = self._expr(e, scope, ctes)
            name = (e.alias_or_name or e.sql(dialect="duckdb")).lower() or f"col{i}"
            out.append((name, src))
            if isinstance(e, exp.Alias):
                scope.lateral[name] = src
        rel: Rel = {}
        for name, src in out:
            k, n = name, 1
            while k in rel:
                k, n = f"{name}_{n}", n + 1
            rel[k] = src
        return rel

    def _add(self, scope: Scope, node: exp.Expression, ctes) -> tuple[str, Rel]:
        a = node.args.get("alias")
        cols = [x.name.lower() for x in (a.columns if a and isinstance(a, exp.TableAlias) else [])]
        if isinstance(node, exp.Lateral):
            inner = node.this
            rel = (self.query(inner, ctes, scope) if isinstance(inner, (exp.Subquery, exp.Select))
                   else {"unnest": self._expr(inner, scope, ctes)})
        elif isinstance(node, exp.Unnest):
            src = frozenset().union(*(self._expr(x, scope, ctes) for x in node.expressions))
            rel = {"unnest": src}
        elif isinstance(node, exp.Table) and not isinstance(node.this, exp.Identifier):
            src = self._expr(node.this, scope, ctes)  # table function: known only by its aliases
            if not cols:
                raise Unresolved("table function without column names")
            rel = dict.fromkeys(cols, src)
        elif isinstance(node, exp.Table):
            name = node.name.lower()
            full = f"{node.db.lower()}.{name}" if node.db else name
            if not node.db and name in ctes:
                rel = dict(ctes[name])
            elif full in self.schema:
                rel = {c: frozenset({f"{full}.{c}"}) for c in self.schema[full]}
            else:
                raise Unresolved(f"table {full}")
            if node.args.get("pivots"):
                raise Unresolved("pivot")
        elif isinstance(node, (exp.Subquery, exp.Values)):
            rel = self.query(node, ctes, scope.parent)
        else:
            raise Unresolved(type(node).__name__)
        alias = (node.alias_or_name or f"_{len(scope.rels)}").lower()
        rel = _rename(rel, cols)
        scope.rels[alias] = rel
        # `UNNEST(x) AS t(v)`: both t.v and, in DuckDB, t itself
        for sub in node.args.get("joins") or []:
            self._join(scope, sub, ctes)
        return alias, rel

    def _join(self, scope: Scope, j: exp.Join, ctes) -> None:
        before = list(scope.rels)
        side_only = (j.args.get("kind") or j.args.get("side") or "").upper() in ("SEMI", "ANTI")
        alias, rel = self._add(scope, j.this, ctes)
        using = [x.name.lower() for x in j.args.get("using") or []]
        if (j.args.get("method") or "").upper() == "NATURAL":
            using = [c for c in rel if any(c in scope.rels[b] for b in before)]
        for c in using:
            left = scope.using.get(c)
            if left is None:
                left = next(scope.rels[b][c] for b in before if c in scope.rels[b])
            side = (j.args.get("side") or "").upper()
            right = rel[c]
            scope.using[c] = (right if side == "RIGHT" else left | right if side == "FULL"
                              else left)
            scope.hidden.add((alias, c))
        if side_only:
            scope.hidden |= {(alias, c) for c in rel}

    def _expand(self, scope: Scope, e, star: exp.Star, ctes) -> list[tuple[str, Src]]:
        table = e.table.lower() if isinstance(e, exp.Column) and e.table else None
        drop = {x.name.lower() for x in _listarg(star, "except_", "except")}
        swap = {x.alias.lower(): x for x in _listarg(star, "replace")}
        ren = {x.this.name.lower(): x.alias.lower() for x in _listarg(star, "rename")}
        if table and table not in scope.rels:
            raise Unresolved(f"{table}.*")
        out = []
        for alias, rel in scope.rels.items():
            if table and alias != table:
                continue
            for c, src in rel.items():
                if c in drop or (not table and (alias, c) in scope.hidden):
                    continue
                if c in swap:
                    src = self._expr(swap[c].this, scope, ctes)
                elif not table and c in scope.using:
                    src = scope.using[c]
                out.append((ren.get(c, c), src))
        return out

    def _expr(self, e: exp.Expression, scope: Scope, ctes) -> Src:
        if isinstance(e, exp.Column):
            return scope.find(e.name.lower(), e.table.lower() or None)
        if isinstance(e, (exp.Select, exp.SetOperation)) or (
                isinstance(e, exp.Subquery) and isinstance(e.this, exp.Query)):
            rel = self.query(e, ctes, scope)
            return frozenset().union(*rel.values()) if rel else frozenset()
        if isinstance(e, exp.Exists):
            return frozenset()  # row existence, not a value
        if isinstance(e, exp.In) and e.args.get("query"):
            return self._expr(e.this, scope, ctes)
        if isinstance(e, exp.Window):
            return self._expr(e.this, scope, ctes)  # partition and order do not carry values
        if isinstance(e, exp.Star):
            return frozenset()  # count(*)
        if isinstance(e, (exp.Order, exp.WithinGroup)) and isinstance(e, exp.Order):
            return self._expr(e.this, scope, ctes) if e.this else frozenset()
        if isinstance(e, exp.Lambda):
            inner = Scope(scope)
            inner.rels["_lambda"] = {p.name.lower(): frozenset() for p in e.expressions}
            return self._expr(e.this, inner, ctes)
        out: set[str] = set()
        for child in e.iter_expressions():
            out |= self._expr(child, scope, ctes)
        return frozenset(out)


def _rename(rel: Rel, names: list[str]) -> Rel:
    if not names:
        return rel
    if len(names) > len(rel):
        raise Unresolved("too many column names")
    keys = list(rel)
    return dict(zip(names + keys[len(names):], rel.values()))


def _star(e) -> exp.Star | None:
    if isinstance(e, exp.Star):
        return e
    if isinstance(e, exp.Column) and isinstance(e.this, exp.Star):
        return e.this
    return None


def _listarg(node, *names) -> list:
    for n in names:
        if node.args.get(n):
            return node.args[n]
    return []
