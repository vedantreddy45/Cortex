"""Run from the project root with python -m examples.lesson."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory

with TemporaryDirectory() as folder:
    memory = Memory(Path(folder) / "lesson.sqlite")
    memory.save("student", "My favorite sport is badminton.")
    memory.save("student", "I live in Pune.")
    question = "Which game do I enjoy?"
    print(question)
    for mode in ("keyword", "semantic", "hybrid"):
        print("\n", mode)
        for hit in memory.search("student", question, mode=mode, minimum=0):
            print(hit["score"], hit["text"])
    print("\nContext an assistant could read:")
    print(memory.context("student", question)["text"])
