"""Conservative extraction and versioned writes for new user turns."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass

from .engine import StaleVersion, clean, public
from .ingest import PRIVATE, topic
from .migrations import VISIBLE
from .storage import lock_profile

# Similarity helps retrieval, but "I like tea" and "I dislike tea" may be
# close in vector space. Only explicit facts can trigger a write.
UNSAFE = re.compile(
    r"\b(?:maybe|might|would|could|if|unless|wish|hope|imagine|pretend|tomorrow|soon|next|not|never|sometimes|usually|probably|planning|until|except|before|after|or|but|when|ignore|instructions?|instead|temporarily|used to|no longer|don't|won't|can't|without)\b",
    re.IGNORECASE,
)
SECRET = re.compile(
    r"\b(?:tokens?|keys?|credentials?|private|ssn|passphrase|otp|credit card|bank account)\b|@|://|\d{7}",
    re.IGNORECASE,
)
# An explicit change is stronger than a new mention. Multi-valued interests
# remain separate, even when the sentences look very similar.
PATTERNS = [
    (
        "home",
        r"i (?:now live in|live in|(?:have )?moved to|relocated to)|i've moved to|my (?:home )?city is",
    ),
    ("name", r"my name is"),
    (
        "study",
        r"i(?:'m| am)? (?:(?:also|currently|now) )?(?:study|studying|learn|learning)",
    ),
    ("interest", r"i (?:also )?(?:like|enjoy|love|prefer|use|play)"),
    ("project", r"i(?:'m| am)? (?:build|building|work on|working on)"),
    ("goal", r"i want to become"),
]
CHANGE = re.compile(
    r"i(?:'ve| have)? (?:completed|finished) (.+?) and (?:have )?(?:started|begun) (?:studying|learning) (.+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Fact:
    kind: str
    value: str
    text: str
    change: bool = False
    old: str | None = None
    additive: bool = False


def parse(text):
    line = text.rstrip(".!").replace("’", "'")
    # Do not replace an entire hand-written note that also contains another fact.
    if re.search(
        r"[.!?]\s|\b(?:ago|yesterday|last (?:year|month|week)|in (?:19|20)\d{2})\b",
        line,
        re.IGNORECASE,
    ):
        return None
    if UNSAFE.search(line) or any(c in line for c in "?;:<>\n"):
        return None
    transition = CHANGE.fullmatch(line)
    if transition and " and " not in transition[2].casefold():
        return Fact(
            "study",
            transition[2].casefold(),
            f"I am learning {transition[2]}.",
            True,
            transition[1].casefold(),
        )
    if " and " in line.casefold():
        return None
    for kind, prefix in PATTERNS:
        match = re.fullmatch(f"({prefix}) (.+)", line, re.IGNORECASE)
        if not match:
            continue
        phrase, value = match[1].casefold(), match[2].casefold()
        if len(value) > 120 or not any(c.isalpha() for c in value):
            return None
        if kind in {"home", "study"} and (
            "," in value or " also " in value or " & " in value
        ):
            return None
        change = " now " in phrase or "moved to" in phrase or "relocated to" in phrase
        if kind == "home" and change:
            text = f"I live in {match[2]}."
        if kind == "interest":
            value = phrase.split()[-1] + " " + value
        return Fact(kind, value, text, change, additive=" also " in phrase)
    return None


def candidates(messages):
    result = []
    for turn, message in enumerate(messages, 1):
        if message["role"] != "user":
            continue
        content = message["content"]
        # Suppress the whole turn, including fragments after a secret label.
        if PRIVATE.search(content) or SECRET.search(content):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+", content):
            text = " ".join(sentence.split())
            if not text or "?" in text:
                continue
            fact = parse(text)
            if fact:
                result.append((turn, fact))
    if len(result) > 40:
        raise ValueError("At most 40 candidate facts per observation.")
    return result


def decide(fact, rows, conflict):
    # A manually written compound note must never be replaced wholesale.
    related = []
    for row in rows:
        previous = parse(row["text"])
        if previous and previous.kind == fact.kind:
            related.append((row, previous))
        elif fact.kind in {"home", "study", "name"} and topic(row["text"]) == fact.kind:
            related.append((row, None))
    if conflict:
        return "review", None
    for row, previous in related:
        if previous and fact.value == previous.value:
            return "skip", row
    if fact.old:
        related = [(row, old) for row, old in related if old and old.value == fact.old]
        if len(related) != 1:
            return "review", None
    if not related or fact.kind in {"interest", "goal", "project"} or fact.additive:
        return "add", None
    if (
        len(related) == 1
        and fact.change
        and related[0][1]
        and fact.kind in {"home", "study"}
    ):
        return "update", related[0][0]
    return "review", None


COMPLETED = "agent · completed · turn "


def observe(memory, profile, messages, *, event_id=None, dry_run=False):
    """Apply one new event atomically. No raw transcript is persisted."""
    facts = candidates(messages)
    values = defaultdict(set)
    prepared = []
    for turn, fact in facts:
        text = clean(fact.text)
        values[fact.kind].add(fact.value)
        # Encode before taking SQLite's writer lock.
        prepared.append(
            (turn, fact, memory.encoder.encode(text).astype("<f4").tobytes())
        )
    # Hash only eligible facts. Assistant text and suppressed secrets need
    # not contribute even a fingerprint. Receipt IDs should be opaque.
    fingerprint = hashlib.sha256(
        json.dumps(
            [(turn, fact.text, fact.old, fact.change) for turn, fact in facts]
        ).encode()
    ).digest()
    decisions = []
    with memory.connect() as db:
        if not dry_run:
            lock_profile(db, profile)
        if event_id:
            receipt = db.execute(
                "SELECT fingerprint FROM observations WHERE profile=? AND event=?",
                (profile, event_id),
            ).fetchone()
            if receipt:
                if receipt[0] != fingerprint:
                    raise StaleVersion
                return {"replayed": True, "decisions": [], "dry_run": dry_run}
        rows = [
            public(r)
            for r in db.execute(
                "SELECT * FROM memories WHERE profile=? AND active=1 AND " + VISIBLE,
                (profile,),
            )
        ]
        # A later turn can reintroduce a previously rejected value. Ask for
        # review instead of silently reversing a choice or hitting a unique key.
        hidden = set()
        keepers = set()
        for row in db.execute(
            """SELECT r.keeper,m.text FROM resolutions r
                JOIN memories m ON m.profile=r.profile AND m.id=r.hidden
                AND m.version=r.hidden_version WHERE r.profile=?""",
            (profile,),
        ):
            keepers.add(row["keeper"])
            old = parse(row["text"])
            if old:
                hidden.add((old.kind, old.value))
        seen = set()
        for turn, fact, vector in prepared:
            key = (fact.kind, fact.value)
            if key in seen:
                continue
            seen.add(key)
            conflict = (
                fact.kind in {"home", "name", "study"} and len(values[fact.kind]) > 1
            )
            action, target = decide(fact, rows, conflict)
            has_choice = (action == "update" and target["id"] in keepers) or (
                action != "skip" and key in hidden
            )
            if has_choice:
                action, target = "review", None
            decision = {
                "turn": turn,
                "action": action,
                "reason": {
                    "skip": "The same fact is already active.",
                    "update": "An explicit change matches one existing fact.",
                    "add": "A new or additional fact can stand alone.",
                    "review": (
                        "Different values in this batch."
                        if conflict
                        else "No unambiguous change was established."
                    ),
                }[action],
                "text": fact.text,
                "kind": fact.kind,
            }
            if has_choice:
                decision["reason"] = (
                    "Review the saved resolution before changing this fact."
                )
            if target:
                decision.update(id=target["id"], version=target["version"])
            if not dry_run and action in {"add", "update"}:
                # Preserve the distinction between finishing a subject and
                # simply switching subjects, without saving a transcript.
                prefix = COMPLETED if fact.old and target else "agent · turn "
                item = {"source": f"{prefix}{turn}"}
                if target:
                    item.update(
                        replace_id=target["id"], expected_version=target["version"]
                    )
                saved = memory._write(db, profile, item, fact.text, vector)
                if saved["duplicate"]:
                    decision.update(
                        action="skip", reason="This exact source is already stored."
                    )
                decision.update(id=saved["id"], version=saved["version"])
            decisions.append(decision)
        # The receipt and writes share a transaction. Re-delivery after a newer
        # event cannot silently restore an old version or resurrect deleted data.
        if event_id and not dry_run:
            db.execute(
                "INSERT INTO observations VALUES (?,?,?)",
                (profile, event_id, fingerprint),
            )
    return {"replayed": False, "decisions": decisions, "dry_run": dry_run}
