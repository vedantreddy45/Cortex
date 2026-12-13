"""Run from the project root with python -m examples.lesson."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory

with TemporaryDirectory() as folder:
    memory = Memory(Path(folder) / "lesson.sqlite")
    memory.save("student", "I'm studying recurrent neural networks (RNNs).")
    memory.save("student", "I prefer coding in Python.")
    question = "What am I learning?"
    print(question)
    for mode in ("keyword", "semantic", "hybrid"):
        print("\n", mode)
        for hit in memory.search("student", question, mode=mode, minimum=0):
            print(hit["score"], hit["text"])
    print("\nContext an assistant could read:")
    print(memory.context("student", question)["text"])
