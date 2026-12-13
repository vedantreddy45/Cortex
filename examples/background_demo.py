"""Two loopback apps and a temporary notebook. Run with python -m examples.background_demo."""

import socket
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep

import uvicorn

from cortex.accounts import Accounts
from cortex.api import create_app
from cortex.background import Settings
from cortex.engine import Memory
from cortex.sync import synchronize
from cortex_sdk import MemoryClient


def wait_for(condition, timeout=15):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if condition():
            return
        sleep(0.1)
    raise RuntimeError("The local demo did not receive the expected change.")


@contextmanager
def serve(app):
    # Ask the OS for a free local port. Never bind a public interface.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            wait_for(lambda: server.started)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=15)


@contextmanager
def demo_apps():
    with TemporaryDirectory() as folder:
        db = Path(folder) / "accounts.sqlite"
        local = Path(folder) / "device.sqlite"
        password = token_urlsafe(32)
        Accounts(db).manage("student", "create", password)
        with (
            serve(create_app(db, mode="accounts")) as url,
            MemoryClient(
                url, username="student", password=password, profile="practice"
            ) as owner,
        ):
            grant = owner.create_key("Demo", "write", days=1)
            settings = Settings("practice", url, grant["api_key"], interval=2)
            with MemoryClient(
                url, profile="practice", api_key=settings.api_key
            ) as peer:
                # Pair the empty demo notebook before enabling the worker.
                synchronize(Memory(local), "practice", peer, apply=True)
                app = create_app(local, background=settings)
                with (
                    serve(app) as origin,
                    MemoryClient(origin, profile="practice") as device,
                ):
                    yield device, peer, app


def main():
    with demo_apps() as (device, peer, _):
        note = device.remember("I live in Pune.")
        mid = note["id"]
        print("1. Saved Pune on the first app. Waiting for the worker.")
        wait_for(lambda: bool(peer.history(mid)))
        print("2. The second app received Pune. Editing it to Mumbai.")
        peer.update(mid, "I live in Mumbai.", expected_version=1)
        wait_for(lambda: device.history(mid)[0]["text"] == "I live in Mumbai.")
        print("3. The first app received Mumbai. Both apps agree.")
    print("Both local test servers stopped. The temporary data was removed.")


if __name__ == "__main__":
    main()
