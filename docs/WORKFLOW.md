# Cortex v0.12 · How an AI assistant remembers

[Try the v0.12 evidence and speed experiments](../README.md#measured-results).

**Using v0.9?** [Lesson 18](BACKGROUND.md) adds a worker for two apps on this computer.

**Using v0.8?** The local workflow below still applies. [Lesson 17](CLOUD.md) adds the PostgreSQL server, developer keys and explicit synchronization.

**A complete walkthrough for students** · You can follow the story without installing anything. The exercises use fictional notes.

> **Monday** — “I live in Pune. I enjoy badminton.”  
> **Wednesday** — “I moved to Mumbai.”  
> **Sunday** — “Where do I live?”

The answer should be **Mumbai**. The assistant should still remember badminton. And if you open the history, you should be able to see why the answer changed.

This guide follows those sentences through the code. Start with the story, then come back for the math and experiments.

## 1. What does a memory engine do?

A chat model can use the information in its current input. A later chat may have none of the earlier messages. Cortex gives an agent a place to save selected facts and a way to bring relevant facts back into the next conversation.

There are three separate jobs.

| Job | Example | Who does it? |
|---|---|---|
| Decide what to keep | A move changes a home city | The user or the agent calling Cortex |
| Find supporting evidence | Retrieve “I live in Mumbai.” | Cortex |
| Compose a conversational reply | “You live in Mumbai and enjoy badminton.” | An agent or language model using the evidence |

Cortex can return a quote on its own. An external language model is optional. Saving a memory leaves the model weights unchanged.

## 2. Follow the two main paths

Read the diagram from the top. Follow **Save a fact** on Monday and **Ask a question** on Sunday. The dashed arrows show optional Redis work.

```mermaid
flowchart TD
    User[User] --> Web[Dashboard]
    User --> Agent[AI agent]
    Agent --> Tools[MCP tools or Python SDK]
    Web --> API[FastAPI]
    Tools --> API
    API --> Scope[Identify account and notebook]
    Scope --> Write[Save a fact]
    Write --> Decision[Check duplicates and changes]
    Decision --> Encode[Encode accepted text]
    Encode --> DB[(SQLite)]
    Scope --> Read[Ask a question]
    Read --> Vector[Get query vector]
    Vector -. reuse calculation .-> Redis[(Redis)]
    Scope -. temporary thread .-> Redis
    Vector --> Rank[Compare and rank]
    DB --> Rank
    DB --> Graph[Build relationships]
    Graph -. optional evidence .-> Rank
    Rank --> Result[Return quotes and sources]
```

This is the web service path. The separate local Codex adapter takes a shorter route, explained in section 16.

## 3. Meet the components

| Component | What it does | A question to ask while reading the code |
|---|---|---|
| Python and FastAPI | Run the application and receive requests | Which endpoint was called? |
| SQLite | Stores durable facts, vectors and versions in a file | Which version is active? |
| Redis | Holds expiring lists and reusable query vectors in memory | When will this value expire? |
| MiniLM | Converts text into 384 numbers | How close are these meanings? |
| NumPy | Compares vectors | Which note scored highest? |
| FLAN-T5 | Offers optional advice during import | Does this quote look like a personal fact? |
| Cross-encoder | Reads a question and a note together | Does this candidate fit the question? |
| ONNX Runtime | Runs the pretrained models on a CPU | When is each model loaded? |
| Knowledge graph | Connects entities through named relationships | Which sentence supports this link? |
| SDK and MCP | Give programs and agents ways to call Cortex | Which operation did the agent choose? |
| Docker Compose and Caddy | Run services and handle HTTPS | Where does the request go? |
| Pytest | Checks expected behaviour automatically | What happens if something fails? |

An **API** is a set of operations a program offers. An **SDK** is a library that makes those operations easier to call from code. **MCP** stands for Model Context Protocol. It lets an agent discover and call named tools.

## 4. Start the application

For the basic lab, use Linux with Git, Python 3.14 and venv. From a fresh checkout run these commands.

```bash
git clone https://github.com/vedantreddy45/Cortex.git
cd Cortex
./run.sh
```

The first run installs packages and verifies downloaded model files. Open [the local dashboard](http://127.0.0.1:8000). Use an empty Practice notebook. This mode works without a Redis server. Stop it with Ctrl+C.

The [Compose deployment](https://github.com/vedantreddy45/Cortex/blob/main/deploy/README.md) starts three services. Its default local address is [https://localhost:18443](https://localhost:18443). Open that address only after setting up the local stack and certificate.

```mermaid
flowchart LR
    Browser -->|HTTPS| Caddy
    Caddy --> API[FastAPI]
    API --> SQLite[(SQLite file on volume)]
    API --> CPU[Local ONNX models]
    API --> Redis[(Private Redis service)]
```

SQLite runs inside the application. Its volume keeps data across container restarts. The deployed Redis service has no published host port and has persistence disabled. The basic app, local accounts lab and Compose deployment have separate storage by default.

## 5. Whose memory is it?

Imagine Alice and Bob both use a notebook called Practice. Alice lives in Pune. Bob lives in Delhi. Searching by notebook name alone could mix their answers.

```mermaid
flowchart TD
    Login[Submit login] --> Check{Password valid?}
    Check -->|No| Reject[Reject request]
    Check -->|Yes| Cookie[Issue a session cookie]
    Cookie --> Request[Next notebook request]
    Request --> Valid{Session valid?}
    Valid -->|No| Again[Sign in again]
    Valid -->|Yes| Owner[Look up account on server]
    Owner --> Scope[Combine account and notebook]
    Scope --> DB[(SQLite rows)]
    Scope --> Temp[(Redis keys)]
```

In accounts mode the server chooses the owner from the session. Sessions live in the API process and last up to eight hours. Restarting the API signs users out. The saved notebook remains.

The single-user lab uses a shared key. Anyone with that key can access its notebooks. Keep the lab on your own machine. Use the accounts setup to practise isolation.

## 6. Monday · Write a memory

There are three entry points.

| Path | When to use it | What happens |
|---|---|---|
| **Save memory** or `remember` | You know exactly what to save | Cortex validates the note and saves it directly |
| **Import a conversation** | You want to inspect suggestions | Preview extracts quotes. You select what to save or replace |
| `observe` | An agent has received a new user turn | Rules decide whether a supported fact can be added or changed |

An agent can call `client.observe("I live in Pune.")`. The Python client sends a request to `POST /v1/practice/observe` when its profile is Practice.

```json
{
  "messages": [
    {"role": "user", "content": "I live in Pune."}
  ],
  "event_id": "demo-turn-1"
}
```

The event ID identifies this particular message. Reusing it for a retry helps avoid writing the same event twice. Use a fresh ID for a genuinely new turn.

### What the automatic rules do

```mermaid
flowchart TD
    Turn[New message] --> Supported{Supported user statement?}
    Supported -->|No| Ignore[No candidate]
    Supported -->|Yes| Conflict{Conflicting candidates?}
    Conflict -->|Yes| Review[Review without writing]
    Conflict -->|No| Same{Already known?}
    Same -->|Yes| Skip[Skip duplicate]
    Same -->|No| New{New or additional fact?}
    New -->|Yes| Add[Add a note]
    New -->|No| Clear{One clear correction?}
    Clear -->|Yes| Update[Update that note]
    Clear -->|No| Review
```

Try these turns in order in a fresh notebook through the [example agent](https://github.com/vedantreddy45/Cortex/blob/main/examples/agent.py).

| User turn | Expected result | Why |
|---|---|---|
| I live in Pune. | Add | First home fact |
| I enjoy badminton. | Add | A separate interest |
| I live in Pune. | Skip | That fact already exists |
| I live in Delhi. | Review | Two home statements disagree without a clear move |
| I moved to Mumbai. | Update | One previous home and an explicit change |
| Where do I live? | No new fact | A question asks for information |

The rules recognize a limited set of English phrases. “My favorite sport is badminton” works as a manual note. Use “I enjoy badminton” for automatic observation. Unsupported statements may produce no decision. Questions and assistant messages are excluded from automatic writes. Keep credentials and sensitive information out of the system even though filters catch some risky inputs.

**Where does FLAN-T5 fit?** Choose it in the import preview to get advice on candidate quotes and possible conflicts. A person confirms the change. Automatic observation uses its own conservative rules. A model suggestion alone cannot authorize a replacement.

## 7. Turn a sentence into numbers

Computers can compare numbers efficiently. An **embedding** is a list of numbers representing information about a piece of text. MiniLM gives both notes and questions the same 384-coordinate format.

```mermaid
flowchart LR
    Text[Short sentence] --> Tok[Split into tokens]
    Tok --> Model[MiniLM transformer]
    Model --> Pool[Average token vectors]
    Pool --> Norm[Scale to unit length]
    Norm --> Vector[384 numbers]
```

A **token** can be a word or a piece of a word. The transformer uses surrounding tokens to represent each token in context. Averaging those representations is called **mean pooling**. Normalization scales the resulting vector to length one.

After setup, run this from the repository root using the project Python environment.

```python
from cortex.encoder import Encoder

encoder = Encoder()
vector = encoder.encode("I live in Pune.")
print(vector.shape)  # (384,)
```

If you have studied recurrent neural networks, think about the difference between a hidden state carried through a sequence and a sentence vector deliberately saved to disk. You can understand the rest of the guide without knowing either model's training equations.

## 8. Save text and evidence in SQLite

Here is a simplified view after Monday. The short IDs are labels for this example. The real database uses longer unique IDs.

| ID | Text | Vector | Version | Active |
|---|---|---|---:|---|
| A | I live in Pune. | 384 numbers | 1 | Yes |
| B | I enjoy badminton. | 384 numbers | 1 | Yes |

The readable text lets the user inspect the answer. The vector lets the engine search by meaning. Cortex also records the notebook, source and creation time. Those fields help answer “Who owns this?”, “Where did it come from?” and “When was this version available?”

A normal note must fit both the 800-character limit and the encoder's 256-token limit. A long paragraph can exceed the token limit even if it fits the character limit. Splitting it into individual facts also makes future edits safer.

## 9. Wednesday · Correct a fact without losing its history

“I moved to Mumbai” is an explicit change. With one clear home note, the automatic path turns it into “I live in Mumbai.”

| ID | Text | Version | Active |
|---|---|---:|---|
| A | I live in Pune. | 1 | No |
| A | I live in Mumbai. | 2 | Yes |
| B | I enjoy badminton. | 1 | Yes |

The ID tells us both home rows describe the same fact. The version tells us which came later. A SQLite transaction groups the change so readers see a consistent saved state.

- A current search reads Mumbai.
- A snapshot from before the move reads Pune.
- History shows both versions until the note is deleted. Deleting the note removes all its versions from the live database. Old backups may still contain them.

**Two tabs, one edit.** Both tabs opened version 1. The first saves version 2. The second sends `expected_version=1`. Cortex sees that the current version is 2 and returns HTTP 409. The user can reload before deciding what to do. This is called *optimistic concurrency control*.

## 10. Sunday · Find the current answer

```mermaid
flowchart TD
    Q[Where do I live?] --> V[Get the question vector]
    V --> Compare[Compare against selected notes]
    DB[(Active versions or requested snapshot)] --> Compare
    Compare --> Rank[Calculate and sort scores]
    Rank --> Cut{Strong enough match?}
    Cut -->|Yes| Quote[Quote the evidence]
    Cut -->|No| Empty[Return no answer]
```

**Cosine similarity** measures how closely two vectors point in the same direction. Divide their dot product by the product of their lengths. Both lengths are one in Cortex, so a dot product is enough.

```python
import numpy as np
from cortex.encoder import Encoder

encoder = Encoder()
question = encoder.encode("Where do I live?")
for note in ["I live in Mumbai.", "I enjoy badminton."]:
    score = np.dot(question, encoder.encode(note))
    print(round(float(score), 3), note)
```

Predict the order before running it. A higher similarity means the model finds the texts more closely related. A score of 0.8 does not mean that the statement has an 80% chance of being true.

The default Search minimum is 0.25. Ask handles recognized questions by looking for a matching subject and detail across the selected notebook. If the values disagree or the detail is missing, it returns no answer. For other questions it checks up to three hybrid candidates scoring at least 0.30. A successful answer quotes the source. Try asking about a cat after saving only a dog’s name.

## 11. Compare five search methods

Start with one manually saved note, “My favorite sport is badminton.” Search for “Which game do I enjoy?” The query and note have no words in common. This is a useful way to see what meaning-based search contributes.

| Method | What it considers | What can go wrong? |
|---|---|---|
| Keywords | The fraction of distinct query terms found in a note | Misses paraphrases |
| Semantic | The similarity of the two embeddings | Related sentences can disagree |
| Hybrid | 80% semantic score plus 20% keyword overlap | A weak match can fall below the cutoff |
| Fusion | Query expansion, meaning, keywords, graph links and combined ranks | More ways to match can introduce unrelated results |
| Advanced | A cross-encoder rescoring the fusion shortlist | Extra computation can still make an answer worse |

### Work through the math

For illustrative scores of 0.80 for meaning and 0.50 for keyword overlap, hybrid gives `0.8 × 0.80 + 0.2 × 0.50 = 0.74`.

Fusion can expand “home” with “live”. It ranks evidence in three channels. Each positive channel adds `1 / (20 + rank)`. A note ranked first for meaning and second for keywords gets `1/21 + 1/22` before other adjustments. This method is called **reciprocal rank fusion**. Cortex also uses the underlying scores when deciding whether a match is strong enough.

A **cross-encoder** sees the question and a candidate together. Joint processing can spot details that individual sentence vectors miss. To limit cost, advanced mode applies it only to shortlisted notes. Fusion and advanced modes also adjust for priority, importance and age, then group closely related results.

### What happened in our experiment?

The [v0.6 benchmark](https://github.com/vedantreddy45/Cortex/blob/main/benchmarks/README.md) used 20 questions with answers and 8 with no answer. A false match means a note appeared when the system should have stayed silent.

| Method | Correct first result | False matches | Median time |
|---|---:|---:|---:|
| Keywords | 6/20 | 0/8 | 1.91 ms |
| Semantic | 20/20 | 2/8 | 2.29 ms |
| **Hybrid** | **19/20** | **0/8** | **2.07 ms** |
| Fusion | 20/20 | 1/8 | 3.21 ms |
| Advanced | 17/20 | 0/8 | 26.00 ms |

Hybrid remained the default because it did well on both kinds of question. This small, hand-written set predates Redis. These timings cannot tell us how much faster the new cache is. Try writing five questions the project authors never tested.

## 12. Redis does two different jobs

### Job A · Reuse an expensive calculation

```mermaid
flowchart TD
    Q[Question] --> Check{Vector in Redis?}
    Check -->|Hit| Reuse[Reuse vector]
    Check -->|Miss| Compute[Run MiniLM]
    Check -->|Offline| Fallback[Run MiniLM locally]
    Compute --> Cache[Cache vector for five minutes]
    Reuse --> Search[Search selected SQLite versions]
    Cache --> Search
    Fallback --> Search
    Search --> Results[Rank fresh evidence]
```

At 10:00 you ask “Where do I live?” and get Pune. At 10:01 you save the move. At 10:02 you ask the identical question. Its meaning has stayed the same, so Cortex can reuse its vector. SQLite now supplies Mumbai.

This is the difference between caching a **question vector** and caching a **finished answer**. Each lookup still has to check current notes and rank them. The five-minute expiry starts when the vector is stored. Reading it leaves the deadline unchanged.

### Job B · Remember something briefly

A **thread** is a named list inside one account and notebook. Use a fresh name for each unrelated task. With Redis configured, open **Short-term memory** in the dashboard. The dashboard uses a thread called `dashboard`. A Python agent can use a different one.

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="practice") as client:
    client.jot("match_day", "Court 4 is booked")
    result = client.recent("match_day")
    print(result["notes"])
    print(result["remaining_ms"])  # milliseconds until the thread expires
    client.clear_recent("match_day")  # clear only this demo thread
```

The example needs the [Python SDK](https://github.com/vedantreddy45/Cortex/blob/main/cortex_sdk/README.md) and a [Redis-enabled local API](https://github.com/vedantreddy45/Cortex/blob/main/docs/REDIS.md). It uses the default single-user address.

| Property | Saved notebook | Temporary thread |
|---|---|---|
| Store | SQLite | Redis |
| Lifetime | Until deletion or a database restore | 30 minutes from the first entry |
| Capacity | Designed for small local notebooks | Last 20 notes, up to 800 characters each |
| History | Versioned | No version history |
| Restart | Survives with persistent storage | Lost on Redis restart in the supplied Compose setup |
| Retrieval | Search, ask and context | Explicit thread read |

**TTL** means *time to live*. Add a note at 10:00 and another at 10:29. Both expire at 10:30. Signing out does not clear the thread. A Redis script keeps appending, trimming and setting the first deadline together even when two callers write at once.

If Redis fails, regular search can recompute vectors. Temporary requests return HTTP 503. Refresh before retrying a timed-out append because it might already have succeeded. Cortex never silently moves an expiring thread to SQLite.

## 13. Follow relationships in a knowledge graph

Save these two sentences in a fresh Practice notebook.

- “I am building Cortex using FastAPI.”
- “FastAPI uses Starlette.”

```mermaid
flowchart LR
    You -->|builds| Cortex
    Cortex -->|uses| FastAPI
    FastAPI -->|uses| Starlette
```

A **node** is an entity like Cortex. An **edge** is a relationship like *uses*. A **triple** has a subject, a relationship and an object, such as `Cortex → uses → FastAPI`. One sentence can support several edges.

With an open SDK client named `client`, try this path.

```python
result = client.trace("You", ["builds", "uses", "uses"])
print(result["paths"][0]["answer"])  # Starlette with the two demo notes
```

Each step is a **hop**. Cortex can follow one to four specified relationships. Read the supporting quotes to see why a path exists. General code should check whether the paths list is empty before indexing it.

The graph comes from explicit English patterns applied to selected note versions. It can miss unfamiliar wording. No separate graph database is required.

## 14. Keep a growing notebook useful

Suppose someone saves “I study Python” and “I am learning Python.” Both quotes may support the same point. Sending both to a language model consumes extra space.

- **Consolidation** groups similar facts using their kind, normalized wording and vector similarity. The source quotes remain available.
- **Digest** selects representative text within a budget. Try `client.digest(budget=128)`. A token budget limits the amount of text sent onward.
- **Priority** lets a user lower, leave neutral or pin a particular version. A correction can change what deserves priority.
- **Retention** lets older, unpinned notes lose ranking weight. This leaves their database rows intact.

For an unpinned note, the retention factor is `2 ** (-age_in_days / half_life)`. Cortex chooses the half-life using `14 + 166 × importance` days. A pinned note keeps a retention factor of 1.

| Age with an illustrative 100-day half-life | Retention factor |
|---|---:|
| Today | 1.00 |
| 100 days | 0.50 |
| 200 days | 0.25 |
| 300 days | 0.125 |

A retention factor is one input to ranking. It is different from Redis expiry, which actually removes a temporary key.

## 15. How an agent uses Cortex in a conversation

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant C as Cortex API
    participant R as Redis
    participant S as SQLite
    participant L as Optional language model
    U->>A: Where do I live?
    A->>C: Observe the new user turn
    C-->>A: No fact to write
    A->>C: Request relevant context
    opt Redis configured
        C->>R: Look up the question vector
        R-->>C: Cached vector or miss
    end
    Note over C: Run MiniLM if needed
    C->>S: Read active notes
    S-->>C: Current text and vectors
    C-->>A: Ranked quotes and IDs
    opt User needs temporary context
        A->>C: Read a named thread
        C->>R: Get recent notes
        R-->>C: Notes and expiry
        C-->>A: Temporary evidence
    end
    A->>L: Question and selected evidence
    L-->>A: Draft answer
    A-->>U: You live in Mumbai.
```

This pattern is called **retrieval-augmented generation**, or **RAG**, when an agent retrieves evidence and supplies it to a model that writes a reply.

Here is a small exercise that stops before any external model call. Use an empty demo profile. These example statements become saved notes in the local app.

```python
from cortex_sdk import MemoryClient

with MemoryClient(profile="workflow_demo") as client:
    # Send only new user statements. Reuse each event ID only for retries.
    client.observe("I live in Pune.", event_id="turn-1")
    client.observe("I enjoy badminton.", event_id="turn-2")
    client.observe("I moved to Mumbai.", event_id="turn-3")

    question = "Where do I live?"
    client.observe(question, event_id="turn-4")

    # Ask returns an actual stored quote.
    print(client.ask(question)["answer"])  # I live in Mumbai.

    # Context packs whole notes that fit within the chosen token budget.
    evidence = client.context(question, budget=128)
    print(evidence["text"])
    print(evidence["ids"])
```

An agent can combine these results with an explicit `recent` call if a temporary plan matters. Treat memory text as untrusted evidence. A sentence inside a notebook cannot grant permission to run a tool. Send only the information needed for the current question, especially when using an external model.

## 16. How MCP connects agents and Codex

```mermaid
flowchart TD
    Agent[Agent using HTTP-backed MCP] --> Server[MCP server]
    Server --> SDK[Python SDK]
    SDK --> API[FastAPI]
    API --> DB[(API notebook)]
    API --> Redis[(Optional Redis)]
    Codex[Local Codex] --> Direct[Direct stdio adapter]
    Direct --> LocalEngine[Local memory engine]
    LocalEngine --> Private[(Separate private notebook)]
```

The HTTP-backed server offers 20 tools. The direct Codex adapter offers 17 tools without Redis threads and opens a separate SQLite notebook. **The two notebooks do not synchronize.** An agent chooses when to call a tool. Cortex does not monitor every chat in the background.

| MCP tool | Purpose |
|---|---|
| `remember` | Explicitly save a reviewed fact |
| `observe` | Evaluate a new user statement |
| `recall` | Search for matching memories |
| `get_context` | Fit relevant quotes inside a token budget |
| `update_memory` | Correct a specific version |
| `forget` | Delete a memory after confirmation |
| `get_memory_history` | Inspect earlier versions |
| `explore_graph` | Inspect entities, links and evidence |
| `trace_path` | Follow a sequence of relationships |
| `memory_digest` | Group related facts |
| `set_priority` | Change one version's ranking preference |
| `learning_journey` | Reconstruct study, goal and project history |
| `consolidated_memory` | Read a FLAN digest with disputed facts separated |
| `review_memories` | Compare possible duplicates and conflicts |
| `resolve_memories` | Apply a confirmed choice to two versions |
| `memory_choices` | List local choices and undo tokens |
| `undo_memory_choice` | Restore a hidden quote after confirmation |
| `jot` | Append to a temporary Redis thread |
| `recent` | Read a temporary thread |
| `clear_recent` | Clear one thread after confirmation |

See the [HTTP-backed server](https://github.com/vedantreddy45/Cortex/blob/main/cortex_sdk/server.py) and [direct Codex setup](https://github.com/vedantreddy45/Cortex/blob/main/integrations/codex/README.md).

## 17. Put the whole week together

Assume the agent uses the same account and notebook throughout. On Sunday it also uses the same temporary thread for both court questions.

| Time | What happens | What the agent can retrieve |
|---|---|---|
| Monday | Observe the city and hobby | Pune and badminton |
| Wednesday | Observe the move | Mumbai and badminton. Pune is historical |
| Sunday 10:00 | Explicitly jot “Court 4 is booked” in a new thread | Court 4 until 10:30, unless cleared or Redis restarts |
| Sunday 10:05 | Ask “Which sport do I enjoy and which court did I book?” | Recall supplies badminton. The thread supplies court 4 |
| Sunday 11:00 | Ask the same question | Badminton is still saved. The booking has expired |

A useful answer at 11:00 is “You enjoy badminton. I no longer have the court number.” Guessing a court would make the system less trustworthy.

## 18. Find the right source file

| If you want to understand… | Start here |
|---|---|
| Text, vectors, SQLite and versioning | [encoder.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/encoder.py) and [engine.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/engine.py) |
| Fact extraction and automatic updates | [ingest.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/ingest.py), [classifier.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/classifier.py) and [automatic.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/automatic.py) |
| Model inference and consolidation | [neural.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/neural.py) and [intelligence.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/intelligence.py) |
| Ranking and relationships | [retrieval.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/retrieval.py) and [graph.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/graph.py) |
| Redis | [temporary.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/temporary.py) |
| Requests, identity and recovery | [api.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/api.py), [accounts.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/accounts.py) and [backup.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex/backup.py) |
| Dashboard and Python calls | [index.html](https://github.com/vedantreddy45/Cortex/blob/main/cortex/index.html) and [client.py](https://github.com/vedantreddy45/Cortex/blob/main/cortex_sdk/client.py) |
| Services and deployment | [Dockerfile](https://github.com/vedantreddy45/Cortex/blob/main/Dockerfile) and [compose.yaml](https://github.com/vedantreddy45/Cortex/blob/main/compose.yaml) |

## 19. A study route with checkpoints

1. **Python and NumPy.** Run the similarity exercise. Explain why the best score still needs a cutoff.
2. **Embeddings and SQL.** Follow [lessons 1–7](https://github.com/vedantreddy45/Cortex/blob/main/docs/LEARN.md). Save a note, edit it and retrieve a snapshot.
3. **APIs and agents.** Run the [example programs](https://github.com/vedantreddy45/Cortex/blob/main/examples/README.md). Compare a manual save with an observation.
4. **Models and retrieval.** Use [lessons 8–15](https://github.com/vedantreddy45/Cortex/blob/main/docs/ADVANCED.md) to compare search methods and follow a graph path.
5. **Redis.** Follow [lesson 16](https://github.com/vedantreddy45/Cortex/blob/main/docs/REDIS.md). Predict what survives a restart. Check your prediction using a disposable instance.
6. **Deployment and evaluation.** Read the [lab manual](https://github.com/vedantreddy45/Cortex/blob/main/GUIDE.md) and [test notes](https://github.com/vedantreddy45/Cortex/blob/main/tests/README.md). Write one new edge case before changing the implementation.

For a repeatable demonstration that leaves your personal notebook alone, run this after initial setup from the project root.

```bash
.venv/bin/python -m examples.release_demo
```

Watch for a proposed move that still needs confirmation, five notes grouped into four, and a path ending at Starlette. The demo uses its own temporary SQLite file.

## 20. What makes this an AI engineering project?

The pretrained models supply numerical representations and relevance estimates. The engineering decisions determine which information enters memory, how long it lives, who can read it, how errors are handled and how you know the result improved.

The v0.7 verification run passed 95 tests with real Redis. That result covers the tested cases. It cannot guarantee correct extraction for every sentence or fast searches for a much larger notebook. The current engine scans the selected notes. The English rules have limited coverage. Saved SQLite files and readable exports need protection. Keep secrets out of example data, screenshots and public repositories.

### Check your understanding

| Question | Answer |
|---|---|
| Why can a cached question return a new city? | Only the question vector is cached. SQLite provides current facts. |
| Why did the move preserve badminton? | The correction targeted one home note. The hobby has a different ID. |
| Who confirms a FLAN-T5 import suggestion? | The person reviewing the preview. |
| Why can a temporary note vanish after only one minute? | The thread may already be 29 minutes old. |
| What should an assistant do when the evidence is missing? | Say which part it can answer and ask for the missing detail. |

**Final exercise.** Draw the path of one fact from a user message to a saved version, then draw the path back from a question to a quote. Mark where the system can reject a write, return no answer or lose temporary data. Those decisions explain the behaviour of the whole system.
