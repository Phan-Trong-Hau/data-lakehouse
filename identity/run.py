"""fit: calibrate zones on dev worlds and freeze.  score: held-out worlds.

uv run python -m identity.run fit|score
Second version: v1 was calibrated on easy worlds only and accepted everything (thresholds_v1.json,
results_v1.md; 0.92 precision when fields are missing). v2 also needs the hard dev worlds to pass
and is scored on seeds never used before.
accept: lowest probability with dev pair precision >= 0.99 on normal AND hard worlds.
review: from there down to the lowest probability that still holds 98% of candidate true pairs.
"""

import json
import sys
from pathlib import Path

from identity.splink_model import predict
from labs.linkage.fs import bootstrap, cluster, evaluate
from labs.linkage.world import harden, make

HERE = Path(__file__).parent
FROZEN = HERE / "thresholds.json"
DEV, TEST = (11, 12), (201, 202, 203)
GRID = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999,
        0.9995, 0.9999]


def prepared(seed, hard=False):
    recs, truth = make(seed)
    if hard:
        recs = harden(recs, seed)
    ids = sorted((r["system"], r["ref"]) for r in recs)
    pos = {x: i for i, x in enumerate(ids)}
    sc = [(pos[a], pos[b], p) for a, b, p in predict(recs)]
    return ids, truth, sc


def pooled(worlds, thr):
    rs = [evaluate(i, t, cluster(i, s, thr), {(min(a, b), max(a, b)) for a, b, _ in s})
          for i, t, s in worlds]
    per = [v for r in rs for v in r["per_person"].values()]
    tp, fo, tr = (sum(p[i] for p in per) for i in range(3))
    return {"precision": tp / max(fo, 1), "recall": tp / tr, "ci": bootstrap(per),
            "blocking_recall": sum(r["blocking_recall"] for r in rs) / len(rs)}


def main(cmd):
    if cmd == "fit":
        if FROZEN.exists():
            raise SystemExit("thresholds are frozen")
        sets = [[prepared(s, h) for s in DEV] for h in (False, True)]
        res = {t: [pooled(d, t) for d in sets] for t in GRID}
        hi = min(t for t, rs in res.items() if min(r["precision"] for r in rs) >= 0.99)
        dev = sets[0] + sets[1]
        good = sorted(p for i, t, s in dev for a, b, p in s if t[i[a]] == t[i[b]])
        lo = min(hi, good[int(0.02 * len(good))])
        FROZEN.write_text(json.dumps({"accept": hi, "review": lo, "dev_seeds": DEV}))
        for t, rs in res.items():
            print(t, *(f"{r['precision']:.4f} {r['recall']:.4f}" for r in rs))
        print(hi, lo)
        return
    z = json.loads(FROZEN.read_text())
    out = [(f"Splink 5, ngưỡng đóng băng: tự nhận ≥ {z['accept']}, chờ duyệt ≥ {z['review']:.4f}."
           f" Giữ riêng seed {TEST}."), "",
           ("| Thế giới | Precision (KTC 95%) | Recall (KTC 95%) | Blocking recall | Cặp chờ duyệt"
           " | Trong đó đúng |"), "|---|---|---|--:|--:|--:|"]
    for hard in (False, True):
        ws = [prepared(s, hard) for s in TEST]
        r = pooled(ws, z["accept"])
        q = [t[i[a]] == t[i[b]] for i, t, s in ws for a, b, p in s
             if z["review"] <= p < z["accept"]]
        ci = r["ci"]
        out.append(f"| {'khó' if hard else 'thường'} | {r['precision']:.4f}"
                   f" ({ci['precision'][0]:.4f}–{ci['precision'][1]:.4f}) | {r['recall']:.4f}"
                   f" ({ci['recall'][0]:.4f}–{ci['recall'][1]:.4f}) | {r['blocking_recall']:.4f} |"
                   f" {len(q)} | {sum(q)} |")
    text = "\n".join(out) + "\n"
    (HERE / "results.md").write_text("# Đối sánh vận hành (máy sinh)\n\n" + text)
    print(text)


if __name__ == "__main__":
    main(sys.argv[1])
