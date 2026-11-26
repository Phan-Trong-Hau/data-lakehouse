"""Fit limits on development months, freeze, then score on held-out months and fault variants.

  uv run python -m quality.evaluate fit     writes limits.json (refuses to overwrite)
  uv run python -m quality.evaluate score   writes results.md
Development seeds 0-39, variant 0. Held-out seeds 1000+, variant 1.
"""

import hashlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

from quality import faults
from quality.rules import LIMITS, RULES, Context, baseline, check, load_limits

HERE = Path(__file__).parent


def context(base=None) -> Context:
    return Context(faults.COLS, set(faults.REFS), set(faults.COURSES), faults.DAYS[0],
                   faults.DAYS[-1], base or {})


def fit() -> None:
    if LIMITS.exists():
        raise SystemExit("limits.json is frozen; delete it on purpose to refit")
    months = [faults.clean(s) for s in range(40)]
    ctx = context()
    ctx.base = baseline(months, ctx)
    limits = {}
    for name, (_, _, fn, fitted) in RULES.items():
        if fitted:  # worst clean month plus 15% headroom
            limits[name] = max(fn(m, ctx)[0] for m in months) * 1.15
    LIMITS.write_text(json.dumps({"limits": limits, "base": ctx.base,
                                  "fitted_on": "clean seeds 0-39"}, indent=1, ensure_ascii=False))


def score(per_case: int = 5, clean_months: int = 200, first: int = 1000, case: int = 5000,
          variant: int = 1) -> str:
    frozen = load_limits()
    ctx, limits = context(frozen["base"]), frozen["limits"]
    t = time.perf_counter()
    false, fired_for = defaultdict(int), defaultdict(lambda: defaultdict(int))
    for s in range(first, first + clean_months):
        for r in check(faults.clean(s), ctx, limits):
            false[r["rule"]] += r["status"] == "fail"
    hits = {}
    for f, want in faults.EXPECTED.items():
        for lv in faults.LEVELS:
            n = any_ = 0
            for k in range(per_case):
                seed = case + k + 100 * faults.LEVELS.index(lv)
                bad = faults.inject(faults.clean(seed), f, lv, seed, variant=variant)
                failed = {r["rule"] for r in check(bad, ctx, limits) if r["status"] == "fail"}
                n += want in failed
                any_ += bool(failed)
                for x in failed:
                    fired_for[x][f] += 1
            hits[f, lv] = (n, any_)
    sha = hashlib.sha256(LIMITS.read_bytes()).hexdigest()[:12]
    out = [(f"limits.json sha256 {sha}; {per_case} tháng giữ riêng cho mỗi ô; biến thể lỗi khác lúc"
           " viết luật."), "", "Ô = số tháng bắt được bằng đúng luật / bằng bất kỳ luật nào.", "",
           "| Lỗi | Luật kỳ vọng | Thấp | Vừa | Cao |", "|---|---|--:|--:|--:|"]
    for f, want in faults.EXPECTED.items():
        out.append(f"| {f} | {want} | " + " | ".join(
            f"{hits[f, lv][0]}/{hits[f, lv][1]}" for lv in faults.LEVELS) + " |")
    total = len(hits) * per_case
    right, anyr = (sum(v[i] for v in hits.values()) for i in (0, 1))
    out += ["", (f"Recall đúng luật: {right}/{total} = {right / total:.3f}. Recall bất kỳ luật:"
            f" {anyr}/{total} = {anyr / total:.3f}."), "",
            ("Precision theo luật = lần kêu đúng lỗi kỳ vọng / mọi lần kêu (tháng lỗi + 200 tháng"
            " sạch)."), "", "| Luật | Kêu đúng | Kêu vì lỗi khác | Kêu ở tháng sạch | Precision |",
            "|---|--:|--:|--:|--:|"]
    for r in RULES:
        good = sum(n for f, n in fired_for[r].items() if faults.EXPECTED[f] == r)
        other = sum(fired_for[r].values()) - good
        tot = good + other + false[r]
        out.append(f"| {r} | {good} | {other} | {false[r]} | {good / tot if tot else 0:.2f} |")
    noisy = sum(false.values())
    out += ["", (f"Cảnh báo nhầm: {noisy} lần kêu trên {clean_months * len(RULES)} lượt kiểm ="
            f" {noisy / (clean_months * len(RULES)):.4f}; thời gian"
            f" {time.perf_counter() - t:.0f} s.")]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if sys.argv[1] == "fit":
        fit()
    elif sys.argv[1] == "score2":  # fresh draws, opened once
        if (HERE / "results_v2.md").exists():
            raise SystemExit("already opened")
        text = score(first=20_000, case=90_000, variant=2)
        (HERE / "results_v2.md").write_text("# Chấm luật, lần 2 trên biến thể chưa mở (máy sinh)\n\n"
                                            + text)
        print(text)
    else:
        text = score()
        (HERE / "results.md").write_text("# Chấm luật chất lượng (máy sinh)\n\n" + text)
        print(text)
