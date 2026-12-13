"""One optional, loopback-only sync worker for the single-user dashboard."""

import os
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Condition, Thread
from time import monotonic

from cortex_sdk import CortexError, MemoryClient

from .sync import SyncBusy, synchronize


@dataclass(frozen=True)
class Settings:
    profile: str
    url: str
    api_key: str = field(repr=False)
    interval: int = 30
    ca_file: str | None = None

    def __post_init__(self):
        # Allow only exact loopback origins, with no credentials or path.
        if not re.fullmatch(
            r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?/?", self.url
        ):
            raise ValueError("Background sync requires a loopback Cortex URL.")
        from urllib.parse import urlsplit

        if urlsplit(self.url).port == 0:
            raise ValueError("Choose a valid local port.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", self.profile):
            raise ValueError("A single notebook name is required.")
        if not re.fullmatch(r"ctx_[A-Za-z0-9_-]{43}", self.api_key):
            raise ValueError("Provide the notebook's developer key.")
        if type(self.interval) is not int or not 2 <= self.interval <= 3600:
            raise ValueError("Choose a sync interval of 2 to 3600 seconds.")

    @classmethod
    def from_env(cls):
        # SDK credentials alone must never activate a worker.
        if not os.getenv("CORTEX_SYNC_PROFILE"):
            return None
        return cls(
            os.environ["CORTEX_SYNC_PROFILE"],
            os.getenv("CORTEX_URL", ""),
            os.getenv("CORTEX_API_KEY", ""),
            int(os.getenv("CORTEX_SYNC_SECONDS", "30")),
            os.getenv("CORTEX_CA_FILE"),
        )


class Worker:
    """Run one pass at a time. UI commands wake the wait without busy polling."""

    def __init__(self, memory, settings):
        self.memory = memory
        self.profile = settings.profile
        self.interval = settings.interval
        self.client = MemoryClient(
            settings.url,
            profile=self.profile,
            api_key=settings.api_key,
            ca_file=settings.ca_file,
            timeout=5,
        )
        self.condition = Condition()
        self.thread = Thread(target=self._loop, name="cortex-sync", daemon=True)
        self.paused = False
        self.closed = False
        self.due = 0.0
        self.failures = 0
        self.running = False
        self.last_success = None
        self.counts = {}
        self.issue = None

    def status(self):
        # Return counts only. No text, credentials, URL or exception strings.
        with self.condition:
            state = (
                "paused"
                if self.paused
                else "syncing"
                if self.running
                else "retrying"
                if self.issue
                else "waiting"
            )
            return {
                "state": state,
                "issue": self.issue,
                "interval": self.interval,
                "last_success": self.last_success,
                "counts": self.counts,
                "running": self.running,
                "next_seconds": None
                if self.paused or self.running
                else round(max(0, self.due - monotonic()), 1),
            }

    def command(self, action):
        with self.condition:
            if action == "pause":
                self.paused = True
            elif action == "resume":
                self.paused = False
                self.due = 0
            elif action == "now" and not self.paused:
                self.due = 0
            else:
                raise ValueError("Resume sync before requesting a pass.")
            self.condition.notify_all()
            return self.status()

    def cancelled(self):
        with self.condition:
            return self.closed or self.paused

    def _pass(self):
        try:
            changes = synchronize(
                self.memory,
                self.profile,
                self.client,
                apply=True,
                automatic=True,
                cancelled=self.cancelled,
            )
            return None, dict(Counter(item["action"] for item in changes))
        except SyncBusy:
            return "busy", {}
        except sqlite3.OperationalError:
            return "database", {}
        except CortexError as exc:
            if exc.status in (401, 403):
                return "access", {}
            if exc.status is None or exc.status in (408, 429) or exc.status >= 500:
                return "offline", {}
            return "request", {}
        except ValueError:
            return "configuration", {}
        except Exception:  # noqa: BLE001 - fail closed at the worker boundary
            # Unexpected errors must be visible without leaking a private response.
            return "unexpected", {}

    def _loop(self):
        while True:
            with self.condition:
                while not self.closed:
                    delay = self.due - monotonic()
                    if not self.paused and delay <= 0:
                        break
                    self.condition.wait(None if self.paused else delay)
                if self.closed:
                    return
                # A wake requested during this pass queues at most one next pass.
                self.due = float("inf")
                self.running = True
            issue, counts = self._pass()
            with self.condition:
                self.running = False
                self.issue = issue
                self.counts = counts
                if issue in {"access", "configuration", "request", "unexpected"}:
                    self.paused = True
                if issue:
                    self.failures = min(8, self.failures + 1)
                else:
                    self.failures = 0
                    if not self.paused and not self.closed:
                        self.last_success = datetime.now(UTC).isoformat()
                delay = min(max(300, self.interval), self.interval * 2**self.failures)
                self.due = min(self.due, monotonic() + delay)
                self.condition.notify_all()

    def start(self):
        self.thread.start()

    def stop(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.thread.join()
        self.client.close()
