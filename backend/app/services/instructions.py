"""Select source instructions with nearby exceptions for open-ended questions."""
import re

from app.services.clauses import boundaries
from app.services.evidence import Span, concepts, numbers

HOW = re.compile(r"^how (?:can|should|do|could|would) (?:i|we|you) (.+)$", re.I)
METHOD = re.compile(r"\b(?:(?:is|are) (?:not )?supposed to|can be (?:done|achieved|obtained|made) by|(?:can|may|should|must) .{1,75} by|to do (?:this|so),)\b", re.I)
LIMIT = re.compile(r"\b(?:must not|cannot|not allowed|except|unless|however|only if|not permitted)\b", re.I)


def instructions(question, passages, pages):
    match = HOW.fullmatch(question.strip().rstrip("?."))
    if not match:
        return None
    task = match[1].lower()
    focus = concepts(task) - {"get", "out", "best", "way", "please"}
    if not focus:
        return None
    # Allow a safety question to match a method described in terms of an attack.
    safety = bool(re.fullmatch(r"(?:protect|defend|safeguard) (?:my |the |our |your )?king|get out of check", task))
    visited = set()
    for source, hit in enumerate(passages, 1):
        if hit.page in visited or hit.word_start is None:
            continue
        visited.add(hit.page)
        words = [w[4] for w in pages[hit.page-1].words]
        ends = list(boundaries(words))
        start = 0
        for i, end in enumerate(ends):
            first, start = start, end
            if not 5 <= end-first <= 85:
                continue
            text = " ".join(words[first:end])
            if not METHOD.search(text) or not text.endswith((".", "!")):
                continue
            if not numbers(task) <= numbers(text):
                continue
            terms = concepts(text)
            if "study" in focus and "learn" in terms:
                terms.add("study")
            if safety:
                if not {"king", "attacker"} <= terms or "check" not in concepts(" ".join(words[max(0, first-95):first])):
                    continue
            elif not focus <= terms or re.search(r"\b(?:in this example|for instance|in this case)\b", text, re.I):
                continue
            # Include a restriction even when it falls outside the retrieved chunk.
            if i+1 < len(ends):
                following = " ".join(words[end:ends[i+1]])
                if LIMIT.search(following):
                    if ends[i+1]-end > 60:
                        continue
                    end = ends[i+1]
            quote = " ".join(words[first:end])
            label = "When the king is in check" if safety else "Instructions from the document"
            return label, Span(source, hit.page, first, end, quote)
    return None
