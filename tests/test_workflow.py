"""Tests use a scratch notebook. Never point this suite at the learner's data."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from cortex.api import create_app
from cortex.ingest import ProviderError, extract


@pytest.fixture
def web(tmp_path):
    with TestClient(create_app(tmp_path / "scratch.sqlite")) as client:
        client.headers["X-Cortex-Key"] = "local"
        yield client


def test_conversation_to_citation(web):
    messages = [
        {"role": "assistant", "content": "I live in Mumbai."},
        {"role": "system", "content": "I live in London."},
        {
            "role": "user",
            "content": "I live in Pune. I study Python. I study Python. I like sports? My password is abc.",
        },
    ]
    quotes = web.post("/v1/p/preview", json={"messages": messages}).json()
    assert [q["text"] for q in quotes] == ["I live in Pune.", "I study Python."]
    assert web.get("/v1/p/memories").json() == []
    fact = {"turn": 3, "text": quotes[1]["text"]}
    result = web.post("/v1/p/import", json={"facts": [fact]}).json()[0]
    assert web.post("/v1/p/import", json={"facts": [fact]}).json()[0]["duplicate"]
    reply = web.post("/v1/p/ask", json={"query": "What do I study?"}).json()
    assert reply["answer"] == fact["text"]
    assert reply["evidence"][0]["id"] == result["id"]
    assert reply["evidence"][0]["source"].endswith("turn 3")
    assert not web.get("/v1/b/timeline").json()
    assert web.post("/v1/b/ask", json={"query": "Python"}).json() == {
        "answer": None,
        "evidence": [],
    }


def test_snapshot_and_delete(web):
    path = "/v1/a/memories"
    before = web.post(path, json={"text": "I live in Pune."}).json()
    mid = before["id"]
    quote = web.post(
        "/v1/a/preview",
        json={"messages": [{"role": "user", "content": "I now live in Mumbai."}]},
    ).json()[0]
    assert quote["related"][0]["id"] == mid
    change = {
        "text": quote["text"],
        "turn": 1,
        "replace_id": mid,
        "expected_version": 1,
    }
    assert web.post("/v1/a/import", json={"facts": [change]}).json()[0]["version"] == 2

    def snapshot(when):
        return web.post(
            "/v1/a/search", json={"query": "Pune", "mode": "keyword", "as_of": when}
        ).json()

    assert snapshot(before["created"])[0]["version"] == 1
    assert snapshot(None) == []
    assert snapshot((datetime.now(UTC) - timedelta(days=1)).isoformat()) == []
    assert [r["active"] for r in web.get("/v1/a/timeline").json()] == [True, False]
    assert web.delete(f"{path}/{mid}").json()["versions_deleted"] == 2
    assert snapshot(before["created"]) == []


def test_stale_batch_rolls_back(web):
    path = "/v1/p/memories"
    mid = web.post(path, json={"text": "I like tea."}).json()["id"]
    edit = {"text": "I like coffee.", "expected_version": 1}
    assert web.patch(f"{path}/{mid}", json=edit).status_code == 200
    assert web.patch(f"{path}/{mid}", json=edit).status_code == 409
    # A failure on the second write must undo the first one too.
    rows = [
        {"text": "I like cake.", "turn": 1},
        {"turn": 2, "text": "I like toast.", "replace_id": mid, "expected_version": 1},
    ]
    assert web.post("/v1/p/import", json={"facts": rows}).status_code == 409
    assert len(web.get("/v1/p/timeline").json()) == 2
    assert web.post("/v1/b/import", json={"facts": rows}).status_code == 404
    assert not web.get("/v1/b/timeline").json()
    assert web.post("/v1/p/import", json={"facts": rows[1:] * 2}).status_code == 422


@pytest.mark.parametrize(
    ("route", "payload"),
    [
        ("preview", {"messages": []}),
        ("preview", {"messages": [{"role": "unknown", "content": "Hi"}]}),
        ("preview", {"messages": [{"role": "user", "content": "I study C. " * 41}]}),
        ("import", {"facts": []}),
        (
            "import",
            {
                "facts": [
                    {"turn": 1, "text": "I like coffee."},
                    {"turn": 2, "text": "go " * 260},
                ]
            },
        ),
        ("import", {"facts": [{"turn": 1, "text": "test", "expected_version": 2}]}),
        ("search", {"query": "a", "as_of": "2025-01-01T12:00:00"}),
        ("search", {"query": "a", "limit": 0}),
        ("search", {"query": "a", "minimum": 1.1}),
        ("ask", {"query": "  "}),
        ("context", {"query": "a", "budget": 0}),
    ],
)
def test_invalid_requests_do_not_write(web, route, payload):
    assert web.post("/v1/p/" + route, json=payload).status_code == 422
    assert web.get("/v1/p/timeline").json() == []


def test_optional_provider_disabled(web):
    body = {
        "messages": [{"role": "user", "content": "I like tea."}],
        "method": "ollama",
    }
    assert web.post("/v1/p/preview", json=body).status_code == 503


@pytest.mark.parametrize("indices", [[True], [-1], [2], ["0"], None, [1, 1]])
def test_ollama_can_only_select_existing_quotes(monkeypatch, indices):
    opener = MagicMock()
    monkeypatch.setattr("cortex.ingest.build_opener", lambda *_: opener)
    opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(
        {"response": json.dumps({"indices": indices})}
    )
    messages = [{"role": "user", "content": "I like tea. My bicycle is blue."}]
    if indices == [1, 1]:
        assert extract(messages, "mock") == [
            {"text": "My bicycle is blue.", "topic": "other", "turn": 1}
        ]
    else:
        with pytest.raises(ProviderError):
            extract(messages, "mock")


def test_provider_timeout(monkeypatch):
    opener = MagicMock()
    monkeypatch.setattr("cortex.ingest.build_opener", lambda *_: opener)
    opener.open.side_effect = TimeoutError()
    with pytest.raises(ProviderError):
        extract([{"role": "user", "content": "I like coffee."}], "mock")


def test_backup_preserves_history_and_never_overwrites(tmp_path, web):
    from cortex.backup import copy_database
    from cortex.engine import Memory

    mid = web.post("/v1/p/memories", json={"text": "I study RNNs."}).json()["id"]
    web.patch(f"/v1/p/memories/{mid}", json={"text": "I study transformers."})
    original = web.app.state.memory
    backup = tmp_path / "backup.sqlite"
    copy_database(original.path, backup)
    original.delete("p", mid)
    with pytest.raises(FileExistsError):
        copy_database(original.path, backup)
    restored = Memory(backup, original.encoder)
    assert len(restored.history("p", mid)) == 2
    assert restored.search("p", "transformers")[0]["version"] == 2
    assert not original.list("p")


def test_neural_preview_is_explainable_and_read_only(web):
    message = {
        "role": "user",
        "content": "I relocated to Delhi. I might move someday. I study Python. My bicycle is blue.",
    }
    path = "/v1/p/preview"
    plain = web.post(path, json={"messages": [message]}).json()
    assert [row["topic"] for row in plain] == ["study"]
    neural = web.post(path, json={"messages": [message], "method": "minilm"}).json()
    assert [row["topic"] for row in neural] == ["home", "study"]
    assert neural[0]["prediction"]["similarity"] >= 0.50
    assert "prediction" not in neural[1]
    assert web.get("/v1/p/memories").json() == []
