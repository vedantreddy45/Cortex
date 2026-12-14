"""No real user data. Compare accelerated retrieval with the scalar path."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from benchmarks.contrast import measure
from benchmarks.run import CASES
from cortex.consolidation import resolve, undo
from cortex.encoder import Encoder
from cortex.engine import Memory
from cortex.grounding import verify


@pytest.fixture(scope="module")
def encoder():
    return Encoder()


@pytest.fixture
def memory(tmp_path, encoder):
    db = Memory(tmp_path / "demo.sqlite", encoder)
    yield db
    db.close()


@pytest.mark.parametrize(
    "question,answer,quote",
    [
        ("What is my cat's name?", "Milo", "My dog's name is Milo."),
        ("What is my dog's name?", "Milo", "My neighbor's dog's name is Milo."),
        ("What is my favorite color?", "red", "My favorite fruit is red."),
        ("What is my sister’s name?", "Ada", "My name is Ada."),
        ("What am I studying?", "art", "I am not studying art."),
        ("Where do I live?", "Delhi", "I might live in Delhi."),
        ("Where was I born?", "Kyoto", "I live in Kyoto."),
        ("What year did I move to Goa?", "2020", "I live in Goa. My exam was in 2020."),
        ("Who taught me tennis?", "Ben", "I play tennis with Ben."),
        ("What is my dog's name?", "Nico", "My dog's name is Nico or Max."),
        ("Which instrument do I play?", "tennis", "I play tennis."),
        ("What is my favorite city?", "Paris", "My favorite city is Paris?"),
        ("What is my home city?", "Lyon", "I used to live in Lyon."),
        ("Where does my mother live?", "Pune", "I live in Pune."),
    ],
)
def test_wrong_subject_or_relation(memory, question, answer, quote):
    assert verify(question, answer, "- " + quote) == "UNKNOWN"
    memory.save("a", quote)
    assert memory.answer("a", question) == {"answer": None, "evidence": []}


def test_same_span_in_different_roles(memory):
    for text in [
        "My dog is called June.",
        "My cat is called April.",
        "My favorite month is May.",
    ]:
        memory.save("a", text)
    q = "What is the name of my cat?"
    context = "\n".join("- " + r["text"] for r in memory.list("a"))
    assert verify(q, "April", context) == "April"
    assert verify(q, "May", context) == "UNKNOWN"
    assert memory.answer("a", q)["answer"] == "My cat is called April."
    assert memory.answer("a", "What is my pet's name?")["answer"] is None


def test_committed_changes_across_connections(memory):
    a = memory.save("p", "I live in Lima.")
    other = Memory(memory.path, memory.encoder)
    q = "Where do I live?"
    assert memory.answer("p", q)["answer"] == a["text"]
    stamp = datetime.fromisoformat(a["created"])
    b = other.save("p", "I live in Lisbon.")
    assert memory.answer("p", q)["answer"] is None
    assert memory.answer("p", q, stamp)["answer"] == a["text"]
    choice = resolve(other, "p", b, a)
    assert memory.answer("p", q)["answer"] == b["text"]
    assert memory.search("p", "Lima", mode="keyword") == []
    undo(other, "p", choice["token"])
    assert memory.answer("p", q)["answer"] is None
    other.delete("p", a["id"])
    assert not memory.answer("p", q, stamp)["evidence"]
    other.save("p", "I live in Madrid.", replace_id=b["id"])
    assert memory.answer("p", q)["answer"] == "I live in Madrid."
    other.delete("p", b["id"])
    assert not memory.search("p", "Madrid", minimum=0)


def test_parallel_profile_reads_and_mutated_result(memory):
    for i in range(12):
        memory.save(str(i), f"My name is Tester{i}.")

    def read(i):
        p = str(i % 12)
        result = memory.search(p, "my name", minimum=0)
        assert result[0]["text"] == f"My name is Tester{p}."
        result[0]["text"] = "mutated"
        assert (
            memory.answer(p, "What is my name?")["answer"] == f"My name is Tester{p}."
        )

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(read, range(42)))
    assert len(memory.index.cache) <= 8


def test_index_matches_scalar_scores_and_ties(memory):
    for text, _ in CASES["pairs"]:
        memory.save("a", text)
    stamp = datetime.now(UTC)
    for mode in ("semantic", "hybrid", "keyword"):
        for q in [
            "where is my home?",
            "My favorite language",
            "sport",
            "what",
            "Play guitar",
            "train college",
        ]:
            for limit, minimum in [(1, 0), (5, 0.25), (50, 0), (3, 1)]:
                current = memory.search("a", q, mode=mode, minimum=minimum, limit=limit)
                original = memory.search(
                    "a", q, mode=mode, minimum=minimum, limit=limit, as_of=stamp
                )
                assert current == original
    assert all(memory.answer("a", q)["answer"] is None for q in CASES["unanswered"])
    assert (
        sum(memory.answer("a", q)["answer"] == text for text, q in CASES["pairs"]) >= 19
    )


def test_short_answers_must_match_the_whole_value():
    assert verify("What is my name?", "Ann", "My name is Anna.") == "UNKNOWN"


def test_contrast_pairs():
    result = measure()
    assert result["correct"] == result["pairs"]
    assert result["unsupported"] == 0
