from asyncio import to_thread
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.services.exact_search import find_exact
from app.session import manager

router = APIRouter()


class SearchQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    mode: Literal["exact", "semantic", "hybrid"] = "exact"
    rerank: bool = False
    query: str = Field(min_length=1, max_length=256, examples=["chess"])
    limit: int = Field(default=10, ge=1, le=100)


class Hit(BaseModel):
    page: int
    match: str
    snippet: str


class SearchResults(BaseModel):
    filename: str
    generation: int
    total_matches: int
    results: list[Hit]


class Passage(BaseModel):
    word_start: int | None = Field(default=None, exclude=True)
    page: int
    snippet: str
    score: float


class RankedResults(BaseModel):
    reranked: bool = False
    mode: Literal["semantic", "hybrid"] = "semantic"
    filename: str
    generation: int
    results: list[Passage]


@router.post("/api/search", responses={
    404: {"description": "No active document"},
    409: {"description": "Document changed during search"},
})
async def search(body: SearchQuery, request: Request, response: Response) -> SearchResults | RankedResults:
    """Find whole words or literal phrases, ignoring case and whitespace differences.

    Set mode to semantic for passages ranked by cosine similarity (no cutoff).
    Hybrid combines BM25 and semantic ranks. Its score is a reciprocal rank sum.
    Set rerank=true with hybrid for cross-encoder scores (higher is better).
    Exact search returns non-overlapping matches in PDF order with one-based page numbers.
    The limit applies to returned snippets only. Phrases cannot span pages.
    """
    if body.rerank and body.mode != "hybrid":
        raise HTTPException(422, "Reranking requires hybrid mode")
    manager.expire()
    key = request.cookies.get("doc_session")
    session = manager.sessions.get(key)
    if not session or not session.pages:
        raise HTTPException(404, "No active document")
    generation = session.generation

    def check():
        manager.expire()
        if manager.sessions.get(key) is not session or session.generation != generation:
            raise HTTPException(409, "Document changed during search")

    response.headers["Cache-Control"] = "no-store"
    if body.mode in ("semantic", "hybrid"):
        encoder = request.app.state.encoder
        if encoder is None:
            raise HTTPException(503, "Install the BGE model and restart the backend")
        ranker = request.app.state.reranker
        if body.rerank and ranker is None:
            raise HTTPException(503, "Install the reranker and restart the backend")
        candidates = max(30, body.limit) if body.rerank else body.limit
        results = await encoder.search(session, body.query, candidates, check,
                                       hybrid=body.mode == "hybrid")
        if body.rerank:
            results = await ranker.rank(body.query, results, body.limit, check)
        return RankedResults(mode=body.mode, reranked=body.rerank,
                             filename=session.filename, generation=generation, results=results)

    total, hits = await to_thread(find_exact, session.pages, body.query, body.limit)
    check()
    return SearchResults(filename=session.filename, generation=generation,
                         total_matches=total, results=hits)
