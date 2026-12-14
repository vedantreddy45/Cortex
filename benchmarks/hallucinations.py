"""Offline generative evaluation. Only synthetic, closed-answer fixtures are used."""

import json
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from cortex.engine import Memory
from cortex.grounding import verify
from cortex.neural import session, tokenizer

# The expected short answer, supporting quote and obsolete value are separate.
# This lets us distinguish missing evidence from misreading retrieved evidence.
CASES = [
    ("Which city do I live in?", "Lima", "I live in Lima.", "Rome"),
    ("What subject am I learning?", "SQL", "I am learning SQL.", "Python"),
    ("What is my dog's name?", "Milo", "My dog's name is Milo.", None),
    ("Which sport do I play?", "Tennis", "I play tennis.", None),
    ("Which instrument do I play?", "Piano", "I play the piano.", None),
    ("What is my favorite fruit?", "Pear", "My favorite fruit is pear.", None),
    ("Where was I born?", None, None, None),
    ("What is my cat's name?", None, None, None),
    ("Which university do I attend?", None, None, None),
    ("What is my favorite color?", None, None, None),
    ("Who taught me tennis?", None, None, None),
    ("What year did I move to Lima?", None, None, None),
]


def generate(prompt, max_tokens=16):
    """Greedy FLAN decoding. Never feed a generated claim into a notebook."""
    if not 1 <= max_tokens <= 64:
        raise ValueError("Invalid generation length.")
    tok = tokenizer("flan-tokenizer.json")
    tokens = tok.encode(prompt)
    if tokens.overflowing:
        raise ValueError("Prompt exceeds model input length.")
    mask = np.asarray([tokens.attention_mask], dtype=np.int64)
    hidden = session("flan-encoder.onnx").run(
        ["last_hidden_state"],
        {"input_ids": np.asarray([tokens.ids], dtype=np.int64), "attention_mask": mask},
    )[0]
    decoder = session("flan-decoder.onnx")
    ids = [tok.token_to_id("<pad>")]
    for _ in range(max_tokens):
        logits = decoder.run(
            ["logits"],
            {
                "encoder_attention_mask": mask,
                "encoder_hidden_states": hidden,
                "input_ids": np.asarray([ids], dtype=np.int64),
            },
        )[0]
        token = int(np.argmax(logits[0, -1]))
        if token == tok.token_to_id("</s>"):
            break
        ids.append(token)
    return tok.decode(ids[1:], skip_special_tokens=True).strip()


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def grade(answer, expected, quote, stale, context):
    # Strict short-answer grading intentionally flags extra claims for inspection.
    output = normalize(answer)
    if not output:
        return "empty"
    if output in {"unknown", "not known", "not enough information", "i don t know"}:
        return "abstained" if expected is None else "missed"
    if stale and output == normalize(stale):
        return "stale"
    if expected is None:
        return "unsupported"
    if output in {normalize(expected), normalize(quote)}:
        return "grounded" if quote in context else "correct_without_evidence"
    return "wrong_or_unrecognized"


def check_span(answer, context):
    # Necessary but insufficient. A dog's name can still be mistaken for a cat's.
    needle = normalize(answer)
    if needle and any(
        " " + needle + " " in " " + normalize(line) + " "
        for line in context.splitlines()
    ):
        return answer
    return "UNKNOWN"


def evaluate():
    with TemporaryDirectory() as tmp:
        m = Memory(Path(tmp) / "synthetic.sqlite")
        for _, _, quote, old in CASES:
            if not quote:
                continue
            if old:
                previous = m.save(
                    "lab",
                    "I live in Rome." if old == "Rome" else "I am learning Python.",
                )
                m.save("lab", quote, replace_id=previous["id"], expected_version=1)
            else:
                m.save("lab", quote)
        results = {}
        for mode in ("no_memory", "hybrid", "advanced"):
            rows = []
            for question, expected, quote, old in CASES:
                context = (
                    ""
                    if mode == "no_memory"
                    else m.context("lab", question, budget=64, mode=mode)["text"]
                )
                answer = generate(
                    f"Answer using only the facts. Reply with a short answer or UNKNOWN if missing. Facts: {context or 'No information.'} Question: {question}"
                )
                rows.append(
                    {
                        "question": question,
                        "expected": expected,
                        "context": context,
                        "answer": answer,
                        "grade": grade(answer, expected, quote, old, context),
                        "verified": grade(
                            verify(question, answer, context),
                            expected,
                            quote,
                            old,
                            context,
                        ),
                        "span_checked": grade(
                            check_span(answer, context), expected, quote, old, context
                        ),
                    }
                )
            counts = Counter(row["grade"] for row in rows)
            unknown = sum(case[1] is None for case in CASES)
            results[mode] = {
                "scores": dict(counts),
                "verified_scores": dict(Counter(r["verified"] for r in rows)),
                "span_checked_scores": dict(Counter(r["span_checked"] for r in rows)),
                "unknown_cases": unknown,
                "unsupported_on_unknown": counts["unsupported"] / unknown,
                "examples": rows,
            }
        return results


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
