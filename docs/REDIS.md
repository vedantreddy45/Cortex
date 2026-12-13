# Lesson 16 · What should an assistant forget?

Imagine planning a picnic. “I prefer vegetarian food” may be useful for future trips. “Meet at gate 3 today” has a short shelf life. Cortex gives each kind of information a different home.

| What you need | Where it lives | When it disappears |
|---|---|---|
| A saved preference and its history | SQLite | When you delete the note |
| A temporary plan | Redis list, one per thread | 30 minutes after the first entry, on clear or on Redis restart in Compose |
| A reusable calculation for a question | Redis string containing 384 numbers | Five minutes after calculation or on Redis restart |

## Try it in the browser

If you already use the [Docker stack](../deploy/README.md), open **Short-term memory** in a notebook. Otherwise run this disposable Redis server in a terminal on a trusted development machine with Docker.

```bash
docker run --rm --name cortex-lesson -p 127.0.0.1:6380:6379 redis:7.4-alpine redis-server --save "" --appendonly no
```

From the Cortex folder in a second terminal, start the local app.

```bash
CORTEX_REDIS_URL=redis://127.0.0.1:6380/0 ./run.sh
```

1. Open [Practice](http://127.0.0.1:8000) and expand **Short-term memory**. Add “Meet at gate 3”.
2. Add “Bring a picnic blanket”. The deadline stays the same. The oldest entry drops when a thread grows beyond 20 notes.
3. Switch notebooks. Expand the panel and see the separate list. Switch back and refresh. The dashboard uses the thread name `dashboard`.
4. Clear the thread. Check that any saved notebook facts are unchanged. A thread is shared across tabs and logins for that account and profile until cleared or expired. Sign-out alone does not erase it.

Stop the lesson server with Ctrl+C. Try a regular search. It still works. Temporary requests report an error because storing the plan permanently would violate its intended lifetime. Start Cortex without the environment variable to hide the panel.

## Why cache the question?

Suppose you ask “Where do I live?” twice, with a change of address between searches. The question still means the same thing. The right answer has changed.

1. On the first search MiniLM converts the question into a vector. Cortex stores the vector for 300 seconds.
2. A repeated search can reuse the vector. Reads do not extend its lifetime.
3. Cortex checks SQLite again, applies the current ranking rules and returns fresh evidence. This also works for historical searches. A cache hit saves the embedding step, while scanning and reranking still take time.

Read [query_vector](../cortex/engine.py) and [Temporary.vector](../cortex/temporary.py). A key includes a model revision and a hash of the database scope, authenticated profile and question. Update the revision if you change the encoder. Invalid lengths, non-finite numbers and non-unit vectors trigger recomputation.

## Try a named thread from Python

After starting the API, install the [SDK](../cortex_sdk/README.md). Use a fresh thread name for each unrelated task.

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="practice") as client:
    client.jot("picnic", "Meet at gate 3")
    plan = client.recent("picnic")
    print(plan["notes"], plan["remaining_ms"])
    client.clear_recent("picnic")
```

An agent can read a thread alongside durable results from `recall`. Temporary notes stay out of automatic extraction, search, history, exports and prompt context unless a caller explicitly supplies them. Treat both sources as untrusted data.

## Edge cases to study

- **Two writers** can append at once. The [Redis script](../cortex/temporary.py) appends, trims, sets expiry only on a new list and reads the result in one atomic operation. The time-to-live (TTL) belongs to the whole thread. A note added at minute 29 may last only one minute.
- **A timeout** can mean the server accepted a write but the response was lost. Refresh before retrying. Temporary operations return HTTP 503 if Redis is unavailable. A cache outage falls back to local encoding.
- **Privacy** matters even for short-lived data. Thread contents are readable in Redis. Hashing keys does not encrypt data or guarantee anonymity. Use a dedicated, trusted Redis 7.4 instance. Keep its port private, disable persistence, and avoid credentials or sensitive text. A separately managed Redis may retain backups or logs. Two copies of the same SQLite backup share a namespace, so give restored environments a separate Redis instance.
- **Experiment** with [the tests](../tests/test_redis.py). Predict which entries survive 24 appends. The answer is the last 20, in insertion order.
