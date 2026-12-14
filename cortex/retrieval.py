"""v0.6: an explainable candidate pipeline for small local notebooks."""

import re

import numpy as np

from .engine import public, words
from .graph import graph
from .intelligence import groups, salience
from .neural import pair_score

# Explicit, inspectable expansions. The original query always goes to the reranker.
ALIASES = {
    "home": "live",
    "reside": "live",
    "residence": "live",
    "learning": "studying",
    "studying": "learning",
    "language": "coding",
    "job": "work",
    "hobby": "enjoy",
    "project": "building",
    "stack": "uses",
    "commute": "travel",
}


def rewrite(query):
    terms = words(query)
    extra = sorted({v for k, v in ALIASES.items() if k in terms} - terms)
    return " ".join([query, *extra])


def graph_signals(query, notes):
    # Traverse forward from explicitly mentioned entities. Starting from "You"
    # for every query would make unrelated facts look relevant.
    data = graph(notes)
    frontier = {
        n["id"]
        for n in data["nodes"]
        if n["id"] != "self"
        and re.search(
            r"(?<!\w)" + re.escape(n["label"]) + r"(?!\w)", query, re.IGNORECASE
        )
    }
    scores = {}
    seen = set()
    for depth in (1, 2, 3):
        seen.update(frontier)
        children = set()
        for edge in data["edges"]:
            if edge["from"] in frontier or (depth == 1 and edge["to"] in frontier):
                for mid in edge["sources"]:
                    scores.setdefault(mid, 1 / depth)
                if edge["from"] in frontier:
                    children.add(edge["to"])
        frontier = children - seen
    return scores


def fuse(candidates):
    """Equal values share a rank so recency cannot break every zero-score tie."""
    for item in candidates:
        item["rrf"] = 0.0
    for channel in ("semantic", "keyword", "graph"):
        previous = None
        for position, item in enumerate(
            sorted(candidates, key=lambda h: -h[channel]), 1
        ):
            if item[channel] <= 0:
                break
            if item[channel] != previous:
                rank = position
                previous = item[channel]
            item["rrf"] += 1 / (20 + rank)
    return sorted(candidates, key=lambda h: -h["rrf"])


def advanced(memory, profile, query, limit, minimum, as_of, mode):
    rows = memory.search_rows(profile, as_of)
    if not rows:
        return []
    original = memory.query_vector(profile, query)
    expanded = rewrite(query)
    try:
        alternate = (
            original if query == expanded else memory.query_vector(profile, expanded)
        )
    except ValueError:
        # The original fit the tokenizer but the expansion exceeded its budget.
        expanded, alternate = query, original
    terms = words(expanded)
    graph_scores = graph_signals(query, [public(r) for r in rows])
    preferences = {} if as_of else memory.priorities(profile)
    candidates = []
    for row in rows:
        vector = np.frombuffer(row["vector"], dtype="<f4")
        semantic = max(float(original @ vector), float(alternate @ vector))
        overlap = terms & words(row["text"])
        candidates.append(
            public(row)
            | {
                "semantic": round(min(semantic, 1.0), 5),
                "shared": sorted(overlap),
                "keyword": round(len(overlap) / max(1, len(terms)), 5),
                "graph": graph_scores.get(row["id"], 0),
                "rewrite": expanded,
                **salience(row, preferences.get((row["id"], row["version"]), 0), as_of),
            }
        )
    # Bound pairwise inference. Rank fusion proposes candidates; a high rank
    # alone does not guarantee a good absolute match in an empty-topic search.
    shortlist = fuse(candidates)[: max(12, limit)]
    scored = []
    for hit in shortlist:
        base = (
            0.80 * max(0, hit["semantic"]) + 0.15 * hit["keyword"] + 0.05 * hit["graph"]
        )
        rrf = hit["rrf"] * 21 / 3
        relevance = 0.82 * base + 0.18 * rrf
        if mode == "advanced":
            hit["cross_encoder"] = round(pair_score(query, hit["text"]), 5)
            relevance = 0.57 * relevance + 0.43 * hit["cross_encoder"]
        # Votes change relative order without manufacturing a hit from zero.
        weight = (0.93 + 0.12 * hit["importance"] + 0.12 * hit["priority"]) * (
            0.72 + 0.28 * hit["retention"]
        )
        hit["score"] = round(min(1.0, relevance * weight), 5)
        hit["rrf"] = round(hit["rrf"], 6)
        if hit["score"] >= minimum:
            scored.append(hit)
    scored.sort(key=lambda h: -h["score"])
    by_id = {r["id"]: r for r in rows}
    matches = {h["id"]: h for h in scored}
    final = []
    for cluster in groups([by_id[h["id"]] for h in scored]):
        best = matches[cluster[0]["id"]]
        best["also_supported_by"] = [r["id"] for r in cluster[1:]]
        final.append(best)
    return final[:limit]
