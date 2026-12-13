"""Developer access is tied to one owner, account revision and notebook."""

import hashlib
import secrets
import time

from .storage import connect

# Search-like POSTs are read operations. Unknown routes default to requiring write.
READ_POSTS = {
    "search",
    "context",
    "ask",
    "trace",
    "digest",
    "learning_journey",
    "inspect_decision",
    "review_pairs",
}


class Keys:
    def __init__(self, path):
        self.path = path
        with connect(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS developer_keys (
                id TEXT PRIMARY KEY, uid TEXT NOT NULL, revision INTEGER NOT NULL,
                profile TEXT NOT NULL, label TEXT NOT NULL, permission TEXT NOT NULL,
                expires BIGINT NOT NULL, fingerprint TEXT UNIQUE NOT NULL)""")

    @staticmethod
    def fingerprint(token):
        # This is a high-entropy random secret. Human passwords use scrypt instead.
        return hashlib.sha256(token.encode()).hexdigest()

    def issue(self, uid, revision, profile, label, permission, days):
        token = "ctx_" + secrets.token_urlsafe(32)
        fields = {
            "id": secrets.token_hex(16),
            "profile": profile,
            "label": label,
            "permission": permission,
            "expires": int(time.time()) + days * 86400,
        }
        with connect(self.path) as db:
            inserted = db.execute(
                """INSERT INTO developer_keys
                SELECT ?,uid,revision,?,?,?,?,? FROM accounts WHERE uid=? AND enabled=1 AND revision=?""",
                (
                    fields["id"],
                    profile,
                    label,
                    permission,
                    fields["expires"],
                    self.fingerprint(token),
                    uid,
                    revision,
                ),
            )
            if not inserted.rowcount:
                raise ValueError("Session changed. Sign in again.")
        # Only this response includes the full key. Never log the token.
        return fields | {"api_key": token}

    def listing(self, uid):
        with connect(self.path) as db:
            return [
                dict(row)
                for row in db.execute(
                    """SELECT k.id,k.label,k.profile,k.permission,k.expires
                 FROM developer_keys k JOIN accounts a ON a.uid=k.uid AND a.revision=k.revision
                 WHERE k.uid=? AND k.expires>? AND a.enabled=1 ORDER BY k.label,k.id""",
                    (uid, int(time.time())),
                )
            ]

    def revoke(self, uid, key_id):
        with connect(self.path) as db:
            return bool(
                db.execute(
                    "DELETE FROM developer_keys WHERE uid=? AND id=?", (uid, key_id)
                ).rowcount
            )

    def resolve(self, token):
        with connect(self.path) as db:
            return db.execute(
                """SELECT k.uid,k.profile,k.permission FROM developer_keys k
                JOIN accounts a ON k.uid=a.uid AND k.revision=a.revision
                WHERE a.enabled=1 AND k.expires>? AND k.fingerprint=?""",
                (int(time.time()), self.fingerprint(token)),
            ).fetchone()
