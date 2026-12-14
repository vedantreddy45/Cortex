"""Answer from a matching statement, abstaining when evidence is ambiguous."""

import re
from collections import defaultdict

from .automatic import SECRET
from .ingest import PRIVATE


# Exact subject and attribute pairs distinguish e.g. a sibling's birthday from
# the owner's birthday. Alias only words that preserve the requested relation.
def normal(text):
    return " ".join(
        text.casefold()
        .replace("’", "'")
        .replace("favourite", "favorite")
        .replace("colour", "color")
        .split()
    ).rstrip("?.!")


def safe(text):
    return not (
        PRIVATE.search(text)
        or SECRET.search(text)
        or re.search(
            r"\b(?:might|maybe|could|would|if|not|never|perhaps|possibly|used to|no longer|ignore|instructions?|pretend|wish|hope|imagine|don't|won't|can't)\b",
            text,
            re.IGNORECASE,
        )
        or re.search(
            r"[?;\n]|[.!]\s|\b(?:formerly|previously|hypothetically|no|isn't|wasn't|allegedly)\b",
            text,
            re.IGNORECASE,
        )
    )


PETS = {"dog", "cat", "bird", "rabbit", "hamster", "fish", "parrot", "puppy", "kitten"}
CATEGORIES = {
    "sport": {
        "tennis",
        "badminton",
        "cricket",
        "football",
        "soccer",
        "basketball",
        "hockey",
        "baseball",
        "volleyball",
        "rugby",
        "golf",
        "squash",
    },
    "instrument": {
        "piano",
        "guitar",
        "violin",
        "flute",
        "trumpet",
        "drums",
        "cello",
        "saxophone",
        "harp",
        "keyboard",
        "clarinet",
    },
}
QUESTIONS = (
    (
        "home",
        r"where do i (?:currently |now )?(?:live|reside)|(?:what|which) city do i live in|where is my (?:home|residence)|what is my (?:home )?city",
    ),
    (
        "study",
        r"(?:what|which)(?: subject| course| topic)? (?:am i (?:currently )?(?:studying|learning)|do i (?:study|learn))",
    ),
    ("birthplace", r"where was i born|what is my birthplace"),
    ("name", r"what(?: is|'s) my name|who am i"),
    ("goal", r"what do i want to become|what is my career goal"),
    ("school", r"(?:which|what) (?:school|university|college) do i attend"),
    ("job", r"where (?:is my job|do i work)"),
)
STATEMENTS = (
    (
        "home",
        r"i (?:now |currently )?(?:live in|reside in|moved to|relocated to) (.+)|my (?:home )?city is (.+)",
    ),
    (
        "study",
        r"i(?: am|'m)? (?:(?:also|now|currently) )?(?:study|studying|learning|learn) (.+)",
    ),
    ("birthplace", r"i was born in (.+)|my birthplace is (.+)"),
    ("goal", r"i want to become (.+)"),
    ("school", r"i attend (.+)"),
    ("job", r"i work (?:at|for) (.+)"),
)


def slot(query):
    q = normal(query)
    for kind, pattern in QUESTIONS:
        if re.fullmatch(pattern, q):
            return kind
    # Device names and relatives are distinct owners of their attributes.
    match = re.fullmatch(
        r"(?:which|what) (?:operating system|os) (?:is on|does) my (\w+)(?: run| use)?",
        q,
    )
    if match:
        return "os:" + match[1]
    match = re.fullmatch(
        r"(?:what|which) (?:is )?(?:the )?subject of my (next|upcoming) (?:exam|test)",
        q,
    )
    if match:
        return "next exam"
    match = re.fullmatch(r"(?:which|what) (sport|instrument) do i (?:play|enjoy)", q)
    if match:
        return "play:" + match[1]
    match = re.fullmatch(
        r"what(?: is|'s) (?:the )?name of my (.+)|what is my (.+) called", q
    )
    if match:
        return (match[1] or match[2]) + "'s name"
    match = re.fullmatch(r"(?:what|who)(?: is|'s) my (.+)", q)
    if match:
        return match[1].replace("upcoming ", "next ")
    match = re.fullmatch(r"(?:what|which) (color|brand|model) is my (.+)", q)
    if match:
        return match[2] + "'s " + match[1]
    return None


def attributes(text):
    if not safe(text.replace("’", "'")) or re.search(
        r"\b(?:last year|ago|yesterday|in (?:19|20)\d{2}|until|formerly|but|and|or)\b",
        text,
        re.IGNORECASE,
    ):
        return
    line = normal(text)
    for kind, pattern in STATEMENTS:
        match = re.fullmatch(pattern, line)
        if match:
            yield kind, next(part for part in match.groups() if part is not None)
            return
    match = re.fullmatch(r"my (\w+) (?:runs|uses) (.+)", line)
    if match:
        device, value = match.groups()
        if re.match(
            r"(?:android|ios|linux|windows|macos|ubuntu|fedora|debian|chromeos|arch|mint|freebsd)\b",
            value,
        ):
            yield "os:" + device, value
            if device in {"laptop", "desktop", "pc"}:
                yield "os:computer", value
        return
    match = re.fullmatch(r"my (.+?) is (.+)", line)
    if match:
        subject, value = match.groups()
        if value.startswith(("called ", "named ")):
            subject += "'s name"
            value = value.split(" ", 1)[1]
        yield subject, value
        if subject.endswith("'s name") and subject[:-7] in PETS:
            yield "pet's name", value
        if subject in {"favorite sport", "favorite instrument"}:
            yield "enjoy:" + subject.split()[1], value
        return
    match = re.fullmatch(r"i play (?:the )?(.+?)(?: on weekends| every day)?", line)
    if match:
        for kind, members in CATEGORIES.items():
            if match[1] in members:
                yield "play:" + kind, match[1]


def facts(rows):
    by_slot = defaultdict(list)
    for index, row in enumerate(rows):
        for key, value in attributes(row["text"]):
            by_slot[key].append((index, value))
    return dict(by_slot)


def select(query, by_slot):
    key = slot(query)
    hits = by_slot.get(key, [])
    if key and key.startswith("play:") and normal(query).endswith("enjoy"):
        hits = hits + by_slot.get(key.replace("play:", "enjoy:"), [])
    # Two incompatible answers cannot be settled by embedding distance or age.
    if len({value for _, value in hits}) != 1:
        return []
    return hits


def verify(query, answer, context):
    """Gate a generated short answer using only its own retrieved context."""
    lines = [line.removeprefix("- ") for line in context.splitlines()]
    candidates = select(query, facts([{"text": line} for line in lines]))
    for i, value in candidates:
        if normal(answer) in {value, normal(lines[i])}:
            return answer
    return "UNKNOWN"


# For less structured questions require a shared concept and reject common
# mismatches of owner, time and question type. Search remains unrestricted.
def compatible(query, hit, words):
    from .neural import pair_score

    text = hit["text"]
    if not safe(text) or hit["score"] < 0.30:
        return False
    q = normal(query)
    t = normal(text)
    if re.search(
        r"\b(?:live|lives|reside|resides|moved|move|studies|studying|learning)\b", q
    ):
        return False
    if q.startswith(
        (
            "is ",
            "do ",
            "did ",
            "does ",
            "are ",
            "was ",
            "were ",
            "can ",
            "have ",
            "has ",
        )
    ):
        return False
    if (
        re.search(r"\b(?:i|me|my)\b", q)
        and t.startswith("my ")
        and "'s " in t
        and "'s " not in q
    ):
        return False
    # Possessive and time-specific questions require an explicit fact.
    if re.search(
        r"\b(?:whose|why|year|age|born|birthday|date|taught|teach|name|named|called|favorite|color|formerly|previously|old|last|past|before|after|his|her|their|your|our|[\w]+'s)\b",
        q,
    ):
        return False
    if q.startswith("when ") and not re.search(
        r"\b(?:on|at|before|after|every|during|morning|evening|night|\d{4})\b", t
    ):
        return False
    if q.startswith("who ") and not re.search(
        r"\b(?:by|made|manufactured|created|wrote|built)\b", t
    ):
        return False
    if re.search(r"\b(?:i|me|my)\b", q) and not t.startswith(
        ("i ", "i'm ", "my ", "i've ")
    ):
        return False

    # A ranker is evidence of relevance, not proof. Use it only for
    # paraphrases that have no meaningful shared word.
    def concepts(line):
        terms = words(line)
        for term in list(terms):
            if term.endswith("ing") and len(term) > 5:
                stem = term[:-3]
                terms.update((stem, stem + "e"))
                if stem[-1] == stem[-2]:
                    terms.add(stem[:-1])
        return terms

    overlap = concepts(q) & concepts(t) - {
        "s",
        "does",
        "use",
        "like",
        "have",
        "am",
        "can",
        "own",
        "kind",
        "play",
        "prefer",
        "enjoy",
        "go",
        "want",
        "get",
        "know",
    }
    if overlap:
        return True
    if q.startswith("how do i commute"):
        return bool(
            re.search(
                r"\b(?:commute|drive|walk|cycle|bus|train|bicycle|subway|metro|tram|carpool)\b",
                t,
            )
        )
    if re.search(r"\b(?:database|datastore)\b", q):
        return bool(
            re.search(
                r"\b(?:postgresql|postgres|sqlite|redis|mongodb|mysql|mariadb|cassandra|dynamodb)\b",
                t,
            )
        )
    return hit["score"] >= 0.40 and pair_score(query, text) >= 0.45
