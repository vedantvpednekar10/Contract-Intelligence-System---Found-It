from app.services.questions import direct_quote, search_query
from asyncio import to_thread
from app.services.evidence import RELATED_MIN_SCORE, related_sentences
from app.services.exact_search import topic_matches
from app.services.evidence import verifier, ROOT
from secrets import token_urlsafe

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.search import SearchQuery, retrieve
from app.services.instructions import instructions
from app.services import adjacent, answer_engine, multipart_chat
from app.session import manager

router = APIRouter()


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    previous_citation: str | None = Field(default=None, min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=256, examples=["When is rent due?"])


class Citation(BaseModel):
    id: str
    source_id: int
    page: int
    snippet: str


class Answer(BaseModel):
    generation: int
    answer: str
    citations: list[Citation]
    related: list[Citation] = Field(default_factory=list)


@router.post("/api/chat")
async def chat(body: Question, request: Request, response: Response) -> Answer:
    """Send the question and up to five locally ranked passages to Google Gemini."""
    response.headers["Cache-Control"] = "no-store"
    manager.expire()
    cookie = request.cookies.get("doc_session")
    session = manager.sessions.get(cookie)
    if not session or not session.pages:
        raise HTTPException(404, "No active document")
    if session.scan:
        raise HTTPException(409, "Scanned pages are still processing. Try again shortly.")
    if request.headers.get("if-match", session.version) != session.version:
        raise HTTPException(409, "Document changed. Refresh before asking.")
    tokens = body.question.lower().split()
    starters = {"who", "what", "when", "where", "why", "how", "which", "whose",
                "is", "does", "do", "can", "are", "did", "was", "will", "should",
                "explain", "describe", "compare", "summarize", "list", "find", "show"}
    pair = multipart_chat.parts(body.question)
    if (not pair and not body.previous_citation and len(tokens) <= 4 and "?" not in body.question
            and tokens[0] not in starters):
        generation = session.generation
        count, page_count, matches = await to_thread(topic_matches, session.pages, body.question)
        manager.expire()
        if manager.sessions.get(cookie) is not session or session.generation != generation:
            raise HTTPException(409, "Document changed during lookup")
        if matches:
            citations = []
            for i, (_, page, start, end) in enumerate(matches, 1):
                ref = token_urlsafe(18)
                session.citations[ref] = (page, start, end)
                quote = " ".join(w[4] for w in session.pages[page-1].words[start:end])
                citations.append(Citation(id=ref, source_id=i, page=page, snippet=quote))
            label = "match" if count == 1 else "matches"
            unit = "page" if page_count == 1 else "pages"
            message = f'Found {count} exact {label} for "{body.question}" on {page_count} {unit}.'
            if page_count > len(matches):
                message += " Showing the first 25 pages. Use Exact search for all matches."
            return Answer(generation=generation, answer=message, citations=citations)
    if not all((ROOT / name).is_file() for name in ("model_quantized.onnx", "tokenizer.json")):
        raise HTTPException(503, "Run download_evidence.py to install local citation verification")
    context = ""
    if body.previous_citation:
        span = session.citations.get(body.previous_citation)
        if not span:
            raise HTTPException(409, "Previous source unavailable. Start a new topic.")
        page, start, end = span
        words = session.pages[page - 1].words[start:end]
        context = " ".join(w[4] for w in words)[:320]
    key, model = answer_engine.settings()
    search_text = search_query(body.question, context)
    groups = []
    generation = session.generation
    for part in pair or (body.question,):
        query = SearchQuery(query=search_query(part, context), mode="hybrid", rerank=True, limit=5)
        ranked = await retrieve(query, request, response, chat=True)
        if manager.sessions.get(cookie) is not session or session.generation != generation:
            raise HTTPException(409, "Document changed during retrieval")
        groups.append(ranked.results)
    passages = multipart_chat.balanced(groups) if pair else groups[0]
    fallback = Answer(generation=ranked.generation, citations=[],
                      answer="I couldn't find enough evidence in this document.")
    if not passages:
        fallback.answer = "No searchable passages were found. Check the scan details."
        return fallback

    def publish(answer, spans):
        citations = []
        for span in dict.fromkeys(spans):
            ref = token_urlsafe(18)
            session.citations[ref] = (span.page, span.start, span.end)
            citations.append(Citation(id=ref, source_id=span.source, page=span.page, snippet=span.text))
        return Answer(generation=ranked.generation, answer=answer, citations=citations)

    if not pair and not context:
        method = instructions(body.question, passages, session.pages)
        if method:
            label, span = method
            return publish(f"{label} (page {span.page})\n{span.text}", [span])

    if not pair:
        passages, link = adjacent.expand_boundary(search_text, passages, session.pages)
        extracts = adjacent.linked_quotes(body.question, passages, link) if not context else []
        if extracts:
            text = "\n\n".join(f"Page {s.page}\n{s.text}" for s in extracts)
            return publish(adjacent.quotation_intro(extracts) + "\n\n" + text, extracts)

    questions = pair or (body.question,)
    quotes = {}
    for index, part in enumerate(questions):
        quote = direct_quote(part, passages) if not context else None
        if quote:
            words = session.pages[quote.page - 1].words[quote.start:quote.end]
            if " ".join(w[4] for w in words) == quote.text:
                quotes[index] = quote

    def combine(text="", spans=()):
        blocks, ordered = [], []
        for index in range(len(questions)):
            if index in quotes:
                quote = quotes[index]
                blocks.append(f'From the document (page {quote.page})\n"{quote.text}"')
                ordered.append(quote)
            else:
                blocks.append(text or f"I couldn't verify part {index + 1}.")
                ordered.extend(spans)
        return publish("\n\n".join(blocks), ordered)

    if len(quotes) == len(questions):
        return combine()
    prompt = questions[1 - next(iter(quotes))] if quotes else body.question
    if quotes:
        search_text = search_query(prompt)

    async def show_related(reason):
        if quotes:
            return combine()
        def check():
            manager.expire()
            if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
                raise HTTPException(409, "Document changed during passage lookup")

        candidates = related_sentences(prompt, passages)
        fallback.answer = reason
        if not candidates:
            return fallback
        hits = [{"snippet": span.text, "span": span} for span in candidates]
        results = await request.app.state.reranker.rank(prompt, hits, len(hits), check)
        check()
        seen = set()
        for result in results:
            span = result["span"]
            if result["score"] < RELATED_MIN_SCORE or span.page in seen:
                continue
            seen.add(span.page)
            ref = token_urlsafe(18)
            session.citations[ref] = (span.page, span.start, span.end)
            fallback.related.append(Citation(id=ref, source_id=span.source,
                                             page=span.page, snippet=span.text))
            if len(seen) == 2:
                break
        return fallback
    options = {"previous_source": context} if context else {}
    draft = await answer_engine.generate(prompt, passages, key, model, **options)
    manager.expire()
    if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
        raise HTTPException(409, "Document changed during answer generation")
    ids = list(dict.fromkeys(draft.source_ids))
    if not draft.answer or not ids or any(i < 1 or i > len(passages) for i in ids):
        return await show_related("I couldn't get a direct answer from the retrieved passages.")
    if any(passages[i-1].word_start is None for i in ids):
        return fallback
    spans = await to_thread(lambda: verifier().verify(search_text, draft.answer, passages, ids))
    manager.expire()
    if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
        raise HTTPException(409, "Document changed during verification")
    if not spans:
        return await show_related("I couldn't verify the generated answer against the cited text.")
    if quotes:
        return combine(draft.answer, spans)
    missing = multipart_chat.missing_parts(pair, spans)
    if len(missing) == 2:
        return await show_related("I couldn't verify either part of the question.")
    answer = draft.answer
    if missing:
        answer += f"\n\nI couldn't confirm support for part {missing[0]} in the cited passages."
    return publish(answer, spans)
