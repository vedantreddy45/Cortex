"""v0.5: evidence-preserving consolidation, retention and language-model review."""

import re
from datetime import UTC, datetime

import numpy as np

from .automatic import SECRET, UNSAFE, parse
from .ingest import PRIVATE, topic
from .neural import disagreement, personal


def assess(text, old=None):
    """Use a constrained text-to-text model for extraction and conflict triage."""
    strength = personal(text)
    result = {
        "personal_score": strength,
        "recommendation": "add" if strength >= 0.65 else "review",
    }
    if old:
        difference = disagreement(old["text"], text)
        result.update(
            target=old["id"], expected_version=old["version"], disagreement=difference
        )
        # A high disagreement about hobbies isn't a reason to erase either.
        result["recommendation"] = "review"
        before, after = parse(old["text"]), parse(text)
        if (
            before
            and after
            and before.kind == after.kind
            and before.value == after.value
        ):
            result["recommendation"] = "skip"
        elif (
            before
            and after
            and before.kind == after.kind == "home"
            and strength >= 0.6
            and difference >= 0.55
        ):
            result["recommendation"] = "replace"
    return result


def language_preview(messages, saved):
    """Quotes stay verbatim. Neither generated words nor guesses are auto-saved."""
    quotes = []
    seen = set()
    for turn, message in enumerate(messages, 1):
        if (
            message["role"] != "user"
            or PRIVATE.search(message["content"])
            or SECRET.search(message["content"])
        ):
            continue
        for raw in re.split(r"(?<=[.!?])\s+|[\r\n]+", message["content"]):
            text = " ".join(raw.split())
            if (
                not re.match(r"^(i\b|my )", text, re.IGNORECASE)
                or "?" in text
                or UNSAFE.search(text)
                or text in seen
            ):
                continue
            seen.add(text)
            if len(seen) > 16 or len(text) > 800:
                raise ValueError("FLAN preview accepts up to 16 short sentences.")
            category = topic(text)
            related = [
                row for row in saved if row["topic"] == category and category != "other"
            ]
            advice = assess(text, related[0] if len(related) == 1 else None)
            if advice["personal_score"] < 0.45:
                continue
            if any(row["text"] == text for row in saved):
                advice["recommendation"] = "skip"
            elif len(related) > 1:
                advice["recommendation"] = "review"
            quotes.append(
                {"text": text, "topic": category, "turn": turn, "advice": advice}
            )
    # Model scores describe one pair at a time. A batch may disagree
    # with itself even if each sentence looks convincing in isolation.
    for kind in ("home", "name", "study"):
        proposals = [
            (q, fact)
            for q in quotes
            if (fact := parse(q["text"])) and fact.kind == kind
        ]
        if len({fact.value for _, fact in proposals}) > 1:
            for quote, _ in proposals:
                quote["advice"].update(
                    recommendation="review",
                    reason="Conflicting candidates in this batch.",
                )
    return quotes


def salience(row, priority=0, now=None):
    """Decay the ranking contribution, never delete the evidence."""
    base = {
        "name": 0.95,
        "home": 0.85,
        "study": 0.68,
        "work": 0.72,
        "preference": 0.6,
    }.get(topic(row["text"]), 0.45)
    days = max(
        0,
        (
            (now or datetime.now(UTC)) - datetime.fromisoformat(row["created"])
        ).total_seconds()
        / 86400,
    )
    # Personal feedback belongs to this exact version. A correction starts fresh.
    importance = min(1, max(0.05, base + 0.4 * priority))
    half_life = 14 + 166 * importance
    retention = 1 if priority == 1 else 2 ** (-days / half_life)
    return {
        "importance": round(importance, 4),
        "retention": round(retention, 4),
        "priority": priority,
    }


def signature(text):
    """A high cosine is insufficient. Require the same action and object too."""
    fact = parse(text)
    if not fact:
        return None
    value = fact.value
    if fact.kind == "interest":
        value = re.sub(r"^(enjoy|love|like) ", "like ", value)
    if fact.kind == "project":
        return None
    return fact.kind, value


def groups(rows):
    """Group paraphrases without mutating a single original or hiding a negation."""
    buckets = {}
    result = []
    for row in rows:
        key = signature(row["text"])
        vector = np.frombuffer(row["vector"], dtype="<f4")
        for prototype, group in buckets.get(key, []):
            if float(vector @ prototype) >= 0.68:
                group.append(row)
                break
        else:
            group = [row]
            result.append(group)
            if key:
                buckets.setdefault(key, []).append((vector, group))
    return result


def digest(memory, profile, budget=128, as_of=None):
    """One short quote per semantic cluster, plus all contributing IDs."""
    if not 1 <= budget <= 4096:
        raise ValueError("Invalid token budget.")
    rows = memory._active(profile, as_of)
    prefs = {} if as_of else memory.priorities(profile)

    def weight(r):
        metrics = salience(r, prefs.get((r["id"], r["version"]), 0), as_of)
        return metrics["importance"] * metrics["retention"]

    clusters = groups(sorted(rows, key=weight, reverse=True))

    def count(text):
        return len(memory.encoder.tokenizer.encode(text, add_special_tokens=False).ids)

    lines = []
    evidence = []
    for cluster in clusters:
        best = min(cluster, key=lambda r: count(r["text"]))
        line = "- " + best["text"]
        if count("\n".join(lines + [line])) <= budget:
            lines.append(line)
            evidence.append(
                {
                    "quote": best["text"],
                    "sources": [
                        {"id": r["id"], "version": r["version"]} for r in cluster
                    ],
                }
            )
    text = "\n".join(lines)
    return {
        "text": text,
        "tokens": count(text),
        "original_tokens": count("\n".join("- " + r["text"] for r in rows)),
        "total": len(rows),
        "clusters": len(clusters),
        "omitted": len(clusters) - len(lines),
        "evidence": evidence,
    }
