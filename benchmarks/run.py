"""Fixed small benchmark. No user notebooks, internet or generative judge."""

import json
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from cortex.engine import Memory

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "cases.json").read_text())


def measure(memory, mode, rounds=3):
    queries = CASES["pairs"] + [(None, q) for q in CASES["unanswered"]]
    times = []
    correct = top3 = rr = wrong = 0
    misses = []
    memory.search("trial", queries[0][1], mode=mode)  # warm up lazy models
    for iteration in range(rounds):
        for expected, q in queries:
            start = perf_counter()
            hits = memory.search("trial", q, mode=mode, limit=3, minimum=0.25)
            times.append(1000 * (perf_counter() - start))
            if iteration:  # repetitions estimate latency, not additional test cases
                continue
            texts = [h["text"] for h in hits]
            if expected is None:
                wrong += bool(texts)
            elif expected in texts:
                index = texts.index(expected)
                correct += index == 0
                top3 += 1
                rr += 1 / (index + 1)
            if (texts[0] if texts else None) != expected:
                misses.append(
                    {"question": q, "expected": expected, "returned": texts[:1]}
                )
    return {
        "top1": correct,
        "top3": top3,
        "mrr3": round(rr / len(CASES["pairs"]), 3),
        "false_matches": wrong,
        "median_ms": round(median(times), 2),
        "p95_ms": round(sorted(times)[ceil(0.95 * len(times)) - 1], 2),
        "errors": misses,
    }


def main():
    with TemporaryDirectory() as folder:
        m = Memory(Path(folder) / "tiny.sqlite")
        for text, _ in CASES["pairs"]:
            m.save("trial", text)
        report = {}
        for mode in ("keyword", "semantic", "hybrid", "fusion", "advanced"):
            report[mode] = measure(m, mode)
            print(
                mode,
                {k: v for k, v in report[mode].items() if k != "errors"},
                flush=True,
            )
        (HERE / "results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
