from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parent / "models" / "reranker"
root.mkdir(exist_ok=True, parents=True)
base = ("https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2/"
        "resolve/233902d25c440f23af6f7d6e94d2946bac0bee0a/")
for name, digest in {
    "onnx/model.onnx": "5d3e70fd0c9ff14b9b5169a51e957b7a9c74897afd0a35ce4bd318150c1d4d4a",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}.items():
    target = root / Path(name).name
    if target.exists() and sha256(target.read_bytes()).hexdigest() == digest:
        continue
    with urlopen(base + name, timeout=120) as response:
        data = response.read()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    target.write_bytes(data)
