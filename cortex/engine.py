"""Versioned memories with SQLite or PostgreSQL and pgvector."""

import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import numpy as np

from . import migrations, storage
from .encoder import Encoder
from .index import SQLiteIndex
from .ingest import topic


class StaleVersion(Exception):
    """The active row changed since the reader loaded it."""


STOP = {
    "i",
    "me",
    "my",
    "we",
    "our",
    "you",
    "your",
    "a",
    "an",
    "the",
    "is",
    "was",
    "are",
    "am",
    "to",
    "for",
    "of",
    "in",
    "on",
    "what",
    "which",
    "do",
    "did",
    "how",
    "where",
    "when",
    "who",
    "about",
    "currently",
}


def words(text):
    return set(re.findall(r"\w+", text.casefold())) - STOP


def clean(text):
    text = " ".join(text.split())
    if re.search(r"\bctx_[a-zA-Z0-9_-]{43}", text):
        raise ValueError("Keep developer keys out of notebook text.")
    if "\x00" in text or not 1 <= len(text) <= 800:
        raise ValueError("Enter 1 to 800 characters.")
    return text


def public(row):
    return {k: row[k] for k in ("id", "version", "text", "created", "source")} | {
        "topic": topic(row["text"])
    }


class Memory:
    def __init__(self, path="data/cortex.sqlite", encoder=None):
        self.encoder = encoder or Encoder()
        self.temporary = None
        self.pg = storage.postgres(path)
        self.path = path if self.pg else Path(path)
        with self.connect() as db:
            if self.pg:
                db.execute("CREATE EXTENSION IF NOT EXISTS vector")
            schema = """
            CREATE TABLE IF NOT EXISTS priorities (
                profile TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
                priority INTEGER NOT NULL CHECK(priority IN (-1,0,1)),
                PRIMARY KEY(profile,id,version)
            );
            CREATE TABLE IF NOT EXISTS observations (
                profile TEXT NOT NULL, event TEXT NOT NULL, fingerprint BLOB NOT NULL,
                PRIMARY KEY(profile,event)
            );
            CREATE TABLE IF NOT EXISTS memories (
                profile TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL,
                text TEXT NOT NULL, vector BLOB NOT NULL, source TEXT NOT NULL,
                created TEXT NOT NULL, active INTEGER NOT NULL,
                PRIMARY KEY(profile, id, version)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS current_text
            ON memories(profile, text) WHERE active=1;
            CREATE TABLE IF NOT EXISTS removed (
                profile TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(profile,id)
            );
            """
            if self.pg:
                # Use a fixed-size index key even for long, multi-byte notes.
                schema = (
                    schema.replace("vector BLOB", "vector vector(384)")
                    .replace("BLOB", "BYTEA")
                    .replace("memories(profile, text)", "memories(profile, md5(text))")
                )
            db.executescript(schema)
            migrations.migrate(db)
        self.index = None if self.pg else SQLiteIndex(self.path)

    def close(self):
        if self.index is not None:
            self.index.close()

    def search_rows(self, profile, as_of=None):
        if self.index is not None and as_of is None:
            return self.index.get(profile, words).rows
        return self._active(profile, as_of)

    def connect(self):
        return storage.connect(self.path)

    def save(
        self, profile, text, *, replace_id=None, source="manual", expected_version=None
    ):
        return self.save_many(
            profile,
            [
                {
                    "text": text,
                    "replace_id": replace_id,
                    "source": source,
                    "expected_version": expected_version,
                }
            ],
        )[0]

    def save_many(self, profile, items):
        # Inference is slow. Finish it before locking the database, then commit
        # everything together so one bad sentence cannot leave a partial import.
        if not 1 <= len(items) <= 40:
            raise ValueError("Select between 1 and 40 facts.")
        prepared = []
        for item in items:
            text = clean(item["text"])
            vector = self.encoder.encode(text).astype("<f4").tobytes()
            prepared.append((item, text, vector))
        with self.connect() as db:
            storage.lock_profile(db, profile)
            return [
                self._write(db, profile, item, text, vector)
                for item, text, vector in prepared
            ]

    def _write(self, db, profile, item, text, vector):
        replace_id = item.get("replace_id")
        source = item.get("source", "manual")
        expected = item.get("expected_version")
        if replace_id is not None:
            current = db.execute(
                "SELECT version FROM memories WHERE profile=? AND id=? AND active=1",
                (profile, replace_id),
            ).fetchone()
            if not current:
                raise KeyError(replace_id)
            if expected is not None and current["version"] != expected:
                raise StaleVersion
        duplicate = db.execute(
            "SELECT * FROM memories WHERE profile=? AND text=? AND active=1",
            (profile, text),
        ).fetchone()
        if duplicate:
            if db.execute(
                "SELECT 1 FROM resolutions WHERE profile=? AND hidden=?",
                (profile, duplicate["id"]),
            ).fetchone():
                raise ValueError(
                    "This source is hidden. Undo the saved choice before reusing it."
                )
            if replace_id is not None and duplicate["id"] != replace_id:
                raise ValueError("Another memory already has this text.")
            return public(duplicate) | {"duplicate": True}
        version = 1
        if replace_id is not None:
            old = db.execute(
                "UPDATE memories SET active=0 WHERE profile=? AND id=? AND active=1 RETURNING version",
                (profile, replace_id),
            ).fetchone()
            if old is None:
                raise KeyError(replace_id)
            migrations.invalidate(db, profile, replace_id)
            version = old["version"] + 1
        statement = "INSERT INTO memories VALUES(?,?,?,?,?,?,?,1) RETURNING *"
        if self.pg:
            statement = (
                "INSERT INTO memories VALUES(?,?,?,?,?::vector,?,?,1) RETURNING *"
            )
            vector = storage.vector_literal(np.frombuffer(vector, dtype="<f4"))
        row = db.execute(
            statement,
            (
                profile,
                replace_id or item.get("new_id") or uuid4().hex,
                version,
                text,
                vector,
                source,
                datetime.now(UTC).isoformat(),
            ),
        ).fetchone()
        return public(row) | {"duplicate": False}

    def _active(self, profile, as_of=None):
        with self.connect() as db:
            if as_of is not None:
                if as_of.utcoffset() is None:
                    raise ValueError("Include a timezone with the snapshot time.")
                # Pick ONE version per id *before* scoring. Otherwise an old,
                # highly similar version can outrank the version valid then.
                return db.execute(
                    """
                    SELECT * FROM (
                        SELECT *, ROW_NUMBER() OVER(PARTITION BY id ORDER BY version DESC) AS position
                        FROM memories WHERE profile=? AND created<=?
                    ) WHERE position=1 ORDER BY created DESC
                """,
                    (profile, as_of.astimezone(UTC).isoformat(timespec="microseconds")),
                ).fetchall()
            return db.execute(
                "SELECT * FROM memories WHERE profile=? AND active=1 AND "
                + migrations.VISIBLE
                + " ORDER BY created DESC,id",
                (profile,),
            ).fetchall()

    def list(self, profile, as_of=None):
        return [public(row) for row in self._active(profile, as_of)]

    def history(self, profile, key):
        with self.connect() as db:
            return [
                public(row)
                for row in db.execute(
                    "SELECT * FROM memories WHERE profile=? AND id=? ORDER BY version DESC",
                    (profile, key),
                )
            ]

    def priorities(self, profile):
        with self.connect() as db:
            return {
                (r["id"], r["version"]): r["priority"]
                for r in db.execute(
                    "SELECT * FROM priorities WHERE profile=?", (profile,)
                )
            }

    def rate(self, profile, key, expected_version, priority):
        if type(priority) is not int or priority not in (-1, 0, 1):
            raise ValueError("Choose -1, 0 or 1.")
        with self.connect() as db:
            storage.lock_profile(db, profile)
            current = db.execute(
                "SELECT version FROM memories WHERE profile=? AND id=? AND active=1",
                (profile, key),
            ).fetchone()
            if not current or expected_version != current["version"]:
                raise StaleVersion
            db.execute(
                "INSERT INTO priorities VALUES(?,?,?,?) ON CONFLICT(profile,id,version) DO UPDATE SET priority=excluded.priority",
                (profile, key, expected_version, priority),
            )
        return {"id": key, "version": expected_version, "priority": priority}

    def digest(self, profile, budget=128, as_of=None):
        from .intelligence import digest

        return digest(self, profile, budget, as_of)

    def trace(self, profile, start, relations, as_of=None):
        from .graph import follow

        return follow(self.list(profile, as_of), start, relations)

    def delete(self, profile, key, expected_version=None):
        with self.connect() as db:
            storage.lock_profile(db, profile)
            if expected_version is not None:
                current = db.execute(
                    "SELECT version FROM memories WHERE profile=? AND id=? AND active=1",
                    (profile, key),
                ).fetchone()
                if current and current["version"] != expected_version:
                    raise StaleVersion
            return self._remove(db, profile, key)

    @staticmethod
    def _remove(db, profile, key):
        migrations.invalidate(db, profile, key)
        db.execute("DELETE FROM priorities WHERE profile=? AND id=?", (profile, key))
        count = db.execute(
            "DELETE FROM memories WHERE profile=? AND id=?", (profile, key)
        ).rowcount
        if count:
            # Keep only an opaque marker. An offline device must distinguish
            # a deletion from a note the other device has never seen.
            db.execute(
                "INSERT INTO removed VALUES(?,?) ON CONFLICT DO NOTHING", (profile, key)
            )
        return count

    def query_vector(self, profile, query):
        if self.temporary is None:
            return self.encoder.encode(query)
        return self.temporary.vector(profile, query, self.encoder.encode)

    def search(self, profile, query, limit=5, minimum=0.25, mode="hybrid", as_of=None):
        if (
            mode not in {"semantic", "keyword", "hybrid", "fusion", "advanced"}
            or not 1 <= limit <= 50
            or not 0 <= minimum <= 1
        ):
            raise ValueError("Invalid retrieval settings.")
        query = clean(query)
        if mode in {"fusion", "advanced"}:
            from .retrieval import advanced

            return advanced(self, profile, query, limit, minimum, as_of, mode)
        query_vector = self.query_vector(profile, query)
        terms = words(query)
        if self.index is not None and as_of is None:
            snapshot = self.index.get(profile, words)
            return [
                public(row)
                | {
                    "score": score,
                    "semantic": semantic,
                    "keyword": keyword,
                    "shared": shared,
                }
                for row, score, semantic, keyword, shared in snapshot.rank(
                    query_vector, terms, mode, minimum, limit
                )
            ]
        matches = []
        if self.pg and as_of is None:
            # PostgreSQL computes cosine distance in the database. Hybrid
            # still needs all keyword candidates, so only pure semantic search
            # limits rows before combining scores.
            sql = (
                """SELECT id,version,text,source,created,1-(vector <=> ?::vector) AS similarity
                   FROM memories WHERE profile=? AND active=1 AND """
                + migrations.VISIBLE
                + " ORDER BY similarity DESC,created DESC"
            )
            args = (storage.vector_literal(query_vector), profile)
            if mode == "semantic":
                sql += " LIMIT ?"
                args += (limit,)
            with self.connect() as db:
                rows = db.execute(sql, args).fetchall()
        else:
            rows = self._active(profile, as_of)
        for row in rows:
            if self.pg and as_of is None:
                semantic = float(row["similarity"])
            else:
                vector = np.frombuffer(row["vector"], dtype="<f4")
                semantic = float(np.clip(query_vector @ vector, -1, 1))
            shared = terms & words(row["text"])
            keyword = len(shared) / max(1, len(terms))
            score = {
                "semantic": semantic,
                "keyword": keyword,
                "hybrid": 0.8 * semantic + 0.2 * keyword,
            }[mode]
            if score >= minimum:
                matches.append(
                    public(row)
                    | {
                        "score": round(score, 5),
                        "semantic": round(semantic, 5),
                        "keyword": round(keyword, 5),
                        "shared": sorted(shared),
                    }
                )
        return sorted(matches, key=lambda hit: hit["score"], reverse=True)[:limit]

    def context(self, profile, query, budget=128, mode="hybrid"):
        """Pack complete memories into a token budget. No generated claims."""
        if not 1 <= budget <= 4096:
            raise ValueError("Use a budget of 1 to 4096 tokens.")
        lines = []
        ids = []
        tokenizer = self.encoder.tokenizer
        for hit in self.search(profile, query, limit=20, mode=mode):
            candidate = "\n".join(lines + [f"- {hit['text']}"])
            if len(tokenizer.encode(candidate, add_special_tokens=False).ids) <= budget:
                lines.append(f"- {hit['text']}")
                ids.append(hit["id"])
        text = "\n".join(lines)
        return {
            "text": text,
            "ids": ids,
            "tokens": len(tokenizer.encode(text, add_special_tokens=False).ids),
        }

    def answer(self, profile, query, as_of=None):
        from . import grounding

        query = clean(query)
        if grounding.slot(query):
            # Inspect every possible answer, including conflicts below top-k.
            # Score only matching quotes from this same snapshot.
            if self.index is not None and as_of is None:
                snapshot = self.index.get(profile, words)
                rows, attributes = snapshot.rows, snapshot.attributes
            else:
                rows = self._active(profile, as_of)
                attributes = grounding.facts(rows)
            choices = grounding.select(query, attributes)
            hits = []
            if choices:
                vector = self.query_vector(profile, query)
                terms = words(query)
                for i, _ in choices:
                    row = rows[i]
                    semantic = float(
                        np.clip(
                            vector @ np.frombuffer(row["vector"], dtype="<f4"), -1, 1
                        )
                    )
                    shared = terms & words(row["text"])
                    kw = len(shared) / max(1, len(terms))
                    hits.append(
                        public(row)
                        | {
                            "score": round(0.8 * semantic + 0.2 * kw, 5),
                            "semantic": round(semantic, 5),
                            "keyword": round(kw, 5),
                            "shared": sorted(shared),
                        }
                    )
                hits.sort(key=lambda h: -h["score"])
        else:
            ranked = self.search(profile, query, limit=3, minimum=0.30, as_of=as_of)
            hits = [h for h in ranked if grounding.compatible(query, h, words)]
        return {"answer": hits[0]["text"] if hits else None, "evidence": hits[:3]}

    def timeline(self, profile, *, curated=False):
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM memories WHERE profile=? "
                + (
                    "AND NOT EXISTS(SELECT 1 FROM resolutions WHERE resolutions.profile=memories.profile AND resolutions.hidden=memories.id) "
                    if curated
                    else ""
                )
                + "ORDER BY created DESC",
                (profile,),
            )
            return [public(row) | {"active": bool(row["active"])} for row in rows]
