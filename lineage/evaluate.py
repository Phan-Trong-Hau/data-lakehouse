"""Score edges on 100 hand-labelled queries. uv run python -m lineage.evaluate"""

from collections import defaultdict
from pathlib import Path

import yaml

from lineage.columns import lineage

HERE = Path(__file__).parent


def parse(text: str) -> dict[str, set[str]]:
    return {o: set(filter(None, s.split(","))) for o, s in (x.split("<") for x in text.split())}


def run() -> tuple[dict, list]:
    doc = yaml.safe_load((HERE / "cases.yaml").read_text())
    res, wrong = {}, []
    for cat, cases in doc["cases"].items():
        c = defaultdict(int)
        for sql, want in cases:
            w = parse(want)
            try:
                g = lineage(sql, doc["schema"])
                err = None
            except Exception as e:  # noqa: BLE001
                g, err = {}, f"{type(e).__name__}: {e}"
            we = {(o, s) for o, ss in w.items() for s in ss}
            ge = {(o, s) for o, ss in g.items() for s in ss}
            c["tp"] += len(we & ge)
            c["fp"] += len(ge - we)
            c["fn"] += len(we - ge)
            c["exact"] += w == g
            if w != g:
                wrong.append((cat, sql, w, g, err))
        res[cat] = dict(c)
    return res, wrong


def main() -> None:
    res, wrong = run()
    out = ["| Loại | Câu đúng hoàn toàn | Precision cạnh | Recall cạnh |", "|---|--:|--:|--:|"]
    tot = defaultdict(int)
    for cat, c in [*res.items(), ("TỔNG", tot)]:
        if cat != "TỔNG":
            for k, v in c.items():
                tot[k] += v
        p, r = c["tp"] / max(c["tp"] + c["fp"], 1), c["tp"] / max(c["tp"] + c["fn"], 1)
        out.append(f"| {cat} | {c['exact']}/{100 if cat == 'TỔNG' else 10} | {p:.3f} | {r:.3f} |")
    out += ["", "Câu sai:", ""] + [f"- `{w[1]}`: mong {w[2]}, ra {w[3]} {w[4] or ''}" for w in wrong]
    (HERE / "results.md").write_text("# Chấm lineage cột (máy sinh)\n\n" + "\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
