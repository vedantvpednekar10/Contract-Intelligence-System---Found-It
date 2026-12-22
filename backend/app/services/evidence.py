"""Choose minimal source spans and reject unsupported generated claims."""
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from itertools import combinations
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


# Raw MS MARCO reranker score, used only to suppress weak fallback suggestions.
RELATED_MIN_SCORE = -3.5
FILLER = {"other", "better", "should", "any", "also", "some", "please", "explain",
          "find", "show", "tell", "author", "book", "could", "would", "have", "has"}


def topic_words(text):
    text = re.sub(r"(?<=\w)[-\u2010\u2011](?=\w)", "", text)
    return concepts(text) - FILLER


def related_sentences(question, passages):
    """Filter against the user's words, without injected history or retrieval hints."""
    focus = topic_words(question)
    if not focus:
        return []
    # In "password for the club", matching the club alone is insufficient.
    target = topic_words(re.split(r"\s+(?:for|of|at|in|from|on)\s+", question, maxsplit=1, flags=re.I)[0])
    required = numbers(question)
    candidates = []
    seen = set()
    for i, passage in enumerate(passages, 1):
        if passage.word_start is None:
            continue
        for span in sentences(passage, i):
            words = span.text.split()
            if not 4 <= len(words) <= 80 or span.text.casefold() in seen:
                continue
            if sum(w.strip(".,:;!?").isalpha() and len(w)>2 for w in words) < 3:
                continue
            if not required <= numbers(span.text):
                continue
            available = topic_words(expand(span.text))
            overlap = available & focus
            if not overlap or len(overlap)*3 < len(focus):
                continue
            if target and not target.intersection(available):
                continue
            if len(target) > 1 and target != focus and not target <= available:
                continue
            seen.add(span.text.casefold())
            candidates.append((len(overlap), span))
    return [s for _, s in sorted(candidates, key=lambda item: -item[0])[:16]]


def split_claims(answer):
    # Keep abbreviated titles and numbered references attached to their subject.
    pieces = re.split(r"(?<!\bNo\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bSec\.)(?<!\bArt\.)(?<=[.!?;])[ \t]+|\n+", answer, flags=re.I)
    return [x.strip(" -*") for x in pieces if x.strip(" -*")]


CONDITION = re.compile(r"\b(if|unless|when|except|before|after|during|until|provided|without|with|only|under)\b")
MODAL = re.compile(r"^(.+?)\s+(can(?:not| not|'t)?|may(?: not)?|must(?: not)?)\s+(\w+)(.*)$")
VALUE = re.compile(r"\b\d+(?:\.\d+)?\b")


def canonical(text):
    text = re.sub(r"^(?:yes|no),\s*", "", text.casefold().strip(" .!?"))
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.replace("\u2019", "'"))


def prohibition(statement, spans):
    """Find a matching explicit ban, including gerunds such as park/parking."""
    match = MODAL.match(canonical(statement))
    if not match or match[2] not in {"can", "may", "must"}:
        return None
    actor, _, verb, tail = match.groups()
    objects = concepts(CONDITION.split(tail)[0]) - {"through", "across", "into", "over"}
    if len(objects) < 2:
        return None
    forms = {verb, verb + "ing", verb.removesuffix("e") + "ing"}
    for span in spans:
        source = canonical(span.text)
        rule = re.search(r"\b(\w+) (?:is|are) (?:not permitted|prohibited|forbidden|not allowed)\b", source)
        if not rule or rule[1] not in forms:
            continue
        if not objects <= concepts(source) or not numbers(tail) <= numbers(source):
            continue
        if actor not in {"you", "i", "we"} and not concepts(actor) <= concepts(source):
            continue
        if not re.search(r"\b(?:not|never|unless|except)\b", source[rule.end():]):
            return span
    return None


def opposing_claims(claims):
    """Compare permissions with matching subjects, actions and objects."""
    permissions = []
    for claim in claims:
        for part in re.split(r",?\s+(?:but|yet)\s+", canonical(claim)):
            match = MODAL.match(part)
            if match:
                permissions.append(match.groups())
    for (actor, modal, verb, tail), (other, second, action, rest) in combinations(permissions, 2):
        if (actor, verb) != (other, action):
            continue
        if modal.endswith(("not", "'t")) == second.endswith(("not", "'t")):
            continue
        if tail == rest:
            return True
        # An unconditional action can also be the condition of a prohibition.
        for obj, condition in ((tail, rest), (rest, tail)):
            obj = CONDITION.split(obj)[0]
            words = concepts(obj) - {"through", "across", "into", "over"}
            if (len(words) >= 2 and condition.startswith(" if ") and words <= concepts(condition)
                    and not re.search(r"\b(?:not|never)\b", condition)):
                return True
    return False


def conflicting_values(left, right):
    # Only compare a single scalar in otherwise identical factual statements.
    # Keep identifiers and dates in the subject intact.
    a, b = canonical(left), canonical(right)
    x, y = VALUE.findall(a), VALUE.findall(b)
    if len(x) != len(y) or not x or x[:-1] != y[:-1]:
        return False
    if VALUE.sub("#", a) != VALUE.sub("#", b):
        return False
    if re.search(r"\b(?:at least|at most|more than|less than|up to|before|after|within|by)\b", a):
        return False
    prefix = a[:list(VALUE.finditer(a))[-1].start()]
    if not re.search(r"\b(?:is|was|equals|costs|lasts|amounts to)\b", prefix):
        return False
    if re.search(r"\b(?:in|for|during|on|section|page|clause|no\.)\s*$", prefix):
        return False
    return Decimal(x[-1]) != Decimal(y[-1])


class Verifier:
    def __init__(self):
        self.tokenizer=Tokenizer.from_file(str(ROOT/"tokenizer.json")).compile()
        options=ort.SessionOptions()
        options.intra_op_num_threads=3
        self.net=ort.InferenceSession(str(ROOT/"model_quantized.onnx"), options,
                                      providers=["CPUExecutionProvider"])

    def probabilities(self, evidence, claim):
        ids=self.tokenizer.encode(evidence).ids+self.tokenizer.encode(claim).ids[1:]
        if len(ids)>512:
            return (0., 0., 1.)
        ids=np.asarray([ids],dtype=np.int64)
        logits=self.net.run(["logits"],dict(input_ids=ids,attention_mask=np.ones_like(ids)))[0][0]
        weights=np.exp(logits-logits.max())
        return weights / weights.sum()

    def score(self, evidence, claim):
        return float(self.probabilities(evidence, claim)[1])

    def conflict(self, claims):
        if opposing_claims(claims):
            return "opposing permissions"
        for a, b in combinations(claims, 2):
            if conflicting_values(a, b):
                return "conflicting values"
            # Avoid comparing separate dates, parties, or conditional exceptions.
            left, right = canonical(a), canonical(b)
            if numbers(left) != numbers(right) or CONDITION.search(left) or CONDITION.search(right):
                continue
            if left == right or not concepts(left) & concepts(right):
                continue
            if left.split()[:2] != right.split()[:2]:
                continue
            if (self.probabilities(a, b)[0] >= .95 and
                    self.probabilities(b, a)[0] >= .95):
                return "mutually contradictory statements"
        return None

    def verify(self, question, answer, passages, ids, *, trace=None):
        cited = [s for i in ids for s in sentences(passages[i-1], i)]
        others = [s for i, p in enumerate(passages, 1) if i not in ids and p.word_start is not None
                  for s in sentences(p, i)]
        subject=concepts(expand(question))
        selected=[]
        claims = split_claims(answer)
        if not claims or len(claims)>12:
            return []
        conflict = self.conflict(claims)
        if conflict:
            if trace is not None:
                trace.append(dict(decision=conflict))
            return []
        for claim in claims:
            ban = prohibition(claim, cited + others)
            if ban:
                if trace is not None:
                    trace.append(dict(decision="conflicting prohibition", page=ban.page))
                return []
            row = dict(claim=claim, incompatible=0, subject_misses=0, scores=[], decision="unsupported")
            if trace is not None:
                trace.append(row)
            # Remove conversational framing only when the full negative statement remains.
            statement = re.sub(r"^no,\s+(?=.+\b(?:cannot|not|never)\b)", "", claim, flags=re.I)
            if statement != claim:
                statement = statement[:1].upper() + statement[1:]
            focus=concepts(expand(statement))
            if not focus - {"day","week","month","hour","year","usd","eur","gbp"}:
                row["decision"] = "missing subject"
                # Bare numbers are ambiguous even when the same value occurs in a passage.
                return []
            def relevance(span):
                return len(concepts(span.text) & focus)

            candidates = sorted(cited, key=relevance, reverse=True)
            accepted = []
            for pool, threshold in ((candidates, .72), (others, .85)):
                if pool is others:
                    if len(focus) < 2:
                        continue
                    pool = sorted(others, key=relevance, reverse=True)
                for s in pool[:10]:
                    if not compatible(statement, s.text):
                        row["incompatible"] += 1
                        continue
                    if subject and not subject.intersection(concepts(s.text)):
                        row["subject_misses"] += 1
                        continue
                    if statement.casefold().rstrip(".") == s.text.casefold().rstrip("."):
                        accepted = [s]
                        break
                    score = self.score(s.text, statement)
                    if trace is not None:
                        row["scores"].append((s.page, round(score, 4), threshold))
                    if score >= threshold:
                        accepted = [s]
                        break
                if accepted:
                    row["source"] = accepted[0].source
                    break
            if not accepted and len(candidates)>1:
                # A comparison may require two clauses. Avoid adding unrelated sentences.
                pair=[s for s in candidates if concepts(s.text)&focus and
                      (not numbers(claim) or numbers(s.text)&numbers(claim))][:2]
                if len(pair)==2:
                    context=" ".join(s.text for s in pair)
                    if (not subject or subject & concepts(context)) and compatible(claim,context):
                        score = self.score(context, claim)
                        if trace is not None:
                            row["scores"].append(([s.page for s in pair], round(score, 4), .8))
                        if score >= .8:
                            accepted=pair
            if not accepted:
                return []
            row["decision"] = "supported"
            selected.extend(accepted)
        return list(dict.fromkeys(selected))


@lru_cache(maxsize=1)
def verifier():
    return Verifier()
