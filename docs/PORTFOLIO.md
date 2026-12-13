# Cortex · Interview and demo guide

## The short explanation

Cortex gives an AI assistant a private notebook that survives restarts. Each fact has an ID and a version. A later question can retrieve a current note, show the exact evidence or reconstruct an older view. Everything in the core demo runs on a CPU.

## Three-minute walkthrough

| Time | Demonstrate | Explain |
|---|---|---|
| 0:00–0:30 | Run `.venv/bin/python -m examples.release_demo` | The demo builds temporary notes and runs actual local models |
| 0:30–1:00 | Show the proposed city change | Relevance and truth are separate. A model recommendation cannot silently replace the source |
| 1:00–1:30 | Point to five notes becoming four groups | Both source IDs remain available. The digest saves six tokens in this example |
| 1:30–2:00 | Compare the three results for “Where is my home?” | Expanding “home” with “live” recovers a result below the original threshold |
| 2:00–2:30 | Follow You → Cortex → FastAPI → Starlette | A typed path joins evidence across two notes |
| 2:30–3:00 | Open the benchmark failures | Fusion answered more, hybrid made fewer false matches, and reranking cost more CPU |

## Architecture to sketch on a whiteboard

```mermaid
flowchart LR
  A[Dashboard or Python SDK] --> B[FastAPI and account scope]
  B -. optional .-> R[Redis cache and temporary threads]
  C[MCP client] --> A
  B --> D[Quote review or automatic rules]
  D --> E[MiniLM embeddings]
  E --> F[(SQLite versions and feedback)]
  B --> G[Query and snapshot]
  G --> H[Keyword, vector and graph ranks]
  F --> H
  H --> I[Rank fusion]
  I --> J[Optional cross-encoder]
  J --> K[Scored notes and citations]
  F --> L[Consolidated digest]
```

The Codex launcher is an alternate single-user adapter that calls the engine directly in an isolated notebook. The general MCP server talks through the Python SDK.

## Sample project description

Implemented a local AI memory service with versioned SQLite storage, FastAPI, a Python SDK and 14 HTTP-backed MCP tools and optional Redis memory. Compared five retrieval strategies on 28 authored questions. Fusion retrieved the expected first result for 20 of 20 answerable questions and produced one false match across eight unanswered questions. Added source-preserving compression and regression tests for account boundaries, stale writes and graph cycles.

Adapt this wording to your own contributions. Describe which parts you built, studied, tested and changed yourself, including assistance from Codex. Do not imply independent model training or production traffic.

## Before sharing

Use only the clean source archive and the static case study. The screenshots use fictional data. Leave out personal notebooks, account verifiers, local Codex settings, downloaded models, certificates and environments. Choose a license before inviting redistribution. No public deployment, package registry release or repository publication is required to run the demo.

## Optional v0.8 demonstration

In the [sync lab](CLOUD.md), create a key privately before presenting. Show a preview, apply one fictional note, edit it on the server and pull it back. Explain why a changed version blocks an overwrite and why old versions stay local. Keep actual keys, connection strings and database dumps out of screenshots. The earlier benchmark measures v0.6 retrieval, so it cannot establish a PostgreSQL speedup.
