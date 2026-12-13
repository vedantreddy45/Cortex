"""Pairwise FLAN review with non-destructive, version-bound resolutions."""

from collections import defaultdict
from uuid import uuid4

from .automatic import SECRET, parse
from .engine import StaleVersion, public
from .ingest import PRIVATE
from .intelligence import signature
from .neural import disagreement as flan_score
from .storage import lock_profile


def disagreement(a, b):
    # Average both orders to reduce prompt-order sensitivity.
    return round((flan_score(a, b) + flan_score(b, a)) / 2, 4)


def candidate(text):
    if PRIVATE.search(text) or SECRET.search(text):
        return None
    fact = parse(text)
    if not fact or fact.old:
        return None
    return signature(text) or (fact.kind, fact.value)


def relation(a, b):
    if a and b and a[0] == b[0]:
        if a == b:
            return "duplicate"
        # Distinct interests, studies and goals are allowed to coexist.
        if a[0] in {"home", "name"}:
            return "conflict"
    return None


def review(memory, profile, offset=0, limit=12):
    """Compare each candidate with a representative rather than all O(n²) pairs."""
    if offset < 0 or not 1 <= limit <= 24:
        raise ValueError("Invalid review page.")
    seen = {}
    pairs = []
    for row in memory.list(profile):
        key = candidate(row["text"])
        if not key:
            continue
        bucket = key[0] if key[0] in {"home", "name"} else key
        other = seen.setdefault(bucket, row)
        if row is other:
            continue
        pairs.append((other, row, relation(candidate(other["text"]), key)))
    proposals = []
    for left, right, kind in pairs[offset : offset + limit]:
        # Generative yes/no logits are a ranking signal, never proof of truth.
        diff = disagreement(left["text"], right["text"])
        recommendation = "review"
        if kind == "duplicate" and diff <= 0.5:
            recommendation = "merge"
        if kind == "conflict" and diff >= 0.65:
            recommendation = "choose_current"
        proposals.append(
            {
                "left": left,
                "right": right,
                "kind": kind,
                "disagreement": diff,
                "recommendation": recommendation,
            }
        )
    return {"pairs": proposals, "total": len(pairs), "offset": offset}


def resolve(memory, profile, keep, hide):
    if keep["id"] == hide["id"]:
        raise ValueError("Choose two distinct sources.")
    with memory.connect() as db:
        lock_profile(db, profile)
        rows = []
        for ref in (keep, hide):
            row = db.execute(
                "SELECT * FROM memories WHERE profile=? AND id=? AND version=? AND active=1",
                (profile, ref["id"], ref["version"]),
            ).fetchone()
            if not row:
                raise StaleVersion
            rows.append(row)
        kind = relation(*(candidate(row["text"]) for row in rows))
        if not kind:
            raise ValueError("These notes cannot be consolidated.")
        # Disallow cycles and chains. One keeper can have many direct sources.
        if db.execute(
            "SELECT 1 FROM resolutions WHERE profile=? AND (hidden IN (?,?) OR keeper=?)",
            (profile, keep["id"], hide["id"], hide["id"]),
        ).fetchone():
            raise StaleVersion
        token = uuid4().hex
        db.execute(
            "INSERT INTO resolutions VALUES(?,?,?,?,?,?,?)",
            (
                profile,
                hide["id"],
                hide["version"],
                keep["id"],
                keep["version"],
                kind,
                token,
            ),
        )
        return {
            "token": token,
            "kind": kind,
            "kept": public(rows[0]),
            "hidden": public(rows[1]),
        }


def decisions(memory, profile):
    with memory.connect() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT r.token,r.decision,k.text AS kept,h.text AS hidden
            FROM resolutions r JOIN memories k ON k.profile=r.profile AND k.id=r.keeper AND k.version=r.keeper_version
            JOIN memories h ON h.profile=r.profile AND h.id=r.hidden AND h.version=r.hidden_version
            WHERE r.profile=?""",
                (profile,),
            )
        ]


def undo(memory, profile, token):
    with memory.connect() as db:
        lock_profile(db, profile)
        if (
            db.execute(
                "DELETE FROM resolutions WHERE profile=? AND token=?", (profile, token)
            ).rowcount
            != 1
        ):
            raise StaleVersion
        return {"restored": True}


def synthesis(memory, profile):
    """Build a grounded digest. Model-approved aliases share a quote and citations."""
    buckets = defaultdict(list)
    result = []
    unresolved = []
    # Limit inference even when a notebook has thousands of similar statements.
    notes = memory.list(profile)
    unique = defaultdict(set)
    for note in notes:
        key = candidate(note["text"])
        if key and key[0] in {"home", "name"}:
            unique[key[0]].add(key[1])
    for row in notes[:32]:
        key = candidate(row["text"])
        if not key:
            continue
        bucket = key[0] if key[0] in {"home", "name"} else key
        groups = buckets[bucket]
        if groups:
            group = groups[0]
            score = disagreement(group["quote"], row["text"])
            if relation(candidate(group["quote"]), key) == "duplicate" and score <= 0.5:
                group["sources"].append(row)
                continue
            if key[0] in {"home", "name"}:
                # Do not present either side as a settled fact.
                group["disputed"] = True
                unresolved.append(row)
                continue
        group = {
            "quote": row["text"],
            "sources": [row],
            "disputed": len(unique[key[0]]) > 1,
        }
        groups.append(group)
        result.append(group)
    return {
        "text": "\n".join("- " + g["quote"] for g in result if not g["disputed"]),
        "groups": result,
        "unresolved": unresolved,
        "unscanned": max(0, len(notes) - 32),
    }
