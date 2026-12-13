"""Ordered, transactional upgrades for both existing notebooks and fresh installs."""

from .storage import Postgres

# Keep the old CREATE IF NOT EXISTS schema as the unversioned baseline.
# Each entry is one immutable migration. Avoid SQLite executescript's implicit commit.
STEPS = (
    ("CREATE INDEX IF NOT EXISTS notebook_timeline ON memories(profile,created)",),
    (
        """CREATE TABLE IF NOT EXISTS resolutions (
        profile TEXT NOT NULL, hidden TEXT NOT NULL, hidden_version INTEGER NOT NULL,
        keeper TEXT NOT NULL, keeper_version INTEGER NOT NULL, decision TEXT NOT NULL,
        token TEXT NOT NULL, PRIMARY KEY(profile,hidden), CHECK(hidden<>keeper))""",
        "CREATE INDEX IF NOT EXISTS resolution_keepers ON resolutions(profile,keeper)",
    ),
)


def migrate(db):
    if isinstance(db, Postgres):
        db.execute("SELECT pg_advisory_xact_lock(71350184)")
    else:
        db.execute("BEGIN IMMEDIATE")
    db.execute(
        "CREATE TABLE IF NOT EXISTS cortex_migrations (version INTEGER PRIMARY KEY)"
    )
    applied = [
        r[0]
        for r in db.execute("SELECT version FROM cortex_migrations ORDER BY version")
    ]
    if applied != list(range(1, len(applied) + 1)) or len(applied) > len(STEPS):
        raise RuntimeError("Unsupported Cortex migration history.")
    for number, statements in enumerate(STEPS, 1):
        if number <= len(applied):
            continue
        for statement in statements:
            db.execute(statement)
        db.execute("INSERT INTO cortex_migrations VALUES(?)", (number,))


# Decisions are local overlays. Sync keeps both originals and history stays intact.
VISIBLE = """NOT EXISTS (SELECT 1 FROM resolutions r WHERE r.profile=memories.profile
        AND r.hidden=memories.id AND r.hidden_version=memories.version)"""


def invalidate(db, profile, mid):
    db.execute(
        "DELETE FROM resolutions WHERE profile=? AND (keeper=? OR hidden=?)",
        (profile, mid, mid),
    )
