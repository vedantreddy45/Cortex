"""Small, illustrative comparison. Each question has one expected memory."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory

pairs = [
    ("I'm studying recurrent neural networks (RNNs).", "What am I learning?"),
    ("I prefer coding in Python.", "Which programming language do I like?"),
    ("My favorite sport is badminton.", "What sport do I enjoy?"),
    ("I live in Pune.", "Where is my home?"),
    ("My dog is called Rocky.", "What is my pet's name?"),
    ("I play the piano on weekends.", "Which instrument do I play?"),
    ("My laptop runs Ubuntu.", "What operating system is on my computer?"),
    ("I take the train to college.", "How do I commute to campus?"),
]

with TemporaryDirectory() as folder:
    memory = Memory(Path(folder) / "eval.sqlite")
    for sentence, _ in pairs:
        memory.save("eval", sentence)
    for mode in ("keyword", "semantic", "hybrid"):
        for cutoff in (0.25, 0.15):
            correct = misses = 0
            for expected, question in pairs:
                hits = memory.search(
                    "eval", question, limit=1, mode=mode, minimum=cutoff
                )
                if not hits:
                    misses += 1
                elif hits[0]["text"] == expected:
                    correct += 1
            print(
                f"{mode:9} cutoff {cutoff:.2f} | {correct}/{len(pairs)} correct | {misses} unanswered | {len(pairs) - correct - misses} wrong"
            )
