from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cortex.api import create_app
from cortex.encoder import Encoder
from cortex.engine import Memory


@pytest.fixture(scope="module")
def encoder():
    return Encoder()


@pytest.fixture
def memory(tmp_path, encoder):
    return Memory(tmp_path / "test.sqlite", encoder)


def test_vectors(encoder):
    vector = encoder.encode("hello")
    assert vector.shape == (384,)
    assert np.linalg.norm(vector) == pytest.approx(1)
    with pytest.raises(ValueError):
        encoder.encode("go " * 300)


def test_restart_and_paraphrase(memory):
    note = memory.save("a", "I'm studying recurrent neural networks (RNNs).")
    memory.save("a", "I prefer coding in Python.")
    reopened = Memory(memory.path, memory.encoder)
    matches = reopened.search("a", "What am I learning?")
    assert matches[0]["id"] == note["id"]
    assert matches[0]["shared"] == []
    assert not reopened.search("a", "What am I learning?", mode="keyword")


def test_edits_and_deletion(memory):
    mid = memory.save("a", "I use Django.")["id"]
    memory.save("a", "I use FastAPI.", replace_id=mid)
    assert not memory.search("a", "Django", mode="keyword")
    assert [v["version"] for v in memory.history("a", mid)] == [2, 1]
    assert memory.delete("a", mid) == 2
    assert memory.history("a", mid) == []
    assert not Memory(memory.path, memory.encoder).list("a")


def test_conflict(memory):
    mid = memory.save("a", "one")["id"]
    memory.save("a", "two")
    with pytest.raises(ValueError):
        memory.save("a", "two", replace_id=mid)
    assert len(memory.list("a")) == 2


def test_duplicates(memory):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda text: memory.save("p", text), ["a b", "a  b", " a b ", "a b"]
            )
        )
    assert sum(not row["duplicate"] for row in results) == 1
    assert len(memory.list("p")) == 1


def test_profiles(memory):
    mid = memory.save("a", "I like rabbits.")["id"]
    assert not memory.search("b", "rabbits")
    assert not memory.history("b", mid)
    assert not memory.delete("b", mid)
    with pytest.raises(KeyError):
        memory.save("b", "changed", replace_id=mid)
    assert len(memory.list("a")) == 1


def test_context(memory):
    note = memory.save("a", "I like rabbits.")
    assert memory.context("a", "rabbits", 1)["text"] == ""
    packed = memory.context("a", "rabbits", 10)
    assert packed["ids"] == [note["id"]]
    assert 0 < packed["tokens"] <= 10


def test_http(tmp_path):
    with TestClient(create_app(tmp_path / "web.sqlite", "secret")) as c:
        assert c.get("/").status_code == 200
        path = "/v1/a/memories"
        c.headers["X-Cortex-Key"] = "bad"
        assert c.get(path).status_code == 401
        c.headers["X-Cortex-Key"] = "secret"
        assert c.post(path, json={"text": "  "}).status_code == 422
        mid = c.post(path, json={"text": "I like cats."}).json()["id"]
        assert c.post("/v1/a/search", json={"query": "cats"}).json()[0]["id"] == mid
        assert (
            c.patch(f"{path}/{mid}", json={"text": "I like dogs."}).json()["version"]
            == 2
        )
        assert len(c.get(f"{path}/{mid}/history").json()) == 2
        assert c.post("/v1/a/context", json={"query": "dogs"}).json()["ids"] == [mid]
        assert c.delete(f"{path}/{mid}").json()["versions_deleted"] == 2
