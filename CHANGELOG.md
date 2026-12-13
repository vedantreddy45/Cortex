# Release notes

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
