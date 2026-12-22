import asyncio
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parents[2] / "models" / "reranker"


class Reranker:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json")).compile()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.model = ort.InferenceSession(str(ROOT / "model.onnx"), options,
                                          providers=["CPUExecutionProvider"])
        self.lock = asyncio.Lock()

    def score(self, query, hits):
        # BERT pairs use [CLS] query [SEP] passage [SEP].
        question = self.tokenizer.encode(query).ids
        sep = self.tokenizer.token_to_id("[SEP]")
        rows = []
        for hit in hits:
            passage = self.tokenizer.encode(hit["snippet"], add_special_tokens=False).ids
            rows.append(question + passage[:511-len(question)] + [sep])
        ids = np.zeros((len(rows), max(map(len, rows))), dtype=np.int64)
        mask = np.zeros_like(ids)
        segments = np.zeros_like(ids)
        for i, row in enumerate(rows):
            ids[i, :len(row)] = row
            mask[i, :len(row)] = 1
            segments[i, len(question):len(row)] = 1
        inputs = dict(input_ids=ids, attention_mask=mask, token_type_ids=segments)
        return self.model.run(["logits"], inputs)[0][:, 0].tolist()

    async def rank(self, query, hits, limit, check):
        ranked = []
        async with self.lock:
            for start in range(0, len(hits), 8):
                check()
                batch = hits[start:start+8]
                scores = await asyncio.to_thread(self.score, query, batch)
                ranked.extend(dict(hit, score=score) for hit, score in zip(batch, scores))
            check()
        return sorted(ranked, key=lambda hit: -hit["score"])[:limit]
