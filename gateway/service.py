"""The only way a user reaches data: identity -> decision -> cost -> gate -> suppression -> audit.

gate.py stays the security boundary and is used unchanged. Around it:
- only the tables a decision names are handed over, already masked and row-limited;
- DuckDB's own parser independently lists the tables of the rewritten SQL;
- estimated bytes and rows are checked before anything runs;
- no answer leaves unless its audit row was written.
"""

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, replace

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import sqlglot
from sqlglot import exp

from authz.audit import Audit
from authz.pdp import Decision, decide, key
from authz.store import Store, User
from lakehouse import gate
from lakehouse.gate import Access, Denied
from lakehouse.storage import Lake
from semantic.compiler import Query, Refused, compile_query

MAX_BYTES = {"admin": 2 << 28, "auditor": 2 << 28, "analyst": 2 << 28, "teacher": 1 << 28,
             "advisor": 1 << 28}
MAX_ROWS_PRODUCT = 5e9
WIDTH = {"string": 40, "large_string": 40}  # bytes per value, strings are a guess
SAFE = {"NOT_SELECT", "UNKNOWN_TABLE", "FORBIDDEN_FUNCTION", "NO_PERMISSION", "COST_LIMIT",
        "SMALL_GROUP", "TIMEOUT", "UNAUTHENTICATED", "BAD_REQUEST", "QUERY_ERROR", "UNAVAILABLE"}


class Rejected(Exception):
    def __init__(self, code: str):
        self.code = code if code in SAFE else "QUERY_ERROR"
        super().__init__(self.code)


def public_code(e: Denied) -> str:
    """Gate reasons mapped to the published list; detail stays inside."""
    s = str(e)
    if s.startswith("FORBIDDEN_NODE"):
        return "FORBIDDEN_FUNCTION"
    return {"UNKNOWN_TABLE": "UNKNOWN_TABLE", "TABLE_OPTION": "UNKNOWN_TABLE",
            "CTE_NAME": "UNKNOWN_TABLE", "TIMEOUT": "TIMEOUT", "NOT_SELECT": "NOT_SELECT",
            "PARSE": "NOT_SELECT", "TOO_LONG": "COST_LIMIT",
            "NESTED_OR_RECURSIVE_CTE": "FORBIDDEN_FUNCTION"}.get(s, "QUERY_ERROR")


@dataclass
class Result:
    query_id: str
    columns: list[str]
    rows: list[list]
    snapshot: dict[str, int]
    est_bytes: int
    sql: str


class Gateway:
    def __init__(self, lake: Lake, store: Store, audit: Audit, pepper: bytes | None = None,
                 timeout_s: float = 5):
        self.lake, self.store, self.audit, self.timeout = lake, store, audit, timeout_s
        # pseudonyms are stable for one process only unless a pepper is configured
        self.pepper = pepper or secrets.token_bytes(32)

    # -- identity -------------------------------------------------------
    def user(self, token: str | None) -> User | None:
        return self.store.user(token, time.time())

    def require(self, user: User | None, action: str) -> Decision:
        d = decide(user, action)
        if not d.allow:
            self.audit.write(user.name if user else "anonymous", "deny", d.reason, purpose=action)
            raise Rejected(d.reason)
        return d

    # -- data -----------------------------------------------------------
    def _load(self, name: str, rule: Access, d: Decision) -> tuple[pa.Table, int]:
        t = self.lake.delta(f"gold/{name}")
        ds = t.to_pyarrow_dataset()
        flt = None
        if rule.row_column:
            flt = pc.field(rule.row_column).isin(list(rule.row_values)) if rule.row_values \
                else pc.scalar(False)
        cols = list(rule.columns)
        if rule.row_column and rule.row_column not in cols:
            cols.append(rule.row_column)  # the gate filters on it again
        data = ds.to_table(columns=cols, filter=flt)
        if d.mask_keys:
            for c in ("student_key", "submission_id", "payment_id", "enrollment_id"):
                if c in data.schema.names:
                    data = data.set_column(data.schema.get_field_index(c), c,
                                           self._mask(data[c]))
        return data, t.version()

    def _mask(self, col) -> pa.Array:
        d = pc.dictionary_encode(col.combine_chunks())
        names = [None if v is None else hmac.new(self.pepper, v.encode(), hashlib.sha256)
                 .hexdigest()[:24] for v in d.dictionary.to_pylist()]
        return pa.array(names, pa.string()).take(d.indices)

    def _narrow(self, user: User, d: Decision) -> Decision:
        """A teacher sees the students currently or formerly enrolled in own courses."""
        if user.role != "teacher":
            return d
        courses = [key(c) for c in user.scope]
        ids: list[str] = []
        if courses:
            t = self.lake.delta("gold/fact_enrollment_snapshot").to_pyarrow_dataset().to_table(
                columns=["student_key"], filter=pc.field("course_key").isin(courses))
            ids = pc.unique(t["student_key"]).to_pylist()
        tables = {**d.tables, "dim_student": replace(d.tables["dim_student"],
                                                     row_values=tuple(sorted(ids)))}
        return replace(d, tables=tables)

    def estimate(self, sql: str, tables: dict[str, Access]) -> tuple[int, float]:
        """(bytes, rows product) from Delta statistics alone, before reading data.
        Counts each scanned occurrence; the product bounds a join without a useful condition."""
        tree = sqlglot.parse_one(sql, read="duckdb")
        ctes = {c.alias.lower() for c in tree.find_all(exp.CTE)}
        names = [t.name.lower() for t in tree.find_all(exp.Table) if t.name.lower() not in ctes]
        total, product = 0, 1.0
        for n in names:
            if n not in tables:
                continue
            dt = self.lake.delta(f"gold/{n}")
            rows = sum(a["num_records"] for a in
                       pa.table(dt.get_add_actions(flatten=True)).to_pylist())
            types = {f.name: str(f.type) for f in pa.schema(dt.schema().to_arrow())}
            need = {*tables[n].columns, *([tables[n].row_column] if tables[n].row_column else [])}
            total += rows * sum(_width(types[c]) for c in need)
            product *= max(rows, 1)
        joined = len(list(tree.find_all(exp.Join)))
        limited = any(j.args.get("on") or j.args.get("using") for j in tree.find_all(exp.Join))
        return total, (product if joined and not limited else 0.0)

    # -- queries --------------------------------------------------------
    def sql(self, user: User | None, sql: str, purpose: str | None = None) -> Result:
        d = self.require(user, "sql")
        return self._run(user, self._narrow(user, d), sql, purpose)

    def metric(self, user: User | None, body: dict, purpose: str | None = None,
               action: str = "metric") -> Result:
        d = self.require(user, action)
        try:
            text = compile_query(Query.parse(body, d.min_group))
        except Refused as e:
            self.audit.write(user.name, "deny", "BAD_REQUEST", purpose=purpose)
            raise Rejected("BAD_REQUEST") from e
        return self._run(user, self._narrow(user, d), text, purpose)

    def _run(self, user: User, d: Decision, sql: str, purpose: str | None) -> Result:
        digest = hashlib.sha256(sql.encode()).hexdigest()
        log = {"purpose": purpose, "sql_hash": digest}

        def deny(code: str, **kw):
            self.audit.write(user.name, "deny", code, **log, **kw)
            return Rejected(code)

        try:
            safe = gate.rewrite(sql, d.tables)
            names = _second_opinion(safe)
        except Denied as e:
            raise deny(public_code(e)) from None
        except Exception:  # noqa: BLE001 - anything unexpected while checking means no
            raise deny("QUERY_ERROR") from None
        if not names <= d.tables.keys():
            raise deny("UNKNOWN_TABLE")
        tables = _used_columns(sql, {n: d.tables[n] for n in names})
        est, product = self.estimate(sql, tables)
        if est > MAX_BYTES[user.role] or product > MAX_ROWS_PRODUCT:
            raise deny("COST_LIMIT", est_bytes=est)
        data, snapshot, actual = {}, {}, 0
        for n in sorted(names):
            data[n], snapshot[n] = self._load(n, tables[n], d)
            actual += data[n].nbytes
        try:
            out = gate.run(sql, tables, data, self.timeout)
        except Denied as e:
            raise deny(public_code(e), tables=sorted(names), est_bytes=est) from None
        except Exception:  # noqa: BLE001 - engine failures must not leak text
            raise deny("QUERY_ERROR", tables=sorted(names)) from None
        seq = self.audit.write(user.name, "allow", d.reason, tables=sorted(names),
                               snapshot=snapshot, est_bytes=est, actual_bytes=actual,
                               rows_out=out.num_rows, **log)
        return Result(f"q{seq}", out.schema.names,
                      [list(r.values()) if len(set(out.schema.names)) == len(out.schema.names)
                       else list(r) for r in _rows(out)], snapshot, est, sql)


def _used_columns(sql: str, tables: dict[str, Access]) -> dict[str, Access]:
    """Drop columns the statement never names. This only removes rights, so a mistake here makes a
    query fail, never leak. A star outside count(*) keeps everything."""
    tree = sqlglot.parse_one(sql, read="duckdb")
    if any(not isinstance(s.parent, exp.Count) for s in tree.find_all(exp.Star)) or any(
            j.args.get("method") for j in tree.find_all(exp.Join)):
        return tables
    named = {i.name.lower() for i in tree.find_all(exp.Identifier)}
    return {n: replace(a, columns=tuple(c for c in a.columns if c in named) or a.columns[:1])
            for n, a in tables.items()}


def _rows(t: pa.Table):
    if len(set(t.schema.names)) == len(t.schema.names):
        return t.to_pylist()
    return zip(*(c.to_pylist() for c in t.columns))


def _width(t: str) -> int:
    if t in WIDTH:
        return WIDTH[t]
    if t.startswith("decimal"):
        return 16
    return {"date32[day]": 4, "int32": 4, "int8": 1, "bool": 1}.get(t, 8)


def _second_opinion(safe: str) -> set[str]:
    """Base tables according to DuckDB's parser, which shares no code with sqlglot."""
    con = duckdb.connect(config={"enable_external_access": False})
    try:  # binding table functions could otherwise touch files
        return {n.lower() for n in con.get_table_names(safe)}
    finally:
        con.close()
