"""uv run python -m lakehouse.cli ingest|build|questions  (local lake under data/)"""

import sys
from pathlib import Path

from lakehouse.ingest import Ingestor
from lakehouse.load import load_folder
from lakehouse.warehouse import build, connect

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WAREHOUSE = DATA / "wh" / "warehouse.duckdb"


def main(cmd: str) -> None:
    if cmd in ("ingest", "build"):
        ing = Ingestor(DATA / "lake")
        print(load_folder(ing, DATA / "landing"))
        if cmd == "build":
            print(build(ing.lake, WAREHOUSE))
    elif cmd == "questions":
        con = connect(WAREHOUSE)
        for q in sorted((ROOT / "queries").glob("*.sql")):
            text = q.read_text()
            rows = con.execute(text).fetchall()
            print(q.stem, text.splitlines()[0][3:], "->", rows[:3], "..." if len(rows) > 3 else "")
        con.close()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
