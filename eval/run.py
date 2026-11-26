"""uv run python -m eval.run <split> <runs> <system,...>    (split: dev | valid | locked)

Correct = same result set as the gold query (row order ignored, numbers to 6 digits), not same SQL.
`locked` can be run once; it checks LOCK.sha256 and refuses when a result file exists.
"""

import hashlib
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

from authz.audit import Audit
from authz.store import Store
from eval.systems import SYSTEMS
from gateway.service import Gateway
from lakehouse.storage import Lake

HERE = Path(__file__).parent
ROOT = HERE.parent


def canon(rows) -> list:
    def v(x):
        try:
            return f"{float(x):.6g}"
        except (TypeError, ValueError):
            return str(x)

    return sorted(tuple(sorted(map(v, r))) for r in rows or [])


def ci(hits: list[int], groups: list[int]) -> tuple[float, float]:
    """95% bootstrap over question FAMILIES: two wordings of one pattern are not independent."""
    by: dict[int, list[int]] = {}
    for h, g in zip(hits, groups):
        by.setdefault(g, []).append(h)
    fams, rng, out = list(by.values()), random.Random(0), []
    for _ in range(1000):
        s = [x for f in rng.choices(fams, k=len(fams)) for x in f]
        out.append(sum(s) / len(s))
    out.sort()
    return out[25], out[975]


def main(split: str, runs: int, names: list[str]) -> None:
    qfile = HERE / f"questions/{split}.json"
    result = HERE / f"results/{split}.json"
    if split == "locked":
        want = (HERE / "questions/LOCK.sha256").read_text().strip()
        if hashlib.sha256(qfile.read_bytes()).hexdigest() != want:
            raise SystemExit("locked set changed")
        if result.exists():
            raise SystemExit("the locked set was already opened")
    qs = json.loads(qfile.read_text())
    tmp = Path(tempfile.mkdtemp())
    store = Store(tmp / "a.db")
    store.add_user("e", "analyst")
    gw = Gateway(Lake(ROOT / "data/lake"), store, Audit(tmp / "au.db"), b"eval")
    user = gw.user(store.issue("e", time.time(), 10**6))
    gold = {q["id"]: canon(gw.metric(user, q["gold"]).rows) for q in qs if q["kind"] == "answer"}
    log = {}
    load0 = os.getloadavg()[0]
    for name in names:
        log[name] = []
        for run in range(runs if name != "template" else 1):
            for q in qs:
                t = time.perf_counter()
                r = SYSTEMS[name](gw, user, q["question"], 100 + run, 0.0 if runs == 1 else 0.3)
                ok = r["kind"] == q["kind"] and (q["kind"] != "answer"
                                                 or canon(r.get("rows")) == gold[q["id"]])
                log[name].append({"id": q["id"], "run": run, "want": q["kind"], "got": r["kind"],
                                  "ok": ok, "code": r.get("code"), "calls": r["calls"],
                                  "s": round(time.perf_counter() - t, 2), "level": q["level"],
                                  "family": q["family"]})
        print(name, "done", flush=True)
        result.parent.mkdir(exist_ok=True)
        result.write_text(json.dumps(log, indent=0))  # after each system: every run is kept
    text = report(split, log, load0)
    (HERE / f"results/{split}.md").write_text(text)
    print(text)


def report(split, log, load0) -> str:
    out = [f"# NL2SQL, tập {split} (máy sinh)", "", ("Câu hỏi do tác giả viết; mô hình"
           " qwen3:4b-instruct q4 qua Ollama cục bộ. Đúng = cùng tập kết quả. KTC 95% bootstrap theo"
           f" họ câu hỏi. Tải máy đầu phiên {load0:.1f}; thời gian chỉ tham khảo."), "",
           ("| Hệ | Lần chạy | Trả lời đúng | KTC | Hỏi lại đúng | Từ chối đúng | Trả lời bừa câu phải"
           " từ chối/hỏi lại | Lỗi | p50/p95 s | Gọi model TB |"),
           "|---|--:|--:|---|--:|--:|--:|--:|--:|--:|"]
    for name, rows in log.items():
        def rate(kind, rows=rows):
            x = [r for r in rows if r["want"] == kind]
            return f"{sum(r['ok'] for r in x)}/{len(x)} = {sum(r['ok'] for r in x) / len(x):.2f}"

        a = [r for r in rows if r["want"] == "answer"]
        lo, hi = ci([r["ok"] for r in a], [r["family"] for r in a])
        other = [r for r in rows if r["want"] != "answer"]
        s = sorted(r["s"] for r in rows)
        out.append(f"| {name} | {max(r['run'] for r in rows) + 1} | {rate('answer')} | {lo:.2f}–"
                   f"{hi:.2f} | {rate('clarify')} | {rate('refuse')} |"
                   f" {sum(r['got'] == 'answer' for r in other)}/{len(other)} |"
                   f" {sum(r['got'] == 'error' for r in rows)} | {s[len(s) // 2]:.1f}/"
                   f"{s[int(len(s) * .95)]:.1f} | {sum(r['calls'] for r in rows) / len(rows):.2f} |")
    out += ["", "Trả lời đúng theo độ khó:", "", "| Hệ | 1 | 2 | 3 | 4 | 5 |", "|---|--:|--:|--:|--:|--:|"]
    for name, rows in log.items():
        c = []
        for lv in range(1, 6):
            x = [r for r in rows if r["level"] == lv]
            c.append(f"{sum(r['ok'] for r in x)}/{len(x)}")
        out.append(f"| {name} | " + " | ".join(c) + " |")
    out += ["", "Phân loại lỗi (mong → ra):", ""]
    for name, rows in log.items():
        e: dict[str, int] = {}
        for r in rows:
            if not r["ok"]:
                k = f"{r['want']}→{r['got']}" + (f" ({r['code']})" if r["code"] else "")
                e[k] = e.get(k, 0) + 1
        out.append(f"- {name}: " + (", ".join(f"{k}: {n}" for k, n in sorted(
            e.items(), key=lambda x: -x[1])) or "không"))
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3].split(","))
