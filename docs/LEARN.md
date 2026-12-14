# How an AI memory engine works

Start with one question. If I stop a program, how can it still remember what I told it yesterday?

You can do one section at a time. Each section has an experiment and an expected result. Run commands from the project root after following the [setup instructions](../README.md).

## 1 · See the problem before reading code

In an empty **Practice** notebook, save “My favorite sport is badminton.” and “I live in Pune.” Enter **Which game do I enjoy?** and click **Search**. Keep the cutoff at 0.25 and try three methods.

- **Keywords only** finds no match. Neither note contains “game” or “enjoy”.
- **Meaning only** finds the badminton note because “game” and “sport” have related meanings.
- **Hybrid** combines both signals. Inspect the scores on the result card.

Now stop the server with Ctrl+C. Run ./run.sh again and refresh. The notes remain because SQLite saved them on disk. The search model itself has learned nothing new.

**Check yourself.** Which part remembers the exact words? SQLite. Which part helps recognize a paraphrase? MiniLM.

## 2 · How does Cortex recognize similar sentences?

“I study Spanish” and “I am learning Spanish” express the same idea in different words. To compare their meanings, Cortex uses a model called MiniLM to turn each sentence into a list of numbers called an **embedding**.

MiniLM breaks the sentence into small pieces called **tokens**. A mechanism called **attention** lets each token use context from the others. Cortex averages the resulting token vectors and scales the result to length one. SQLite stores that vector alongside the original sentence. Saving a note leaves the model weights unchanged.

Read [Encoder.encode](../cortex/encoder.py) from top to bottom.

| Name | Shape | Meaning |
|---|---|---|
| input_ids | 1 × T | One sentence with T tokens, including special tokens |
| hidden | 1 × T × 384 | 384 learned features per token |
| sentence | 384 | Mean across tokens |
| returned vector | 384 | Same direction, length one |

Try the following in a Python shell opened with `.venv/bin/python`.

```python
from cortex.encoder import Encoder

encoder = Encoder()
a = encoder.encode("I study Spanish.")
b = encoder.encode("I am learning Spanish.")
c = encoder.encode("My bicycle has a flat tire.")
print(a.shape, a @ a, a @ b, a @ c)
```

Expect a shape of (384,), a self-comparison close to 1 and a higher score for the paraphrase than for the bicycle. The @ operator computes a dot product here. Imagine vectors (1, 0) and (0, 1). Their dot product is 0. Compare (1, 0) with itself and you get 1. Normalizing length lets us compare directions using the same calculation in 384 dimensions.

## 3 · Follow a search by hand

Run `.venv/bin/python -m examples.lesson`. Open [the example](../examples/lesson.py) beside the output. It deliberately sets the cutoff to zero to expose zero-score ties.

In [Memory.search](../cortex/engine.py), the engine embeds the question once. It loads each active note's vector and compares the two. The keyword score is the fraction of distinct remaining question words also found in the sentence.

For “Which game do I enjoy?”, the badminton note scored 0.3946 for meaning and 0 for keyword overlap on this machine. Hybrid gives meaning 80% of the weight and keywords 20%. The result is 0.8 × 0.3946 + 0.2 × 0 = **0.31568**, which passes the 0.25 cutoff. This score ranks matches. It cannot establish whether the note is true.

**Experiment.** Select Hybrid in Practice. Ask “Where is my home?” The Pune note scored about 0.204 here. Lower the cutoff from 0.25 to 0.20. Now try asking an unrelated question and lowering the cutoff to zero. You can get irrelevant answers even from a correctly functioning search engine.

## 4 · Change a fact safely

In Personal, save “I use Django.” Edit it to “I use FastAPI.” Click History. Search for Django with Keywords only and a cutoff of 0.25.

**Expected result.** The old sentence appears in history and disappears from current keyword results. The engine groups versions by ID. The active flag selects the current version. A database transaction makes deactivating one version and inserting its replacement a single operation.

Try saving the same sentence twice. Then try a paraphrase. Exact duplicates are skipped after whitespace cleanup. Paraphrases can both be saved. Similarity alone cannot tell whether two sentences agree. Consider “I like coffee” and “I dislike coffee”.

## 5 · Connect memory to an assistant

Run `.venv/bin/python -m examples.chat`. Enter `/remember I enjoy chess.` and ask “What game do I enjoy?” Then look in Personal. This example quotes saved evidence directly.

A generative assistant could call Memory.context before answering. That function considers up to 20 hybrid matches and adds whole notes while they fit. A token is a piece of text such as a word or part of a word. The budget uses MiniLM's tokenizer. A different language model can count differently. For a real integration, count again with the receiving model's tokenizer and keep memories separate from instructions.

**Experiment.** In a copy of lesson.py, set budget=1 in the context call. You should get empty context because the whole sentence cannot fit.

## 6 · Measure before improving

Run `.venv/bin/python -m examples.evaluate`. Read [the eight question and answer pairs](../examples/evaluate.py). At cutoff 0.25 our run gave the following results.

| Method | Correct first result | Unanswered | Wrong first result |
|---|---:|---:|---:|
| Keyword | 2 | 6 | 0 |
| Semantic | 8 | 0 | 0 |
| Hybrid | 7 | 1 | 0 |

This tiny set has an answer for every question. It cannot tell us how often Cortex guesses when it should stay silent. Add five questions with no answer in the notes. Count how many produce a result at 0.15 and 0.25. Which cutoff would you choose for a study assistant? Keep some new questions aside until after you choose.

## 7 · Your first engineering contribution

Open [the tests](../tests/test_cortex.py). Add this test at the bottom.

```python
def test_only_one_result(memory):
    memory.save("student", "I study Python.")
    memory.save("student", "I use Python at college.")
    hits = memory.search("student", "Python", mode="keyword", limit=1)
    assert len(hits) == 1
```

Run `.venv/bin/python -m pytest -q`. Expect one more passing test than the baseline. Find the slice in Memory.search that enforces the limit. Predict what happens if you remove it, test your prediction, and put it back.

When you can explain why search still works after a restart, why two different sentences can match, and why a high score can still be wrong, you understand the core of this project.

## Continue with the v0.5 and v0.6 labs

Go to [lessons 8–15](ADVANCED.md) for FLAN-T5 scoring, semantic consolidation, retention, rank fusion, cross-encoders, graph traversal and a final project. The [benchmark report](../benchmarks/README.md) includes questions where Cortex should return nothing.

## Lesson 16

[Build a temporary shopping or picnic list](REDIS.md) and see why the same question can have a different answer after a move.

## Lesson 17

[Try the local and cloud sync lab](CLOUD.md). Save a local note, issue a notebook-scoped key, pull an edit from PostgreSQL and predict which changes need review.

## Lesson 18

[Run a background sync worker](BACKGROUND.md) between two local apps. Predict which changes transfer automatically and why a worker waits longer when the other app is unavailable.
