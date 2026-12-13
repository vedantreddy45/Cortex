"""The global Codex profile must never be used as a test fixture."""

import asyncio
import shutil
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from integrations.codex.notes import read_notes
from integrations.codex.server import Notebook

ROOT = Path(__file__).resolve().parents[1]


def test_direct_writes_protect_notes(tmp_path):
    path = tmp_path / "isolated.sqlite"
    client = Notebook(path)
    note = client.remember("I study statistics.")
    assert client.journey()["events"][0]["quote"] == note["text"]
    for text in (
        "My password is example",
        "My API key is example",
        "My email is fake@example.org",
        "Bearer xxxxxxxx",
    ):
        with pytest.raises(ValueError):
            client.remember(text)
        with pytest.raises(ValueError):
            client.update(note["id"], text, expected_version=1)
        with pytest.raises(ValueError):
            client.observe(text)
    assert read_notes(path, True)[0]["version"] == 1
    with pytest.raises(ValueError):
        client.recall("statistics", as_of="2026-01-01")


async def call_in_new_session(launcher, folder, name, arguments):
    # A clean child process with a different working directory every time.
    config = StdioServerParameters(
        command=sys.executable, args=["-I", str(launcher)], cwd=str(folder)
    )
    async with (
        stdio_client(config) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        result = await session.call_tool(name, arguments)
        assert not result.isError, result.content
        return result.structuredContent


def test_notebook_survives_independent_processes(tmp_path):
    # Copy only the launcher. Code and weights are shared read-only with tests.
    launcher = tmp_path / "integrations" / "codex" / "server.py"
    launcher.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "integrations" / "codex" / "server.py", launcher)
    for folder in ("cortex", "cortex_sdk", "models"):
        (tmp_path / folder).symlink_to(ROOT / folder, target_is_directory=True)

    def call(name, **args):
        cwd = tmp_path / name
        cwd.mkdir()
        return asyncio.run(
            asyncio.wait_for(call_in_new_session(launcher, cwd, name, args), 30)
        )

    initial = call("observe", text="I live in Pune.", event_id="first")["decisions"][0]
    edited = call(
        "update_memory",
        memory_id=initial["id"],
        text="I live in Mumbai.",
        expected_version=1,
    )
    assert edited["version"] == 2
    assert call("recall", query="Mumbai")["matches"][0]["id"] == initial["id"]
    db = tmp_path / "data" / "codex" / "notebook.sqlite"
    assert [row["version"] for row in read_notes(db, True)] == [2, 1]
    assert len(read_notes(db)) == 1
    assert db.stat().st_mode & 0o077 == 0
