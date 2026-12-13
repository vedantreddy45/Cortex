"""Real-model and deterministic boundary tests for the two releases."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from cortex.api import create_app
from cortex.encoder import Encoder
from cortex.engine import Memory, StaleVersion
from cortex.intelligence import assess, language_preview, salience
from cortex.retrieval import fuse, rewrite


@pytest.fixture(scope="module")
def encoder():
    return Encoder()


@pytest.fixture
def memory(tmp_path, encoder):
    return Memory(tmp_path / "scratch.sqlite", encoder)


def test_retention_is_reversible():
    now = datetime.now(UTC)
    old = {"created": (now - timedelta(days=150)).isoformat(), "text": "I study math."}
    assert (
        salience(old, -1, now)["retention"]
        < salience(old, 0, now)["retention"]
        < salience(old, 1, now)["retention"]
        == 1
    )
    assert salience(old, 0, now - timedelta(days=200))["retention"] == 1


def test_digest_preserves_evidence_and_polarity(memory):
    for text in [
        "I study Python.",
        "I am learning Python.",
        "I do not study Python.",
        "I study Rust.",
    ]:
        memory.save("a", text)
    digest = memory.digest("a")
    assert digest["clusters"] == 3 and digest["total"] == 4
    assert "not" in digest["text"] and "Rust" in digest["text"]
    assert sum(len(row["sources"]) for row in digest["evidence"]) == 4
    assert digest["tokens"] < digest["original_tokens"]
    assert memory.digest("a", 1)["omitted"] == 3
    assert len(memory.timeline("a")) == 4
    assert memory.digest("b")["tokens"] == 0


@pytest.mark.parametrize(
    "pair",
    [
        ("I use C.", "I use C++."),
        ("I live in Pune.", "I live in Mumbai."),
        ("I have 2 dogs.", "I have 3 dogs."),
        ("I like tea.", "I dislike tea."),
    ],
)
def test_shared_words_alone_cannot_merge(memory, pair):
    for note in pair:
        memory.save("p", note)
    assert memory.digest("p")["clusters"] == 2


def test_feedback_is_per_version_and_owner(memory):
    note = memory.save("p", "I like tea.")
    mid = note["id"]
    with pytest.raises(StaleVersion):
        memory.rate("other", mid, 1, 1)

    def score():
        return memory.search("p", "tea", mode="fusion", minimum=0)[0]["score"]

    normal = score()
    memory.rate("p", mid, 1, 1)
    assert score() > normal
    memory.rate("p", mid, 1, -1)
    assert score() < normal
    memory.save("p", "I like coffee.", replace_id=mid)
    with pytest.raises(StaleVersion):
        memory.rate("p", mid, 1, 1)
    assert memory.search("p", "coffee", mode="advanced")[0]["priority"] == 0
    old = memory.search(
        "p", "tea", mode="fusion", as_of=datetime.fromisoformat(note["created"])
    )[0]
    assert old["priority"] == 0 and old["version"] == 1
    memory.delete("p", mid)
    assert not memory.priorities("p")


def test_graph_paths_cycles_and_provenance(memory):
    a = memory.save("p", "I am building Cortex using Python.")
    b = memory.save("p", "Python uses NumPy.")
    memory.save("p", "NumPy uses Python.")
    route = ["builds", "uses", "uses"]
    result = memory.trace("p", "You", route)
    assert result["paths"][0]["answer"] == "NumPy"
    assert set(result["evidence"]) == {a["id"], b["id"]}
    assert not memory.trace("p", "You", route + ["uses"])["paths"]
    assert not memory.trace("other", "You", route)["paths"]
    assert not memory.trace("p", "You", route, datetime.fromisoformat(a["created"]))[
        "paths"
    ]
    with pytest.raises(ValueError):
        memory.trace("p", "You", ["uses"] * 5)
    hits = memory.search("p", "Cortex", mode="fusion", minimum=0)
    assert next(h for h in hits if h["id"] == b["id"])["graph"] == 0.5


def test_rrf_tied_and_empty_scores():
    hits = fuse(
        [
            {"semantic": 1, "keyword": 0, "graph": 0},
            {"semantic": 1, "keyword": 0, "graph": 0},
            {"semantic": 0, "keyword": 0, "graph": 0},
        ]
    )
    assert hits[0]["rrf"] == hits[1]["rrf"] == pytest.approx(1 / 21)
    assert hits[-1]["rrf"] == 0
    assert rewrite("home") == "home live"
    assert rewrite("home live") == "home live"


def test_local_model_and_role_guards(memory):
    old = memory.save("p", "I live in Pune.")
    rows = language_preview(
        [
            {"role": "assistant", "content": "I live in Goa."},
            {"role": "user", "content": "My password is private."},
            {"role": "user", "content": "I live in Mumbai."},
        ],
        [old],
    )
    assert len(rows) == 1 and rows[0]["text"] == "I live in Mumbai."
    assert 0 <= rows[0]["advice"]["personal_score"] <= 1
    assert rows[0]["advice"]["target"] == old["id"]
    assert memory.list("p")[0]["text"] == old["text"]


def test_model_conflict_gate(monkeypatch):
    monkeypatch.setattr("cortex.intelligence.personal", lambda _: 0.99)
    monkeypatch.setattr("cortex.intelligence.disagreement", lambda *_: 0.99)
    old = {"text": "I live in Pune.", "id": "first", "version": 1, "topic": "home"}
    assert assess("I live in Mumbai.", old)["recommendation"] == "replace"
    assert assess("I live in Pune.", old)["recommendation"] == "skip"
    assert (
        assess("I like tea.", old | {"text": "I like coffee."})["recommendation"]
        == "review"
    )
    assert (
        language_preview([{"role": "user", "content": "I live in Goa."}], [old, old])[
            0
        ]["advice"]["recommendation"]
        == "review"
    )


def test_real_reranking_concurrent(memory):
    memory.save("a", "I live in Pune.")
    memory.save("a", "I play tennis.")
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(
                lambda _: memory.search("a", "Where is my home?", mode="advanced"),
                range(4),
            )
        )
    for hits in results:
        assert hits[0]["text"] == "I live in Pune."
        assert 0 < hits[0]["cross_encoder"] <= 1 and "live" in hits[0]["rewrite"]


def test_http_integration(tmp_path):
    with TestClient(create_app(tmp_path / "web.sqlite")) as c:
        c.headers["X-Cortex-Key"] = "local"
        note = c.post("/v1/a/memories", json={"text": "I live in Pune."}).json()
        mid = note["id"]
        assert c.post("/v1/a/digest", json={"budget": 1}).json()["omitted"] == 1
        assert c.post("/v1/b/digest", json={}).json()["total"] == 0
        assert (
            c.post(
                "/v1/a/trace", json={"start": "You", "relations": ["lives in"]}
            ).json()["paths"][0]["answer"]
            == "Pune"
        )
        assert (
            c.post("/v1/a/trace", json={"start": "You", "relations": []}).status_code
            == 422
        )
        for invalid in (True, 2, -3, "1"):
            assert (
                c.post(
                    f"/v1/a/memories/{mid}/priority",
                    json={"priority": invalid, "expected_version": 1},
                ).status_code
                == 422
            )
        assert c.post(
            "/v1/a/context", json={"query": "Pune", "mode": "advanced"}
        ).json()["ids"] == [mid]
        preview = c.post(
            "/v1/a/preview",
            json={
                "method": "flan",
                "messages": [{"role": "user", "content": "I live in Mumbai."}],
            },
        ).json()
        assert preview[0]["advice"]["target"] == mid
        assert c.get("/v1/a/memories").json()[0]["version"] == 1
