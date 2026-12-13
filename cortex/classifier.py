"""An optional nearest-example classifier using the existing MiniLM encoder."""

from functools import cached_property

import numpy as np

# Each example is a point in the embedding space. Include distractors so the
# nearest class can also mean "skip this sentence". No training loop is needed.
EXAMPLES = {
    "home": ["I relocated to London.", "My apartment is in Mumbai.", "I live in Pune."],
    "study": [
        "I am enrolled in a mathematics course.",
        "I study computer science.",
        "I'm learning to code.",
    ],
    "work": [
        "I am employed as a designer.",
        "My job is in software development.",
        "I am building a robot.",
    ],
    "preference": [
        "I enjoy playing tennis.",
        "My favourite food is pasta.",
        "I prefer coding in Python.",
    ],
    "skip": [
        "I might move someday.",
        "I want to know something.",
        "Hello, how are you?",
        "Thanks for your help.",
        "Please remember this.",
        "I need help with a question.",
    ],
}


class Classifier:
    def __init__(self, encoder):
        self.encoder = encoder
        self.examples = [
            (label, text) for label, phrases in EXAMPLES.items() for text in phrases
        ]

    @cached_property
    def vectors(self):
        # Encode the fixed examples only when someone first selects this mode.
        return np.stack([self.encoder.encode(text) for _, text in self.examples])

    def predict(self, text):
        # One dot product per example. All our vectors have unit length.
        scores = self.vectors @ self.encoder.encode(text)
        best = int(np.argmax(scores))
        label, example = self.examples[best]
        return {
            "label": label,
            "example": example,
            "similarity": round(float(scores[best]), 4),
        }

    def suggest(self, text):
        # Scope this experiment to first-person statements. Similarity alone
        # cannot tell whether a statement is true, hypothetical or negated.
        if not text.casefold().startswith(("i ", "i'", "i’", "my ")):
            return None
        guess = self.predict(text)
        if guess["label"] == "skip" or guess["similarity"] < 0.50:
            return None
        return guess
