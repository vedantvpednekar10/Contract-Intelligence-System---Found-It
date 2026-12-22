from asyncio import to_thread
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.services.exact_search import find_exact
from app.session import manager
from app.services.highlights import highlights

router = APIRouter()


class SearchQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    mode: Literal["exact", "semantic", "hybrid"] = "exact"
    rerank: bool = False
    query: str = Field(min_length=1, max_length=256, examples=["chess"])
    offset: int = Field(default=0, ge=0, description="Results to skip")
    limit: int = Field(default=10, ge=1, le=100)


class Hit(BaseModel):
    page: int
    match_offset: int
    boxes: list[tuple[float, float, float, float]]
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
    boxes: list[tuple[float, float, float, float]] = Field(default_factory=list)


class RankedResults(BaseModel):
    total_passages: int
    indexed_pages: int
    reranked: bool = False
    reranked_count: int = 0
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
    Set rerank=true with hybrid to rescore the first 30. Later scores use hybrid fusion.
    Exact search returns non-overlapping matches in PDF order with one-based page numbers.
    The limit applies to returned snippets only. Phrases cannot span pages.
    """
    return await retrieve(body, request, response)


async def retrieve(body: SearchQuery, request: Request, response: Response, *, chat=False):
    if body.rerank and body.mode != "hybrid":
        raise HTTPException(422, "Reranking requires hybrid mode")
    manager.expire()
    key = request.cookies.get("doc_session")
    session = manager.sessions.get(key)
    if not session or not session.pages:
        raise HTTPException(404, "No active document")
    if session.scan:
        raise HTTPException(409, "Scanned pages are still processing. Try again shortly.")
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
        cache = session.last_ranking
        key_fields = (body.mode, body.query, body.rerank)
        if not chat and cache and cache[0] == key_fields:
            results = cache[1]
        else:
            # Keep the hybrid tail available for browsing without rescoring it.
            results = await encoder.search(session, body.query, 30 if chat else None,
                                           check, hybrid=body.mode == "hybrid")
            if body.rerank:
                head = await ranker.rank(body.query, results[:30], 30, check)
                results = head + results[30:]
            check()
            if not chat:
                session.last_ranking = (key_fields, results)
        visible = []
        for hit in results[body.offset:body.offset + body.limit]:
            start = hit.get("word_start")
            if not chat and start is not None:
                page = session.pages[hit["page"] - 1]
                end = start + len(hit["snippet"].split(" "))
                hit = dict(hit, boxes=highlights(page, start, end))
            visible.append(hit)
        return RankedResults(mode=body.mode, reranked=body.rerank,
                             reranked_count=min(30, len(results)) if body.rerank else 0,
                             total_passages=len(results),
                             indexed_pages=len({hit["page"] for hit in results}),
                             filename=session.filename, generation=generation,
                             results=visible)

    total, hits = await to_thread(find_exact, session.pages, body.query, body.limit, body.offset)
    check()
    return SearchResults(filename=session.filename, generation=generation,
                         total_matches=total, results=hits)
