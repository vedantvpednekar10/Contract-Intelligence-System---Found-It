"""Balanced retrieval for comparisons and two independently phrased questions."""
from itertools import zip_longest
import re

from app.services.evidence import concepts, numbers

QUESTION = r"(?:what|which|when|where|why|who|how|can|does|is|are|should|will)\b"


def parts(question):
    text = question.strip().rstrip("?.")
    comparison = re.fullmatch(
        r"(?:compare|contrast|(?:what (?:is|are) )?(?:the )?differences? between)\s+"
        r"(.+?)\s+(?:and|with|versus|vs\.?)\s+(.+)", text, re.I)
    if comparison:
        pair = comparison.groups()
    else:
        pair = re.split(r"(?:\?\s+(?:and\s+)?|,?\s+and\s+)(?=" + QUESTION + ")",
                        text, flags=re.I)
    if len(pair) != 2 or not all(p.strip() for p in pair):
        return ()
    return tuple(p.strip() for p in pair)


def balanced(groups):
    # Keep the first result for each part, then prefer fresh pages over repeats.
    first, fresh, repeats = [], [], []
    pages, seen = set(), set()
    for rank, row in enumerate(zip_longest(*groups)):
        for hit in row:
            if hit is None:
                continue
            key = (hit.page, hit.word_start, hit.snippet)
            if key in seen:
                continue
            seen.add(key)
            bucket = first if rank == 0 else repeats if hit.page in pages else fresh
            bucket.append(hit)
            pages.add(hit.page)
    return (first + fresh + repeats)[:5]


def missing_parts(pair, spans):
    if not pair:
        return []
    terms = [concepts(p) - {"compare", "difference", "say", "explain", "describe",
                            "author", "document", "book", "please"} for p in pair]
    missing = []
    for i, part in enumerate(pair):
        distinctive = terms[i] - terms[1-i]
        ids = numbers(part)
        def matches(span):
            words = concepts(span.text)
            if re.search(r"\b\d{4}\b", span.text):
                words.add("year")
            return ids <= numbers(span.text) and (not distinctive or distinctive & words)
        if not any(matches(s) for s in spans):
            missing.append(i + 1)
    return missing
