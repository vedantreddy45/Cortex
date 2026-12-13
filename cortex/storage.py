"""Small SQL boundary shared by the SQLite lab and PostgreSQL deployment."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import numpy as np


def postgres(path):
    return str(path).startswith(("postgresql://", "postgres://"))


def configured(default):
    url = os.getenv("CORTEX_DATABASE_URL")
    if url is not None and not postgres(url):
        raise ValueError("CORTEX_DATABASE_URL must be a PostgreSQL URL.")
    return url or os.getenv("CORTEX_DB", default)


def vector_literal(vector):
    # pgvector accepts a JSON-style list of finite floats, bound as a parameter.
    return json.dumps(vector.tolist(), allow_nan=False)


class Row(dict):
    """Keep the named and positional reads used by sqlite3.Row."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


def pg_row(cursor):
    names = [field.name for field in cursor.description or ()]

    def build(values):
        row = Row(zip(names, values, strict=True))
        if "vector" in row:
            row["vector"] = np.asarray(json.loads(row["vector"]), dtype="<f4").tobytes()
        return row

    return build


class Postgres:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        # All statements here are fixed application SQL. User text stays in args.
        return self.conn.execute(sql.replace("?", "%s"), args)

    def executescript(self, sql):
        self.conn.execute(sql)


@contextmanager
def connect(path):
    if postgres(path):
        import psycopg

        with psycopg.connect(path, row_factory=pg_row, connect_timeout=5) as conn:
            yield Postgres(conn)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()


def lock_profile(db, profile):
    # Serialize the read/check/write cycle even when two clients create a
    # first note simultaneously. Different PostgreSQL notebooks can progress.
    if isinstance(db, Postgres):
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?,0))", (profile,))
    else:
        db.execute("BEGIN IMMEDIATE")
