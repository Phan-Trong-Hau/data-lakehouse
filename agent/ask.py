"""Bounded agent: plan -> check -> run with the ASKER's rights -> render. At most 3 plans.

- The model only chooses names from the semantic layer. It never writes SQL or numbers.
- The query goes through Gateway.metric as the asker; the agent has no rights of its own.
- Every number in the answer is copied from a result cell and carries its query id.
- Errors fed back to the model are fixed codes, never data.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from agent import prompt
from agent.llm import LlmError, chat
from authz.store import User
from gateway.service import Gateway, Rejected, Result
from semantic.compiler import MODEL

MAX_PLANS = 3
INT_DIMS = {"month", "weekday"}


class BadPlan(ValueError):
    pass


def to_body(plan: dict) -> dict:
    """Model output -> metric query. Strict: unknown shapes are refused, not repaired."""
    if plan.get("action") not in ("answer", "clarify", "refuse"):
        raise BadPlan("action")
    body: dict = {"metrics": plan.get("metrics") or [], "dims": plan.get("dims") or []}
    if not all(isinstance(x, str) for x in [*body["metrics"], *body["dims"]]):
        raise BadPlan("names")
    body["dims"] = list(dict.fromkeys(body["dims"]))
    body["metrics"] = list(dict.fromkeys(body["metrics"]))
    filters = []
    for f in plan.get("filters") or []:
        if not isinstance(f, dict) or set(f) != {"dim", "op", "value"}:
            raise BadPlan("filter")
        v = f["value"]
        if f["dim"] in INT_DIMS:
            try:
                v = [int(x) for x in v] if isinstance(v, list) else int(v)
            except (TypeError, ValueError):
                raise BadPlan("number expected") from None
        elif isinstance(v, (int, float)):
            v = str(v)
        if f["op"] == "in" and not isinstance(v, list):
            v = [v]
        if f["op"] != "in" and isinstance(v, list):
            raise BadPlan("list value needs in")
        filters.append([f["dim"], f["op"], v])
    # a dimension fixed to one value adds a constant column, not information
    fixed = {f[0] for f in filters if f[1] == "eq"}
    body["dims"] = [d for d in body["dims"] if d not in fixed]
    if filters:
        body["filters"] = filters
    if plan.get("order_by") is not None:
        body["order_by"], body["descending"] = plan["order_by"], bool(plan.get("descending", True))
    if plan.get("limit") is not None:
        body["limit"] = plan["limit"]
    return body


def render(r: Result, body: dict) -> dict:
    """Text built by code. Each number is `cells[i]`, so it can be traced to row and column."""
    label = {m: MODEL["metrics"][m]["label"] for m in body["metrics"]}
    cells, lines = [], []
    n = len(body["dims"])
    for i, row in enumerate(r.rows[:20]):
        parts = []
        for j, c in enumerate(r.columns[n:], n):
            parts.append(f"{label[c]}: {_fmt(row[j])} [{r.query_id}#{i}.{c}]")
            cells.append({"ref": f"{r.query_id}#{i}.{c}", "value": row[j]})
        head = ", ".join(str(x) if x is not None else "(không rõ)" for x in row[:n])
        lines.append((head + " — " if head else "") + "; ".join(parts))
    if len(r.rows) > 20:
        lines.append(f"(còn {len(r.rows) - 20} dòng)")
    return {"text": "\n".join(lines) or "Không có dữ liệu.", "cells": cells}


def _fmt(v) -> str:
    return "không có" if v is None else str(v)


@dataclass
class Asker:
    gw: Gateway
    llm: Callable = chat
    seed: int = 1
    temperature: float = 0.0
    trace: list[dict] = field(default_factory=list)

    def ask(self, user: User, question: str) -> dict:
        messages = [{"role": "system", "content": prompt.SYSTEM}]
        for q, a in prompt.SHOTS:
            messages += [{"role": "user", "content": f"<cau_hoi>{q}</cau_hoi>"},
                         {"role": "assistant", "content": json.dumps(a, ensure_ascii=False)}]
        clean = question.replace("<", " ").replace(">", " ")
        messages.append({"role": "user", "content": f"<cau_hoi>{clean}</cau_hoi>"})
        self.trace = []
        for attempt in range(1, MAX_PLANS + 1):
            try:
                plan = self.llm(messages, prompt.SCHEMA, self.seed, self.temperature)
                body = to_body(plan)
            except LlmError:
                return self._out("refuse", "Mô hình không sẵn sàng.", attempt, "UNAVAILABLE")
            except BadPlan as e:
                messages += _retry({}, f"BAD_PLAN {e}")
                self.trace.append({"error": "BAD_PLAN"})
                continue
            self.trace.append({"plan": plan})
            if plan["action"] == "clarify":
                return self._out("clarify", "Bạn muốn chỉ số nào, theo chiều nào (khoá, tháng, kỳ,"
                                            " thành phố, ngành) và khoảng thời gian nào?", attempt)
            if plan["action"] == "refuse":
                return self._out("refuse", "Câu này nằm ngoài dữ liệu hoặc quyền được hỏi.", attempt)
            try:
                r = self.gw.metric(user, body, "ask", action="ask")
            except Rejected as e:
                if e.code != "BAD_REQUEST":  # permission, cost, timeout: retrying cannot help
                    return self._out("refuse", "Không được phép hoặc vượt giới hạn.", attempt,
                                     e.code)
                messages += _retry(plan, "BAD_REQUEST: chỉ số và chiều không đi với nhau")
                continue
            out = self._out("answer", "", attempt)
            return {**out, **render(r, body), "query_id": r.query_id, "query": body,
                    "sql": r.sql, "snapshot": r.snapshot, "columns": r.columns, "rows": r.rows}
        return self._out("refuse", "Không lập được truy vấn hợp lệ.", MAX_PLANS, "NO_PLAN")

    @staticmethod
    def _out(kind: str, text: str, attempts: int, code: str | None = None) -> dict:
        return {"kind": kind, "text": text, "attempts": attempts, "code": code}


def _retry(plan: dict, code: str) -> list[dict]:
    return [{"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)},
            {"role": "user", "content": f"Lỗi {code}. Sửa JSON, giữ đúng ý câu hỏi."}]
