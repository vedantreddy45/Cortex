"""Use synthetic turns in isolated notebooks, including destructive test cases."""

from datetime import datetime

import pytest

from cortex.automatic import observe
from cortex.engine import Memory
from cortex.intelligence import language_preview
from cortex.journey import journey


def test_history_without_future_leakage(tmp_path):
    memory = Memory(tmp_path / "study.sqlite")

    def send(text):
        return observe(memory, "a", [{"role": "user", "content": text}])["decisions"][0]

    note = send("I study Python.")
    before = datetime.fromisoformat(memory.list("a")[0]["created"])
    send("I finished Python and started learning SQL.")
    send("I am now studying Rust.")
    send("I want to become an engineer.")
    send("I am building a compiler.")
    events = journey(memory, "a")["events"]
    assert [e["status"] for e in events] == [
        "completed",
        "previous",
        "current",
        "current",
        "current",
    ]
    assert events[0]["sources"][0]["confirmed_by_version"] == 2
    then = journey(memory, "a", as_of=before)["events"]
    assert len(then) == 1 and then[0]["status"] == "current"
    assert "confirmed_by_version" not in then[0]["sources"][0]
    assert not journey(memory, "b")["events"]
    assert journey(memory, "a", budget=1)["omitted"] == 5
    memory.delete("a", note["id"])
    assert not journey(memory, "a", as_of=before)["events"]
    with pytest.raises(ValueError):
        journey(memory, "a", as_of=datetime(2020, 1, 1))
    with pytest.raises(ValueError):
        journey(memory, "a", budget=0)


def test_duplicate_quotes_and_unsafe_notes(tmp_path):
    m = Memory(tmp_path / "demo.db")
    for text in [
        "I study SQL.",
        "I'm learning sql.",
        "I study SQL. I like tea.",
        "I am learning my password.",
        "I might study Rust.",
        "I am learning C++.",
    ]:
        m.save("lab", text)
    result = journey(m, "lab")
    assert len(result["events"]) == 2
    assert len(result["events"][0]["sources"]) == 2
    assert "C++" in result["text"]
    assert len(m.list("lab")) == 6


def test_conflicting_language_model_proposals(monkeypatch):
    monkeypatch.setattr("cortex.intelligence.personal", lambda _: 0.99)
    monkeypatch.setattr("cortex.intelligence.disagreement", lambda *_: 0.99)
    old = {"id": "one", "version": 1, "text": "I live in Rome.", "topic": "home"}
    result = language_preview(
        [{"role": "user", "content": "I live in Oslo. I live in Tokyo."}], [old]
    )
    assert [q["advice"]["recommendation"] for q in result] == ["review", "review"]
