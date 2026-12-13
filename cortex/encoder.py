"""Convert a short sentence into a unit vector with 384 coordinates."""

from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODELS = Path(__file__).resolve().parents[1] / "models"


class Encoder:
    def __init__(self):
        ort.disable_telemetry_events()
        self.tokenizer = Tokenizer.from_file(str(MODELS / "tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(MODELS / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )

    def encode(self, text: str) -> np.ndarray:
        tokens = self.tokenizer.encode(text)
        if len(tokens.ids) > 256:
            raise ValueError(
                "Please split this into shorter sentences (256 tokens maximum)."
            )
        inputs = {
            "input_ids": np.array([tokens.ids], dtype=np.int64),
            "attention_mask": np.array([tokens.attention_mask], dtype=np.int64),
            "token_type_ids": np.array([tokens.type_ids], dtype=np.int64),
        }
        # One sentence per call, so there is no padding to exclude from the mean.
        hidden = self.model.run(None, inputs)[0]
        sentence = hidden[0].mean(axis=0)
        return sentence / np.linalg.norm(sentence)
