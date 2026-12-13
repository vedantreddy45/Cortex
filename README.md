<div align="center">

# Cortex
**A local memory engine for AI agents**

Save a fact. Ask in different words. See the sentence behind the answer.

[Quick start](#quick-start) · [Architecture](#architecture) · [Screenshots](#screenshots) · [15 lessons](docs/LEARN.md) · [Lab manual](GUIDE.md)

<sub>v0.6.0 &nbsp; · &nbsp; Python 3.14 &nbsp; · &nbsp; FastAPI &nbsp; · &nbsp; SQLite &nbsp; · &nbsp; ONNX Runtime</sub>

</div>

---

Imagine a study assistant that remembers your last lesson. Yesterday you were learning recurrent neural networks (RNNs). Today you finish RNNs and start transformers. **What should the assistant recall tomorrow?**

| What you say | What Cortex does |
|---|---|
| “I am learning RNNs.” | Saves a note as version 1 |
| “I am learning RNNs.” | Skips the duplicate |
| “I've completed RNNs and started learning transformers.” | Updates the same note to version 2 |
| “What am I learning?” | Retrieves the current study note. Version 1 stays in the timeline. |

Try this with the [example agent](GUIDE.md#connect-an-agent). The web app also lets you review changes by hand.

![Cortex finds the RNN note for “What am I learning?” even though the words differ](docs/demo.png)

## Quick start

You need Linux, Git and Python 3.14 with `venv`. The first run downloads Python packages and about 138 MiB of [model files](docs/MODELS.md). A CPU is enough. No paid API key is required.

```bash
git clone https://github.com/vedantreddy45/Cortex.git
cd Cortex
./run.sh
```

Open [the memory lab](http://127.0.0.1:8000), select **Practice**, and click **Load 4 examples** in an empty notebook. Enter **What am I learning?** and click **Search**. Now switch from **Hybrid** to **Keywords only** and search again.

**Why does the result change?** Keyword search looks for shared words. MiniLM turns text into a list of 384 numbers called an *embedding*. Sentences with related meanings can have similar embeddings even when their words differ. Hybrid search combines both signals.

For a repeatable demo without saving anything to your notebook, open a second terminal in the project folder and run `.venv/bin/python -m examples.release_demo`. Stop the server with Ctrl+C.

## Architecture

```mermaid
flowchart TB
    UI["Browser"] --> API["FastAPI"]
    Agent["Agent via MCP"] --> SDK["Python SDK"] --> API
    API --> Write["Save or update a fact"]
    API --> Read["Ask a question"]
    Write --> Review["Check duplicates and versions"]
    Review --> Embed["MiniLM creates a vector"]
    Embed --> DB[("SQLite · notes, vectors and history")]
    DB --> Rank["Rank matching notes"]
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

These examples use fictional data from [automated browser tests](tests/browser_check.py). Select either screenshot for the full-size view.

| Group related notes and inspect a score | Follow a path through the knowledge graph |
|:---:|:---:|
| [![Digest and ranking explanation](docs/ranking.png)](docs/ranking.png) | [![Evidence linking a student to Cortex and Python](docs/graph.png)](docs/graph.png) |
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
| [Lessons 1–7](docs/LEARN.md) | Compare an RNN's hidden state with a saved embedding. |
| [Lessons 8–15](docs/ADVANCED.md) | Change a ranking signal and trace the effect on a search result. |
| [Lab manual](GUIDE.md) | Edit a fact, then ask the same question in an earlier snapshot. |
| [Tests](tests/README.md) | Check what happens when two clients edit the same version. |
| [Portfolio walkthrough](docs/PORTFOLIO.md) | Present a three-minute demo and explain one failure. |

## Keep your notebook private

The default app is for one person on this computer. Its SQLite file is unencrypted. Use fictional notes while experimenting. Keep databases, exported histories, backups, credentials and local agent settings out of Git. Review screenshots before sharing them.

For separate logins, follow the [accounts exercise](GUIDE.md#try-accounts-and-the-knowledge-graph). Read the [deployment guide](deploy/README.md) before exposing a service. See [limitations](GUIDE.md#boundaries) and [release notes](CHANGELOG.md).
