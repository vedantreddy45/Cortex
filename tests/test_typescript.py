"""Test the TypeScript client against real routes without touching a running app."""

import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from cortex.api import create_app


def test_typescript(tmp_path):
    node = shutil.which("node")
    if (
        not node
        or int(
            subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])
        )
        < 24
    ):
        pytest.skip("Node 24+ needed for native TypeScript")
    server = uvicorn.Server(
        uvicorn.Config(create_app(tmp_path / "sdk.sqlite"), log_level="warning")
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            script = (
                Path(__file__).resolve().parents[1] / "typescript" / "integration.mjs"
            )
            subprocess.run(
                [node, script, str(sock.getsockname()[1])], check=True, timeout=30
            )
        finally:
            server.should_exit = True
            thread.join(timeout=5)
