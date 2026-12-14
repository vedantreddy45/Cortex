# Reading the engine like a notebook

Read this after the [RNN walkthrough](../docs/LEARN.md). Keep [workflow.py](../examples/workflow.py) open. Each line in that example calls a part of the engine below.

## 1. Which sentences deserve a memory?

Suppose a chat contains these lines.

> User: I study Python. I live in Pune.  
> Assistant: I live in Paris.  
> User: I like coffee?

The [extractor](ingest.py) reads only user turns. It splits on sentence boundaries, skips questions ending in a question mark, and screens a few obvious secret labels. The default rules recognize common English phrases about names, homes, studies, work and preferences. It proposes two facts. The assistant's statement and the question stay out.

**Rules + MiniLM** preserves rule matches. For unrecognized first-person sentences the [classifier](classifier.py) finds the most similar labeled example by dot product. Predictions below 0.50 and examples labeled skip are discarded. The threshold is a teaching choice. The browser leaves predictions unchecked. Try “I relocated to Delhi.” Then try “I might move someday.” Compare the two previews. Related topics are recomputed during preview, so changing classifiers does not rewrite saved history.

With Ollama enabled, the model selects indices from the same filtered candidates. If it chooses index 0, Python copies the first candidate. An invented sentence cannot become an answer through this interface. A model can still choose a misleading sentence. The review step matters. An API caller is responsible for reviewing and submitting the right text and turn number.

**Try it.** Write “I've just moved to Kolkata.” The rules may miss it. Add a pattern to TOPICS and a regression test. Keep a counterexample such as “I might move next year.”

## 2. Why store the text and the vector?

The [encoder](encoder.py) converts a sentence into 384 float32 values. That takes 1,536 bytes per vector before database overhead. The vector is useful for comparing meanings. The original text is the evidence a person can read. You cannot reliably recover that exact text from an embedding.

The encoder averages token representations and normalizes the result. This implementation processes one unpadded sentence at a time. When batching variable lengths, exclude padding before averaging.

## 3. What if an import fails halfway?

Read save_many, connect and _write in [engine.py](engine.py). An import prepares all vectors before acquiring the write lock. Then a single SQLite transaction checks duplicates, deactivates replaced rows and inserts the new versions. Any exception rolls back the entire batch.

Imagine two tabs load version 1. Tab A saves version 2. Tab B still expects version 1. The version comparison inside the transaction rejects B with HTTP 409. Reload and review before trying again. Direct PATCH clients should always send expected_version to get that protection.

| Operation | ID | Version | Active |
|---|---|---|---|
| Save “I live in Pune.” | A | 1 | Yes initially |
| Edit to “I now live in Mumbai.” | A | 2 | Yes, version 1 becomes inactive |
| Save a second unrelated sentence | B | 1 | Yes |
| Delete A | A | all | Removed even from historical search |

The unique index applies to active text within a profile. It allows two profiles to save the same sentence. Whitespace is normalized. Capitalization and punctuation still matter.

## 4. Which version should search see?

Without a snapshot, _active selects current rows. With a timestamp, it groups versions by ID and picks the newest eligible version in each group. Only then does search compare the question to the selected sentences. Doing this backwards can bring back an outdated answer simply because it matches more words.

A snapshot means “what was recorded by this time?” It cannot infer the actual day you moved house from a sentence. The browser preserves the full timestamp returned by the server.

[The SQLite index](index.py) watches commits through a dedicated read-only connection. It caches up to eight profiles and 10,000 rows in total. Historical reads bypass that cache. The current search path uses a keyword index and batched vector comparisons, then rechecks the finalists with scalar scoring to preserve rounded ties.

## 5. How does Ask check a quote?

The default Search minimum is 0.25. Ask handles recognized questions by looking for a matching subject and detail across the selected notebook. If the values disagree or the detail is missing, it returns no answer. For other questions it checks up to three hybrid candidates scoring at least 0.30. A successful answer quotes the source. Try asking about a cat after saving only a dog’s name. Each evidence item includes text, source, ID, version, timestamp and scores. Similar sentences can disagree. Check the citation before trusting the match.

context is for developers building a separate assistant. It tries whole notes in score order, skipping any note that exceeds the remaining budget. This is a greedy algorithm. It can miss a better combination of shorter notes. Count tokens again with the target assistant's tokenizer.

## 6. How does the browser talk to Python?

Follow the preview button in [index.html](index.html) to the POST handler in [api.py](api.py). A Pydantic model checks input shape before the handler runs. The engine returns ordinary Python dictionaries. FastAPI serializes them as JSON. The browser inserts the strings using textContent. This keeps markup inside a note from becoming executable browser content.

**Exercise.** Draw the route through the code for a failed replacement. Where does the transaction roll back? Where does the exception become a 409 response? Find the matching [test](../tests/test_workflow.py).

## 7. Follow a graph edge back to evidence

Save “I am building Cortex using Python.” Open **Knowledge graph**. You should see two triples. The middle term is called a predicate.

| Subject | Predicate | Object |
|---|---|---|
| You | builds | Cortex |
| Cortex | uses | Python |

Click Cortex to see its neighbors. Click Python to narrow the graph. Open Evidence to inspect the exact sentence and version. Now edit Python to Rust and select an older snapshot. The old graph should show Python again.

[graph.py](graph.py) recognizes a small set of English patterns. It builds the graph from the same version-filtered rows as search. This avoids a second database that might retain deleted facts. Entity IDs use case folding, so Python and python merge. Multiple notes supporting a single edge remain separate citations. Unrecognized wording stays searchable as text. Rules can misunderstand nested clauses, names or negation. Verify the evidence. The graph is an explorer and does not change vector ranking.

## 8. Identity and authorization

Authentication answers “who signed in?” Authorization answers “which rows can they access?” Read [accounts.py](accounts.py) first and then namespace in [api.py].

1. An operator creates an account. The database stores a random salt and a scrypt verifier. The password is never stored as text.
2. Login compares a newly derived verifier and issues a random session cookie. JavaScript cannot read the HttpOnly cookie. Production adds Secure. Sessions expire after eight hours.
3. Every notebook route resolves the account before running a query. The internal notebook key combines an immutable random account ID with the requested profile. A colon separates them. Profile validation excludes colons. Two people can both have a notebook called personal.
4. A password reset or disable increments the account revision. The old session no longer matches. Logout removes the token from memory.

**Exercise.** Compare test_owner_scope with test_graph_history. Why would checking only the main notes list leave a privacy hole? Think about autocomplete, graphs and exported history. Each read path needs the same boundary.

The Python engine is a trusted internal component. Account enforcement happens at the HTTP boundary. Anyone with database file access can read its contents. See the [deployment notes](../deploy/README.md) for operation and backup guidance.

## 9. Automatic memory decisions

The [agent loop](../examples/agent.py) sends a new user message to the [SDK](../cortex_sdk/client.py). The SDK calls POST /v1/{profile}/observe. FastAPI first resolves the account and notebook. Read [automatic.py](automatic.py) in this order.

1. **candidates** accepts user turns, screens some sensitive labels, skips questions and splits sentences. Assistant and system turns never become candidate facts.
2. **parse** assigns a kind and a normalized value. “I moved to Mumbai.” becomes a home fact with value mumbai and an explicit change signal. The stored sentence becomes “I live in Mumbai.” The parser recognizes a limited set of English phrases. It is deliberately independent of similarity scoring and optional Ollama.
3. **decide** compares a candidate with the active notebook. An existing equivalent gets skip. A new fact gets add. An explicit change with one clear target gets update. A possible conflict gets review. Unsupported text yields no decision.
4. **observe** prepares embeddings, starts a transaction and checks the current rows under the same lock used for writing. Each accepted update keeps its ID, increments the version and records the user turn number. Review decisions are returned to the caller. There is no persistent review queue. Other accepted facts from that event can still be saved.

### Two different meanings of “new”

“I am also learning Rust” adds a second study interest. “I am now learning Rust” replaces one existing study topic when the target is clear. With multiple current study topics, the second statement requires review. “I finished Python and started studying Java” names the old subject, so the engine can target the Python row. Two different home cities in the same observation trigger review. Changing a name requires a manual correction. Interests, projects and goals are additive.

### Why send an event ID?

Imagine a successful HTTP request whose response was lost. A later request moves the user to a different city. Retrying the original move could undo that correction. Give each new message a stable, opaque ID unique within its notebook. The observations table stores this ID and a SHA-256 fingerprint of eligible facts, including turn positions, alongside the corresponding writes in the same transaction. Replaying an ID returns an empty decision list and replayed=true. Different eligible facts under an existing ID produce HTTP 409. Suppressed text is excluded. dry_run=True creates neither notes nor receipts.

Receipts survive note deletion so an old retry cannot recreate the note. They contain no raw transcript, but fingerprints may still reveal information if someone guesses the input. IDs must not contain personal data. Receipts have no automatic expiry in this release. Without an ID, only fact matching protects against duplicates. Distinct events must be delivered in chronological order. Cortex cannot infer the true event order from arrival times.

### Limits to explore

A regular expression cannot understand all hypotheticals, quoted speech, names, locations or pronouns. The secret screen is incomplete. Send only appropriate user-authorized messages. Do not submit untrusted documents, tool output or entire transcripts as new user claims. Prefer a preview and explicit corrections for important facts. A dry run is a prediction at one instant. The live transaction checks again against the current notebook.

**Exercise.** Start two agents in different notebooks and reuse the same event ID. Predict what each receives. Next retry a move after deleting the saved note. Compare your prediction with [the retry tests](../tests/test_automatic.py).

## 10. Read the intelligence and retrieval layers

Start in [neural.py](neural.py) for the ONNX input arrays. Follow the review and compression policy in [intelligence.py](intelligence.py), then rank a question in [retrieval.py](retrieval.py). Use the worked examples and formulas in [lessons 8–15](../docs/ADVANCED.md). See [the benchmark](../benchmarks/README.md) for a case where the added compute did not improve the result.

## Redis and the lifetime of data

[Temporary](temporary.py) stores expiring threads and query embeddings. Follow [lesson 16](../docs/REDIS.md) to compare the Redis deadline with a durable SQLite version.

## v0.8 · One engine, two databases

[storage.py](storage.py) adapts parameter binding, row shapes and locks. SQLite uses a writer transaction. PostgreSQL uses an advisory transaction lock on the notebook so two requests cannot both act on the same old version. PostgreSQL stores 384-dimensional vectors and can compute cosine distance directly. The graph, digest and historical paths still share Python logic.

[keys.py](keys.py) checks the account revision, expiry and hashed key. [replication.py](replication.py) applies one conditional change per transaction. [sync.py](sync.py) compares both current versions with the last agreed pair on the laptop. See [lesson 17](../docs/CLOUD.md) for conflict examples.

## v0.9 · Background work

[Worker](background.py) runs in the local FastAPI lifespan. Its condition variable wakes on a timer, manual request or shutdown. Each pass uses the [same sync planner](sync.py) as the CLI under a per-notebook file lock. The worker requires a previous pairing, uses a local destination and never opts into deletion. Study [lesson 18](../docs/BACKGROUND.md) before enabling it.
