"""Reconstruct a learning timeline without saving another copy of anyone's notes."""

from datetime import datetime

from .automatic import COMPLETED, SECRET, parse
from .ingest import PRIVATE


def journey(memory, profile, budget=128, as_of=None):
    """Return a compact reading view and the full evidence behind it."""
    if not 1 <= budget <= 4096:
        raise ValueError("Invalid token budget.")
    if as_of is not None and as_of.utcoffset() is None:
        raise ValueError("Include a time zone.")

    # One snapshot avoids mixing an update with its predecessor during a write.
    # Never use today's active flag to answer a historical question.
    history = {}
    for row in memory.timeline(profile, curated=as_of is None):
        if as_of is None or datetime.fromisoformat(row["created"]) <= as_of:
            history.setdefault(row["id"], {})[row["version"]] = row

    groups = {}
    for versions in history.values():
        latest = max(versions)
        for version, row in versions.items():
            # Only include single, supported assertions. A manual compound note
            # must not leak unrelated text into a student summary.
            text = row["text"]
            if PRIVATE.search(text) or SECRET.search(text):
                continue
            fact = parse(text)
            if not fact or fact.text != text:
                continue
            if fact.kind not in {"goal", "study", "project"}:
                continue
            after = versions.get(version + 1)
            status = "current" if version == latest else "previous"
            if fact.kind == "study" and after and after["source"].startswith(COMPLETED):
                status = "completed"
            key = (status, fact.kind, fact.value)
            group = groups.setdefault(
                key, {"status": status, "kind": fact.kind, "sources": []}
            )
            source = {k: row[k] for k in ("id", "version", "created", "text")}
            if status == "completed":
                source["confirmed_by_version"] = version + 1
            group["sources"].append(source)

    for group in groups.values():
        group["sources"].sort(key=lambda s: (s["created"], s["version"], s["id"]))
        group["quote"] = group["sources"][-1]["text"]

    events = sorted(groups.values(), key=lambda g: g["sources"][-1]["created"])

    def tokens(text):
        return len(memory.encoder.tokenizer.encode(text, add_special_tokens=False).ids)

    # Prefer current information, then recent history. Print in chronological
    # order. Keep entire quotes, including negation and punctuation, or omit.
    lines = {}
    for i, g in sorted(
        enumerate(events),
        key=lambda pair: (pair[1]["status"] == "current", pair[0]),
        reverse=True,
    ):
        line = f"[{g['status']} {g['kind']}] {g['quote']}"
        proposal = lines | {i: line}
        g["included"] = (
            tokens("\n".join(proposal[j] for j in sorted(proposal))) <= budget
        )
        if g["included"]:
            lines = proposal
    text = "\n".join(lines[i] for i in sorted(lines))
    return {
        "text": text,
        "tokens": tokens(text),
        "omitted": len(events) - len(lines),
        "events": events,
    }
