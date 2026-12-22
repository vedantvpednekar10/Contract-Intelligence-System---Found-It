from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from app.session import manager

router = APIRouter()


class WordBox(BaseModel):
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


class Evidence(BaseModel):
    id: str
    generation: int
    page: int
    snippet: str
    width: float
    height: float
    rotation: int
    words: list[WordBox]


@router.get("/api/citations/{id}", responses={404: {"description": "Citation unavailable"}})
async def citation(id: str, request: Request, response: Response) -> Evidence:
    """Use the citation id from chat. Page is one-based. Word bounds and page
    size use unrotated PDF points from the top left. Rotation is clockwise degrees.
    """
    manager.expire()
    session = manager.sessions.get(request.cookies.get("doc_session"))
    span = session.citations.get(id) if session else None
    if not span:
        raise HTTPException(404, "Citation unavailable", headers={"Cache-Control": "no-store"})
    number, start, end = span
    page = session.pages[number-1]
    words = [WordBox(text=w[4], x0=w[0], y0=w[1], x1=w[2], y1=w[3])
             for w in page.words[start:end]]
    response.headers["Cache-Control"] = "no-store"
    return Evidence(id=id, generation=session.generation, page=number,
                    snippet=" ".join(w.text for w in words), words=words,
                    width=page.width, height=page.height, rotation=page.rotation)
