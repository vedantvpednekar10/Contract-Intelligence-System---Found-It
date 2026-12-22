"""Choose minimal source spans and reject unsupported generated claims."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from app.services.clauses import boundaries, expand
from app.services.hybrid_search import terms

ROOT = Path(__file__).resolve().parents[2] / "models" / "nli"
GENERIC = set("this that document contract agreement say says give tell me about does much many long "
              "there any price cost amount value time required standard state stated both which "
              "section clause under only per their your our its from these those between".split())


@dataclass(frozen=True)
class Span:
    source: int
    page: int
    start: int
    end: int
    text: str


def sentences(passage, source):
    words = passage.snippet.split(" ")
    start = 0
    for end in boundaries(words):
        yield Span(source, passage.page, passage.word_start + start, passage.word_start + end,
                   " ".join(words[start:end]))
        start = end


def concepts(text):
    return {w.rstrip("s") for w in terms(text) if w not in GENERIC and len(w)>2 and not w.isdigit()}


def numbers(text):
    cleaned = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower())
    return set(re.findall(r"\d+(?:\.\d+)?%?", cleaned))


def compatible(claim, evidence):
    if not numbers(claim) <= numbers(evidence):
        return False
    for number, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(day|week|month|year|hour|minute|usd|eur|gbp)s?\b",claim.lower()):
        if not re.search(r"(?<![\d.])"+re.escape(number)+r"\s*"+unit+r"s?\b",evidence.lower()):
            return False
    for symbol in "$£€":
        if symbol in claim and symbol not in evidence and {"$":"usd","£":"gbp","€":"eur"}[symbol] not in evidence.lower():
            return False
    if re.search(r"\b(?:maximum|minimum|at least|at most|up to)\b",claim,re.I) and not re.search(
            r"\b(?:maximum|minimum|at least|at most|up to|exceed|cap|limit)\b",evidence,re.I):
        return False
    return True


class Verifier:
    def __init__(self):
        self.tokenizer=Tokenizer.from_file(str(ROOT/"tokenizer.json")).compile()
        options=ort.SessionOptions()
        options.intra_op_num_threads=3
        self.net=ort.InferenceSession(str(ROOT/"model_quantized.onnx"), options,
                                      providers=["CPUExecutionProvider"])

    def score(self, evidence, claim):
        ids=self.tokenizer.encode(evidence).ids+self.tokenizer.encode(claim).ids[1:]
        if len(ids)>512:
            return 0.0
        ids=np.asarray([ids],dtype=np.int64)
        logits=self.net.run(["logits"],dict(input_ids=ids,attention_mask=np.ones_like(ids)))[0][0]
        weights=np.exp(logits-logits.max())
        return float(weights[1]/weights.sum())

    def verify(self, question, answer, passages, ids):
        spans=[s for i in ids for s in sentences(passages[i-1],i)]
        subject=concepts(expand(question))
        selected=[]
        claims=[x.strip(" -*") for x in re.split(r"(?<=[.!?;])\s+|\n+",answer) if x.strip(" -*")]
        if not claims or len(claims)>12:
            return []
        for claim in claims:
            focus=concepts(expand(claim))
            if not focus - {"day","week","month","hour","year","usd","eur","gbp"}:
                # Bare numbers are ambiguous even when the same value occurs in a passage.
                return []
            candidates=sorted(spans,key=lambda s: len(concepts(s.text)&focus),reverse=True)
            accepted=[]
            for s in candidates[:10]:
                if not compatible(claim,s.text):
                    continue
                if subject and not subject.intersection(concepts(s.text)):
                    continue
                if claim.casefold().rstrip(".") == s.text.casefold().rstrip("."):
                    accepted=[s]
                    break
                if self.score(s.text,claim)>=.72:
                    accepted=[s]
                    break
            if not accepted and len(candidates)>1:
                # A comparison may require two clauses. Avoid adding unrelated sentences.
                pair=[s for s in candidates if concepts(s.text)&focus and
                      (not numbers(claim) or numbers(s.text)&numbers(claim))][:2]
                if len(pair)==2:
                    context=" ".join(s.text for s in pair)
                    if (not subject or subject & concepts(context)) and compatible(claim,context) and self.score(context,claim)>=.8:
                        accepted=pair
            if not accepted:
                return []
            selected.extend(accepted)
        return list(dict.fromkeys(selected))


@lru_cache(maxsize=1)
def verifier():
    return Verifier()
