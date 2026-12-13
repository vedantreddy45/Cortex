"""Two types of disposable state. SQLite stays authoritative for saved facts."""

import hashlib
import json
import secrets

import numpy as np
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

CACHE_SECONDS = 300
THREAD_SECONDS = 1800
MAX_NOTES = 20

# Redis runs a script atomically. Two writers cannot both reset the deadline.
# The whole thread expires together, even if the user keeps adding notes.
_THREAD = """
local k = KEYS[1]
if ARGV[1] == 'clear' then
  redis.call('DEL', k)
elseif ARGV[1] == 'add' then
  redis.call('RPUSH', k, ARGV[2])
  redis.call('LTRIM', k, -tonumber(ARGV[3]), -1)
  redis.call('EXPIRE', k, ARGV[4], 'NX')
end
return {redis.call('PTTL', k), redis.call('LRANGE', k, 0, -1)}
"""


class Unavailable(Exception):
    """Do not disclose Redis connection details to clients."""


class Temporary:
    def __init__(self, url, database_id):
        # Keep failures brief. Retrying an append after a timeout could duplicate it.
        self.client = Redis.from_url(
            url,
            socket_connect_timeout=0.25,
            socket_timeout=0.4,
            retry=Retry(NoBackoff(), 0),
            protocol=2,
        )
        self.database_id = database_id

    def key(self, kind, profile, value):
        # Unambiguous boundaries and no raw query, user or thread in key names.
        encoded = json.dumps([self.database_id, profile, value]).encode()
        return f"cortex:v7:{kind}:" + hashlib.sha256(encoded).hexdigest()

    def vector(self, profile, query, encode):
        # Only reuse deterministic MiniLM work. Candidate notes, scores, graph
        # links and version checks are always read afresh. Bump v1 if models change.
        key = self.key("minilm-v1", profile, query)
        try:
            raw = self.client.get(key)
            if raw is not None and len(raw) == 384 * 4:
                vector = np.frombuffer(raw, dtype="<f4")
                if np.isfinite(vector).all() and abs(np.linalg.norm(vector) - 1) < 1e-4:
                    return vector
        except (RedisError, OSError):
            return encode(query)
        vector = encode(query)
        try:
            self.client.set(key, vector.astype("<f4").tobytes(), ex=CACHE_SECONDS)
        except (RedisError, OSError):
            pass  # Losing a cache entry must never lose a search.
        return vector

    def thread(self, profile, thread, action="read", text=""):
        key = self.key("thread", profile, thread)
        try:
            ttl, items = self.client.eval(
                _THREAD, 1, key, action, text, MAX_NOTES, THREAD_SECONDS
            )
            if ttl == -1:
                raise Unavailable
            return {
                "notes": [item.decode() for item in items],
                "remaining_ms": max(ttl, 0),
            }
        except (RedisError, OSError, UnicodeError):
            # A failed read is different from an empty thread. Never silently
            # fall back to permanent storage for something meant to disappear.
            raise Unavailable from None


def attach(memory, url):
    # A new SQLite database gets a different namespace, even on a shared Redis.
    with memory.connect() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS redis_scope (id INTEGER PRIMARY KEY, salt TEXT NOT NULL)"
        )
        db.execute(
            "INSERT INTO redis_scope VALUES(1, ?) ON CONFLICT DO NOTHING",
            (secrets.token_hex(16),),
        )
        salt = db.execute("SELECT salt FROM redis_scope WHERE id=1").fetchone()[0]
    memory.temporary = Temporary(url, salt)
    return memory.temporary
