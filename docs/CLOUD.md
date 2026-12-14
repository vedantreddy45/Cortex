# Lesson 17 · One notebook on two machines

Imagine writing “Meet at the library” on your laptop while offline. Your study agent runs on another computer. How can it read the new plan later? What if a teammate using the same account changed it to “Meet at the café” while you were offline?

In this lab you will run both computers on one machine. Use fictional data and a separate profile. The same sync client can target a trusted HTTPS Cortex server later.

## 1. Follow the data

```mermaid
flowchart LR
    L[(Local SQLite)] <--> S[Sync command]
    S <-->|Scoped developer key| A[Cortex API]
    Agent[Agent or SDK] --> A
    A --> K[Check owner, profile and permission]
    K --> P[(PostgreSQL and pgvector)]
    K -. optional .-> R[(Temporary Redis)]
```

| Component | Job | What crosses the network? |
|---|---|---|
| Local SQLite | Save notes while offline | Only the selected profile participates |
| Sync client | Compare the last agreed versions to both current copies | Downloads the active snapshot and deletion IDs. Sends individual changes on apply |
| Server | Authenticate each call and check the version before writing | IDs, current text, version numbers and deletion markers |
| PostgreSQL | Store accounts, developer key fingerprints, notes, history, priorities and receipts | The server alone connects to this database |
| pgvector | Store 384 numbers per note and calculate distances | Each side generates its own vectors |
| Redis | Cache question vectors and keep temporary plans | No Redis content is synchronized |

**Manual sync is opt-in, on demand and per notebook.** It transfers all eligible current facts in the named profile. Separate private notes into another profile before applying. Login sessions, API keys, source labels, past versions, votes, model weights, backups and temporary threads are outside the sync payload. API authentication uses the key in a request header. The remote service can read the synchronized text.

## 2. Choose a server

You can practise against the SQLite accounts server with `./shared.sh` on port 8010 after running the [quick start](../README.md#quick-start). Use `http://127.0.0.1:8010` in step 4 and omit the custom CA setting. For the full PostgreSQL lab, follow the steps below.

### A separate PostgreSQL stack

Use Docker Compose on Linux and Python 3.14. Run the [initial setup](../README.md#quick-start) once for the local Python environment and pretrained models. Stop the single-user server if you wish. From the project root run the following Bash commands. The two database passwords are generated locally for this new installation. Keep the file private and reuse it for future starts.

```bash
# Run this block only for a fresh project. Never overwrite existing credentials.
mkdir -p data
if [ ! -e data/pg.env ]; then
  (umask 077
   set -C
   exec > data/pg.env || exit 1
   printf 'CORTEX_PG_ADMIN=%s\n' "$(openssl rand -hex 32)"
   printf 'CORTEX_PG_APP=%s\n' "$(openssl rand -hex 32)"
  )
fi
export COMPOSE_FILE=compose.yaml:compose.postgres.yaml
export COMPOSE_PROJECT_NAME=cortexpg
export CORTEX_HTTP_PORT=28080 CORTEX_HTTPS_PORT=28443
.venv/bin/python -m pip download --only-binary=:all: -r requirements.txt -d deploy/wheels
docker build --network=none -t cortex-memory:0.12-dev .
docker compose --env-file data/pg.env up -d --no-build --wait
docker compose --env-file data/pg.env exec api python -m cortex.accounts create student1
docker compose --env-file data/pg.env exec -T edge cat /data/caddy/pki/authorities/local/root.crt > deploy/local-root.crt
curl --cacert deploy/local-root.crt https://localhost:28443/v1/health
```

Check for `"storage":"postgresql"`. The two Compose files merge into one stack. A separate project name gives PostgreSQL its own data volume. Existing SQLite accounts and memories stay where they are. The bootstrap script creates a restricted application role and installs the vector extension when the database volume is first created. Changing the environment file alone cannot rotate an existing database password.

Use a trusted local certificate for the [dashboard](https://localhost:28443) or use the SDK with the exported CA. For an existing managed PostgreSQL database, see the [operator notes](../deploy/README.md#postgresql-and-pgvector). You do not need a cloud provider to complete this exercise.

## 3. Give one agent one notebook

Sign in and open **Developer API keys**. Enter a label, a notebook such as `study`, a permission and an expiry of 1–365 days. Copy the new secret into a password manager. The dashboard only shows the full secret when it is created. Use **Hide key** or collapse the panel when done.

- **Read** allows querying that profile, including its history, current sync snapshot and temporary threads. Use this for an agent that only answers questions.
- **Read and write** also allows edits, sync uploads and deletions. Use this for the lab. An ordinary agent cannot issue more keys with its bearer token.
- **Revoke** stops future requests using that key. Expiry, account disablement and password reset also invalidate authorization. Signing out only ends the browser session.

The server stores a SHA-256 fingerprint of a random secret. Passwords use a separate salted scrypt verifier. Keep keys out of prompts, memory text, shell history and Git. A write key authorizes deletions even though the CLI requires an extra deletion flag.

### Alternative for a local certificate

If the browser does not trust the local CA, run this snippet inside the project Python interpreter. The SDK verifies the server with the exported certificate. Use a private terminal since this displays the newly issued secret once.

```python
from getpass import getpass
from cortex_sdk import MemoryClient

with MemoryClient(
    "https://localhost:28443",
    profile="study",
    username="student1",
    password=getpass(),
    ca_file="deploy/local-root.crt",
) as owner:
    grant = owner.create_key("Laptop sync", permission="write", days=7)
    print(grant["api_key"])
```

## 4. Practise a two-way sync

In Bash, create a disposable local notebook. The first command writes only to this demo file. The CLI expects an existing single-user SQLite database, a profile, a server URL and a key. For a public service use its HTTPS origin and omit the local CA variable if its certificate is publicly trusted.

```bash
.venv/bin/python -c 'from cortex.engine import Memory; Memory("data/study-demo.sqlite").save("study", "I live in Pune.")'
export CORTEX_URL=https://localhost:28443
export CORTEX_CA_FILE=deploy/local-root.crt
read -rs -p 'Developer key: ' CORTEX_API_KEY
echo
export CORTEX_API_KEY

# Preview first. Expect one push in a fresh lab.
.venv/bin/python -m cortex.sync --db data/study-demo.sqlite --profile study

# Recheck the destination and send the current note.
.venv/bin/python -m cortex.sync --db data/study-demo.sqlite --profile study --apply
```

Preview fetches remote data and can initialize local metadata tables. It does not transfer local note text or change the facts on either side. Applying recalculates the plan. The first apply pairs the local profile to the server origin and remote account scope. A key rotated for the same account and profile still works. A new destination needs a separate local notebook.

Now edit the server copy from Python, in the same shell.

```bash
CORTEX_PROFILE=study .venv/bin/python - <<'PY'
from cortex_sdk import MemoryClient

with MemoryClient.from_env() as agent:
    agent.observe("I moved to Mumbai.")
    print(agent.ask("Where do I live?")["answer"])
PY

# Expect a pull. Run again to verify that no work remains.
.venv/bin/python -m cortex.sync --db data/study-demo.sqlite --profile study --apply
.venv/bin/python -m cortex.sync --db data/study-demo.sqlite --profile study
.venv/bin/python -c 'from cortex.engine import Memory; print(Memory("data/study-demo.sqlite").list("study"))'
unset CORTEX_API_KEY
```

Use only the developer key for SDK authentication in that shell. Unset old username, password or shared-key variables if you previously configured another login. For a real local app substitute its SQLite path and a deliberately selected notebook name. The CLI never chooses your personal or Codex notebook automatically.

## 5. Predict the decision

Imagine the agreed versions were 2 on the laptop and 5 on the server. They can differ because each side has its own history.

| Current local | Current remote | What the sync command does |
|---|---|---|
| 3 | 5 | Push local text with expected remote version 5 |
| 2 | 6 | Pull remote text after checking local version 2 |
| 3 | 6 with different text | Report conflict and keep both copies |
| 3 | 6 with identical text | Record agreement without creating another version |
| Deleted locally | 5 | Report a pending remote deletion |
| Deleted locally | 6 | Preserve the remote edit and report conflict |

A deletion leaves an opaque ID called a **tombstone**. Absence by itself cannot erase an existing fact. Use `--apply --allow-delete` only after reviewing the plan and backing up both sides. This applies all eligible deletions in the selected notebook, including each deleted note's history. Other non-conflicting changes can succeed even when some items conflict. Exit code 2 signals a conflict.

**Resolving conflicts.** For two edits, inspect both notes, choose the final text and edit both copies to match. Run sync again. For edit versus deletion, preserve any wanted text separately, then explicitly remove the surviving old ID if appropriate. Recreate the wanted fact under a fresh ID on one side and sync. For identical text saved under unrelated IDs, keep one copy and remove the unwanted duplicate only after checking its history. Cortex never merges unrelated IDs automatically.

**A lost connection.** Each change is committed separately. If a reply is lost after a successful write, retrying with identical current text can repair the checkpoint without duplicating the fact. If a concurrent edit intervened, review the reported conflict. Use one sync process per local notebook at a time.

## 6. What pgvector changes

The PostgreSQL schema stores each embedding in a `vector(384)` column. The expression `1 - (vector <=> query_vector)` converts cosine distance into similarity. Current semantic search can limit the ranked rows in SQL. Hybrid scoring also needs keyword evidence. Historical and advanced modes continue to use application-side scoring. This first implementation uses exact distances and a full current sync snapshot. It targets small notebooks. The manual command also supports an optional [local background worker](BACKGROUND.md) from v0.9 onward. Search uses exact distances and histories stay on each side.

Read [storage.py](../cortex/storage.py), [the server operations](../cortex/replication.py), [the sync planner](../cortex/sync.py) and [the edge cases](../tests/test_cloud.py). Try disconnecting between preview and apply on a disposable notebook. Which facts stay available offline?
