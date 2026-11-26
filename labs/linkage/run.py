"""Hand-written linkage. fit: threshold on dev worlds. score: other worlds.

uv run python -m labs.linkage.run fit|score
The threshold is the smallest one whose pooled dev precision is at least 0.985 (the goal is 0.98).
"""

import json
import sys
from pathlib import Path

from labs.linkage.fs import BLOCKS, Linker, bootstrap, cluster, evaluate
from labs.linkage.world import harden, make

HERE = Path(__file__).parent
FROZEN = HERE / "threshold.json"
DEV, TEST = (11, 12, 13), (101, 102, 103, 104, 105)


def prepared(seed, hard=False):
    recs, truth = make(seed)
    if hard:
        recs = harden(recs, seed)
    lk = Linker(recs)
    lk.fit()
    sc = lk.score()
    return lk, truth, sc, {(a, b) for a, b, _ in sc}


def pooled(worlds, thr):
    rs = [evaluate(lk.ids, t, cluster(lk.ids, sc, thr), cand) for lk, t, sc, cand in worlds]
    per = [v for r in rs for v in r["per_person"].values()]
    tp, fo, tr = (sum(p[i] for p in per) for i in range(3))
    avg = {k: sum(r[k] for r in rs) / len(rs) for k in ("blocking_recall", "bcubed_p", "bcubed_r",
                                                        "candidates")}
    return {"precision": tp / max(fo, 1), "recall": tp / tr, **avg, "ci": bootstrap(per)}


def main(cmd):
    if cmd == "fit":
        if FROZEN.exists():
            raise SystemExit("threshold is frozen")
        dev = [prepared(s) for s in DEV]
        res = {t: pooled(dev, t) for t in range(-4, 25)}
        ok = [t for t, r in res.items() if r["precision"] >= 0.985]
        FROZEN.write_text(json.dumps({"threshold_bits": min(ok), "dev_seeds": DEV}))
        for t, r in res.items():
            print(t, f"{r['precision']:.4f} {r['recall']:.4f}")
        return
    thr = json.loads(FROZEN.read_text())["threshold_bits"]
    test = [prepared(s) for s in TEST]
    r = pooled(test, thr)
    out = [f"Ngưỡng đóng băng {thr} bit; thế giới giữ riêng seed {TEST}, 1.500 người mỗi thế giới.",
           "", "| Đo | Giá trị | KTC 95% (bootstrap theo người) |", "|---|--:|---|"]
    for k in ("precision", "recall"):
        out.append(f"| {k} cặp (mẫu số gồm cả cặp bị blocking bỏ) | {r[k]:.4f} |"
                   f" {r['ci'][k][0]:.4f}–{r['ci'][k][1]:.4f} |")
    for k in ("blocking_recall", "bcubed_p", "bcubed_r"):
        out.append(f"| {k} | {r[k]:.4f} | |")
    h = pooled([prepared(s, True) for s in TEST], thr)
    for k in ("precision", "recall"):
        out.append(f"| {k}, thế giới khó (xoá 40% ngày sinh/điện thoại/email) | {h[k]:.4f} |"
                   f" {h['ci'][k][0]:.4f}–{h['ci'][k][1]:.4f} |")
    out.append(f"| blocking_recall, thế giới khó | {h['blocking_recall']:.4f} | |")
    out += [f"| cặp ứng viên TB | {r['candidates']:.0f} | |", "", ("Recall của từng luật blocking"
            " (thế giới 101):"), "", "| Luật | Recall | Cặp |", "|---|--:|--:|"]
    lk, truth, _, _ = test[0]
    for name, on in BLOCKS.items():
        p = {(int(a), int(b)) for a, b, *_ in lk.pairs({name: on})}
        e = evaluate(lk.ids, truth, {i: i for i in range(len(lk.ids))}, p)
        out.append(f"| {name} | {e['blocking_recall']:.3f} | {len(p):,} |")
    text = "\n".join(out) + "\n"
    (HERE / "results.md").write_text("# Đối sánh tự viết (máy sinh)\n\n" + text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1])
