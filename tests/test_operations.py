import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from cortex import migrations
from cortex.api import create_app
from cortex.backup import Scheduler, snapshot
from cortex.engine import Memory
from cortex.operations import Limiter, Metrics
from cortex.storage import connect


def test_upgrade_reopen_and_rollback(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    db = Memory(path)
    note = db.save("a", "I study chemistry.")
    with db.connect() as c:
        c.execute("DROP TABLE resolutions")
        c.execute("DROP TABLE cortex_migrations")
    for _ in range(2):
        assert Memory(path).list("a") == [db.list("a")[0]]
        assert db.list("a")[0]["id"] == note["id"]
    monkeypatch.setattr(
        migrations,
        "STEPS",
        migrations.STEPS + (("CREATE TABLE scratch (test INTEGER)", "BROKEN SQL"),),
    )
    with pytest.raises(sqlite3.Error):
        Memory(path)
    with connect(path) as c:
        assert not c.execute(
            "SELECT name FROM sqlite_master WHERE name='scratch'"
        ).fetchone()
        c.execute("INSERT INTO cortex_migrations VALUES(99)")
    with pytest.raises(RuntimeError):
        Memory(path)


def test_concurrent_limit_and_window():
    t = [0]
    limiter = Limiter(3, lambda: t[0])
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(limiter.retry_after, ["user"] * 20)).count(0) == 3
    assert limiter.retry_after("other") == 0
    t[0] = 59.9
    assert limiter.retry_after("user") == 1
    t[0] = 60
    assert limiter.retry_after("user") == 0


def test_headers_and_metrics(tmp_path):
    path = tmp_path / "web.db"
    with TestClient(create_app(path, rpm=1, metrics_enabled=True)) as client:
        client.headers["X-Cortex-Key"] = "local"
        assert client.post(
            "/v1/private/memories", json={"text": "example-marker"}
        ).is_success
        response = client.get("/v1/other/memories")
        assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
        assert client.get("/v1/health").is_success
        metrics = client.get("/internal/metrics").text
        assert (
            'status="429"' in metrics
            and "example-marker" not in metrics
            and "private" not in metrics
        )
    with TestClient(create_app(path)) as client:
        assert client.get("/internal/metrics").status_code == 404


def test_rotation_recovery_and_failed_copy(tmp_path):
    db = tmp_path / "source.db"
    m = Memory(db)
    m.save("a", "I like cats.")
    folder = tmp_path / "snapshots"
    first = snapshot(db, folder, 2)
    extra = folder / "unrelated.sqlite"
    extra.touch()
    snapshot(db, folder, 2)
    m.save("a", "I prefer tea.")
    latest = snapshot(db, folder, 2)
    assert extra.exists() and not first.exists()
    assert Memory(latest).list("a") == m.list("a")
    assert latest.stat().st_mode & 0o077 == 0
    with pytest.raises(sqlite3.Error):
        snapshot(tmp_path / "missing.db", folder, 1)
    assert len(list(folder.glob("cortex-*.sqlite"))) == 2
    assert not list(folder.glob("*.partial"))


def test_scheduler_runs_and_stops(tmp_path):
    db = tmp_path / "notes.db"
    Memory(db)
    metrics = Metrics()
    scheduler = Scheduler(db, tmp_path / "snap", metrics)
    scheduler.thread.start()
    try:
        for _ in range(100):
            if metrics.backup_timestamp:
                break
            time.sleep(0.03)
        assert metrics.backup_timestamp > 0
    finally:
        scheduler.stop()
    assert not scheduler.thread.is_alive()
