"""Page-local clause boundaries and conservative query expansion."""
import re

ALIASES = [
    ("annual leave", "paid holiday", "paid vacation"),
    ("resignation", "quitting", "leaving the company"),
    ("probation", "trial period", "probationary period"),
    ("confidentiality", "non-disclosure", "keeping information secret"),
    ("refund", "money back", "reimbursement"),
    ("termination", "ending the agreement", "cancel the contract"),
    ("remuneration", "salary", "compensation"),
    ("liquidated damages", "agreed damages"),
    ("renewal", "extend the contract"),
    ("expiry", "expiration"),
    ("notice period", "advance warning"),
    ("non-compete", "work for a competitor"),
]


def expand(text):
    extra = []
    for group in ALIASES:
        if any(re.search(r"\b" + re.escape(term) + r"s?\b", text, re.I) for term in group):
            extra.extend(term for term in group if term not in text.lower())
    return text + (" " + " ".join(extra) if extra else "")


def boundaries(words):
    """Exclusive endpoints. Keep abbreviations and decimal clause numbers intact."""
    for i, word in enumerate(words[:-1], 1):
        tail = word.rstrip('"\u201d\u2019)')
        if tail.endswith(("?", "!")) or (
            tail.endswith(".") and not re.fullmatch(r"(?:[a-z]|[a-z.]{1,5}\.[a-z]|mr|ms|dr|no|sec|art|e\.g|i\.e|[0-9.]+)\.", tail, re.I)
        ):
            yield i
    if words:
        yield len(words)


def windows(page):
    words = [w[4] for w in page.words]
    stops = set(boundaries(words))
    starts = {i for i in range(1, len(words))
              if page.words[i][7] == 0 and (
                  re.fullmatch(r"\d+(?:\.\d+)+\.?|\([a-z0-9]+\)", words[i], re.I)
                  or words[i].lower() in {"article", "section", "clause"}
                  or (page.words[i][5] != page.words[i-1][5] and
                      abs(page.words[i][0]-page.words[i-1][2]) > page.width * .35 and
                      page.words[i][1] < page.words[i-1][1] - 12))}
    start = 0
    while start < len(words):
        cap = min(len(words), start+100)
        end = next((n for n in range(start+1,cap) if n in starts), cap)
        if end == cap and cap < len(words):
            end = next((n for n in range(cap,start+49,-1) if n in stops), cap)
        yield words[start:end], start
        if end == len(words):
            break
        start = end if end in stops or end in starts else end-20
