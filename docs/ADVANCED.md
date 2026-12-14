# From embeddings to memory intelligence

Continue here after [the introductory lessons](LEARN.md). Run `.venv/bin/python -m examples.release_demo` before opening the source. It builds five notes in a temporary database, prints a recommendation, compares methods and traces a graph path. No real notes change.

## 8 · How a language model scores a memory suggestion

Suppose someone says “My bicycle is blue.” Cortex asks a language model called FLAN-T5 whether the speaker shared a personal fact. How does the model weigh “yes” against “no”?

The **encoder** reads the input. The **decoder** assigns a score to each possible next token, a small piece of text. These raw scores are called **logits**. For this decision, Cortex uses just the first decoding step and compares four ways to answer.

Read [yes_score](../cortex/neural.py). The input has shape 1 × T. The encoder emits one hidden vector per input token. The decoder starts with token ID 0. We take its logits at the first output position, keep four token IDs for Yes, yes, No and no, subtract their maximum to avoid overflow, exponentiate and divide the sum for Yes by the sum for all four.

**Calculate it.** If the four retained weights are 3, 1, 2 and 2, what score is shown? The result is (3 + 1) / 8 = 0.5. This is a relative preference among four alternatives. We discarded the rest of the vocabulary. It is not a probability that the fact is true.

**Try it.** In Import a conversation choose FLAN-T5. Paste “My bicycle is blue.” Preview, then inspect the proposed quote. Change the speaker to Assistant. The role check should eliminate it before inference. Change it back and try a hypothetical. A low model score or a rule can exclude a sentence.

## 9 · Conflicts and safe updates

Read [language_preview and assess](../cortex/intelligence.py). The model scores whether a first-person statement appears personal. Below 0.45 it is dropped. At 0.45 through just below 0.65 an unmatched sentence goes to review. At 0.65 or higher it can be proposed for addition. The preview keeps source text after whitespace cleanup. It never fabricates a replacement sentence.

A second prompt compares a candidate with a single related note. Disagreement equals one minus the model's equivalence score. Two different hobbies can both be true. Only two parsed, distinct home facts can earn a replacement proposal, requiring personal score ≥ 0.60 and disagreement ≥ 0.55. Identical parsed values suggest skipping. Multiple possible targets require review. These cutoffs are engineering choices, not calibrated guarantees.

**Experiment.** Save “I live in Pune.” Preview “I live in Mumbai.” The release demo suggested replacement. Inspect History before applying. The first version still stands. Select the target deliberately and confirm if you want to create version 2. A concurrent edit can cause a 409, because a proposal carries the original version. The separate agent observe endpoint uses conservative automatic rules and does not rely on FLAN approval.

## 10 · Consolidation and compression

An embedding places two statements near each other when they talk about similar things. Opposite claims may also be close. A high score alone cannot safely remove a note.

[groups](../cortex/intelligence.py) first checks a normalized fact kind and value. For example, “I study Python” and “I am learning Python” both point to the study subject Python. Then the vector dot product must reach 0.68. Every member is compared to the representative, avoiding long chains of weak matches. Unsupported statements stay separate. Even these rules can conflate nuances such as liking and loving something.

**Exercise.** Add the two Python sentences, then “I do not study Python.” Ask for a digest. Expect one grouped positive quote with two sources and one separate negative quote. No source row is deleted. The digest chooses a short original quote per group, in importance order, and skips groups that do not fit. Distinguish compression from omission. The demo used 35 original tokens and 29 after consolidation with zero groups omitted, saving 6 / 35, about 17%. A budget of one token can output nothing. Calling that 100% compression would be misleading.

## 11 · Importance and adaptive forgetting

A note has a starting importance based on its topic. Study starts at 0.68. Manual priority adds 0.4 times the vote, clamped between 0.05 and 1. The half-life in days is 14 + 166 × importance. Retention equals 2 raised to the power of negative age divided by half-life. One half-life gives 0.5. Two give 0.25.

A pinned version keeps retention 1. A lowered version gets a shorter half-life. Fusion and cross-encoder search multiply their scores by a bounded factor. Old notes remain recoverable. No time-based deletion runs. Votes belong to a profile, memory ID and version. Edits start with neutral priority. Historical search evaluates age at the requested time and ignores current votes. Cortex does not reconstruct a historical vote log.

**Exercise.** Compare the score of the same sentence with Normal, Pinned and Lower. Use fusion for this experiment. Hybrid ignores votes. Read [test_retention_is_reversible](../tests/test_intelligence.py) to see how to simulate aging without waiting.

## 12 · Query expansion and reciprocal rank fusion

Open [retrieval.py](../cortex/retrieval.py). “Where is my home?” becomes “Where is my home? live”. This is a small English lookup table. The original question is retained. We take the larger of the original and expanded embedding similarities, and compute word overlap against the expanded question.

Three channels rank candidates independently by meaning, keyword overlap and graph links. Each positive channel contributes 1 / (20 + rank). Equal scores share a rank. Zero contributes nothing. A note ranked first in two channels earns 2 / 21, about 0.09524. A single first place earns 1 / 21. No raw keyword count needs to be compared directly to a graph distance.

Cortex takes at least twelve candidates when available, or the requested limit if larger. A weighted blend of signal magnitudes and normalized rank fusion protects against a weak candidate winning only because everything else was worse. Click **Why this result?** to see the individual terms.

## 13 · Bi-encoder versus cross-encoder

MiniLM embeds the query once and compares it with cached vectors. A cross-encoder instead reads a pair of texts in one sequence, using attention across the boundary. It can model subtle interactions, but requires one forward pass per candidate. Its logit is transformed with the sigmoid function. In this implementation it contributes 43% of the reranked score and fusion contributes 57%, before feedback and age.

**Prediction check.** Will a more expensive model always improve the result? Read [the measured comparison](../benchmarks/README.md). The cross-encoder missed the commute, bread and exam questions. Inspect their expected answers in results.json. Try a lower cutoff, count additional false matches, and avoid judging a change using only the examples that inspired it.

## 14 · Multi-hop evidence

The [graph module](../cortex/graph.py) can join two separate notes. Save “I am building Cortex using FastAPI.” and “FastAPI uses Starlette.” Start at You and enter `builds, uses, uses` under Knowledge graph. Each edge carries the IDs of its sources. The expected answer is Starlette.

Graph-assisted retrieval gives a bonus to notes connected to an entity named in a query, with decreasing weight by distance. Explicit trace instead follows the exact predicates in order. A missing edge gives no complete path. Each branch tracks visited nodes. Cycles stop. The service caps depth at four and refuses more than 100 paths at a step.

## 15 · Final project and self-check

Design a ten-note notebook for one subject you know well. Include a duplicate, a negation, a corrected fact and a two-note relationship. Write five questions with known answers and five with none. Save the expected answers before changing the code.

- **Retrieval.** Compare all five modes on those questions. Record one failure, its score components and a proposed fix.
- **Memory safety.** Prove a stale edit fails and one account cannot see the other's digest or graph path.
- **Evaluation.** Change one parameter at a time. Use fresh questions to check whether the improvement holds.
- **Interview.** Explain why the engine stores both text and vectors, why evidence survives consolidation, and why a refusal to guess can be the correct result.

You are ready to present the project when you can trace one user turn from API authentication to the SQLite transaction, then trace a later question back to the precise stored version. Use the [walkthrough](PORTFOLIO.md) as a rehearsal script.
