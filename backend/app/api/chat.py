from asyncio import to_thread
from app.services.evidence import verifier, ROOT
from secrets import token_urlsafe

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.search import SearchQuery, retrieve
from app.services import answer_engine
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


@router.post("/api/chat")
async def chat(body: Question, request: Request, response: Response) -> Answer:
    """Send the question and up to five locally ranked passages to Google Gemini."""
    response.headers["Cache-Control"] = "no-store"
    manager.expire()
    cookie = request.cookies.get("doc_session")
    session = manager.sessions.get(cookie)
    if not session or not session.pages:
        raise HTTPException(404, "No active document")
    if request.headers.get("if-match", session.version) != session.version:
        raise HTTPException(409, "Document changed. Refresh before asking.")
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
    search_text = (body.question + " " + context)[:256].strip()
    query = SearchQuery(query=search_text, mode="hybrid", rerank=True, limit=5)
    ranked = await retrieve(query, request, response, chat=True)
    passages = ranked.results
    fallback = Answer(generation=ranked.generation, citations=[],
                      answer="I couldn't find enough evidence in this document.")
    if not passages:
        return fallback
    options = {"previous_source": context} if context else {}
    draft = await answer_engine.generate(body.question, passages, key, model, **options)
    manager.expire()
    if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
        raise HTTPException(409, "Document changed during answer generation")
    ids = list(dict.fromkeys(draft.source_ids))
    if not draft.answer or not ids or any(i < 1 or i > len(passages) for i in ids):
        return fallback
    if any(passages[i-1].word_start is None for i in ids):
        return fallback
    spans = await to_thread(lambda: verifier().verify(search_text, draft.answer, passages, ids))
    manager.expire()
    if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
        raise HTTPException(409, "Document changed during verification")
    if not spans:
        return fallback
    citations = []
    for span in spans:
        ref = token_urlsafe(18)
        session.citations[ref] = (span.page, span.start, span.end)
        citations.append(Citation(id=ref, source_id=span.source, page=span.page, snippet=span.text))
    return Answer(generation=ranked.generation, answer=draft.answer, citations=citations)
