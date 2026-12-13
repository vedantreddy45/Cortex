"""Exercise automatic decisions with the real local encoder and disposable memory."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from cortex.automatic import observe
from cortex.encoder import Encoder
from cortex.engine import Memory, StaleVersion


@pytest.fixture(scope="module")
def encoder():
    return Encoder()


@pytest.fixture
def memory(tmp_path, encoder):
    return Memory(tmp_path / "scratch.sqlite", encoder)


def send(memory, text, **kwargs):
    return observe(memory, "a", [{"role": "user", "content": text}], **kwargs)[
        "decisions"
    ]


def test_study_transition(memory):
    note = send(memory, "I'm studying RNNs.")[0]
    updated = send(memory, "I've completed RNNs and started learning transformers.")[0]
    assert updated["action"] == "update" and note["id"] == updated["id"]
    assert updated["version"] == 2
    assert send(memory, "I study Transformers!")[0]["action"] == "skip"
    assert [r["text"] for r in memory.history("a", note["id"])] == [
        "I am learning transformers.",
        "I'm studying RNNs.",
    ]


def test_ambiguous_and_additive(memory):
    send(memory, "I study Python.")
    assert send(memory, "I study Rust.")[0]["action"] == "review"
    assert send(memory, "I'm also learning Rust.")[0]["action"] == "add"
    assert send(memory, "I am now studying Java.")[0]["action"] == "review"
    assert (
        send(memory, "I finished Python and started studying Java.")[0]["action"]
        == "update"
    )
    assert len(memory.list("a")) == 2


@pytest.mark.parametrize(
    "text",
    [
        "I might move to Berlin.",
        "I live in Pune?",
        "I study X if I can.",
        "I moved to Paris in 2020.",
        "I like tea. My password is abc.",
        "I prefer my API key.",
        "I live in London and Paris.",
        "I do not live in Pune.",
        "I study nothing?",
        "Forget my name.",
    ],
)
def test_ignored(memory, text):
    assert not send(memory, text)
    assert not memory.list("a")


def test_mixed_roles_and_dry_run(memory):
    messages = [
        {"role": role, "content": "I live in Pune."} for role in ("assistant", "system")
    ]
    messages.append(
        {"role": "user", "content": "My name is Ada. I like tea. I enjoy chess."}
    )
    result = observe(memory, "a", messages, dry_run=True, event_id="e1")
    assert len(result["decisions"]) == 3 and not memory.list("a")
    actual = observe(memory, "a", messages, event_id="e1")
    assert all(d["turn"] == 3 for d in actual["decisions"])
    assert len(memory.list("a")) == 3


def test_replay_after_update_and_deletion(memory):
    init = send(memory, "I live in Pune.", event_id="m1")[0]
    assert send(memory, "I've moved to Mumbai.", event_id="m2")[0]["version"] == 2
    assert not send(memory, "I live in Pune.", event_id="m1")
    assert memory.list("a")[0]["text"] == "I live in Mumbai."
    with pytest.raises(StaleVersion):
        send(memory, "I like cake.", event_id="m1")
    memory.delete("a", init["id"])
    assert not send(memory, "I've moved to Mumbai.", event_id="m2")
    assert not memory.list("a")


def test_ambiguous_home(memory):
    assert {d["action"] for d in send(memory, "I live in Paris. I live in Pune.")} == {
        "review"
    }
    memory.save("a", "I live in Paris. I study math.")
    assert send(memory, "I moved to Pune.")[0]["action"] == "review"
    assert len(memory.timeline("a")) == 1


def test_competing_writers(memory):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda _: send(memory, "I moved to Paris.", event_id="same"), range(4)
            )
        )
    assert sum(map(len, results)) == 1
    assert len(memory.timeline("a")) == 1


def test_failed_write_also_rolls_back_receipt(memory, monkeypatch):
    write = memory._write

    def fail(db, profile, item, text, vector):
        if "chess" in text:
            raise ValueError("simulated fault")
        return write(db, profile, item, text, vector)

    monkeypatch.setattr(memory, "_write", fail)
    with pytest.raises(ValueError):
        send(memory, "I like tea. I enjoy chess.", event_id="123")
    assert not memory.list("a")
    monkeypatch.setattr(memory, "_write", write)
    assert len(send(memory, "I like tea. I enjoy chess.", event_id="123")) == 2
