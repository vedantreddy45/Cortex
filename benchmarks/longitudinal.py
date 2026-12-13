"""Repeatable synthetic sessions, scored against known facts. No external APIs."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from cortex.automatic import observe
from cortex.engine import Memory, words

CITIES = ("Rome", "Lima", "Tokyo", "Delhi", "Paris", "Sydney")
SUBJECTS = ("Python", "SQL", "Rust", "Java", "Physics", "Calculus", "Biology")
GOAL = "I want to become a teacher."


def baseline(notes, query):
    # A simple bag of words with the oldest matching note winning ties.
    terms = words(query)
    best = max(notes, key=lambda note: len(terms & words(note)), default=None)
    return best if best and terms & words(best) else None


def evaluate(sessions=30, workers=4, price_per_million=0.0):
    if (
        not 1 <= sessions <= 500
        or not 1 <= workers <= 16
        or not isfinite(price_per_million)
        or price_per_million < 0
    ):
        raise ValueError(
            "Use 1–500 sessions, 1–16 workers and a nonnegative finite price."
        )
    with TemporaryDirectory() as folder:
        memory = Memory(Path(folder) / "trial.sqlite")

        def tokens(text):
            return len(
                memory.encoder.tokenizer.encode(text, add_special_tokens=False).ids
            )

        history = []
        totals = {
            name: {"correct": 0, "stale": 0, "false_answers": 0, "abstained": 0}
            for name in (
                "append_only",
                "last_three",
                "keyword",
                "hybrid",
                "fusion",
                "advanced",
            )
        }
        full = packed = 0
        previous = None
        for i in range(sessions):
            city = CITIES[i % len(CITIES)]
            subject = SUBJECTS[i % len(SUBJECTS)]
            home = f"I live in {city}."
            study = f"I am learning {subject}."
            # Normalize the two baselines to the same facts that Cortex stores.
            turns = [
                (f"I moved to {city}.", home),
                (
                    f"I finished {previous} and started learning {subject}."
                    if previous
                    else study,
                    study,
                ),
                (f"I like puzzle {i}.", f"I like puzzle {i}."),
            ]
            if i == 0:
                turns.insert(0, (GOAL, GOAL))
            for turn, quote in turns:
                observe(memory, "demo", [{"role": "user", "content": turn}])
                history.append(quote)
            previous = subject
            probes = {
                "Where do I live?": home,
                "What am I learning?": study,
                "What do I want to become?": GOAL,
                "What is my pet's name?": None,
            }
            active = {row["text"] for row in memory.list("demo")}
            if not {home, study, GOAL} <= active:
                raise RuntimeError("Fixture failed to update.")
            full += len(probes) * tokens("\n".join("- " + h for h in history))
            for query, expected in probes.items():
                packed += memory.context("demo", query, budget=64)["tokens"]
                for mode, counter in totals.items():
                    if mode in ("append_only", "last_three"):
                        answer = baseline(
                            history if mode == "append_only" else history[-3:], query
                        )
                    else:
                        hits = memory.search(
                            "demo", query, minimum=0.30, limit=1, mode=mode
                        )
                        answer = hits[0]["text"] if hits else None
                    # An unrelated quote is a false answer even if the source is real.
                    # This does not measure hallucinations of a downstream generator.
                    counter["correct"] += expected is not None and answer == expected
                    counter["stale"] += answer is not None and answer not in active
                    counter["false_answers"] += expected is None and answer is not None
                    counter["abstained"] += expected is None and answer is None

        # Separate load from quality measurement. Only warmed hybrid reads here.
        def timed(query):
            start = perf_counter()
            memory.search("demo", query)
            return 1000 * (perf_counter() - start)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            start = perf_counter()
            times = sorted(pool.map(timed, list(probes) * 25))
            elapsed = perf_counter() - start
        return {
            "sessions": sessions,
            "answerable": 3 * sessions,
            "unknown": sessions,
            "scores": totals,
            "hybrid_load": {
                "workers": workers,
                "requests": len(times),
                "reads_per_second": round(len(times) / elapsed, 2),
                "p95_ms": round(times[ceil(0.95 * len(times)) - 1], 2),
            },
            "minilm_input_estimate": {
                "full_history_tokens": full,
                "hybrid_tokens": packed,
                "reduction_percent": round(100 * (full - packed) / full, 2),
                "price_per_million": price_per_million,
                "estimated_savings": (full - packed) * price_per_million / 1e6,
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=30)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--price-per-million", type=float, default=0.0)
    print(json.dumps(evaluate(**vars(parser.parse_args())), indent=2))
