"""Codex stdio launcher for one private Cortex notebook on this computer.

Launch with the repository's Python and -I. Never import packages from a
random chat's current working directory. No HTTP port or password is needed.
"""

import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cortex import consolidation
from cortex.automatic import SECRET
from cortex.automatic import observe as apply_turn
from cortex.engine import Memory, StaleVersion
from cortex.graph import graph
from cortex.ingest import PRIVATE
from cortex.journey import journey
from cortex_sdk.server import build_server


def check_content(text):
    # Explicit writes bypass automatic extraction. Screen them here too.
    # This is a second line of defense, not a complete secret detector.
    if (
        PRIVATE.search(text)
        or SECRET.search(text)
        or re.search(
            r"(?i)\b(?:bearer\s+|sk-|ghp_|github_pat_|xox[baprs]-)\S{8,}", text
        )
    ):
        raise ValueError("Omit sensitive details and save only a short, safe fact.")


def snapshot(value):
    if value is None:
        return None
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Snapshot times need a UTC offset.")
    return stamp


def check_target(memory_id, version):
    if not re.fullmatch("[a-f0-9]{32}", memory_id) or version < 1:
        raise ValueError("Supply a memory ID and a positive version.")


class Notebook:
    """Match the SDK interface while keeping ownership fixed by the launcher."""

    profile = "codex"

    def __init__(self, path):
        self.memory = Memory(path)

    def remember(self, text):
        check_content(text)
        return self.memory.save(self.profile, text, source="Codex")

    def observe(self, text, *, event_id=None, dry_run=False):
        if not text.strip() or len(text) > 4000:
            raise ValueError("Provide a short user statement.")
        if event_id is not None and not re.fullmatch(
            r"[A-Za-z0-9_.:-]{1,128}", event_id
        ):
            raise ValueError("Use a short opaque event ID.")
        check_content(text)
        return apply_turn(
            self.memory,
            self.profile,
            [{"role": "user", "content": text}],
            event_id=event_id,
            dry_run=dry_run,
        )

    def recall(self, query, *, limit=5, as_of=None, mode="hybrid"):
        return self.memory.search(
            self.profile, query, limit=limit, as_of=snapshot(as_of), mode=mode
        )

    def context(self, query, *, budget=128, mode="hybrid"):
        return self.memory.context(self.profile, query, budget=budget, mode=mode)

    def consolidate(self, offset=0, limit=12):
        return consolidation.review(self.memory, self.profile, offset, limit)

    def resolve(self, keep, hide):
        for ref in (keep, hide):
            check_target(ref["id"], ref["version"])
        return consolidation.resolve(self.memory, self.profile, keep, hide)

    def resolutions(self):
        return consolidation.decisions(self.memory, self.profile)

    def undo_resolution(self, token):
        return consolidation.undo(self.memory, self.profile, token)

    def synthesis(self):
        return consolidation.synthesis(self.memory, self.profile)

    def journey(self, *, budget=128, as_of=None):
        return journey(self.memory, self.profile, budget, snapshot(as_of))

    def digest(self, *, budget=128, as_of=None):
        return self.memory.digest(self.profile, budget, snapshot(as_of))

    def trace(self, start, relations, *, as_of=None):
        return self.memory.trace(self.profile, start, relations, snapshot(as_of))

    def rate(self, memory_id, priority, *, expected_version):
        check_target(memory_id, expected_version)
        return self.memory.rate(self.profile, memory_id, expected_version, priority)

    def history(self, memory_id):
        return self.memory.history(self.profile, memory_id)

    def graph(self, *, as_of=None):
        return graph(self.memory.list(self.profile, snapshot(as_of)))

    def update(self, memory_id, text, *, expected_version):
        check_target(memory_id, expected_version)
        check_content(text)
        try:
            return self.memory.save(
                self.profile,
                text,
                replace_id=memory_id,
                expected_version=expected_version,
                source="Codex edit",
            )
        except (KeyError, StaleVersion) as exc:
            raise ValueError(
                "Missing or stale memory. Read its history before editing."
            ) from exc

    def forget(self, memory_id, *, expected_version):
        check_target(memory_id, expected_version)
        return {
            "versions_deleted": self.memory.delete(
                self.profile, memory_id, expected_version=expected_version
            )
        }


def main():
    # Protect new files including SQLite journals from other OS users.
    os.umask(0o077)
    path = ROOT / "data" / "codex" / "notebook.sqlite"
    client = Notebook(path)
    server = build_server(client)
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
