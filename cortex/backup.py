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


def snapshot(source, folder, keep=7):
    """Publish only integrity-checked snapshots. Rotate only our own filenames."""
    import fcntl
    import re
    import time

    if keep < 1:
        raise ValueError("Keep at least one snapshot.")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (folder / ".cortex.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        dest = folder / f"cortex-{time.time_ns():020d}.sqlite"
        tmp = dest.with_suffix(".partial")
        copy_database(source, tmp)
        tmp.replace(dest)
        owned = sorted(
            p
            for p in folder.iterdir()
            if re.fullmatch(r"cortex-[0-9]{20}\.sqlite", p.name)
            and p.is_file()
            and not p.is_symlink()
        )
        for stale in owned[:-keep]:
            if stale.resolve() != source.resolve():
                stale.unlink()
        return dest


class Scheduler:
    """Start on first use, resume the interval across restarts and retry failures."""

    def __init__(self, source, folder, metrics, interval=86400, keep=7):
        from threading import Event, Thread

        if interval < 60 or keep < 1:
            raise ValueError("Invalid backup interval or retention.")
        self.source = Path(source)
        self.folder = Path(folder)
        self.metrics = metrics
        self.interval = interval
        self.keep = keep
        self.done = Event()
        self.thread = Thread(target=self.run, daemon=True, name="sqlite-snapshot")

    def run(self):
        import time

        while not self.done.is_set():
            try:
                stamp = max(
                    (
                        p.stat().st_mtime
                        for p in self.folder.glob("cortex-" + "[0-9]" * 20 + ".sqlite")
                        if p.is_file() and not p.is_symlink()
                    ),
                    default=0,
                )
                if not stamp or not 0 <= time.time() - stamp < self.interval:
                    stamp = (
                        snapshot(self.source, self.folder, self.keep).stat().st_mtime
                    )
                self.metrics.backup(stamp)
                delay = max(1, stamp + self.interval - time.time())
            except (OSError, sqlite3.Error, ValueError):
                self.metrics.backup(None)
                delay = min(300, self.interval)
            self.done.wait(delay)

    def stop(self):
        self.done.set()
        self.thread.join(timeout=10)
