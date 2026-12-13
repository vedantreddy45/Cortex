"""Build a notebook's graph from current evidence, avoiding stale stored edges."""

import re

# Each pattern yields a subject → predicate → object triple. The optional
# 'using' clause adds a second hop from a project to its technology.
PATTERNS = [
    (
        "lives in",
        r"(?:i (?:now )?live in|i(?: have|'ve)? moved to|i relocated to) (.+)",
    ),
    (
        "studies",
        r"i(?: am|'m)? (?:(?:also|currently|now) )?(?:study|learn|studying|learning) (.+)",
    ),
    ("builds", r"i(?: am|'m)? (?:build|am building|building|work on|working on) (.+)"),
    ("prefers", r"i (?:prefer|like|enjoy|love) (.+)"),
    ("plays", r"i play (.+)"),
    ("uses", r"i use (.+)"),
    ("named", r"my name is (.+)"),
    ("favorite", r"my favou?rite (.+?) is (.+)"),
]


def triples(text):
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        sentence = sentence.strip().rstrip(".!").replace("’", "'")
        for relation, pattern in PATTERNS:
            match = re.fullmatch(pattern, sentence, re.IGNORECASE)
            if not match:
                continue
            label = match.group(1)
            if relation == "favorite":
                relation += " " + label.casefold()
                label = match.group(2)
            if relation == "builds":
                parts = re.split(
                    r" using | with ", label, maxsplit=1, flags=re.IGNORECASE
                )
                label = parts[0]
                if len(parts) == 2:
                    yield label, "uses", parts[1]
            yield None, relation, label
            break
        else:
            # An explicit project dependency can connect facts from TWO notes.
            # Keep the grammar narrow. Never derive links from questions.
            link = re.fullmatch(
                r"([A-Z][\w.+-]{1,48}) (uses|requires|depends on) ([\w.+-]+(?: [\w.+-]+){0,3})",
                sentence,
            )
            if link:
                yield link[1], link[2], link[3]


def graph(rows):
    nodes = {"self": "You"}
    edges = {}
    evidence = {}

    def entity(label):
        if label is None:
            return "self"
        # A real entity named "You" must not become the owner's node.
        key = "entity:" + label.casefold()
        nodes.setdefault(key, label)
        return key

    for row in rows:
        for subject, relation, obj in triples(row["text"]):
            evidence[row["id"]] = row
            key = (entity(subject), relation, entity(obj))
            edge = edges.setdefault(
                key, {"from": key[0], "relation": relation, "to": key[2], "sources": []}
            )
            if row["id"] not in edge["sources"]:
                edge["sources"].append(row["id"])
    return {
        "evidence": evidence,
        "nodes": [{"id": k, "label": v} for k, v in nodes.items()],
        "edges": list(edges.values()),
    }


def follow(rows, start, relations):
    """Execute a bounded chain of predicates, preserving evidence for every hop."""
    if not 1 <= len(relations) <= 4:
        raise ValueError("Choose one to four graph steps.")
    data = graph(rows)
    labels = {node["id"]: node["label"] for node in data["nodes"]}
    first = "self" if start.casefold() == "you" else "entity:" + start.casefold()
    paths = [(first, [], {first})]
    for predicate in relations:
        next_paths = []
        for node, steps, visited in paths:
            for edge in data["edges"]:
                child = edge["to"]
                if (
                    node != edge["from"]
                    or edge["relation"] != predicate.casefold()
                    or child in visited
                ):
                    continue
                step = {
                    "subject": labels[node],
                    "relation": predicate,
                    "object": labels[child],
                    "sources": edge["sources"],
                }
                next_paths.append((child, steps + [step], visited | {child}))
                if len(next_paths) > 100:
                    raise ValueError("Too many paths. Use a narrower starting node.")
        paths = next_paths
    return {
        "paths": [{"answer": labels[node], "steps": steps} for node, steps, _ in paths],
        "evidence": {
            key: data["evidence"][key]
            for _, steps, _ in paths
            for step in steps
            for key in step["sources"]
        },
    }
