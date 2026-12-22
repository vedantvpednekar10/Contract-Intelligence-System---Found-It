from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.search import SearchQuery, search
from app.services import answer_engine
from app.session import manager

router = APIRouter()


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=256, examples=["When is rent due?"])


class Citation(BaseModel):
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
    key, model = answer_engine.settings()
    query = SearchQuery(query=body.question, mode="hybrid", rerank=True, limit=5)
    ranked = await search(query, request, response)
    passages = ranked.results
    fallback = Answer(generation=ranked.generation, citations=[],
                      answer="I couldn't find enough evidence in this document.")
    if not passages:
        return fallback
    draft = await answer_engine.generate(body.question, passages, key, model)
    manager.expire()
    if manager.sessions.get(cookie) is not session or session.generation != ranked.generation:
        raise HTTPException(409, "Document changed during answer generation")
    ids = list(dict.fromkeys(draft.source_ids))
    if not draft.answer or not ids or any(i < 1 or i > len(passages) for i in ids):
        return fallback
    citations = [Citation(source_id=i, page=passages[i-1].page,
                          snippet=passages[i-1].snippet) for i in ids]
    return Answer(generation=ranked.generation, answer=draft.answer, citations=citations)
