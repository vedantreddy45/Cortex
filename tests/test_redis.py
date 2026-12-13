"""Opt in to real Redis with CORTEX_TEST_REDIS_URL. Never flush a shared DB."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from redis import RedisError

from cortex.api import create_app
from cortex_sdk.client import thread_path

BASE = "/v1/practice/"
ROOM = BASE + "short-term/trip"
HEADERS = {"X-Cortex-Key": "local"}


@pytest.fixture
def client(tmp_path):
    url = os.getenv("CORTEX_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set CORTEX_TEST_REDIS_URL to a disposable Redis 7.4 instance")
    with TestClient(
        create_app(tmp_path / "test.db", redis_url=url), headers=HEADERS
    ) as c:
        yield c


@pytest.mark.parametrize("url", [None, "redis://127.0.0.1:1/0"])
def test_optional_and_outage(tmp_path, url):
    with TestClient(create_app(tmp_path / "db", redis_url=url), headers=HEADERS) as c:
        assert c.get("/v1/health").json()["redis_configured"] == bool(url)
        assert c.post(ROOM, json={"text": "never persist this"}).status_code == 503
        assert c.get(ROOM).status_code == c.delete(ROOM).status_code == 503
        assert c.get(BASE + "timeline").json() == []
        c.post(BASE + "memories", json={"text": "I live in Pune."})
        assert (
            c.post(BASE + "search", json={"query": "Pune"}).json()[0]["text"]
            == "I live in Pune."
        )


@pytest.mark.parametrize("bad", ["../memories", "x?y", "a/b", "", "x" * 49])
def test_sdk_thread_validation(bad):
    with pytest.raises(ValueError):
        thread_path(bad)


def test_thread_boundaries(client):
    assert client.get(ROOM, headers={"X-Cortex-Key": "wrong"}).status_code == 401
    assert client.post(ROOM, json={"text": " "}).status_code == 422
    assert client.post(ROOM, json={"text": "X" * 801}).status_code == 422
    assert client.get(ROOM + "!").status_code == 422
    for i in range(24):
        data = client.post(ROOM, json={"text": str(i)}).json()
    assert data["notes"] == [str(i) for i in range(4, 24)]
    assert not client.get(ROOM + "2").json()["notes"]
    assert not client.get(ROOM.replace("practice", "personal")).json()["notes"]
    assert not client.get(BASE + "timeline").json()
    assert (
        client.delete(ROOM).json()
        == client.delete(ROOM).json()
        == {"notes": [], "remaining_ms": 0}
    )


def test_deadline_never_slides(client):
    store = client.app.state.memory.temporary
    key = store.key("thread", "practice", "trip")
    assert 0 < client.post(ROOM, json={"text": "one"}).json()["remaining_ms"] <= 1800000
    # Shorten just this test key instead of changing Redis time for other tests.
    assert store.client.pexpire(key, 350)
    assert 0 < client.post(ROOM, json={"text": "two"}).json()["remaining_ms"] <= 350
    time.sleep(0.4)
    assert not client.get(ROOM).json()["notes"]
    assert client.post(ROOM, json={"text": "three"}).json()["notes"] == ["three"]


def test_parallel_appends(client):
    store = client.app.state.memory.temporary
    with ThreadPoolExecutor(6) as pool:
        list(
            pool.map(
                lambda i: store.thread("practice", "trip", "add", str(i)), range(20)
            )
        )
    assert set(client.get(ROOM).json()["notes"]) == set(map(str, range(20)))


def test_cache_reuses_vectors_but_sees_changes(client, monkeypatch):
    m = client.app.state.memory
    store = m.temporary
    note = m.save("practice", "I live in Pune.")
    encode = Mock(wraps=m.encoder.encode)
    monkeypatch.setattr(m.encoder, "encode", encode)
    for mode in ("hybrid", "semantic", "advanced", "fusion"):
        assert m.search("practice", "Pune", mode=mode, minimum=0)[0]["id"] == note["id"]
    assert [c.args for c in encode.call_args_list].count(("Pune",)) == 1
    key = store.key("minilm-v1", "practice", "Pune")
    assert "Pune" not in key and 0 < store.client.ttl(key) <= 300
    assert not m.search("other", "Pune")
    assert store.client.exists(store.key("minilm-v1", "other", "Pune"))
    m.save("practice", "I live in Mumbai.", replace_id=note["id"])
    assert m.search("practice", "Pune", minimum=0)[0]["version"] == 2
    m.delete("practice", note["id"])
    assert not m.search("practice", "Pune", minimum=0)


def test_corrupt_or_full_cache(client, monkeypatch):
    m = client.app.state.memory
    store = m.temporary
    key = store.key("minilm-v1", "practice", "query")
    for raw in (b"short", bytes(1536), b"\xff" * 1536):
        store.client.set(key, raw, ex=10)
        assert m.query_vector("practice", "query").shape == (384,)
        assert store.client.get(key) != raw
    monkeypatch.setattr(store.client, "set", Mock(side_effect=RedisError("full")))
    assert m.query_vector("practice", "fresh").shape == (384,)


def test_redis_shared_by_two_databases(client, tmp_path):
    client.post(ROOM, json={"text": "first database"})
    with TestClient(
        create_app(
            tmp_path / "other.db", redis_url=os.environ["CORTEX_TEST_REDIS_URL"]
        ),
        headers=HEADERS,
    ) as other:
        assert not other.get(ROOM).json()["notes"]


def test_expired_vector_is_recomputed(client, monkeypatch):
    memory = client.app.state.memory
    store = memory.temporary
    encode = Mock(wraps=memory.encoder.encode)
    monkeypatch.setattr(memory.encoder, "encode", encode)
    first = memory.query_vector("practice", "picnic")
    key = store.key("minilm-v1", "practice", "picnic")
    # Expire the key now, without sleeping for the real five-minute interval.
    assert store.client.expire(key, 0)
    assert (first == memory.query_vector("practice", "picnic")).all()
    assert encode.call_count == 2
