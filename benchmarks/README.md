# Cortex experiments

Run these from the repo root after the first local setup. The commands below use synthetic data and print their results.

| Question | Command | Read the result |
|---|---|---|
| Does changing the subject fool Ask? | `.venv/bin/python -m benchmarks.contrast` | Read correct answers and unsupported answers together. Silence on every question would score zero correct. |
| Does FLAN invent answers? | `.venv/bin/python -m benchmarks.hallucinations` | Compare raw, word-span and relationship checks for each retrieval mode. Strict grading can miss valid paraphrases. |
| Does an old answer return after a correction? | `.venv/bin/python -m benchmarks.longitudinal` | Compare retrieval with append-only and recent-note baselines across 30 sessions. Token counts use MiniLM. Cost depends on the price you supply. |
| What happens under concurrent traffic? | `.venv/bin/python -m benchmarks.load --notes 1000 --requests 1200 --workers 16` | The temporary loopback server handles a write every 20 requests. Compare HTTP failures, successful requests per second and p95 together. |

See [the v0.12 run](../README.md#measured-results). The earlier report below measures a different workload.

# Retrieval report · v0.6

**Question.** Given a small personal notebook, which method retrieves a correct note and which method knows when to return nothing?

[Fixed questions and notes](cases.json) · [Complete results and failures](results.json) · [Runner](run.py)

## Results on this computer

The benchmark contains 20 answerable questions and eight intentionally unanswered questions. Top 1 and Top 3 are counts out of 20. False matches are counts out of eight. Smaller is better for false matches and latency.

| Method | Top 1 | Top 3 | MRR@3 | False matches | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| Keywords | 6 | 7 | .325 | 0 | 1.91 | 3.28 |
| Meaning | 20 | 20 | 1.000 | 2 | 2.29 | 3.24 |
| Hybrid | 19 | 19 | .950 | 0 | 2.07 | 3.19 |
| Fusion | 20 | 20 | 1.000 | 1 | 3.21 | 4.23 |
| Cross-encoder | 17 | 17 | .850 | 0 | 26.00 | 31.97 |

**Decision.** Keep hybrid as the default. Fusion recovered the home query that hybrid missed, but it matched a dog's name to a question about a sister. The cross-encoder eliminated that false match while missing three answerable questions. It took about 12.6 times as long as hybrid at the median. It remains selectable for experiments.

The keyword test still computes and displays a semantic diagnostic. Its timings reflect this implementation, not an optimized standalone keyword index.

## How the scores work

Each question has at most one target. Count a top-1 hit if the first note matches that target. For reciprocal rank, assign 1, 1/2 or 1/3 for a hit at positions one through three and zero for a miss. Average over the 20 answerable questions. Keyword search had six first-place hits and one second-place hit, giving (6 + 0.5) / 20 = 0.325. For each unanswered question, count one false match if any result passes the cutoff.

Run `.venv/bin/python -m benchmarks.run` from the repository root. The runner writes results.json using a disposable SQLite notebook. It uses one warm-up per method, then three passes through 28 questions. Quality counts use the first pass only. Latency uses all 84 calls per method and includes local embedding, SQLite reads and ranking, excluding network, dashboard and cold model startup. Reported p95 is the nearest rank. CPU was an Intel Core i5-13420H, using Python 3.14 and ONNX Runtime with two intra-op threads.

## What these numbers cannot show

The examples are hand-authored and include the original eight practice prompts. The holdout is not independent. The same 0.25 cutoff and limit of three are used for all modes despite different score distributions. All notes are new, have neutral feedback, and fit on one machine. The test says little about large notebooks, other languages, concurrent requests or model extraction accuracy. Latency will vary. Re-running overwrites the machine-readable report. Update this table and the portfolio snapshot separately if publishing new measurements.

## A useful next experiment

Collect unseen paraphrases from separate topics before changing any weights. Put similar names, changing preferences and negations in the same notebook. Split questions by topic into development and held-out sets. Tune each method's cutoff only on development questions. Report both coverage and false matches on the untouched set. Log timeouts and cold-start latency separately.
