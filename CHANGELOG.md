# Release notes

## 0.12.0.dev1 · Evidence and retrieval speed

- Ask checks supported details and can abstain when facts disagree. SQLite reuses a bounded search index and invalidates it after commits.
- Added [paired questions](benchmarks/contrast.py) and a relationship check for generated answers. [Measurements and limits](README.md#measured-results).

## 0.11.0.dev1 · Review and operations

- Added reversible, version-checked choices for duplicates and conflicting facts. FLAN suggestions require review.
- Added migrations, request limits, scheduled backups, local monitoring, HTTP load testing and a generative evaluation.

## 0.10.0.dev1 · Memory lab

- Added cited learning journeys, the decision inspector, search comparisons, notebook statistics, model settings, graph navigation and a TypeScript client.
- Added repeated-session tests comparing current facts with older memory strategies.

## 0.9.0 · Automatic local sync

- Added an opt-in worker for one previously paired single-user SQLite notebook and a loopback accounts app. Default behaviour remains offline.
- Added pause, resume, check now and status in the dashboard and Python SDK. A Linux file lock prevents overlapping sync passes.
- Added bounded retries for temporary outages and a pause on key or pairing errors. Conflicts stay unresolved and deletions remain manual.
- Added [lesson 18](docs/BACKGROUND.md) and [a disposable two-app demonstration](examples/background_demo.py). No hosting subscription or external deployment is needed.

## 0.8.0 · Server storage and offline sync

- Added a PostgreSQL backend with 384-dimensional pgvector storage and exact cosine search. SQLite remains the default.
- Added notebook-scoped developer keys with read or write access, expiry, a one-time secret display and revocation. Password resets and disabling an account invalidate its keys.
- Added preview-first two-way sync for one selected local SQLite profile. It detects conflicts, supports retries and requires a separate flag to propagate deletions. Previous versions stay on their original device.
- Added [lesson 17](docs/CLOUD.md), a PostgreSQL Compose overlay, browser coverage and the same integration tests against both databases. The existing API stack can stay on SQLite without a server migration.

## 0.7.0 · Short-term memory

- Added an optional five-minute Redis query embedding cache. Search still reads SQLite for each request.
- Added bounded 30-minute threads in the dashboard, REST API, Python client and HTTP-backed MCP server.
- Added a private Redis service in Compose, real Redis tests in CI and [lesson 16](docs/REDIS.md).
- Existing notebook data stays in place. Restarting the API signs account users out. Plain local mode and the direct Codex notebook work without a Redis service.

## 0.6.0 · Advanced retrieval

- Added explicit query expansion, reciprocal rank fusion, graph evidence and an optional quantized cross-encoder. The three original modes retain their behavior. Hybrid remains the default.
- Added version-specific feedback, score explanations and graph paths of up to four steps.
- Added SDK calls, three new MCP tools, a benchmark with negative examples and a reproducible demo. Existing clients can keep their original calls.
- The API creates the priorities table when a notebook opens. It does not re-embed or rewrite previous notes. Back up important notebooks before switching versions.

## 0.5 · Memory intelligence milestone included in 0.6

- Added local FLAN-T5 review, conflict suggestions, importance scores, reversible time decay and source-preserving consolidation.
- Added token-budgeted extractive digests. No automatic erasure, free-form generated facts or new external service.
- Both milestones ship together in 0.6.0. There is no separate published 0.5 package.

## Earlier milestones

0.1 introduced MiniLM and SQLite. 0.2 introduced conversation review and snapshots. 0.3 added accounts, graph exploration and local HTTPS deployment. 0.4 added automatic decisions, a Python SDK and MCP.
