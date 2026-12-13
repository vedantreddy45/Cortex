# Testing notes

Run from the root of Cortex. Tests load the real MiniLM model and use isolated temporary SQLite files. They do not need a running server or an Ollama installation.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -vv -k stale
.venv/bin/ruff check cortex tests examples setup_model.py
.venv/bin/ruff format --check cortex tests examples setup_model.py
```

## Read a test in three steps

Open [test_stale_batch_rolls_back](test_workflow.py). First, arrange the scenario by saving a note and changing it. Second, act by importing two facts. The second fact refers to an outdated version. Finally, assert both the HTTP response and the database contents. A correct error message alone would miss a partially saved batch.

| Edge case | Expected behavior |
|---|---|
| Four parallel submissions with extra spaces | One current row |
| No shared words | Meaning can recover a paraphrase |
| Empty profile | Ask returns null with no evidence |
| Assistant statements, questions and repeated sentences | Only distinct eligible user quotes appear |
| Invalid role, batch, cutoff, timestamp or token count | HTTP 422 and no new rows |
| Replacement points at another notebook | HTTP 404 and full rollback |
| A second writer got there first | HTTP 409 for a version-checked edit |
| Delete after multiple edits | Older snapshots cannot recover deleted records |
| Model returns a boolean, negative index or unknown index | Reject the selection |
| Timeout or unconfigured local model | Report failure without silently storing guesses |
| Backup destination already exists | Refuse to overwrite |

[Core tests](test_cortex.py) exercise the Python engine and the original HTTP endpoints. [Workflow tests](test_workflow.py) drive imports, historical retrieval, backup and optional model handling. Simulated responses keep model edge cases reproducible. They cannot measure the quality of an installed language model.

## Optional browser test

Install Playwright separately if you want to run a real browser. The test starts its own temporary server on a free loopback port. Do not point it at Personal.

```bash
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
PYTHONPATH=. .venv/bin/python tests/browser_check.py
```

With an existing Chrome installation, skip the browser download and set CHROME_BIN to the executable's absolute path. The script checks a sample conversation, reviewed replacement, citations, historical search, JSON export, deletion and narrow-screen overflow.

## Add a regression test

Before changing a rule, write one example that should match and one very similar example that should be ignored. Run the failing test first. Make the smallest fix, then run the full suite. Avoid asserting an exact floating-point similarity across CPUs. Prefer checking the order of hits and the selected memory ID.

## Account and graph labs

[Account and graph tests](test_accounts_graph.py) use temporary users and HTTPS test clients. Follow the same memory ID across two logins. The second account must see no rows in search, graph, history or preview. An edit using that ID must fail. A delete must affect zero rows. Finally the first user signs in again to prove the original still exists.

The time-based test replaces the monotonic clock. This lets us check an eight-hour expiry without waiting eight hours. A separate test changes the account revision to revoke sessions before their expiry. Invalid login payloads are checked for reflected passwords.

Graph tests check two-hop relationships, source merging, deletion and earlier snapshots. The browser check runs twice, once with ordinary notebooks and once with accounts. The second run signs in, traverses edges, checks evidence and switches users.

## Deployment test

[smoke.py](../deploy/smoke.py) talks over real HTTPS to the local Docker stack. See the [deployment guide](../deploy/README.md) before running it. The restart option ends active sessions and should only be used on an isolated stack. CI builds the image, starts a disposable stack, runs this check and takes the stack down.

## Agent tests in v0.4

The full suite now needs the MCP extra. From a fresh checkout, after the regular server setup, install the SDK and run the focused suites.

```bash
.venv/bin/python -m pip install -c requirements.txt '.[mcp]'
.venv/bin/python -m pytest -q tests/test_automatic.py tests/test_agents.py
```

[Decision tests](test_automatic.py) use real embeddings and temporary databases. Look for three distinct kinds of failure.

| What might go wrong | Test strategy |
|---|---|
| A new interest overwrites a different one | Compare “also” with explicit completion and ambiguous updates |
| Duplicate message delivery causes repeated edits | Submit the same ID concurrently and retry after a newer update and deletion |
| A database exception leaves partial notes or a stuck receipt | Fail the second write deliberately, then retry the same ID |

[Agent integration tests](test_agents.py) start FastAPI on a random loopback port with temporary accounts. The SDK test checks login, account separation, dry runs, history and stale deletion. The MCP test launches a separate process and negotiates an actual MCP session. It discovers eleven tools and calls each, including a rejected deletion before confirmation. The test reads structuredContent to detect regressions where a tool returned only human-readable text.

The [deployment check](../deploy/smoke.py) also submits two turns over HTTPS and checks replay handling, history isolation and versioned deletion against the running container.

## Codex cross-chat tests

[test_codex.py](test_codex.py) uses a temporary launcher directory. It starts independent MCP processes from different working directories, then verifies that the same memory ID survives a write, an edit and a later search. The test checks old versions, restrictive file permissions, secret screening and invalid snapshot dates. It never connects to your real Codex notebook. See [the integration guide](../integrations/codex/README.md) for setup and inspection.

## v0.5 and v0.6

[The new suite](test_intelligence.py) exercises real FLAN-T5 and cross-encoder inference. Controlled scores isolate the replacement gate from model variation. Cases include contradictory statements, numeric differences, C versus C++, pinning a stale version, account boundaries, graph cycles, time travel, identical ranks and concurrent ranking.

The Chrome check additionally verifies explicit language-model review, token counts, pinned feedback, a ranking explanation and typed path traversal. The production smoke test checks both lazy model loads inside the container. To reproduce the small quality comparison independently run `.venv/bin/python -m benchmarks.run`.

## Redis edge cases

Use the disposable Redis container in [lesson 16](../docs/REDIS.md), then run the suite with the test URL.

```bash
CORTEX_TEST_REDIS_URL=redis://127.0.0.1:6380/0 .venv/bin/python -m pytest -q
```

Without that variable, real Redis cases skip and fallback tests still run. CI supplies a fresh Redis service. Tests cover expiration without renewal, concurrent appends, malformed cache entries, fresh results after edits and deletes, thread and database boundaries, and SDK and MCP calls. The Compose smoke test checks account isolation. Never point tests at a production service.

## PostgreSQL and sync

[Cloud tests](test_cloud.py) run on temporary SQLite files. Set `CORTEX_TEST_POSTGRES_URL` to a disposable PostgreSQL 17 database with pgvector to repeat the matrix. Tests create accounts and records. Never supply a real service. CI provides pgvector and Redis. Run `.venv/bin/python -m pytest -q tests/test_cloud.py` to exercise both sides.

Predict what happens when a reply is lost after a successful push, two devices edit the same ID, or a token is used against a different profile. The tests check stored state after each operation. The browser check also exercises key creation, hiding the secret and revocation.

## Local background sync

Run `.venv/bin/python -m pytest -q tests/test_background.py`. The tests simulate temporary failures and rejected keys, check the file lock and use two real loopback servers for a complete round trip. The browser check also pauses and resumes the worker at phone width and confirms that refreshing notes preserves a draft.
