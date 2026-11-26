"""Score the tool on the 20 labelled changes. uv run python -m tools.impact.evaluate"""

from pathlib import Path

from lineage.graph import Project, compile_project, roots
from tests.impact_cases import CASES
from tools.impact.core import diff, reach, read_queries

ROOT = Path(__file__).resolve().parents[2]


def run():
    sql, r = compile_project(), roots()
    base = Project(sql, r)
    queries, _ = read_queries(ROOT / "queries")
    rows = []
    for name, model, old, new, models, qs in CASES:
        assert old in sql[model], (name, sql[model])
        changed = {**sql, model: sql[model].replace(old, new, 1)}
        head = Project(changed, r, strict=False)
        got = reach(base, diff(base, head), queries)
        gm = set(got["models"]) - {model}
        gq = set(got["queries"]) | set(got["broken"])
        rows.append((name, models, gm, qs, gq))
    return rows


def main():
    rows, out = run(), []
    tp = fp = fn = 0
    for name, wm, gm, wq, gq in rows:
        w, g = wm | wq, gm | gq
        tp, fp, fn = tp + len(w & g), fp + len(g - w), fn + len(w - g)
        out.append(f"| {name} | {'đúng' if w == g else 'lệch'} | {', '.join(sorted(g - w))} |"
                   f" {', '.join(sorted(w - g))} |")
    exact = sum("| đúng |" in x for x in out)
    text = ("# 20 thay đổi có đáp án (máy sinh)\n\n"
            f"Đúng hoàn toàn {exact}/20; precision {tp / max(tp + fp, 1):.3f}, recall"
            f" {tp / max(tp + fn, 1):.3f} (tính trên bảng + câu hỏi bị ảnh hưởng).\n\n"
            "| Thay đổi | Kết quả | Báo thừa | Bỏ sót |\n|---|---|---|---|\n" + "\n".join(out)
            + "\n")
    (Path(__file__).parent / "results.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
