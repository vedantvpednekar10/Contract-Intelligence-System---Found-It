"""Fetch optional local verification and OCR assets. No user data is sent."""
from pathlib import Path
from hashlib import sha256
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent / "models"
NLI = "https://huggingface.co/Xenova/nli-deberta-v3-xsmall/resolve/2a4f614a701367a02d51389039afc998faeda637/"
ASSETS = [
    ("tessdata/eng.traineddata", "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata",
     "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    ("nli/model_quantized.onnx", NLI + "onnx/model_quantized.onnx",
     "3fac2500c45c75af42c7711de0d1b93d59577456100208be0dc1f9e8811946b6"),
    ("nli/tokenizer.json", NLI + "tokenizer.json",
     "a86f883318afa11c8c10466f1bf4efaeb6ded28a52cbe57217a8fa0d0a2a87df"),
]
for name, url, digest in ASSETS:
    path = ROOT / name
    if path.exists() and sha256(path.read_bytes()).hexdigest() == digest:
        continue
    path.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(url, timeout=180) as response:
        content = response.read()
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {name}")
    path.write_bytes(content)
