"""Local, lazy CPU models. Keep free-form generated text out of the database."""

from functools import lru_cache
from threading import RLock

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .encoder import MODELS

# Only one thread should allocate the large weights on a cold start.
LOAD = RLock()


@lru_cache(maxsize=3)
def session(name):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(
        str(MODELS / name), options, providers=["CPUExecutionProvider"]
    )


@lru_cache(maxsize=2)
def tokenizer(name):
    t = Tokenizer.from_file(str(MODELS / name))
    t.no_padding()
    t.enable_truncation(max_length=512)
    return t


def pair_score(query, text):
    """A cross-encoder can attend across the question and document boundary."""
    with LOAD:
        model = session("ranker.onnx")
        tok = tokenizer("rank-tokenizer.json")
    pair = tok.encode(query, text)
    inputs = {
        "input_ids": [pair.ids],
        "attention_mask": [pair.attention_mask],
        "token_type_ids": [pair.type_ids],
    }
    logit = model.run(
        ["logits"], {k: np.asarray(v, dtype=np.int64) for k, v in inputs.items()}
    )[0].item()
    return float(1 / (1 + np.exp(-np.clip(logit, -40, 40))))


def yes_score(prompt):
    """One constrained generation step. Compare the next-token logits for Yes and No."""
    with LOAD:
        encoder = session("flan-encoder.onnx")
        decoder = session("flan-decoder.onnx")
        tok = tokenizer("flan-tokenizer.json")
    tokens = tok.encode(prompt)
    mask = np.asarray([tokens.attention_mask], dtype=np.int64)
    hidden = encoder.run(
        ["last_hidden_state"],
        {"input_ids": np.asarray([tokens.ids], dtype=np.int64), "attention_mask": mask},
    )[0]
    logits = decoder.run(
        ["logits"],
        {
            "encoder_attention_mask": mask,
            "encoder_hidden_states": hidden,
            "input_ids": np.array([[0]], np.int64),
        },
    )[0][0, 0]
    # Combine capitalized and lowercase tokens. This margin is not calibrated.
    ids = [
        tok.encode(label, add_special_tokens=False).ids[0]
        for label in ("Yes", "yes", "No", "no")
    ]
    alternatives = logits[ids]
    weights = np.exp(alternatives - alternatives.max())
    return round(float(weights[:2].sum() / weights.sum()), 4)


def personal(text):
    return yes_score(
        f"{text} Based on this, can we conclude that the speaker has shared something about themselves?"
    )


def disagreement(previous, current):
    # Non-equivalence alone is NOT a contradiction. Consumers must also verify
    # that both statements describe a single-valued property of the same owner.
    return round(
        1 - yes_score(f"Are the following sentences equivalent? {previous} {current}"),
        4,
    )
