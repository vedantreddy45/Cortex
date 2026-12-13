"""A repeatable v0.5/v0.6 interview demo. No accounts, credentials or network."""

from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory
from cortex.intelligence import language_preview


def demo():
    with TemporaryDirectory() as folder:
        memory = Memory(Path(folder) / "demo.sqlite")
        for sentence in (
            "I live in Pune.",
            "I am learning Python.",
            "I study Python.",
            "I am building Cortex using FastAPI.",
            "FastAPI uses Starlette.",
        ):
            memory.save("demo", sentence)

        # Reading FLAN's recommendation is deliberately separate from writing it.
        messages = [{"role": "user", "content": "I live in Mumbai."}]
        proposal = language_preview(messages, memory.list("demo"))[0]["advice"]
        print(
            "Proposed action:",
            proposal["recommendation"],
            " | Saved city is still Pune.",
        )
        compact = memory.digest("demo")
        print(
            f"Digest: {compact['total']} notes → {compact['clusters']} groups, {compact['original_tokens']} → {compact['tokens']} tokens"
        )
        print(compact["text"])

        # Keep the query fixed. Only change the retrieval pipeline.
        for mode in ("hybrid", "fusion", "advanced"):
            found = memory.search("demo", "Where is my home?", mode=mode, limit=1)
            print(mode, found[0]["text"] if found else "No result above cutoff")
        path = memory.trace("demo", "You", ["builds", "uses", "uses"])["paths"][0]
        for step in path["steps"]:
            print(step["subject"], "→", step["relation"], "→", step["object"])
        assert path["answer"] == "Starlette"
        assert compact["clusters"] == 4
        assert len(memory.timeline("demo")) == 5


if __name__ == "__main__":
    demo()
