"""Recover context for references at the beginning of a PDF page."""
import re
from app.services.clauses import boundaries
from app.services.evidence import concepts, Span, sentences

REFERENCE = re.compile(r"\b(?:this|that|these|those|such)\s+([a-z]{4,})\b", re.I)


def expand_boundary(question, passages, pages):
    """Preserve source offsets and the five-passage limit. Only expand explicit references."""
    focus = concepts(question)
    for pos, hit in enumerate(passages[:2]):
        if hit.page <= 1 or hit.word_start is None or hit.word_start > 8:
            continue
        previous = [w[4] for w in pages[hit.page-2].words[-72:]]
        if not previous:
            continue
        text = " ".join(previous)
        for ref in REFERENCE.finditer(hit.snippet):
            term = ref[1].lower().removesuffix("s")
            if term not in focus or term not in concepts(text):
                continue
            pattern = re.compile(r"\b" + re.escape(term) + r"s?\b", re.I)
            positions = [i for i, word in enumerate(previous) if pattern.search(word)]
            if not positions:
                continue
            start = max((n for n in boundaries(previous) if n <= positions[-1]), default=0)
            source = pages[hit.page-2]
            neighbor = hit.model_copy(update=dict(
                page=hit.page-1, word_start=len(source.words)-len(previous)+start,
                snippet=" ".join(previous[start:]), boxes=[]))
            # Keep the two spans consecutive in reading order, without duplicating the same tail.
            ordered = [p for p in passages if not (
                p.page == neighbor.page and p.word_start is not None and
                p.word_start <= neighbor.word_start and
                p.word_start + len(p.snippet.split()) >= len(source.words))]
            ordered.insert(ordered.index(hit), neighbor)
            return ordered[:5], (neighbor, hit, ref.start())
    return passages, None


def linked_quotes(question, passages, link):
    """Show literal text for an explicit recommendation that continues across pages."""
    if not link or not re.search(r"\b(?:study|recommend|recommendation|suggest)\b", question, re.I):
        return []
    left, right, offset = link
    for span in sentences(right, passages.index(right)+1):
        if not span.start <= right.word_start + len(right.snippet[:offset].split()) < span.end:
            continue
        if not re.search(r"\b(?:should|recommend|must|suggest)\b", span.text, re.I):
            continue
        return [Span(passages.index(left)+1, left.page, left.word_start,
                     left.word_start+len(left.snippet.split()), left.snippet), span]
    return []


def quotation_intro(extracts):
    """Use an unambiguous capitalized name from the preceding source as a label."""
    left, right = extracts
    names = set()
    for reference in REFERENCE.finditer(right.text):
        noun = re.escape(reference[1].lower().removesuffix("s"))
        pattern = r"\b(?:[A-Z][\w'\u2019-]*\s+){1,4}(?i:" + noun + r"s?)\b"
        names.update(re.findall(pattern, left.text))
    if re.search(r"\b(?:not|never|avoid|against|unless|except|without|if|only|no)\b|n['\u2019]t\b",
                 right.text, re.I):
        return "Check the conditions in the source passages."
    if len(names) == 1:
        return f"Suggested study topic from the document: {names.pop()}."
    return "The document discusses this across two pages."
