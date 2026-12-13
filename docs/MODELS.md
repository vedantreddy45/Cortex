# Model inventory

All three pretrained models use quantized ONNX weights on CPU. [setup_model.py](../setup_model.py) pins the download revisions and checks the SHA-256 of each file. Tokenizers are loaded from the corresponding model repository. Model files are outside the source release. Review the linked repositories for model terms and upstream documentation before redistributing weights.

| Model artifact | Purpose | Loaded |
|---|---|---|
| [all-MiniLM-L6-v2](https://huggingface.co/Xenova/all-MiniLM-L6-v2/tree/751bff37182d3f1213fa05d7196b954e230abad9) | 384-dimensional normalized sentence vectors | Engine startup |
| [FLAN-T5-small](https://huggingface.co/Xenova/flan-t5-small/tree/311454e83bc784267fd7eef5940ee854144abbec) | First-person quote selection and pairwise equivalence advice | First FLAN preview |
| [MS MARCO MiniLM L6](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2/tree/a09144355adeed5f58c8ed011d209bf8ee5a1fec) | Score question and note together | First advanced result set |

The base encoder rejects inputs above 256 tokens. The other two tokenizers truncate to 512 tokens. Keep notes short and check important claims. First inference includes session startup. Reusing cached sessions saves load time but consumes memory per process. The optional Ollama selector is separate and off by default.

No model weights are trained on notebook contents. Priority feedback changes arithmetic at query time. The models are fallible on personal questions, negation, unfamiliar phrases and non-English text. Quoting stored evidence lets readers inspect mistakes.

If setup reports a checksum mismatch, keep the verification in place. Check connectivity and download the pinned file again. If moving the checkout, recreate the virtual environment and update any absolute MCP launcher paths.
