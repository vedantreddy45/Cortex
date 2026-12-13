"""Shared reconciliation logic. Manual CLI previews changes by default."""

import argparse
import hashlib
import os
import re
from contextlib import contextmanager
from pathlib import Path

from cortex_sdk import CortexError, MemoryClient

from .engine import Memory, StaleVersion
from .replication import change, snapshot


def plan(local, remote, base, gone_here, gone_there):
    """Compare both versions with their last agreed pair, never wall clocks."""
    if local and remote and local["text"] == remote["text"]:
        return "agree"
    if not local and not remote:
        return "gone" if gone_here and gone_there else "conflict"
    if base is None:
        if local and not remote and not gone_there:
            return "push"
        if remote and not local and not gone_here:
            return "pull"
        return "conflict"
    if local and remote:
        if local["version"] == base[0] and remote["version"] > base[1]:
            return "pull"
        if remote["version"] == base[1] and local["version"] > base[0]:
            return "push"
    elif gone_here and remote and remote["version"] == base[1]:
        return "delete_remote"
    elif gone_there and local and local["version"] == base[0]:
        return "delete_local"
    return "conflict"


class SyncBusy(Exception):
    """A second worker or manual sync already owns this notebook."""


@contextmanager
def exclusive(memory, profile):
    # Linux releases this advisory lock even if a process crashes. Never hold a
    # SQLite writer transaction while waiting on the other server.
    import fcntl

    path = memory.path.resolve()
    with path.with_name(f"{path.name}.sync-{profile}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SyncBusy("Another sync is running for this profile.") from None
        yield


def synchronize(
    memory,
    profile,
    client,
    *,
    apply=False,
    allow_delete=False,
    automatic=False,
    cancelled=None,
):
    if (
        memory.pg
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", profile)
        or profile != client.profile
    ):
        raise ValueError("Choose a matching, single-user SQLite notebook.")
    if automatic and (allow_delete or not apply):
        raise ValueError("Automatic sync cannot propagate deletions.")
    with exclusive(memory, profile):
        return _reconcile(
            memory, profile, client, apply, allow_delete, automatic, cancelled
        )


def _reconcile(memory, profile, client, apply, allow_delete, automatic, cancelled):
    if automatic:
        # A newly created or restored local file may have lost its pairing.
        # Require a deliberate manual apply before even contacting the peer.
        with memory.connect() as db:
            paired = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_peer'"
            ).fetchone()
            if (
                not paired
                or not db.execute(
                    "SELECT 1 FROM sync_peer WHERE profile=?", (profile,)
                ).fetchone()
            ):
                raise ValueError("Run a manual sync to pair this profile first.")
    remote = client.snapshot()
    scope = hashlib.sha256((client.origin + "|" + remote["scope"]).encode()).hexdigest()
    with memory.connect() as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS sync_peer(profile TEXT PRIMARY KEY, scope TEXT NOT NULL)"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS sync_versions(
            profile TEXT, id TEXT, here INTEGER, there INTEGER, PRIMARY KEY(profile,id))""")
        if apply and not automatic:
            db.execute(
                "INSERT INTO sync_peer VALUES(?,?) ON CONFLICT DO NOTHING",
                (profile, scope),
            )
        peer = db.execute(
            "SELECT scope FROM sync_peer WHERE profile=?", (profile,)
        ).fetchone()
        if (automatic and not peer) or (peer and peer[0] != scope):
            raise ValueError("This notebook is paired with another destination.")
        base = {
            r[0]: (r[1], r[2])
            for r in db.execute(
                "SELECT id,here,there FROM sync_versions WHERE profile=?", (profile,)
            )
        }
    local = snapshot(memory, profile)
    here = {r["id"]: r for r in local["notes"]}
    there = {r["id"]: r for r in remote["notes"]}
    lg, rg = set(local["removed"]), set(remote["removed"])
    # Detect independently created duplicates in preview too. Never combine
    # unrelated histories simply because their current text matches.
    local_text = {r["text"]: mid for mid, r in here.items()}
    remote_text = {r["text"]: mid for mid, r in there.items()}
    reports = []
    for mid in sorted(here.keys() | there.keys() | base.keys()):
        if cancelled and cancelled():
            break
        left, right = here.get(mid), there.get(mid)
        op = plan(left, right, base.get(mid), mid in lg, mid in rg)
        if (op == "push" and remote_text.get(left["text"], mid) != mid) or (
            op == "pull" and local_text.get(right["text"], mid) != mid
        ):
            op = "conflict"
        lv = left["version"] if left else 0
        rv = right["version"] if right else 0
        if op == "agree" and base.get(mid) == (lv, rv):
            continue
        if op.startswith("delete_") and not allow_delete:
            op = "pending_" + op
        reports.append({"id": mid, "action": op})
        if not apply or op.startswith("pending_") or op == "conflict":
            continue
        # Commit one pair at a time. If the reply is lost, equal text on the
        # next run repairs the checkpoint without creating another version.
        try:
            if op in ("push", "delete_remote"):
                rv = client.send_change(mid, rv, left["text"] if left else None)[
                    "version"
                ]
            elif op in ("pull", "delete_local"):
                lv = change(memory, profile, mid, lv, right["text"] if right else None)[
                    "version"
                ]
        except (StaleVersion, CortexError) as exc:
            if isinstance(exc, CortexError) and exc.status != 409:
                raise
            reports[-1]["action"] = "conflict"
            continue
        with memory.connect() as db:
            if op.startswith("delete_") or op == "gone":
                db.execute(
                    "DELETE FROM sync_versions WHERE profile=? AND id=?", (profile, mid)
                )
            else:
                db.execute(
                    "INSERT OR REPLACE INTO sync_versions VALUES(?,?,?,?)",
                    (profile, mid, lv, rv),
                )
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument(
        "--apply", action="store_true", help="Transfer changes. Default is a preview."
    )
    parser.add_argument(
        "--allow-delete",
        action="store_true",
        help="Also propagate confirmed, non-conflicting deletions.",
    )
    args = parser.parse_args()
    if (
        not args.db.is_file()
        or not os.getenv("CORTEX_URL")
        or not os.getenv("CORTEX_API_KEY")
    ):
        parser.error("Provide an existing SQLite file, CORTEX_URL and CORTEX_API_KEY.")
    try:
        with MemoryClient(
            os.environ["CORTEX_URL"],
            profile=args.profile,
            api_key=os.environ["CORTEX_API_KEY"],
            ca_file=os.getenv("CORTEX_CA_FILE"),
        ) as client:
            results = synchronize(
                Memory(args.db),
                args.profile,
                client,
                apply=args.apply,
                allow_delete=args.allow_delete,
            )
    except (ValueError, CortexError, SyncBusy) as exc:
        parser.exit(1, str(exc) + "\n")
    print("Apply" if args.apply else "Preview", len(results), "items")
    for row in results:
        print(row["action"], row["id"])
    if any(row["action"] == "conflict" for row in results):
        parser.exit(2, "Conflicting notes left unchanged. Review both copies.\n")


if __name__ == "__main__":
    main()
