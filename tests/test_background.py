"""Background sync uses synthetic notes, never real profiles or cloud services."""

from secrets import token_urlsafe
from threading import Event
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from cortex.api import create_app
from cortex.background import Settings, Worker
from cortex.engine import Memory
from cortex.sync import SyncBusy, exclusive, synchronize
from cortex_sdk import CortexError
from examples.background_demo import demo_apps, wait_for

URL = "http://127.0.0.1:8010"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org",
        "http://localhost.example.org",
        "http://user@localhost",
        "http://0.0.0.0",
        "http://127.0.0.1/path",
        "http://localhost:0",
        "http://localhost:65536",
    ],
)
def test_only_loopback(url):
    with pytest.raises(ValueError):
        Settings("practice", url, "ctx_" + token_urlsafe(32))


@pytest.mark.parametrize("seconds", [True, 0, 1, 3601])
def test_intervals(seconds):
    with pytest.raises(ValueError):
        Settings("lab", URL, "ctx_" + token_urlsafe(32), seconds)


def test_requires_explicit_profile(monkeypatch):
    monkeypatch.delenv("CORTEX_SYNC_PROFILE", raising=False)
    monkeypatch.setenv("CORTEX_URL", URL)
    monkeypatch.setenv("CORTEX_API_KEY", "ctx_" + token_urlsafe(32))
    assert Settings.from_env() is None
    monkeypatch.setenv("CORTEX_SYNC_PROFILE", "lab")
    assert Settings.from_env().interval == 30
    assert "ctx_" not in repr(Settings.from_env())
    with pytest.raises(ValueError):
        create_app(mode="accounts", background=Settings.from_env())


def test_controls_protected_and_off(tmp_path):
    with TestClient(create_app(tmp_path / "local.sqlite", key="test")) as web:
        path = "/v1/practice/background"
        assert web.get(path).status_code == 401
        assert web.post(path + "/resume").status_code == 401
        web.headers["X-Cortex-Key"] = "test"
        assert web.get(path).json() == {"state": "off"}
        assert web.post(path + "/resume").status_code == 404
        assert web.post(path + "/erase").status_code == 422


def test_no_first_pair_or_overlap(tmp_path):
    m = Memory(tmp_path / "offline.db")
    client = Mock(profile="lab")
    with pytest.raises(ValueError, match="pair"):
        synchronize(m, "lab", client, automatic=True, apply=True)
    with pytest.raises(ValueError, match="deletions"):
        synchronize(m, "lab", client, automatic=True, apply=True, allow_delete=True)
    with exclusive(m, "lab"), pytest.raises(SyncBusy):
        synchronize(m, "lab", client)
    client.snapshot.assert_not_called()


@pytest.fixture
def worker(tmp_path):
    settings = Settings("lab", URL, "ctx_" + token_urlsafe(32), 30)
    instance = Worker(Memory(tmp_path / "local.db"), settings)
    yield instance
    instance.stop()
    assert not instance.thread.is_alive()


def test_outage_and_recovery(worker, monkeypatch):
    calls = Mock(
        side_effect=[
            CortexError("sensitive detail", 503),
            CortexError("failed", 429),
            [{"action": "pull"}],
        ]
    )
    monkeypatch.setattr("cortex.background.synchronize", calls)
    worker.start()
    wait_for(lambda: worker.status()["state"] == "retrying")
    assert 50 < worker.status()["next_seconds"] <= 60
    assert "sensitive" not in str(worker.status())
    worker.command("now")
    wait_for(lambda: worker.failures == 2)
    assert 110 < worker.status()["next_seconds"] <= 120
    worker.command("now")
    wait_for(lambda: worker.status()["last_success"])
    assert worker.status()["counts"] == {"pull": 1}
    assert worker.failures == 0
    assert worker.status()["next_seconds"] <= 30


@pytest.mark.parametrize("code", [401, 403])
def test_rejected_key_pauses(worker, monkeypatch, code):
    monkeypatch.setattr(
        "cortex.background.synchronize",
        Mock(side_effect=CortexError("private data", code)),
    )
    worker.start()
    wait_for(lambda: worker.status()["state"] == "paused")
    assert worker.status()["issue"] == "access"
    assert worker.status()["next_seconds"] is None
    assert "private data" not in str(worker.status())
    with pytest.raises(ValueError):
        worker.command("now")


def test_pause_mid_pass(worker, monkeypatch):
    started = Event()
    finish = Event()
    interrupted = Event()

    def pass_one(*args, cancelled, **kwargs):
        started.set()
        finish.wait(timeout=3)
        if cancelled():
            interrupted.set()
        return []

    monkeypatch.setattr("cortex.background.synchronize", pass_one)
    worker.start()
    assert started.wait(3)
    worker.command("pause")
    finish.set()
    assert interrupted.wait(3)
    wait_for(lambda: not worker.status()["running"])
    assert worker.status()["last_success"] is None


def test_real_worker_roundtrip_conflict_and_pending_delete():
    with demo_apps() as (device, peer, app):
        mid = device.remember("Start here.")["id"]
        wait_for(lambda: bool(peer.history(mid)))
        peer.update(mid, "Received.", expected_version=1)
        wait_for(lambda: device.history(mid)[0]["version"] == 2)
        device.control_sync("pause")
        wait_for(lambda: not device.sync_status()["running"])
        device.update(mid, "Local edit.", expected_version=2)
        peer.update(mid, "Peer edit.", expected_version=2)
        device.control_sync("resume")
        wait_for(lambda: device.sync_status()["counts"].get("conflict") == 1)
        assert peer.history(mid)[0]["text"] == "Peer edit."
        assert device.history(mid)[0]["text"] == "Local edit."
        second = peer.remember("Keep until reviewed.")["id"]
        wait_for(lambda: bool(device.history(second)))
        device.forget(second, expected_version=1)
        wait_for(
            lambda: device.sync_status()["counts"].get("pending_delete_remote") == 1
        )
        assert peer.history(second)
        assert "Local edit." not in str(device.sync_status())
        assert peer.sync_status() == {"state": "off"}
        assert app.state.worker.thread.is_alive()
    assert not app.state.worker.thread.is_alive()
