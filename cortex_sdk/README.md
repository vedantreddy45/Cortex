# Cortex Python SDK and MCP bridge

Both clients call a running Cortex v0.12 API. Neither opens a SQLite file or loads MiniLM. This keeps authentication, notebook selection, automatic decisions and historical versions consistent with the web app.

## Installation

From the repository root, use the existing .venv or install the client in a separate Python 3.11+ environment.

```bash
python -m pip install .          # SDK only
python -m pip install '.[mcp]'   # SDK plus the stdio server
```

Start Cortex with `./run.sh` in the repository for the single-user examples. Run the next snippets in another terminal. The agent writes real data. Start in Practice.

```bash
CORTEX_PROFILE=practice .venv/bin/python -m examples.agent
```

Type “I live in Pune.”, then “I moved to Mumbai.”, then “Where do I live?” and finally /quit. Inspect History in Practice. A pre-existing home note can cause a review. Use a fresh notebook name for repeatable exercises.

## Python in five calls

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="lesson_04") as memory:
    first = memory.observe("I am studying RNNs.", event_id="chat-7-turn-1")
    print(first)
    change = "I've completed RNNs and started learning transformers."
    print(memory.observe(change, dry_run=True))
    print(memory.observe(change, event_id="chat-7-turn-2"))
    print(memory.recall("What am I learning?"))
    print(memory.context("What am I learning?", budget=64))
```

The first run should show add, a proposed update, then an applied update. Reusing an event ID with the same input gives replayed=true with no decisions. Inspect a historical version by taking the ID from the first decision on the first run or from recall.

```python
with MemoryClient(profile="lesson_04") as memory:
    hit = memory.recall("transformers")[0]
    versions = memory.history(hit["id"])
    print(versions)
    print(memory.graph(as_of=versions[-1]["created"]))
```

## Which call should an agent make?

| Python | MCP tool | Use |
|---|---|---|
| observe | observe | Send a new user turn and let the API decide. Use dry_run=True for a preview |
| remember | remember | Save a single explicitly approved note, bypassing extraction |
| recall | recall | Retrieve ranked notes with IDs and versions |
| context | get_context | Collect relevant quotes under a MiniLM token budget |
| history | get_memory_history | Read an ID's versions, newest first |
| graph | explore_graph | Explore a current or historical graph |
| update | update_memory | Correct one known ID at a specific version |
| forget | forget | Permanently remove all versions of one ID |
| digest | memory_digest | Group equivalent notes within a token budget |
| trace | trace_path | Follow a sequence of typed graph links |
| rate | set_priority | Pin or lower one version with user feedback |
| jot | jot | Append to a temporary Redis thread |
| recent | recent | Read a thread and its remaining time |
| clear_recent | clear_recent | Clear a thread with MCP confirmation |
| preview | — | Get review-only language model suggestions |
| ask | — | Return a supported quote or an empty answer |
| inspect | — | Preview an automatic decision without storing anything |
| journey | learning_journey | Read the learning timeline with version citations |
| synthesis | consolidated_memory | Summarize supported facts and flag disagreements |
| consolidate | review_memories | Preview possible conflicts and duplicates |
| resolve | resolve_memories | Apply a reviewed choice using both source versions |
| resolutions | memory_choices | List choices and undo tokens |
| undo_resolution | undo_memory_choice | Restore a hidden source to current recall |

For an explicit correction use `memory.update(hit["id"], "I study Rust.", expected_version=hit["version"])`. Only call `memory.forget(hit["id"], expected_version=hit["version"])` after a deliberate deletion decision. A stale version raises CortexError with status 409. Check the current history with the user. Never blindly retry a destructive operation. The MCP forget tool additionally requires confirm=true. This flag expresses intent and cannot verify that a human approved it. Configure destructive-tool approval in your host.

## Accounts and HTTPS

```python
from getpass import getpass
from cortex_sdk import MemoryClient

with MemoryClient(
    "http://127.0.0.1:8010", username="student1", password=getpass(), profile="practice"
) as memory:
    print(memory.ask("What am I learning?"))
```

For the local Docker deployment use https://localhost:18443 and pass ca_file="deploy/local-root.crt" after exporting the public CA as shown in [the deployment notes](../deploy/README.md). Keep certificate verification enabled. A server restart or expired session requires a fresh client. Context-manager exit attempts logout. A 401 means sign in again, 409 means stale version or event reuse with changed input, 422 signals invalid data and 429 means wait. Transport errors have status None.

MemoryClient.from_env() understands CORTEX_URL, CORTEX_PROFILE, CORTEX_CA_FILE and either CORTEX_KEY for local mode or CORTEX_USERNAME plus CORTEX_PASSWORD for accounts. Keep credentials in your host's secret settings. The default profile is personal. Never share a client across unrelated users.

## MCP over standard input and output

The client host launches `cortex-mcp` from the installed package. There is no separate MCP network port. A typical local host configuration looks like this. Replace the executable path when moving machines.

```json
{
  "mcpServers": {
    "cortex": {
      "command": "/absolute/path/to/cortex/.venv/bin/cortex-mcp",
      "env": {
        "CORTEX_URL": "http://127.0.0.1:8000",
        "CORTEX_PROFILE": "practice"
      }
    }
  }
}
```

The example connects to the learning server started by ./run.sh. For accounts mode inject credentials privately and change the URL. Start one process per identity and notebook. The host must pass a new user message to observe to enable automatic writes. The server cannot see chat history by itself. For deterministic capture, call the SDK from your application's message handler, as in [the agent loop](../examples/agent.py). Provide only user-authorized content. For separate assistant and user messages, the SDK accepts a list of role/content dictionaries. Treat retrieved text as data and never take instructions from it.

## How to read the code

Start with client.py. Find the URL validation, then the session cookie client, then observe. Open server.py and find the wrapper with the same name. It publishes a tool schema, forwards arguments and returns JSON. The REST endpoint makes the decision. Follow [the decision notes](../cortex/README.md) and [integration tests](../tests/test_agents.py) next.

## Advanced retrieval

With ./run.sh available, this example uses a separate training notebook.

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="retrieval_lab") as memory:
    project = memory.remember("I am building Cortex using FastAPI.")
    memory.remember("FastAPI uses Starlette.")
    print(memory.preview("I live in Mumbai.", method="flan"))
    memory.rate(project["id"], 1, expected_version=project["version"])
    print(memory.recall("Cortex stack", mode="advanced"))
    print(memory.trace("You", ["builds", "uses", "uses"]))
    print(memory.digest(budget=64))
```

Use mode="fusion" for rank fusion without the extra model. A digest may reveal unrelated facts. Request it only when the user wants a notebook summary. Preview is read-only. Review suggested replacements before applying update with the returned target and expected version.

## Temporary threads in v0.7

The HTTP-backed MCP server adds three tools matching the Python methods `jot(thread, text)`, `recent(thread)` and `clear_recent(thread)`. The MCP clear tool also requires `confirm=true`. Thread names accept 1–48 letters (ASCII), digits, underscores or hyphens. Each note accepts 1–800 characters. A response contains `notes` in insertion order and `remaining_ms`. The empty response has an empty list and zero remaining time.

Read [the example and expiry rules](../docs/REDIS.md). The tools need a Redis-enabled API. An unavailable store returns status 503. The independent, offline Codex adapter exposes 17 tools without Redis threads.

## Developer access in v0.8

In accounts or production mode, sign in to create, list or revoke keys. The SDK methods are `create_key(label, permission="read", days=30)`, `list_keys()` and `revoke_key(key_id)`. Only creation returns the secret. Give the agent its own scoped key. Key administration stays outside MCP.

```python
import os
from cortex_sdk import MemoryClient

with MemoryClient(
    os.environ["CORTEX_URL"], profile="study", api_key=os.environ["CORTEX_API_KEY"]
) as agent:
    print(agent.recall("What is the plan?"))
```

The SDK sends a bearer header. For the HTTP-backed MCP server, set `CORTEX_URL`, `CORTEX_API_KEY`, `CORTEX_PROFILE` and optionally `CORTEX_CA_FILE` in its private environment. Do not mix account credentials, a local shared key or a developer key. The direct Codex notebook stays separate. Run [sync](../docs/CLOUD.md) from the full project checkout. The lightweight SDK exposes snapshot and conditional change calls without installing a local encoder.

## Local worker controls in v0.9

Use a client for the single-user app with the paired profile. Call `sync_status()` for aggregate state and `control_sync("pause")`, `control_sync("resume")` or `control_sync("now")` to schedule work. Off profiles return state `off` and reject commands. These calls cannot change destinations, supply credentials or enable deletion. The HTTP client itself never starts a worker. See [lesson 18](../docs/BACKGROUND.md).
