# Lesson 18 · A notebook that syncs in the background

Suppose you keep a note in two places. You edit one copy and forget to press Sync. How does the second copy catch up? In v0.9, a small worker checks for changes while your local app is running. Both apps live on the same computer. No hosting account is needed.

## 1. Watch the complete loop

After the [first local setup](../README.md#quick-start), run this from the Cortex folder on Linux.

```bash
.venv/bin/python -m examples.background_demo
```

The example creates two temporary SQLite databases, starts two apps on free loopback ports and pairs empty Practice notebooks. It creates a temporary account and developer key for the exercise. It never opens your normal notebooks.

| Watch the terminal | What the program does |
|---|---|
| Saved Pune | App A writes to its local SQLite file |
| The second app received Pune | The worker noticed the new note and sent it to app B |
| The first app received Mumbai | App B edited the note. The worker pulled version 2 back to A |
| Both local test servers stopped | The temporary directory and demo data are removed |

Open [the demo](../examples/background_demo.py). Find the initial call to `synchronize`. It pairs the empty notebooks. Find the two later calls to `wait_for`. They only check results. The worker does the actual transfer.

## 2. What runs in the background?

```mermaid
flowchart LR
    Browser[Dashboard] --> A[Local FastAPI app]
    A --> L[(SQLite A)]
    A --> W[One worker thread]
    W <-->|Read current facts| L
    W <-->|Loopback HTTP with a scoped key| B[Accounts app]
    B --> S[(SQLite B or PostgreSQL)]
```

A **thread** lets one part of a program wait or do work while another handles requests. A **poll** asks the other application what has changed. Each pass reads the current snapshot, compares the two copies with their last agreed versions and applies only safe updates.

The first pass runs when the local server starts. The default wait is 30 seconds after each completed pass. Changing tabs, switching the displayed notebook or closing the browser does not stop the server. Stopping the local server stops its worker. There is no startup service installed on your computer.

## 3. Predict the next decision

```mermaid
flowchart TD
    A[Wake up] --> B{Already paired?}
    B -->|No| Pause[Pause for manual setup]
    B -->|Yes| C[Fetch peer snapshot]
    C --> D{Same destination and valid key?}
    D -->|No| Pause
    D -->|Yes| E[Compare version pairs]
    E --> F[One side changed · copy it]
    E --> G[Different edits · report conflict]
    E --> H[Deleted · wait for manual review]
    F --> I[Wait before the next check]
    G --> I
    H --> I
    C -->|Connection unavailable| J[Wait longer and retry]
    J --> A
    I --> A
```

Suppose both devices last agreed on “Meet at the library”. You edit app A to say “Meet at the café” and app B to say “Meet at the park” before the next check. Cortex keeps the two edits and reports a conflict. Neither computer's clock chooses the winner. Review both copies and edit them to agree. See [lesson 17](CLOUD.md#5-predict-the-decision) for deletion conflicts.

**An important limit.** The worker copies all eligible current facts in the one configured profile. It leaves old versions, priorities and Redis threads on their original side. A manual deletion on one side leaves the other copy intact until you explicitly propagate it. Never assume deleting one copy erases both.

## 4. Set up your own local practice pair

Skip this section if you only want the demo. Use two terminals in the project root after the quick start. Stop any previous lab occupying the chosen ports. The commands use dedicated lab paths. Use fresh paths if you have used these names before.

### Terminal A · Start the second notebook

```bash
CORTEX_DB=data/lesson18-accounts.sqlite PORT=8010 ./shared.sh
```

Create a lab account when prompted. Open [the accounts app](http://127.0.0.1:8010) and sign in. Under **Developer API keys**, create a **Read and write** key for `practice` with a short expiry. Keep it private. The worker needs write access to send changes.

### Terminal B · Pair an empty notebook

```bash
export CORTEX_DB=data/lesson18-device.sqlite
export CORTEX_URL=http://127.0.0.1:8010
.venv/bin/python -c 'from cortex.engine import Memory; import os; Memory(os.environ["CORTEX_DB"])'
read -rs -p 'Practice key: ' CORTEX_API_KEY
echo
export CORTEX_API_KEY
.venv/bin/python -m cortex.sync --db "$CORTEX_DB" --profile practice
```

Check the preview and destination. With fresh files you should see zero items. The next command explicitly pairs the profile, even when there are no notes. Run it only for the intended pair.

```bash
.venv/bin/python -m cortex.sync --db "$CORTEX_DB" --profile practice --apply
```

### Terminal B · Start automatic checks

```bash
CORTEX_SYNC_PROFILE=practice CORTEX_SYNC_SECONDS=10 ./run.sh
```

Open [the local notebook](http://127.0.0.1:8000) and choose **Practice**. Save “I enjoy badminton.” Wait for a pass, then refresh the accounts app. Edit the note there, wait for the next check and click **Refresh notebook** on the local dashboard. The page lets you refresh deliberately so a background update does not replace an open draft.

| Control | Behaviour |
|---|---|
| Sync now | Requests an immediate check without starting a second simultaneous pass |
| Pause | Stops scheduling new work. An in-flight operation can finish |
| Resume | Wakes the worker for an immediate check |
| Refresh notebook | Loads the latest local rows into the page |

The dashboard has Practice and Personal selectors. For a custom profile use the SDK status call below. The interval accepts whole seconds from 2 to 3600. The worker only accepts local origins using 127.0.0.1, localhost or the IPv6 loopback address. The existing manual CLI is separate.

**Turn it off.** Stop the local server with Ctrl+C. Run `unset CORTEX_API_KEY CORTEX_URL CORTEX_DB` in terminal B. Starting normally without `CORTEX_SYNC_PROFILE` leaves the worker off. Pause lasts for the current process only. Revoke the lab key from the accounts app when finished and stop terminal A. The dedicated lab files remain local.

## 5. Follow failures without losing data

| Situation | Expected response |
|---|---|
| The second server is offline | Continue using local SQLite. The worker waits longer and retries |
| The key expired or was revoked | Pause. Replace the key in the environment and restart the local server |
| Another account is used with the same profile | Pause on a mismatched pairing. Recheck the account and URL |
| A manual and automatic check overlap | A Linux file lock lets one pass proceed. The worker retries later |
| A response is lost after a write | Matching IDs and text let the next pass repair the checkpoint |
| Both copies changed | Preserve both and show a conflict count |
| Someone deleted a note | Leave it pending. Pause and review manually before using the separate deletion flag |

**Backoff** means increasing the delay after a temporary failure. With the default 30-second interval, consecutive failures wait 60, 120, 240 and then 300 seconds. A successful check resets the delay. For intervals longer than five minutes the normal interval acts as the cap.

## 6. Check status from Python

In a third terminal, call the local app. The following snippet uses the default local header and needs no account key.

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="practice") as local:
    print(local.sync_status())
    local.control_sync("pause")
    local.control_sync("resume")
    local.control_sync("now")
```

The API returns aggregate counts, timing and a short issue code. It leaves note contents, raw errors and credentials out of status. Counts describe the last pass. A new check with zero changes can replace an earlier nonzero count. Only a configured profile can control its worker.

## 7. Read and experiment

- [Background worker](../cortex/background.py) — look for the condition variable that lets a control wake a sleeping thread.
- [Sync planner](../cortex/sync.py) — find the check that prevents automatic deletion and the lock that prevents overlapping passes.
- [API lifespan](../cortex/api.py) — trace how the worker starts and stops with the server.
- [Edge case tests](../tests/test_background.py) — see how a simulated outage tests the delay without making you wait five minutes.

Try stopping terminal A while B keeps running. Add a new fictional note locally. Restart A using the same file and port. Predict what happens before clicking **Sync now**. You should see the note on A after a successful pass. If the remote account or database changed, the pairing check should stop the transfer.
