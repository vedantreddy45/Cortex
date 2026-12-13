# Cortex lab manual

**Python 3.14 · FastAPI · SQLite · ONNX Runtime · MCP · Docker**

Cortex stores versioned facts, retrieves them by meaning and shows which original note supports each result. A separate language model proposes changes for review. The system runs on a CPU after the initial downloads.

[Portfolio walkthrough](docs/PORTFOLIO.md) · [15 learning lessons](docs/LEARN.md) · [Measured results](benchmarks/README.md) · [Build the offline demo](portfolio/README.md) · [Release notes](CHANGELOG.md)

![Cortex showing grouped evidence and an explained result](docs/ranking.png)

## First run

From the unpacked source directory on Linux with Python 3.14 and venv installed, run `./run.sh`. Open [the memory lab](http://127.0.0.1:8000). First setup installs dependencies and verifies approximately 138 MiB of [model assets](docs/MODELS.md). Later runs can work offline. Stop with Ctrl+C. Use `PORT=8100 ./run.sh` if needed.

For a safe demo, run `.venv/bin/python -m examples.release_demo` in another terminal. It uses temporary data. For the SDK, MCP tools and full tests install `.venv/bin/python -m pip install -c requirements.txt '.[mcp]'` once.

## What changed

| Release | Experiment | Where to look |
|---|---|---|
| 0.9 | Watch two local notebooks reconcile in the background | [Automatic sync lab](docs/BACKGROUND.md) |
| 0.8 | Compare SQLite with pgvector, create a scoped key and sync a notebook | [Server and offline lab](docs/CLOUD.md) |
| 0.7 | Keep a temporary plan separate from saved notes | [Short-term memory and caching](docs/REDIS.md) |
| 0.5 | Review a possible conflict and consolidate paraphrases | Import a conversation → FLAN-T5, then Memory digest |
| 0.6 | Compare five ranking strategies and see their evidence | Choose Rank fusion or Cross-encoder and open Why this result? |
| 0.6 | Follow a typed path through several notes | Knowledge graph → Trace path |

On [28 hand-authored questions](benchmarks/cases.json), fusion found 20 of 20 expected first results with one false match on eight unanswered questions. Hybrid found 19 of 20 with no false matches. It remains the default. [Read the failures and timings](benchmarks/README.md).

## Codex cross-chat memory

The [Codex integration](integrations/codex/README.md) runs Cortex directly over stdio. It uses an isolated, persistent notebook across local Codex chats. No running web service or Docker login is required. The [instructions template](integrations/codex/AGENTS.md) explains automatic recall and selective updates. Inspect your notes privately with `.venv/bin/python -I integrations/codex/notes.py`.

## Choose a mode

| Goal | Start | Data |
|---|---|---|
| Study with existing notes | `./run.sh` | data/cortex.sqlite on port 8000 |
| Try separate accounts locally | `./shared.sh` | data/accounts.sqlite on port 8010 |
| Operate the HTTPS stack | [Deployment guide](deploy/README.md) | Separate Docker volume, localhost port 18443 by default |

Each mode uses its own storage by default. Switching modes leaves your original notebooks intact. Accounts are provisioned by the operator. No default password or open sign-up page is included.

## Connect an agent

The [Python SDK and MCP guide](cortex_sdk/README.md) covers installation, authenticated connections, tool names, version checks and host configuration. For a fresh checkout run `.venv/bin/python -m pip install -c requirements.txt '.[mcp]'` after server setup.

With ./run.sh running, start the example in a second terminal. Practice is a real notebook. Use a fresh profile such as lesson_04 if you want to keep the experiment separate.

```bash
CORTEX_PROFILE=practice .venv/bin/python -m examples.agent
```

Try these four turns in an empty notebook.

| You type | Expected result |
|---|---|
| I am learning RNNs. | Add a study fact |
| I am learning RNNs. | Skip the duplicate |
| I've completed RNNs and started learning transformers. | Update the original ID to version 2 |
| What am I learning? | Retrieve the current study note |

Type /quit to leave. Refresh the dashboard to see the saved versions. The example agent calls observe on every new user turn. The dashboard import remains a manual preview. An MCP host must be configured to invoke observe. No conversation is monitored in the background.

## Try accounts and the knowledge graph

After the initial Python setup, run `./shared.sh`. The first run asks for your username and password in the terminal. Open [the accounts lab](http://127.0.0.1:8010) and sign in. To create a second account from another terminal in the same folder, run `.venv/bin/python -m cortex.accounts create student2`.

Save “I am building Cortex using Python.” Open **Knowledge graph**, click Cortex, then Python. Expand Evidence to inspect the source sentence. Edit Python to Rust and compare the graph using an earlier timeline snapshot. Sign out and switch accounts to check notebook isolation.

![Graph explorer in a temporary example account](docs/graph.png)

## Try the full workflow in five minutes

1. In an empty Practice notebook, open **Import a conversation → Try sample → Preview facts**. If you already have practice notes, review the related facts before ticking the ones you want.
2. Click **Save selected**. The three facts are stored. The assistant's question is ignored.
3. Ask “Where do I live?” using **Ask**. Check the quote, source turn, version and score. Search lets you experiment with a different scoring method and cutoff.
4. Paste `User: I now live in Mumbai.` and preview again. Tick the sentence and select **Replace: I live in Pune.** Save the change.
5. Open **Timeline & export**. Choose **Search from here** beside the original Pune version. Ask the same question, then click **Back to now** and ask again. Watch the evidence change.
6. Restart the server. The updated facts survive. Deleting a note removes every version, including historical search results.

## Study notes

| Read in order | What you will learn |
|---|---|
| [RNNs to embeddings](docs/LEARN.md) | Why an embedding can find a paraphrase |
| [Advanced labs](docs/ADVANCED.md) | Language models, consolidation, aging, ranking and graph paths |
| [Practice notebook](examples/README.md) | Run the local and agent examples |
| [Engine notes](cortex/README.md) | Extraction, vectors, transactions and time travel |
| [Deployment notes](deploy/README.md) | Docker, HTTPS, accounts, backups and recovery |
| [Testing notes](tests/README.md) | How to turn failure cases into regression tests |

## Study without the web server

From the project root, run any of these after setup.

```bash
.venv/bin/python -m examples.lesson
.venv/bin/python -m examples.workflow
.venv/bin/python -m examples.chat
.venv/bin/python -m examples.evaluate
.venv/bin/python -m pytest -q
```

In chat try `/remember I prefer coding in Python.`, then `Which programming language do I like?` and `/quit`. Chat quotes the nearest matching note. It shares the default Personal database. The lesson, evaluation and automated tests use temporary databases.

## Architecture

```text
Conversation → Preview → Review → Save selected facts
Browser → FastAPI → Memory.save   → MiniLM → SQLite (text + vector + version)
                  → Memory.search → MiniLM → compare with active vectors
                                           → rank, filter and return evidence
Python applications → Memory.context → fit whole notes into a token budget
```

- [Encoder](cortex/encoder.py) runs a pretrained transformer with ONNX Runtime.
- [Engine](cortex/engine.py) normalizes whitespace, prevents identical case-sensitive duplicates, keeps edit history and scores matches. Two independently entered conflicting facts can coexist. Use Edit to explicitly replace a fact.
- [API](cortex/api.py) handles HTTP requests. [Browser UI](cortex/index.html) uses plain HTML, CSS and JavaScript.
- [Tests](tests/test_cortex.py) cover persistence, simultaneous writes, profile filtering, input validation, ranking, versioning, deletion, HTTP and context size.

## HTTP example in single-user mode

With the server running, use another terminal.

```bash
curl -H 'X-Cortex-Key: local' -H 'Content-Type: application/json' \
  -d '{"text":"I prefer coding in Python."}' http://127.0.0.1:8000/v1/practice/memories
curl -H 'X-Cortex-Key: local' -H 'Content-Type: application/json' \
  -d '{"query":"Which programming language do I like?","limit":3}' http://127.0.0.1:8000/v1/practice/search
```

All paths below start with `/v1/{profile}`. Use practice or personal to share data with the UI. Other profile names create separate namespaces.

| Method | Path | Input |
|---|---|---|
| GET | /background | State, last check, counts and next wait for the selected profile |
| POST | /background/{action} | Local worker controls. Choose pause, resume or now |
| GET / POST | /sync | Account mode only. Read a current snapshot or apply one expected-version change. See [sync rules](docs/CLOUD.md) |
| GET / POST / DELETE | /short-term/{thread} | Read, append a text field or clear one Redis thread. Returns notes and remaining_ms |
| GET / POST | /memories | List current notes or save a text field |
| PATCH | /memories/{id} | text, expected_version for stale edit detection |
| POST | /observe | New messages, optional event_id and dry_run. Returns add, update, skip or review decisions |
| POST | /preview | messages with role and content, optional method (rules, minilm, flan or ollama). No writes |
| POST | /import | facts containing text and turn, plus replace_id and expected_version for replacements |
| POST | /ask | query and optional as_of, returns the closest quote and evidence |
| GET | /graph | Optional as_of timestamp. Returns nodes, directed edges and evidence keyed by memory ID |
| GET | /timeline | All surviving versions in the profile, newest first |
| GET | /memories/{id}/history | Newest version first |
| DELETE | /memories/{id} | Deletes every version of this note. Optional expected_version query parameter protects against stale deletes |
| POST | /search | query, mode (hybrid, semantic, keyword, fusion or advanced), minimum (0–1), limit (1–50), optional as_of |
| POST | /context | query, mode and budget (1–4096 MiniLM tokens) |
| POST | /digest | budget and optional as_of. Returns grouped evidence and token counts |
| POST | /trace | start, relations (1–4 strings), optional as_of |
| POST | /memories/{id}/priority | expected_version, priority (-1 lower, 0 normal, 1 pinned) |

Use an ISO timestamp including timezone for as_of. Copy created from a timeline row to preserve microsecond precision. Preview supports 1–20 messages of up to 4,000 characters each and up to 40 candidate sentences. FLAN review accepts up to 16 eligible short sentences. Each imported quote must fit the normal note limits.

In accounts mode, use a cookie-aware HTTP client and set `X-Cortex-Client: web` on every request. POST a JSON object with name and password to /auth/login. Retain the session cookie, call /auth/me to check the current identity and POST /auth/logout to revoke it. Notebook requests identify the owner from that session. The shared local key cannot grant access. See [identity notes](cortex/README.md#8-identity-and-authorization).

## Backups and recovery

**Download history** exports one notebook as readable JSON including previous versions. Keep that file private. For a restorable copy with vectors and all notebooks, use the SQLite backup tool after the first run.

```bash
.venv/bin/python -m cortex.backup data/cortex.sqlite data/backup-01.sqlite
.venv/bin/python -m cortex.backup data/backup-01.sqlite data/restored.sqlite
CORTEX_DB=data/restored.sqlite PORT=8100 ./run.sh
```

The last command opens a separate copy at http://127.0.0.1:8100. Choose a new filename each time. Originals stay untouched. Backup files can retain deleted information.

## Try neural extraction offline

Paste “I relocated to Delhi.” in Import a conversation. Compare **English rules** with **Rules + MiniLM**. The second method compares unrecognized first-person sentences to labeled examples. It shows the nearest example and score. Manually tick a prediction to confirm it. No extra model is required.

## Optional local Ollama

The default English rules work without a second model. If you already run Ollama locally, start Cortex with `CORTEX_OLLAMA_MODEL=your-installed-model ./run.sh` using the actual name of a local model. Choose Local Ollama under Import a conversation. Only filtered candidate sentences go to the service at 127.0.0.1 on port 11434. Use a locally hosted model for offline operation. Confirm the preview before saving. If the service fails, choose English rules and preview again.

## Boundaries

Keep ./run.sh and ./shared.sh on loopback. The following shared-key behavior applies only to ./run.sh. The default header value is public. Set CORTEX_KEY in the server environment for an optional shared key. Anyone with that key has access to every notebook. Data in data/cortex.sqlite is unencrypted. Deletion removes database records, without secure disk erasure. Avoid secrets and treat retrieved text as untrusted data. CORTEX_DB overrides the server and account CLI path. The chat example always opens the original local database.

Search scans all current notes in one profile. Use short English sentences, up to 800 characters and 256 model tokens. Changing encoders would require regenerating stored vectors. Conversation extraction proposes exact quotes. Topic matches flag possible replacements and do not prove a contradiction. The secret filter is incomplete. Ask quotes stored evidence and can return a related but incorrect match. The model weights stay fixed. Graph edges come from explicit English patterns. Automatic updates use explicit English change patterns. Ambiguous changes require review. The Docker deployment is designed for one host and one API process.
