"""Make a full offline copy, including all profiles and past versions."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def copy_database(source: Path, destination: Path):
    # mode=ro prevents a typo in the source path from creating an empty database.
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute(
            "SELECT profile,id,version,text,vector,source,created,active FROM memories LIMIT 0"
        )
        # Exclusive creation means even a restore cannot overwrite live notes.
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(destination)) as target:
                # SQLite's backup API takes a consistent copy even during use.
                db.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError(
                        "The resulting database failed its integrity check."
                    )
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        copy_database(args.source, args.destination)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.exit(1, f"Copy failed: {error}\n")
    print("Verified copy:", args.destination)
