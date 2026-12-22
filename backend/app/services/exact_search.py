from bisect import bisect_right
from app.services.highlights import highlights
import re
import unicodedata


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def exact_matches(pages, query):
    phrase = normalize(query)
    left = r"(?<!\w)" if re.match(r"\w", phrase[0]) else ""
    right = r"(?!\w)" if re.match(r"\w", phrase[-1]) else ""
    pattern = re.compile(left + re.escape(phrase) + right, re.IGNORECASE)
    for number, page in enumerate(pages, start=1):
        tokens = [normalize(w[4]) for w in page.words]
        text = " ".join(tokens)
        offsets = []
        position = 0
        for token in tokens:
            offsets.append(position)
            position += len(token) + 1
        for match in pattern.finditer(text):
            first = bisect_right(offsets, match.start()) - 1
            last = bisect_right(offsets, match.end() - 1)
            yield number, first, last, text, match


def find_exact(pages, query: str, limit: int, offset: int = 0):
    hits = []
    total = 0
    for number, first, last, text, match in exact_matches(pages, query):
        total += 1
        if total > offset and len(hits) < limit:
            start = max(0, match.start() - 80)
            end = match.end() + 80
            hits.append(dict(page=number, match=match.group(), snippet=text[start:end],
                             match_offset=match.start() - start,
                             boxes=highlights(pages[number-1], first, last)))
    return total, hits


def topic_matches(pages, query):
    # Prefer likely headings and show at most one citation per page.
    best = {}
    total = 0
    for number, first, last, _, match in exact_matches(pages, query):
        total += 1
        rank = (not match.group().isupper(), first, number)
        if number not in best or rank < best[number][0]:
            best[number] = (rank, number, first, last)
    return total, len(best), list(best.values())[:25]
