from asyncio import to_thread

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.services.exact_search import find_exact
from app.session import manager

router = APIRouter()


class SearchQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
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


@router.post("/api/search", responses={
    404: {"description": "No active document"},
    409: {"description": "Document changed during search"},
})
async def exact_search(body: SearchQuery, request: Request, response: Response) -> SearchResults:
    """Find whole words or literal phrases, ignoring case and whitespace differences.

    Returns non-overlapping matches in PDF order with one-based page numbers.
    The limit applies to returned snippets only. Phrases cannot span pages.
    """
    manager.expire()
    key = request.cookies.get("doc_session")
    session = manager.sessions.get(key)
    if not session or not session.pages:
        raise HTTPException(404, "No active document")
    generation = session.generation
    total, hits = await to_thread(find_exact, session.pages, body.query, body.limit)
    manager.expire()
    if manager.sessions.get(key) is not session or session.generation != generation:
        raise HTTPException(409, "Document changed during search")
    response.headers["Cache-Control"] = "no-store"
    return SearchResults(filename=session.filename, generation=generation,
                         total_matches=total, results=hits)
