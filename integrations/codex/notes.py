"""Inspect only this integration's notebook. No running API or model required."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).resolve().parents[2] / "data" / "codex" / "notebook.sqlite"


def read_notes(path, history=False):
    # Read-only mode prevents typos from creating a new empty notebook.
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT id,version,active,created,source,text
          FROM memories WHERE profile='codex' AND (active=1 OR ?)
          ORDER BY created DESC""",
            (history,),
        )
        return [dict(row) for row in rows]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="Include old versions.")
    args = parser.parse_args()
    if not DATABASE.exists():
        parser.exit(message="No Codex notebook has been created yet.\n")
    print(json.dumps(read_notes(DATABASE, args.history), ensure_ascii=False, indent=2))
