"""A complete notebook lifecycle without a browser or a persistent database."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from cortex.engine import Memory
from cortex.ingest import extract

with TemporaryDirectory() as folder:
    engine = Memory(Path(folder) / "demo.sqlite")
    messages = [
        {"role": "user", "content": "I live in Pune. I study Python."},
        {"role": "assistant", "content": "I live in Paris."},
    ]
    # Real imports use the review screen. This example knows the two sample facts.
    quotes = extract(messages)
    print("Candidates:", quotes)
    home, study = engine.save_many(
        "demo",
        [
            {"text": q["text"], "source": f"conversation · turn {q['turn']}"}
            for q in quotes
        ],
    )
    # Keep the same id so the version chain survives the change.
    engine.save(
        "demo",
        "I now live in Mumbai.",
        replace_id=home["id"],
        expected_version=home["version"],
        source="edit",
    )
    question = "Where do I live?"
    earlier = datetime.fromisoformat(home["created"])
    print("Then:", engine.answer("demo", question, as_of=earlier)["answer"])
    print("Now:", engine.answer("demo", question)["answer"])
    print("Evidence for a language model:", engine.context("demo", question, budget=32))
    print("Versions removed:", engine.delete("demo", home["id"]))
    print("Remaining notes:", engine.list("demo"))
