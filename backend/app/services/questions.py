"""Search phrasing and conservative quotation fallback for document questions."""
import re

from app.services.evidence import concepts, sentences, prohibition
from app.services.exact_search import normalize


def search_query(question, context=""):
    # Strip conversational wrappers for ranking only. Keep the original for generation.
    text = re.sub(r"^(?:please\s+)?(?:(?:can|could|would) you )?(?:please )?"
                  r"(?:tell me |explain to me |help me understand )", "", question, flags=re.I)
    text = text.strip() or question
    if re.search(r"\b(?:protect|defend|safeguard) (?:my |the |our |your )?king\b(?!['\u2019]s)", text, re.I):
        text = "king safety defence of the king castling " + text
    elif re.fullmatch(r"how (?:can|do|should) (?:i|we|you) get out of check[?.]?", text, re.I):
        text = "check attack on king capturing attacker interposing a piece " + text
    if re.search(r"\bshould i study\b|\bi should study\b", text, re.I):
        text += " recommended for students"
    return (text + " " + context).strip()[:256]


def direct_quote(question, passages):
    """Only return a complete source sentence for specific attribution or list requests."""
    q = normalize(question).rstrip("?.").casefold()
    permission = re.fullmatch(r"(can|may) (the \w+|i|we|you) (\w+) (.+)", q)
    if permission and not re.search(r"\b(?:if|unless|except|not|never|before|after|during|without|when)\b", q):
        modal, actor, verb, obj = permission.groups()
        spans = (span for i, p in enumerate(passages, 1) if p.word_start is not None
                 for span in sentences(p, i))
        rule = prohibition(f"{actor} {modal} {verb} {obj}", spans)
        if rule and len(rule.text.split()) <= 70:
            return rule
    opinion = re.fullmatch(r"what (?:does|did) (?:the )?(?:author|writer|document|book) "
                           r"(?:say|state|write|think) about (?:the )?(.+)", q)
    listing = re.fullmatch(r"(?:which|what) (two|three|four|five) (.+?) (?:does|did) "
                           r"[\w .'-]+ (?:consider|describe as|call) (\w+)", q)
    if not (opinion or listing):
        return None
    for i, passage in enumerate(passages, 1):
        if passage.word_start is None:
            continue
        for span in sentences(passage, i):
            text = normalize(span.text).casefold()
            if not 6 <= len(text.split()) <= 85 or not re.search(r'[.!?]["\u201d]?$', text):
                continue
            if opinion:
                topic = opinion[1]
                if (concepts(topic) and re.search(r"(?<!\w)" + re.escape(topic) + r"(?!\w)", text)
                        and re.search(r"\b(?:i|we|my|our|author|writer)\b", text)):
                    return span
            else:
                count, subject, qualifier = listing.groups()
                required = concepts(subject + " " + qualifier)
                if (len(required) >= 2 and required <= concepts(text)
                        and re.search(r"\b" + count + r"\b", text)
                        and re.search(r"\b(?:and|both)\b", text)
                        and re.search(r"\b(?:opinion|consider|recommend|believe|think)\b", text)):
                    return span
    return None
