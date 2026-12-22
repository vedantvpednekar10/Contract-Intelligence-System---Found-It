from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parent / "models" / "bge"
root.mkdir(exist_ok=True, parents=True)
for name, digest in {
    "onnx/model_quantized.onnx": "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}.items():
    target = root / Path(name).name
    if target.exists() and sha256(target.read_bytes()).hexdigest() == digest:
        continue
    with urlopen("https://huggingface.co/Xenova/bge-small-en-v1.5/resolve/main/" + name,
                 timeout=120) as response:
        data = response.read()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected checksum for {name}")
    target.write_bytes(data)
