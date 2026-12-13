"""One-time download. The engine itself never downloads weights."""

import hashlib
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent / "models"
BASE = "https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/"
FILES = {
    "model.onnx": (
        "onnx/model_quantized.onnx",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
    ),
}

# Freeze both repository revisions and content hashes for reproducible scoring.
RANK = "https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/resolve/a09144355adeed5f58c8ed011d209bf8ee5a1fec/"
FLAN = "https://huggingface.co/Xenova/flan-t5-small/resolve/311454e83bc784267fd7eef5940ee854144abbec/"
FILES.update(
    {
        "rank-tokenizer.json": (
            RANK + "tokenizer.json",
            "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        ),
        "ranker.onnx": (
            RANK + "onnx/model_quantized.onnx",
            "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe",
        ),
        "flan-tokenizer.json": (
            FLAN + "tokenizer.json",
            "d7af4599a1914d04aaf44839418757f40ccca4c78033edeba369484978378335",
        ),
        "flan-encoder.onnx": (
            FLAN + "onnx/encoder_model_quantized.onnx",
            "968ce399b8dcdfd4c36833db51e9f78f327f7272ee9e2777fc2b3c8693208e90",
        ),
        "flan-decoder.onnx": (
            FLAN + "onnx/decoder_model_quantized.onnx",
            "7f090cbd1281a9c896a070b424ceb18df45da6e78d16895a14c72387708db216",
        ),
    }
)

if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    for name, (remote, digest) in FILES.items():
        path = ROOT / name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            with urlopen(
                remote if remote.startswith("https://") else BASE + remote, timeout=120
            ) as response:
                content = response.read()
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f"Checksum failed for {name}")
            path.write_bytes(content)
        print("Verified", name)
