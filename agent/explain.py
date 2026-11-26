"""Why did a metric change between two periods? Additive decomposition, no causal words.

Sums: contribution of a segment = its change; contributions add up to the total change.
Ratios (num/den): with share w and rate r per segment,
  mix = (w1 - w0) * (r0 + r1) / 2,  rate = (w0 + w1) / 2 * (r1 - r0);  sum = R1 - R0 exactly.
"""

import math
from dataclasses import dataclass

from authz.store import User
from gateway.service import Gateway
from semantic.compiler import MODEL


@dataclass
class Part:
    segment: object
    before: float
    after: float
    contribution: float
    mix: float | None = None
    rate: float | None = None


def additive(before: dict, after: dict) -> list[Part]:
    keys = sorted({*before, *after}, key=str)
    return sorted((Part(k, before.get(k, 0), after.get(k, 0), after.get(k, 0) - before.get(k, 0))
                   for k in keys), key=lambda p: -abs(p.contribution))


def ratio(b: dict, a: dict) -> list[Part]:
    """b, a: segment -> (numerator, denominator)."""
    nb, na = sum(x[1] for x in b.values()), sum(x[1] for x in a.values())
    if not nb or not na:
        raise ValueError("empty period")
    total0 = sum(x[0] for x in b.values()) / nb
    out = []
    for k in sorted({*b, *a}, key=str):
        (n0, d0), (n1, d1) = b.get(k, (0, 0)), a.get(k, (0, 0))
        w0, w1 = d0 / nb, d1 / na
        # a segment that did not exist has no rate; using the other period's rate makes its whole
        # effect a mix effect
        r0 = n0 / d0 if d0 else n1 / d1 if d1 else 0.0
        r1 = n1 / d1 if d1 else r0
        # measured against the old total, so growing a below-average segment counts as negative
        mix, rate = (w1 - w0) * ((r0 + r1) / 2 - total0), (w0 + w1) / 2 * (r1 - r0)
        out.append(Part(k, r0, r1, mix + rate, mix, rate))
    return sorted(out, key=lambda p: -abs(p.contribution))


def simpson(parts: list[Part], total: float) -> bool:
    """Every segment moved one way and the total the other."""
    d = [p.after - p.before for p in parts if p.before != p.after]
    return bool(d) and (all(x > 0 for x in d) and total < 0 or all(x < 0 for x in d) and total > 0)


def explain(gw: Gateway, user: User, metric: str, dim: str, before: list, after: list) -> dict:
    """`before` and `after` are filter lists. Uses only what the asker may see; segments hidden by
    small-group suppression show up as an unexplained remainder, not as zero."""
    spec = MODEL["metrics"][metric]
    names = spec.get("ratio", [metric])
    if spec.get("agg") in ("avg", "count_distinct"):
        raise ValueError("not additive: choose a ratio or a sum")
    for n in names:
        if MODEL["metrics"][n]["agg"] == "count_distinct":
            raise ValueError("a distinct count does not add over segments")

    def get(filters, dims):
        r = gw.metric(user, {"metrics": names, "dims": dims, "filters": filters})
        return {row[0] if dims else None: tuple(float(x or 0) for x in row[len(dims):])
                for row in r.rows}, r.query_id

    (b, q0), (a, q1) = get(before, [dim]), get(after, [dim])
    (tb, q2), (ta, q3) = get(before, []), get(after, [])
    if not tb or not ta:
        raise ValueError("empty period")
    if "ratio" in spec:
        parts = ratio(b, a)
        total = ta[None][0] / ta[None][1] - tb[None][0] / tb[None][1]
    else:
        parts = additive({k: v[0] for k, v in b.items()}, {k: v[0] for k, v in a.items()})
        total = ta[None][0] - tb[None][0]
    seen = sum(p.contribution for p in parts)
    rest = total - seen
    if math.isclose(seen, total, rel_tol=1e-9, abs_tol=1e-9):
        rest = 0.0
    if not parts:
        raise ValueError("every segment is hidden")
    top = parts[0]
    words = (f"{spec['label']} {'tăng' if total > 0 else 'giảm' if total < 0 else 'không đổi'}"
             f" {abs(total):.6g}. Phần đóng góp lớn nhất đi cùng {dim} = {top.segment}"
             f" ({top.contribution:+.6g}). Đây là phân rã số học, không cho biết nguyên nhân.")
    flip = simpson(parts, total)
    if flip:
        words += " Lưu ý: mọi nhóm đổi ngược chiều với tổng (nghịch lý Simpson) do cơ cấu nhóm đổi."
    return {"total": total, "parts": parts, "unexplained": rest, "simpson": flip, "text": words,
            "query_ids": [q0, q1, q2, q3]}
