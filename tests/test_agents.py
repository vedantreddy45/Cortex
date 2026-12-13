"""Real HTTP + subprocess MCP tests. No mocks of the protocol or SDK."""

import asyncio
import os
import socket
import sys
import threading
import time

import pytest
import uvicorn
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cortex.accounts import Accounts
from cortex.api import create_app
from cortex_sdk import CortexError, MemoryClient

PASSWORD = "ephemeral test only"


@pytest.fixture(scope="module")
def url(tmp_path_factory):
    db = tmp_path_factory.mktemp("agent") / "accounts.sqlite"
    for name in ("alice", "bobby", "mcpuser"):
        Accounts(db).manage(name, "create", PASSWORD)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(
                    db, mode="accounts", redis_url=os.getenv("CORTEX_TEST_REDIS_URL")
                ),
                log_level="error",
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(5)


def test_sdk(url):
    with (
        MemoryClient(url, username="alice", password=PASSWORD) as a,
        MemoryClient(url, username="bobby", password=PASSWORD) as b,
    ):
        if os.getenv("CORTEX_TEST_REDIS_URL"):
            a.jot("trip", "Bring water")
            assert not b.recent("trip")["notes"]
            b.clear_recent("trip")
            assert a.recent("trip")["notes"] == ["Bring water"]
            a.clear_recent("trip")
        home = a.observe("I live in Pune.", event_id="1")["decisions"][0]
        mid = home["id"]
        assert a.observe("I live in Pune.", event_id="1")["replayed"]
        assert (
            a.observe("I moved to Delhi.", dry_run=True)["decisions"][0]["action"]
            == "update"
        )
        assert a.history(mid)[0]["version"] == 1
        assert a.observe("I moved to Delhi.")["decisions"][0]["version"] == 2
        assert a.ask("Where do I live?")["answer"] == "I live in Delhi."
        assert a.recall("Delhi")[0]["id"] == mid
        assert a.context("Delhi")["ids"] == [mid]
        assert not b.history(mid)
        assert not b.graph()["edges"]
        assert (
            b.observe("I live in London.", event_id="1")["decisions"][0]["action"]
            == "add"
        )
        assert b.forget(mid, expected_version=2)["versions_deleted"] == 0
        with pytest.raises(CortexError) as exc:
            a.forget(mid, expected_version=1)
        assert exc.value.status == 409
        assert a.update(mid, "I live in Mumbai.", expected_version=2)["version"] == 3
        assert a.forget(mid, expected_version=3)["versions_deleted"] == 3


def test_wrong_credentials(url):
    with pytest.raises(CortexError) as err:
        MemoryClient(url, username="alice", password="incorrect")
    assert err.value.status == 401 and "incorrect" not in str(err.value)


@pytest.mark.parametrize(
    "options",
    [
        {"url": "http://example.com"},
        {"profile": "../personal"},
        {"username": "alice"},
        {"url": "https://user:password@example.org"},
        {"key": "abc", "username": "abc", "password": "pw"},
    ],
)
def test_invalid_configuration(options):
    with pytest.raises(ValueError):
        MemoryClient(**options)


def test_client_input():
    with MemoryClient() as client:
        with pytest.raises(ValueError):
            client.update("0" * 32, "oops", expected_version=None)
        with pytest.raises(ValueError):
            client.history("../auth/logout")


async def conversation(url):
    config = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cortex_sdk.server"],
        env={
            "CORTEX_URL": url,
            "CORTEX_USERNAME": "mcpuser",
            "CORTEX_PASSWORD": PASSWORD,
            "CORTEX_PROFILE": "practice",
        },
    )
    async with (
        stdio_client(config) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == {
            "observe",
            "remember",
            "recall",
            "get_context",
            "get_memory_history",
            "update_memory",
            "explore_graph",
            "forget",
            "memory_digest",
            "learning_journey",
            "consolidated_memory",
            "review_memories",
            "resolve_memories",
            "memory_choices",
            "undo_memory_choice",
            "trace_path",
            "set_priority",
            "jot",
            "recent",
            "clear_recent",
        }

        async def call(name, **kwargs):
            result = await session.call_tool(name, kwargs)
            assert not result.isError, result.content
            return result.structuredContent

        if os.getenv("CORTEX_TEST_REDIS_URL"):
            await call("jot", thread="trip", text="Pack lunch")
            assert (await call("recent", thread="trip"))["notes"] == ["Pack lunch"]
            assert (await session.call_tool("clear_recent", {"thread": "trip"})).isError
            assert not (await call("clear_recent", thread="trip", confirm=True))[
                "notes"
            ]
        note = await call("remember", text="I live in Pune.")
        mid = note["id"]
        updated = await call("observe", text="I moved to Mumbai.", event_id="turn2")
        assert updated["decisions"][0]["version"] == 2
        assert (await call("recall", query="Mumbai"))["matches"][0]["id"] == mid
        assert (await call("get_context", query="Mumbai"))["ids"] == [mid]
        assert "Mumbai" in (await call("consolidated_memory"))["text"]
        assert (await call("learning_journey"))["events"] == []
        assert (await call("memory_digest"))["clusters"] == 1
        assert (await call("trace_path", start="You", relations=["lives in"]))["paths"][
            0
        ]["answer"] == "Mumbai"
        assert (
            await call("set_priority", memory_id=mid, priority=1, expected_version=2)
        )["priority"] == 1
        assert (await call("recall", query="Mumbai", mode="advanced"))["matches"][0][
            "priority"
        ] == 1
        assert (await call("explore_graph"))["edges"][0]["sources"] == [mid]
        assert len((await call("get_memory_history", memory_id=mid))["versions"]) == 2
        await call(
            "update_memory", memory_id=mid, text="I live in Delhi.", expected_version=2
        )
        alternative = await call("remember", text="I live in Berlin.")
        assert (await call("review_memories"))["total"] == 1
        args = {
            "keep_id": mid,
            "keep_version": 3,
            "hide_id": alternative["id"],
            "hide_version": 1,
        }
        assert (await session.call_tool("resolve_memories", args)).isError
        choice = await call("resolve_memories", **args, confirm=True)
        assert (await call("memory_choices"))["choices"][0]["token"] == choice["token"]
        assert (await call("undo_memory_choice", token=choice["token"], confirm=True))[
            "restored"
        ]
        deletion = {"memory_id": mid, "expected_version": 3}
        assert (await session.call_tool("forget", deletion)).isError
        assert (await call("forget", confirm=True, **deletion))["versions_deleted"] == 3


def test_real_mcp_server(url):
    asyncio.run(asyncio.wait_for(conversation(url), timeout=35))
