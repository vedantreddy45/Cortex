"""Sync only current facts. Each database owns its own versions and vectors."""

import hashlib

from .engine import StaleVersion, clean
from .storage import lock_profile


def snapshot(memory, profile):
    # Read notes and deletion markers in a consistent snapshot. A missing
    # record alone is never interpreted as permission to remove a local fact.
    with memory.connect() as db:
        if memory.pg:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        else:
            db.execute("BEGIN")
        notes = [
            dict(r)
            for r in db.execute(
                "SELECT id,version,text FROM memories WHERE profile=? AND active=1",
                (profile,),
            )
        ]
        removed = [
            r[0]
            for r in db.execute("SELECT id FROM removed WHERE profile=?", (profile,))
        ]
    return {
        "scope": hashlib.sha256(profile.encode()).hexdigest(),
        "notes": notes,
        "removed": removed,
    }


def change(memory, profile, mid, expected_version, text):
    """Zero means create only. A missing ID or a stale edit cannot upsert."""
    if text is not None:
        text = clean(text)
        vector = memory.encoder.encode(text).astype("<f4").tobytes()
    with memory.connect() as db:
        lock_profile(db, profile)
        row = db.execute(
            "SELECT version FROM memories WHERE profile=? AND id=? AND active=1",
            (profile, mid),
        ).fetchone()
        if (row[0] if row else 0) != expected_version:
            raise StaleVersion
        if text is None:
            if not row:
                raise StaleVersion
            memory._remove(db, profile, mid)
            return {"version": 0}
        if (
            not row
            and db.execute(
                "SELECT 1 FROM removed WHERE profile=? AND id=?", (profile, mid)
            ).fetchone()
        ):
            raise StaleVersion
        # Never silently attach a new ID to an unrelated same-text record.
        if db.execute(
            "SELECT 1 FROM memories WHERE profile=? AND text=? AND id<>? AND active=1",
            (profile, text, mid),
        ).fetchone():
            raise StaleVersion
        item = {
            "source": "sync",
            "new_id": mid,
            "replace_id": mid if row else None,
            "expected_version": expected_version,
        }
        saved = memory._write(db, profile, item, text, vector)
        return {"version": saved["version"]}
