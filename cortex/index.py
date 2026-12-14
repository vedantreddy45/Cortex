"""Bounded, per-engine SQLite search snapshots. The database owns all writes."""

import sqlite3
from collections import OrderedDict, defaultdict
from functools import cached_property
from threading import Lock
from weakref import finalize

import numpy as np

from .migrations import VISIBLE


class Snapshot:
    def __init__(self, rows, words):
        self.rows = tuple(rows)
        self.terms = []
        postings = defaultdict(list)
        for i, row in enumerate(rows):
            terms = words(row["text"])
            self.terms.append(terms)
            for term in terms:
                postings[term].append(i)
        self.postings = dict(postings)
        if rows:
            self.vectors = np.frombuffer(
                b"".join(row["vector"] for row in rows), dtype="<f4"
            ).reshape(len(rows), -1)

    @cached_property
    def attributes(self):
        from .grounding import facts

        return facts(self.rows)

    def rank(self, vector, terms, mode, minimum, limit):
        if not self.rows:
            return []
        # A single matrix-vector operation avoids thousands of Python calls.
        # einsum avoids firing up a BLAS thread pool for each concurrent request.
        similarities = np.clip(
            np.einsum("ij,j->i", self.vectors, vector), -1, 1
        ).astype(float)
        keywords = np.zeros(len(self.rows))
        for term in terms:
            if term in self.postings:
                keywords[self.postings[term]] += 1
        keywords /= max(1, len(terms))

        def combine():
            if mode == "keyword":
                return keywords
            if mode == "semantic":
                return similarities
            return 0.8 * similarities + 0.2 * keywords

        scores = combine()
        # Leave room for float32 reduction order and five-place rounded
        # ties. Recompute all finalists with the original scalar calculation.
        floor = minimum - 2e-6
        if len(scores) > limit:
            floor = max(floor, np.partition(scores, -limit)[-limit] - 1.3e-5)
        hits = []
        candidates = np.flatnonzero(scores >= floor)
        if mode == "keyword":
            # Equal overlap counts are frequent. Preserve newest-first order
            # without recomputing semantic scores for thousands of tied notes.
            candidates = candidates[
                np.argsort(-scores[candidates], kind="stable")[:limit]
            ]
        for i in candidates:
            sem = min(1.0, max(-1.0, float(vector @ self.vectors[i])))
            kw = float(keywords[i])
            score = {"semantic": sem, "keyword": kw, "hybrid": 0.8 * sem + 0.2 * kw}[
                mode
            ]
            if score >= minimum:
                hits.append(
                    (
                        self.rows[i],
                        round(score, 5),
                        round(sem, 5),
                        round(kw, 5),
                        sorted(terms & self.terms[i]),
                    )
                )
        return sorted(hits, key=lambda hit: -hit[1])[:limit]


class SQLiteIndex:
    """Compare data_version only on the same read-only connection, under a lock."""

    def __init__(self, path):
        self.path = path.resolve()
        self.lock = Lock()
        self.cache = OrderedDict()
        self.reader = None

    def close(self):
        with self.lock:
            if self.reader is not None:
                self.cleanup()
                self.reader = None
            self.cache.clear()

    def get(self, profile, words):
        with self.lock:
            stat = self.path.stat()
            identity = (stat.st_dev, stat.st_ino)
            if self.reader is None or self.identity != identity:
                if self.reader is not None:
                    self.cleanup()
                self.reader = sqlite3.connect(
                    self.path.as_uri() + "?mode=ro", uri=True, check_same_thread=False
                )
                self.reader.row_factory = sqlite3.Row
                self.cleanup = finalize(self, self.reader.close)
                self.identity = identity
                self.epoch = None
            # All writes use other connections. A commit from another process,
            # including a sync, edit, hide or delete, invalidates every snapshot.
            version = self.reader.execute("PRAGMA data_version").fetchone()[0]
            if self.epoch != version:
                self.cache.clear()
                self.epoch = version
            if profile in self.cache:
                self.cache.move_to_end(profile)
                return self.cache[profile]
            rows = self.reader.execute(
                "SELECT * FROM memories WHERE profile=? AND active=1 AND "
                + VISIBLE
                + " ORDER BY created DESC,id",
                (profile,),
            ).fetchall()
            snapshot = Snapshot(rows, words)
            if len(rows) <= 10000:
                self.cache[profile] = snapshot
                while (
                    len(self.cache) > 8
                    or sum(len(v.rows) for v in self.cache.values()) > 10000
                ):
                    self.cache.popitem(last=False)
            return snapshot
