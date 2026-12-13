# How Codex uses Cortex across chats

Two pieces work together. [The MCP server](server.py) makes tools available. [The global instructions](AGENTS.md) tell Codex when to call them. The instructions are defaults and the model decides which calls to make. There is no transcript collector or background polling process.

## Follow a memory through three chats

1. In a local Codex chat, say “Remember that I study statistics.” Cortex can save it using observe. The operation produces an ID and version 1.
2. In a fresh chat, ask “What subject am I studying?” Codex can call recall using only the topic. MiniLM compares the question to active notes. The result includes an ID, version, source and score.
3. Say “I finished statistics and started studying probability.” If there is exactly one matching target, observe can write version 2 using the same ID. Another chat can retrieve the new note. For a precise correction outside the supported patterns, Codex can call update_memory with the version it read.

The agent can also call get_context, get_memory_history, remember, explore_graph and forget. Deletion removes every version. It needs explicit permission. Saying “skip memory for this task” asks Codex to skip both reads and writes. The host may request approval for tool calls.

## Storage and privacy

The registered stdio launcher runs in isolated Python mode using an absolute path. It calls the same Cortex engine and decision logic as the web API. It keeps a separate SQLite file at data/codex/notebook.sqlite relative to this checkout. Access works while Docker and the web server are stopped. The dashboard's Practice, Personal and shared accounts stay separate.

The integration has one notebook shared across local Codex projects for this OS user. Project labels help distinguish notes but do not enforce access control between projects. Use this only on a trusted machine and keep this checkout and its virtual environment trusted. Codex executes this checkout's launcher. Do not replace those files with unreviewed code. New notebook files are owner-only and unencrypted. Git and Docker ignore the data directory. Notes returned to Codex can become part of model context. The local database does not imply offline Codex inference.

The server screens obvious secrets, but filtering can miss sensitive text and can reject innocent statements. Store only short, user-authorized facts. Retry receipts contain opaque event IDs and fingerprints of accepted facts. A deleted note can still exist in backups and older conversations.

## Check the installation

From this repository, run these commands privately. The notes commands display potentially personal information.

```bash
codex mcp get cortex --json
.venv/bin/python -I integrations/codex/notes.py
.venv/bin/python -I integrations/codex/notes.py --history
.venv/bin/python -m pytest -q tests/test_codex.py
```

The first command checks registration. The second lists current notes and the third includes older versions. The tests create isolated files and launch fresh MCP processes from separate working directories.

## Setup after moving or reinstalling

Install the server dependencies, model files and MCP extra. Register the new absolute paths from the repository root. Keep the data directory when moving the repository. If you are replacing an existing server entry, remove that entry first. Restart the app or open a new local chat if an older chat still has its original tool list.

```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python setup_model.py
.venv/bin/python -m pip install -c requirements.txt '.[mcp]'
codex mcp add cortex -- "$PWD/.venv/bin/python" -I "$PWD/integrations/codex/server.py"
```

Merge the Cortex section of integrations/codex/AGENTS.md into your global ~/.codex/AGENTS.md, preserving other instructions. No password or API token is needed in config.toml. A higher-priority global override or more specific instructions can affect memory use.

## Disable or back up

Run `codex mcp remove cortex` and remove only the Cortex section from the global instructions. Start a new chat to verify removal. Removing the registration preserves the notebook. To back it up use `.venv/bin/python -m cortex.backup data/codex/notebook.sqlite data/codex/backup-01.sqlite` with a new filename each time.

See the [Codex MCP configuration guide](https://developers.openai.com/codex/mcp/) and [global AGENTS.md guide](https://developers.openai.com/codex/guides/agents-md/).

## Added in 0.6

The local adapter also supports memory_digest, trace_path and set_priority. Use recall or get_context with mode="fusion" or mode="advanced" to opt in to personalized retrieval. Keep broad notebook summaries limited to explicit requests. The graph, feedback and digest tools use only the Codex notebook.
