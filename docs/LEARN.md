# From RNNs to an AI memory engine

Start with one question. If I stop a program, how can it still remember what I told it yesterday?

You can do one section at a time. Each section has an experiment and an expected result. Run commands from the project root after following the [setup instructions](../README.md).

## 1 · See the problem before reading code

Open the lab and load the four examples in Practice. These are fictional practice facts. Ask **What am I learning?** Try the original three search methods at a cutoff of 0.25.

- Keyword search looks for the term “learning”. The RNN note contains “studying”. No match survives.
- Meaning search returns the RNN sentence. A neural network gave the two sentences similar representations.
- Hybrid combines both signals. Inspect the numbers on the card.

Now stop the server with Ctrl+C. Run ./run.sh again and refresh. The notes remain because SQLite saved them on disk. The search model itself has learned nothing new.

**Check yourself.** Which part remembers the exact words? SQLite. Which part helps recognize a paraphrase? MiniLM.

## 2 · Connect it to your RNN work

In a basic RNN, each step combines the current input with the previous hidden state. You may have used the last hidden state as a summary of a sequence. That state can disappear when a program ends unless you explicitly save it.

MiniLM is a transformer. It uses attention so a token can use information from other tokens in the sentence. Our code takes its output vector for each token and averages them. This produces one vector called a sentence embedding. We save that vector alongside the original sentence. The model weights stay fixed.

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
a = encoder.encode("I study neural networks.")
b = encoder.encode("I am learning about neural nets.")
c = encoder.encode("My bicycle has a flat tire.")
print(a.shape, a @ a, a @ b, a @ c)
```

Expect a shape of (384,), a self-comparison close to 1 and a higher score for the paraphrase than for the bicycle. The @ operator computes a dot product here. Imagine vectors (1, 0) and (0, 1). Their dot product is 0. Compare (1, 0) with itself and you get 1. Normalizing length lets us compare directions using the same calculation in 384 dimensions.

## 3 · Follow a search by hand

Run `.venv/bin/python -m examples.lesson`. Open [the example](../examples/lesson.py) beside the output. It deliberately sets the cutoff to zero to expose zero-score ties.

In [Memory.search](../cortex/engine.py), the engine embeds the question once. It loads each active note's vector and compares the two. The keyword score is the fraction of distinct remaining question words also found in the sentence.

For the RNN question on this machine, the meaning score was about 0.446 and keyword overlap was 0. Hybrid gave 0.8 × 0.446 + 0.2 × 0 = 0.357 after rounding. That passes 0.25. It does not mean a 35.7% chance of being true.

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
