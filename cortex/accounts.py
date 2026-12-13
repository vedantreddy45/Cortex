"""Operator-managed accounts. Sessions live only in the single API process."""

import argparse
import hashlib
import re
import secrets
import sqlite3
from collections import deque
from getpass import getpass
from pathlib import Path
from threading import Lock
from time import monotonic

from .storage import configured, connect, postgres

TTL = 8 * 60 * 60
NAME = r"[a-z0-9_-]{3,48}"


def digest(password, salt):
    # scrypt spends memory as well as CPU. Random per-user salt prevents
    # equal passwords from producing equal stored hashes.
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024
    )


class Throttled(Exception):
    """Limit expensive password checks in a small single-process deployment."""


class Accounts:
    def __init__(self, path):
        self.path = path if postgres(path) else Path(path)
        self.sessions = {}
        self.attempts = deque()
        self.lock = Lock()
        self.hash_lock = Lock()
        with connect(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS accounts (
              name TEXT PRIMARY KEY, uid TEXT UNIQUE NOT NULL, salt BYTEA NOT NULL,
              verifier BYTEA NOT NULL, revision INTEGER NOT NULL, enabled INTEGER NOT NULL)""")

    def manage(self, name, action, password=None):
        if not re.fullmatch(NAME, name):
            raise ValueError(
                "Use 3–48 lowercase letters, digits, underscores or hyphens."
            )
        with connect(self.path) as db:
            if action == "disable":
                changed = db.execute(
                    "UPDATE accounts SET enabled=0,revision=revision+1 WHERE name=?",
                    (name,),
                )
            else:
                if not password or not 12 <= len(password) <= 256:
                    raise ValueError("Use 12–256 characters.")
                salt = secrets.token_bytes(16)
                verifier = digest(password, salt)
                if action == "create":
                    new = db.execute(
                        "INSERT INTO accounts VALUES(?,?,?,?,1,1) ON CONFLICT DO NOTHING",
                        (name, secrets.token_hex(16), salt, verifier),
                    )
                    if not new.rowcount:
                        raise ValueError("Account already exists.")
                    return
                if action != "reset":
                    raise ValueError("Unknown action.")
                # Reset keeps the immutable ID (and notes) but revokes old sessions.
                changed = db.execute(
                    "UPDATE accounts SET salt=?,verifier=?,revision=revision+1,enabled=1 WHERE name=?",
                    (salt, verifier, name),
                )
            if not changed.rowcount:
                raise ValueError("Unknown account.")

    def login(self, name, password):
        with self.lock:
            now = monotonic()
            while self.attempts and self.attempts[0][0] <= now - 60:
                self.attempts.popleft()
            if (
                len(self.attempts) >= 40
                or sum(n == name for _, n in self.attempts) >= 6
            ):
                raise Throttled
            self.attempts.append((now, name))
        # Serialize memory-intensive hashes and do the same work for unknown names.
        with self.hash_lock, connect(self.path) as db:
            row = db.execute(
                "SELECT uid,salt,verifier,revision,enabled FROM accounts WHERE name=?",
                (name,),
            ).fetchone()
            candidate = digest(password, row[1] if row else bytes(16))
            if not row or not secrets.compare_digest(candidate, row[2]) or not row[4]:
                return None
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if v[3] > now}
            self.sessions[token] = (row[0], name, row[3], now + TTL)
        return token

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def identity(self, token, *, include_revision=False):
        with self.lock:
            session = self.sessions.get(token)
        if session:
            uid, name, revision, expires = session
            with connect(self.path) as db:
                valid = db.execute(
                    "SELECT 1 FROM accounts WHERE uid=? AND revision=? AND enabled=1",
                    (uid, revision),
                ).fetchone()
            if valid and expires > monotonic():
                return (uid, name, revision) if include_revision else (uid, name)
            self.logout(token)
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "reset", "disable", "bootstrap"])
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    accounts = Accounts(configured("data/accounts.sqlite"))
    if args.action == "bootstrap":
        # An interrupted first run can leave an empty file. Check rows instead.
        with connect(accounts.path) as db:
            if db.execute("SELECT 1 FROM accounts WHERE enabled=1").fetchone():
                parser.exit()
        args.action = "create"
        args.name = input("First username (3–48 lowercase characters): ")
    if not args.name:
        parser.error("Specify the username.")
    password = None
    if args.action != "disable":
        password = getpass("Password (12–256 characters): ")
        if password != getpass("Confirm password: "):
            parser.error("Passwords differ.")
    try:
        accounts.manage(args.name, args.action, password)
    except (ValueError, sqlite3.IntegrityError) as error:
        parser.error(str(error))
    print("Account updated.")
