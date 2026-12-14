"""Change the requested relationship while keeping the evidence fixed."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory

PAIRS = [
    (
        "My brother's name is Ayan.",
        "What is my brother's name?",
        "What is my sister's name?",
    ),
    ("My cat is named Luna.", "What is my cat called?", "What is my dog's name?"),
    (
        "My favorite color is violet.",
        "What is my favourite colour?",
        "What is my favorite fruit?",
    ),
    ("I was born in Venice.", "Where was I born?", "Where do I live?"),
    ("I live in Oslo.", "Where do I live?", "Where was I born?"),
    ("I play the violin.", "Which instrument do I play?", "What sport do I play?"),
    ("I play hockey.", "Which sport do I play?", "Which instrument do I play?"),
    ("I study robotics.", "What do I study?", "Who taught me robotics?"),
    (
        "My laptop runs Debian.",
        "What OS does my laptop run?",
        "What OS does my phone run?",
    ),
    (
        "My bicycle's color is blue.",
        "What color is my bicycle?",
        "What color is my car?",
    ),
    ("My manager is Ana.", "Who is my manager?", "Who is my dentist?"),
    ("I attend River College.", "Which college do I attend?", "Where do I work?"),
]


def measure():
    supported = unsupported = 0
    errors = []
    with TemporaryDirectory() as tmp:
        memory = Memory(Path(tmp) / "pairs.sqlite")
        try:
            for i, (fact, positive, negative) in enumerate(PAIRS):
                # Profiles isolate each pair. Evidence from a different pair
                # must never turn an unanswerable question into an answer.
                profile = str(i)
                memory.save(profile, fact)
                answer = memory.answer(profile, positive)["answer"]
                guess = memory.answer(profile, negative)["answer"]
                supported += answer == fact
                unsupported += guess is not None
                if answer != fact or guess is not None:
                    errors.append(
                        {
                            "fact": fact,
                            "positive": positive,
                            "answer": answer,
                            "negative": negative,
                            "guess": guess,
                        }
                    )
        finally:
            if hasattr(memory, "close"):
                memory.close()
    return {
        "pairs": len(PAIRS),
        "correct": supported,
        "unsupported": unsupported,
        "errors": errors,
    }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
