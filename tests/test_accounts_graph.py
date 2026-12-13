"""Account boundaries must apply even to secondary views like graph and history."""

import pytest
from fastapi.testclient import TestClient

from cortex.accounts import Accounts, Throttled
from cortex.api import create_app
from cortex.graph import graph

SECRET = "a temporary test password"


def login(client, name):
    return client.post("/auth/login", json={"name": name, "password": SECRET})


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(tmp_path / "shared.sqlite", mode="production", host="lab.example"),
        base_url="https://lab.example",
    ) as c:
        c.headers["X-Cortex-Client"] = "web"
        for username in ("alice", "bobby"):
            c.app.state.accounts.manage(username, "create", SECRET)
        yield c


def test_session_lifecycle(client):
    path = "/v1/p/memories"
    assert client.get(path, headers={"X-Cortex-Key": "local"}).status_code == 401
    response = login(client, "alice")
    cookie = response.headers["set-cookie"]
    for flag in ("HttpOnly", "Secure", "SameSite=strict", "__Host-cortex"):
        assert flag in cookie
    assert client.get(path).status_code == 200
    assert client.get(path, headers={"X-Cortex-Client": ""}).status_code == 403
    assert client.get(path, headers={"X-Cortex-Account": "bobby"}).status_code == 401
    token = client.cookies.get("__Host-cortex")
    assert client.post("/auth/logout").is_success
    assert client.app.state.accounts.identity(token) is None
    assert client.get(path).status_code == 401


def test_owner_scope(client):
    login(client, "alice")
    path = "/v1/p/"
    note = client.post(path + "memories", json={"text": "I live in Pune."}).json()
    assert client.get(path + "graph").json()["edges"]
    assert client.get("/v1/other/memories").json() == []
    assert client.get("/v1/bad:owner/memories").status_code == 422
    login(client, "bobby")
    # Even possession of another account's note ID grants no access.
    target = path + "memories/" + note["id"]
    for route in ("memories", "timeline", "memories/" + note["id"] + "/history"):
        assert client.get(path + route).json() == []
    assert client.get(path + "graph").json()["evidence"] == {}
    for route in ("ask", "context", "search"):
        assert "Pune" not in client.post(path + route, json={"query": "home"}).text
    assert client.patch(target, json={"text": "I live in Mumbai."}).status_code == 404
    assert client.delete(target).json()["versions_deleted"] == 0
    proposal = client.post(
        path + "preview",
        json={"messages": [{"role": "user", "content": "I live in Pune."}]},
    ).json()[0]
    assert not proposal["duplicate"] and not proposal["related"]
    login(client, "alice")
    assert client.get(path + "memories").json()[0]["text"] == "I live in Pune."


def test_revocation(client):
    accounts = client.app.state.accounts
    login(client, "alice")
    accounts.manage("alice", "reset", "a different password")
    assert client.get("/auth/me").json()["name"] is None
    assert login(client, "alice").status_code == 401
    login(client, "bobby")
    accounts.manage("bobby", "disable")
    assert not client.get("/auth/me").json()["name"]
    assert login(client, "bobby").status_code == 401


def test_throttle_and_expiration(tmp_path, monkeypatch):
    accounts = Accounts(tmp_path / "users.sqlite")
    accounts.manage("alice", "create", SECRET)
    monkeypatch.setattr("cortex.accounts.monotonic", lambda: 10)
    token = accounts.login("alice", SECRET)
    assert accounts.identity(token)
    for _ in range(5):
        assert not accounts.login("alice", "incorrect")
    with pytest.raises(Throttled):
        accounts.login("alice", SECRET)
    monkeypatch.setattr("cortex.accounts.monotonic", lambda: 30000)
    assert accounts.identity(token) is None


def test_graph_history(client):
    login(client, "alice")
    base = "/v1/p/"
    note = client.post(
        base + "memories", json={"text": "I am building Cortex using Python."}
    ).json()
    target = base + "memories/" + note["id"]
    client.patch(target, json={"text": "I use Rust."})
    assert "Python" not in client.get(base + "graph").text
    old = client.get(base + "graph", params={"as_of": note["created"]}).json()
    assert {e["relation"] for e in old["edges"]} == {"uses", "builds"}
    assert old["evidence"][note["id"]]["version"] == 1
    client.delete(target)
    assert not client.get(base + "graph", params={"as_of": note["created"]}).json()[
        "edges"
    ]


def test_graph_merges_equivalent_edges():
    result = graph(
        [
            {"id": "1", "text": "I use Python."},
            {"id": "2", "text": "I use python."},
            {"id": "3", "text": "I do not use Go."},
        ]
    )
    assert len(result["nodes"]) == 2
    assert result["edges"][0]["sources"] == ["1", "2"]


def test_invalid_modes():
    for mode in ("production", "typo"):
        with pytest.raises(ValueError):
            create_app(mode=mode)


def test_invalid_password_never_echoed(client):
    secret = "private" * 70
    response = client.post("/auth/login", json={"name": "alice", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text
