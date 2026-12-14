"""Run locally on SQLite. Set CORTEX_TEST_POSTGRES_URL for the same cases on pgvector."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from cortex.api import create_app
from cortex.engine import Memory, StaleVersion
from cortex.sync import synchronize
from cortex_sdk import CortexError, MemoryClient


@pytest.fixture(params=["sqlite", "postgres"])
def server(request, tmp_path):
    db = tmp_path / "remote.sqlite"
    if request.param == "postgres":
        db = os.getenv("CORTEX_TEST_POSTGRES_URL")
        if not db:
            pytest.skip("Provide an empty disposable pgvector database")
    with TestClient(
        create_app(db, mode="accounts", redis_url=os.getenv("CORTEX_TEST_REDIS_URL")),
        headers={"X-Cortex-Client": "web"},
    ) as web:
        user = uuid4().hex
        password = uuid4().hex
        web.app.state.accounts.manage(user, "create", password)
        assert web.post(
            "/auth/login", json={"name": user, "password": password}
        ).is_success
        yield web, user


def issue(web, access="write"):
    return web.post(
        "/auth/keys", json={"profile": "lab", "permission": access, "label": "lesson"}
    ).json()


@pytest.fixture
def agent(server):
    web, _ = server
    token = issue(web)["api_key"]
    with MemoryClient(profile="lab", api_key=token) as sdk:
        # Same FastAPI routes and SDK serialization, no public host or real keys.
        sdk._http.close()
        sdk._http = TestClient(web.app, headers={"Authorization": "Bearer " + token})
        yield sdk


def test_key_lifecycle(server):
    web, user = server
    key = issue(web, "read")
    token = key["api_key"]
    assert token not in web.get("/auth/keys").text
    headers = {"Authorization": "Bearer " + token}
    # A bearer token cannot inherit browser privileges.
    assert web.get("/v1/lab/memories", headers=headers).status_code == 401
    client = TestClient(web.app, headers=headers)
    assert client.get("/v1/lab/memories").json() == []
    assert client.post("/v1/lab/search", json={"query": "city"}).is_success
    assert client.get("/v1/other/memories").status_code == 403
    assert client.post("/v1/lab/memories", json={"text": "test"}).status_code == 403
    assert client.post("/v1/lab/observe", json={"messages": []}).status_code == 403
    assert client.delete("/v1/lab/short-term/tmp").status_code == 403
    assert (
        client.get("/auth/keys", headers={"X-Cortex-Client": "web"}).status_code == 401
    )
    assert web.delete("/auth/keys/" + key["id"]).json()["revoked"]
    assert client.get("/v1/lab/memories").status_code == 401
    other = issue(web)
    web.app.state.accounts.manage(user, "reset", uuid4().hex)
    assert not web.app.state.keys.resolve(other["api_key"])


def test_expiration_and_owner(server):
    web, _ = server
    grant = issue(web)
    keys = web.app.state.keys
    name = uuid4().hex
    web.app.state.accounts.manage(name, "create", name)
    web.post("/auth/login", json={"name": name, "password": name})
    assert not web.get("/auth/keys").json()
    assert not web.delete("/auth/keys/" + grant["id"]).json()["revoked"]
    assert keys.resolve(grant["api_key"])
    with web.app.state.memory.connect() as db:
        row = db.execute(
            "SELECT fingerprint FROM developer_keys WHERE id=?", (grant["id"],)
        ).fetchone()
        assert row[0] == keys.fingerprint(grant["api_key"])
        db.execute("UPDATE developer_keys SET expires=0 WHERE id=?", (grant["id"],))
    assert not keys.resolve(grant["api_key"])
    assert (
        web.post(
            "/auth/keys", json={"profile": "lab", "days": 0, "label": "bad"}
        ).status_code
        == 422
    )


def test_full_retrieval_and_transactions(server, agent):
    web, _ = server
    note = agent.remember("I live in Pune.")
    assert agent.remember("I live in Pune.")["duplicate"]
    for mode in ("semantic", "hybrid", "fusion", "advanced", "keyword"):
        assert agent.recall("Pune", mode=mode, minimum=0)[0]["id"] == note["id"]
    assert agent.rate(note["id"], 1, expected_version=1)["priority"] == 1
    assert agent.digest()["total"] == 1
    assert agent.trace("You", ["lives in"])["paths"][0]["answer"] == "Pune"
    assert not agent.observe("I moved to Mumbai.", event_id="turn")["replayed"]
    assert agent.observe("I moved to Mumbai.", event_id="turn")["replayed"]
    assert (
        agent.ask("Where do I live?", as_of=note["created"])["answer"]
        == "I live in Pune."
    )
    assert agent.history(note["id"])[0]["version"] == 2
    assert agent.forget(note["id"], expected_version=2)["versions_deleted"] == 2
    assert not agent.recall("Pune")
    if web.app.state.memory.pg:
        with web.app.state.memory.connect() as db:
            assert db.execute("SELECT vector_dims('[1,2]'::vector)").fetchone()[0] == 2


def test_concurrency_and_rollback(server):
    memory = server[0].app.state.memory
    p = uuid4().hex

    def add(_):
        return memory.save(p, "I like hiking.")["id"]

    with ThreadPoolExecutor(4) as pool:
        ids = set(pool.map(add, range(6)))
    assert len(ids) == 1
    with pytest.raises(StaleVersion):
        memory.save_many(
            p,
            [
                {"text": "Never committed."},
                {"text": "Changed.", "replace_id": ids.pop(), "expected_version": 3},
            ],
        )
    assert len(memory.list(p)) == 1


def test_round_trip(tmp_path, agent):
    m = Memory(tmp_path / "one.sqlite")
    m.save("other", "Never send this.")
    mid = m.save("lab", "Take a walk.")["id"]

    def sync(**kw):
        return synchronize(m, "lab", agent, **kw)

    assert sync() == [{"id": mid, "action": "push"}]
    assert agent.snapshot()["notes"] == []
    sync(apply=True)
    assert len(agent.snapshot()["notes"]) == 1
    assert sync(apply=True) == []
    second = Memory(tmp_path / "two.sqlite", m.encoder)
    assert synchronize(second, "lab", agent, apply=True)[0]["action"] == "pull"
    assert second.list("lab")[0]["id"] == mid
    m.save("lab", "Take a longer walk.", replace_id=mid)
    sync(apply=True)
    assert agent.history(mid)[0]["version"] == 2
    agent.update(mid, "Take the bus.", expected_version=2)
    sync(apply=True)
    assert m.list("lab")[0]["text"] == "Take the bus."
    agent.forget(mid, expected_version=3)
    assert sync(apply=True)[0]["action"] == "pending_delete_local"
    assert m.list("lab")
    sync(apply=True, allow_delete=True)
    assert not m.list("lab")
    assert not sync()
    with pytest.raises(CortexError) as e:
        agent.send_change(mid, 0, "Old device")
    assert e.value.status == 409


def test_both_changed_and_delete_conflict(tmp_path, agent):
    m = Memory(tmp_path / "offline.sqlite")
    mid = agent.remember("Original.")["id"]

    def sync():
        return synchronize(m, "lab", agent, apply=True, allow_delete=True)

    sync()
    agent.update(mid, "Online.", expected_version=1)
    m.save("lab", "Offline.", replace_id=mid)
    assert sync()[0]["action"] == "conflict"
    assert m.list("lab")[0]["text"] == "Offline."
    assert agent.history(mid)[0]["text"] == "Online."
    m.delete("lab", mid)
    assert sync()[0]["action"] == "conflict"
    assert agent.history(mid)


def test_retry_and_destination(tmp_path, agent, monkeypatch):
    m = Memory(tmp_path / "local.db")
    mid = m.save("lab", "Retry me.")["id"]

    def sync(**kw):
        return synchronize(m, "lab", agent, apply=True, **kw)

    send = agent.send_change

    def lost(*args):
        send(*args)
        raise CortexError("Lost response.")

    monkeypatch.setattr(agent, "send_change", lost)
    with pytest.raises(CortexError):
        sync()
    monkeypatch.setattr(agent, "send_change", send)
    assert sync()[0]["action"] == "agree"
    assert len(agent.history(mid)) == 1
    m.delete("lab", mid)
    assert sync()[0]["action"] == "pending_delete_remote"
    assert sync(allow_delete=True)[0]["action"] == "delete_remote"
    assert not agent.history(mid)
    agent.origin = "https://different.example"
    with pytest.raises(ValueError, match="paired"):
        sync()


def test_duplicate_text_ids(tmp_path, agent):
    m = Memory(tmp_path / "dup.db")
    m.save("lab", "Identical.")
    agent.remember("Identical.")
    result = synchronize(m, "lab", agent, apply=True)
    assert [x["action"] for x in result] == ["conflict", "conflict"]
    assert len(m.list("lab")) == len(agent.snapshot()["notes"]) == 1


def test_secret_filter_and_read_only_sync(server, agent):
    web, _ = server
    grant = issue(web, "read")
    secret = grant["api_key"]
    assert agent.observe("I use " + secret + ".")["decisions"] == []
    with pytest.raises(CortexError) as e:
        agent.remember("I use " + secret)
    assert e.value.status == 422
    client = TestClient(web.app, headers={"Authorization": "Bearer " + secret})
    assert client.get("/v1/lab/sync").is_success
    assert (
        client.post(
            "/v1/lab/sync", json={"id": uuid4().hex, "text": "X", "expected_version": 0}
        ).status_code
        == 403
    )
    web.app.state.accounts.manage(server[1], "disable")
    assert client.get("/v1/lab/sync").status_code == 401


def test_same_url_different_account(tmp_path, server, agent):
    web, _ = server
    m = Memory(tmp_path / "device.sqlite")
    synchronize(m, "lab", agent, apply=True)
    user = uuid4().hex
    web.app.state.accounts.manage(user, "create", user)
    web.post("/auth/login", json={"name": user, "password": user})
    m.save("lab", "Must stay with first account.")
    agent._http.headers["Authorization"] = "Bearer " + issue(web)["api_key"]
    with pytest.raises(ValueError, match="paired"):
        synchronize(m, "lab", agent, apply=True)
    assert not agent.snapshot()["notes"]


def test_bad_db_url(monkeypatch):
    from cortex.storage import configured

    monkeypatch.setenv("CORTEX_DATABASE_URL", "bad-address")
    with pytest.raises(ValueError, match="PostgreSQL"):
        configured("data/test.sqlite")


def test_inspector_is_always_read_only(server, agent):
    web, _ = server
    key = issue(web, "read")["api_key"]
    client = TestClient(web.app, headers={"Authorization": "Bearer " + key})
    body = {
        "messages": [{"role": "user", "content": "I study SQL."}],
        "dry_run": False,
        "event_id": "inspection",
    }
    assert client.post("/v1/lab/inspect", json=body).json()["dry_run"]
    assert agent.inspect("I study SQL.")["decisions"][0]["action"] == "add"
    assert not agent.journey()["events"]
    assert agent.observe("I study SQL.", event_id="inspection")["decisions"]
    assert (
        client.post("/v1/lab/journey", json={}).json()["events"][0]["kind"] == "study"
    )
    assert (
        client.post(
            "/v1/lab/journey", json={"as_of": "2025-01-01T00:00:00"}
        ).status_code
        == 422
    )
    assert client.post("/v1/lab/observe", json=body).status_code == 403


def test_consolidation_roundtrip(server, agent):
    web, _ = server
    old = agent.remember("I live in Rome.")
    new = agent.remember("I live in Paris.")
    agent.remember("I study SQL.")
    agent.remember("I am learning SQL.")
    report = agent.synthesis()
    assert (
        report["text"].count("SQL") == 1
        and "Rome" not in report["text"]
        and "Paris" not in report["text"]
    )
    assert len(report["unresolved"]) == 1
    pairs = agent.consolidate()["pairs"]
    assert {p["kind"] for p in pairs} == {"conflict", "duplicate"}
    assert len(agent.consolidate(limit=1)["pairs"]) == 1
    reader = TestClient(
        web.app, headers={"Authorization": "Bearer " + issue(web, "read")["api_key"]}
    )
    assert reader.post("/v1/lab/consolidate").is_success
    assert (
        reader.post("/v1/lab/resolutions", json={"keep": new, "hide": old}).status_code
        == 403
    )
    assert agent.ask("Where do I live?") == {"answer": None, "evidence": []}
    choice = agent.resolve(new, old)
    assert agent.ask("Where do I live?")["answer"] == new["text"]
    for city in ("Rome", "Oslo"):
        assert (
            agent.observe(f"I moved to {city}.")["decisions"][0]["action"] == "review"
        )
    with pytest.raises(CortexError):
        agent.remember(old["text"])
    assert agent.resolutions()[0]["hidden"] == old["text"]
    for mode in ("keyword", "hybrid", "semantic", "fusion", "advanced"):
        assert old["id"] not in [
            r["id"] for r in agent.recall("Rome", minimum=0, mode=mode)
        ]
    assert agent.history(old["id"])[0]["text"] == old["text"]
    assert agent.undo_resolution(choice["token"])["restored"]
    assert not agent.resolutions()
    with pytest.raises(CortexError):
        agent.resolve(old, old)
    agent.resolve(new, old)
    agent.update(new["id"], "I live in Oslo.", expected_version=1)
    assert not agent.resolutions()
    with pytest.raises(CortexError) as stale:
        agent.resolve(new, old)
    assert stale.value.status == 409
