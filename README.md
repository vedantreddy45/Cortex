<div align="center">

# Cortex
**A memory engine for AI agents · local or self-hosted**

Save a fact. Ask in different words. See the sentence behind the answer.

[Quick start](#quick-start) · [Complete workflow](docs/WORKFLOW.md) · [Architecture](#architecture) · [Screenshots](#screenshots) · [18 lessons](docs/LEARN.md) · [Background sync](docs/BACKGROUND.md) · [Lab manual](GUIDE.md)

<sub>v0.9.0 &nbsp; · &nbsp; Python 3.14 &nbsp; · &nbsp; FastAPI &nbsp; · &nbsp; SQLite or PostgreSQL + pgvector &nbsp; · &nbsp; Redis (optional) &nbsp; · &nbsp; ONNX Runtime</sub>

</div>

---

Imagine you tell an assistant you live in Pune. A month later, you move to Mumbai. **When you ask where you live, which city should it remember?**

| What you say | What Cortex does |
|---|---|
| “I live in Pune.” | Saves Pune as your home city. |
| “I live in Pune.” | Recognizes the repeat and skips it. |
| “I've moved to Mumbai.” | Updates the same note and keeps the previous version in the timeline. |
| “Where do I live?” | Finds the latest note, “I live in Mumbai.” |

Try this with the [example agent](GUIDE.md#connect-an-agent). You can also review changes by hand in the web app.

![Cortex finds “My favorite sport is badminton” when asked “Which game do I enjoy?”](docs/everyday.png)

## Quick start

You need Linux, Git and Python 3.14 with `venv`. The first run downloads Python packages and about 138 MiB of [model files](docs/MODELS.md). A CPU is enough. No paid API key is required.

```bash
git clone https://github.com/vedantreddy45/Cortex.git
cd Cortex
./run.sh
```

Open [the memory lab](http://127.0.0.1:8000) and choose an empty **Practice** notebook.

1. Type **My favorite sport is badminton.** and click **Save memory**.
2. Ask **Which game do I enjoy?** and click **Search**. Cortex finds the badminton note.
3. Switch from **Hybrid** to **Keywords only**. The same search now finds no match.

**Why does the result change?** The question and the note share no words, but “game” and “sport” have related meanings. A model called MiniLM turns each sentence into a list of numbers called an *embedding*. Cortex compares those lists to find similar meanings. Hybrid search combines that comparison with keyword matching.

For a repeatable demo without saving anything to your notebook, open a second terminal in the project folder and run `.venv/bin/python -m examples.release_demo`. Stop the server with Ctrl+C.

## New in v0.9 · Watch two local apps stay in sync

After the quick start, try a complete round trip using fictional data.

```bash
.venv/bin/python -m examples.background_demo
```

One app saves Pune. A second app receives the note and changes it to Mumbai. The first app receives the correction automatically. Both run on your computer, then stop and remove the demo data.

For your own practice notebook, follow [lesson 18](docs/BACKGROUND.md). You choose a local pair and enable the worker explicitly. Pause, resume or request a check from the dashboard. Conflicting edits stay available for review and deletions always require a manual decision.

## Take one notebook offline

Imagine editing a note on your laptop during a train journey. Once you reconnect, preview what changed and sync that notebook with your own Cortex server. If both copies changed, Cortex keeps both for review.

| Choose | What you get |
|---|---|
| Local | SQLite and the existing quick start. No account or sync required |
| Server | Accounts, PostgreSQL with pgvector and expiring developer keys scoped to one notebook |
| Both | Preview and pair a notebook with the manual sync command. Optionally enable periodic sync on this computer |

[Start lesson 17](docs/CLOUD.md) to run both sides on your own machine. The dashboard's **Developer API keys** panel appears after sign-in. Hosting a remote API is a separate deployment step.

## Short-term memory with Redis

Planning a picnic? Save a long-term preference in the notebook and put “Meet at gate 3” in **Short-term memory**. Each thread holds the last 20 notes and expires 30 minutes after it starts. Redis also reuses the calculation for a repeated question for five minutes. Cortex still checks your latest saved facts every time.

[Try the Redis lesson](docs/REDIS.md) or use the [Docker stack](deploy/README.md). The basic quick start above works without Redis.

## Architecture

```mermaid
flowchart TB
    UI["Browser"] --> API["FastAPI"]
    Agent["Agent via MCP"] --> SDK["Python SDK"] --> API
    API --> Write["Save or update a fact"]
    API --> Read["Ask a question"]
    Write --> Review["Check duplicates and versions"]
    Review --> Embed["MiniLM creates a vector"]
    Embed --> DB[("SQLite or PostgreSQL with pgvector")]
    Device[Local SQLite notebook] <-->|Manual or local background sync| API
    DB --> Rank["Rank matching notes"]
    API -. temporary notes .-> Redis[("Redis · optional")]
    Read -. reuse query vector .-> Redis
    Read --> Rank
    DB --> Graph["Build links from sentences"]
    Graph -. optional .-> Rank
    Rank --> Answer["Return a quote, source and score"]
    classDef storage fill:#134e40,color:#fff,stroke:#134e40
    classDef result fill:#dff5be,color:#133b30,stroke:#6c9957
    class DB storage
    class Answer result
```

**Writing** changes the notebook. The model weights stay fixed. The optional FLAN-T5 preview can suggest a replacement and waits for your confirmation.

**Reading** compares a question with saved notes. A score helps rank the matches. It cannot guarantee an answer is true. Follow the source to check it.

The [local Codex adapter](integrations/codex/README.md) takes a shorter route to the engine and keeps its own notebook. [Explore the code](cortex/README.md) or [connect a Python agent](cortex_sdk/README.md).

## Screenshots

These examples use fictional data from [automated browser tests](tests/browser_check.py). Open either example to see the full screenshot.

| Group related notes and inspect a score | Follow a path through the knowledge graph |
|:---:|:---:|
| [View the memory digest](docs/ranking.png) | [View the graph](docs/graph.png) |
| Five notes form four groups. The original quotes remain available. | One sentence supports two links — **You → Cortex → Python**. |

## Which search method worked best?

We tested 20 questions with an answer and 8 with no answer. A false match means Cortex returned a note when it should have returned nothing.

| Search method | Correct first result ↑ | False matches ↓ | Median time ↓ |
|---|---:|---:|---:|
| Keyword | 6/20 | 0/8 | 1.91 ms |
| Semantic | 20/20 | 2/8 | 2.29 ms |
| **Hybrid · default** | **19/20** | **0/8** | **2.07 ms** |
| Rank fusion | 20/20 | 1/8 | 3.21 ms |
| Cross-encoder pipeline | 17/20 | 0/8 | 26.00 ms |

Hybrid stayed fast and avoided false matches on this small, hand-written set. Try adding a question that fools it. [See the questions, mistakes and test method](benchmarks/README.md).

## Learn by changing one thing at a time

| Start here | Experiment |
|---|---|
| [Lessons 1–7](docs/LEARN.md) | See how Cortex finds a note when you use different words. |
| [Lessons 8–15](docs/ADVANCED.md) | Change a ranking signal and trace the effect on a search result. |
| [Lesson 16](docs/REDIS.md) | Give a plan an expiry time and test what happens when Redis stops. |
| [Lesson 17](docs/CLOUD.md) | Create a developer key and reconcile two copies of a notebook. |
| [Lesson 18](docs/BACKGROUND.md) | Watch a background worker retry after a local outage. |
| [Lab manual](GUIDE.md) | Edit a fact, then ask the same question in an earlier snapshot. |
| [Tests](tests/README.md) | Check what happens when two clients edit the same version. |
| [Portfolio walkthrough](docs/PORTFOLIO.md) | Present a three-minute demo and explain one failure. |

## Keep your notebook private

The default app is for one person on this computer. Its SQLite file is unencrypted. Use fictional notes while experimenting. Keep databases, exported histories, backups, credentials and local agent settings out of Git. Review screenshots before sharing them.

For separate logins, follow the [accounts exercise](GUIDE.md#try-accounts-and-the-knowledge-graph). Read the [deployment guide](deploy/README.md) before exposing a service. See [limitations](GUIDE.md#boundaries) and [release notes](CHANGELOG.md).
