from pathlib import Path
import asyncio

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[2] / "models" / "bge"
PREFIX = "Represent this sentence for searching relevant passages: "


class Encoder:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json")).compile()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.model = ort.InferenceSession(str(ROOT / "model_quantized.onnx"), options,
                                          providers=["CPUExecutionProvider"])
        self.lock = asyncio.Lock()

    def encode(self, texts):
        rows = [self.tokenizer.encode(text).ids for text in texts]
        ids = np.zeros((len(rows), max(map(len, rows))), dtype=np.int64)
        mask = np.zeros_like(ids)
        for i, row in enumerate(rows):
            ids[i, :len(row)] = row
            mask[i, :len(row)] = 1
        output = self.model.run(None, dict(input_ids=ids, attention_mask=mask,
                                           token_type_ids=np.zeros_like(ids)))[0]
        vectors = output[:, 0, :]
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)

    def passages(self, pages):
        def split(text):
            if len(self.tokenizer.encode(text).ids) <= 512:
                yield text
            else:
                mid = len(text) // 2
                yield from split(text[:mid])
                yield from split(text[mid:])

        passages = []
        for page, content in enumerate(pages, 1):
            words = content.text.split()
            for start in range(0, len(words), 80):
                text = " ".join(words[start:start+100])
                passages.extend((page, part) for part in split(text))
                if start + 100 >= len(words):
                    break
        return passages

    async def search(self, session, query, limit, check):
        async with self.lock:
            check()
            if session.index is None:
                passages = await asyncio.to_thread(self.passages, session.pages)
                batches = []
                for start in range(0, len(passages), 12):
                    check()
                    texts = [text for _, text in passages[start:start+12]]
                    batches.append(await asyncio.to_thread(self.encode, texts))
                check()
                session.index = (passages, np.vstack(batches) if batches else None)
            passages, vectors = session.index
            if not passages:
                return []
            query_vector = await asyncio.to_thread(self.encode, [PREFIX + query])
            check()
            scores = vectors @ query_vector[0]
            return [dict(page=passages[i][0], snippet=passages[i][1], score=float(scores[i]))
                    for i in np.argsort(-scores, kind="stable")[:limit]]
