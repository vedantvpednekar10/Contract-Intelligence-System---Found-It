from bisect import bisect_right
from app.services.highlights import highlights
import re
import unicodedata


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def find_exact(pages, query: str, limit: int, offset: int = 0):
    phrase = normalize(query)
    left = r"(?<!\w)" if re.match(r"\w", phrase[0]) else ""
    right = r"(?!\w)" if re.match(r"\w", phrase[-1]) else ""
    pattern = re.compile(left + re.escape(phrase) + right, re.IGNORECASE)
    hits = []
    total = 0
    for number, page in enumerate(pages, start=1):
        tokens = [normalize(w[4]) for w in page.words]
        text = " ".join(tokens)
        offsets = []
        position = 0
        for token in tokens:
            offsets.append(position)
            position += len(token) + 1
        for match in pattern.finditer(text):
            total += 1
            if total > offset and len(hits) < limit:
                start = max(0, match.start() - 80)
                end = match.end() + 80
                first = bisect_right(offsets, match.start()) - 1
                last = bisect_right(offsets, match.end() - 1)
                hits.append(dict(page=number, match=match.group(), snippet=text[start:end],
                                 match_offset=match.start() - start,
                                 boxes=highlights(page, first, last)))
    return total, hits
