from secrets import token_urlsafe
import asyncio
from pathlib import PureWindowsPath
from pydantic import BaseModel
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.formparsers import MultiPartParser, MultiPartException
from starlette.datastructures import UploadFile as FormFile
from python_multipart.exceptions import MultipartParseError

from dataclasses import replace
from app.services.parser import parse_pdf, recognize_page
from app.session import manager

router = APIRouter()
LIMIT = 25 * 1024 * 1024
BODY_LIMIT = LIMIT + 65536


class MemoryParser(MultiPartParser):
    spool_max_size = BODY_LIMIT + 1


async def bounded(request):
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > BODY_LIMIT:
            raise HTTPException(413, "Upload too large. Maximum PDF size is 25 MiB.")
        yield chunk


async def read_file(request):
    try:
        form = await MemoryParser(request.headers, bounded(request),
                                  max_files=1, max_fields=0).parse()
    except (MultiPartException, MultipartParseError, ValueError):
        raise HTTPException(400, "Expected one multipart file") from None
    try:
        file = form.get("file")
        if not isinstance(file, FormFile):
            raise HTTPException(422, "Missing file")
        if file.size > LIMIT:
            raise HTTPException(413, "PDF exceeds 25 MiB")
        return await file.read(), PureWindowsPath(file.filename or "document.pdf").name
    finally:
        await form.close()


class Counts(BaseModel):
    generation: int
    page_count: int
    word_count: int


class CurrentDocument(Counts):
    filename: str


async def finish_scans(worker, key, session, generation, indices):
    loop = asyncio.get_running_loop()
    pages = list(session.pages)
    remaining = 200_000 - sum(len(page.words) for page in pages)
    try:
        for done, index in enumerate(indices, 1):
            try:
                text, words, state = await loop.run_in_executor(
                    worker, recognize_page, session.pdf, index)
            except (ValueError, RuntimeError, OSError):
                # The initial pass already marked this page incomplete.
                state = "incomplete"
            manager.expire()
            if manager.sessions.get(key) is not session or session.generation != generation:
                return
            if state == "ocr":
                extra = len(words) - len(pages[index].words)
                if extra <= remaining:
                    pages[index] = replace(pages[index], text=text, words=words, extraction=state)
                    remaining -= extra
            session.scan_progress = f"{done}/{len(indices)}"
        session.pages = tuple(pages)
    finally:
        if session.scan is asyncio.current_task():
            session.scan_progress = ""
            session.scan = None


def metadata(session: manager.Session):
    return dict(generation=session.generation, page_count=len(session.pages),
                word_count=sum(len(p.words) for p in session.pages))


@router.get("/api/documents/current", responses={404: {"description": "No active document"}})
async def current_document(request: Request, response: Response) -> CurrentDocument:
    """Return metadata for the PDF uploaded in this browser session."""
    manager.expire()
    session = manager.sessions.get(request.cookies.get("doc_session"))
    if not session or not session.pages:
        raise HTTPException(404, "No active document", headers={"Cache-Control": "no-store"})
    response.headers["Cache-Control"] = "no-store"
    response.headers["ETag"] = session.version
    response.headers["X-PDF-progress"] = session.scan_progress
    for state in ("ocr", "incomplete"):
        response.headers["X-PDF-" + state] = ",".join(
            str(i) for i, page in enumerate(session.pages, 1) if page.extraction == state
        )
    return CurrentDocument(filename=session.filename, **metadata(session))


@router.post("/api/documents/upload", responses={413: {"description": "PDF exceeds 25 MiB or request overhead exceeds allowance"}}, openapi_extra={
    "requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {"type": "object", "required": ["file"], "properties": {
            "file": {"type": "string", "format": "binary"}}}}}}
})
async def upload(request: Request, response: Response) -> Counts:
    key, session, ticket = manager.begin(request.cookies.get("doc_session"))
    try:
        data, filename = await read_file(request)
        defer = request.headers.get("X-Background-OCR") == "1"
        try:
            pages = await asyncio.get_running_loop().run_in_executor(
                request.app.state.worker, parse_pdf, data, defer)
        except (ValueError, RuntimeError, OSError):
            raise HTTPException(422, "Invalid or protected PDF, or exceeds 500 pages or 200,000 words") from None
        manager.expire()
        if manager.sessions.get(key) is not session or ticket != session.pending:
            raise HTTPException(409, "Upload superseded or expired")
        session.cancel_scan()
        session.citations.clear()
        session.index = session.last_ranking = None
        session.pdf = data
        session.version = f'"{token_urlsafe(16)}"'
        session.pages = pages
        session.filename = filename
        session.generation += 1
        session.expires = monotonic() + manager.TTL
        indices = [i for i, page in enumerate(pages) if page.extraction == "incomplete"]
        if defer and indices:
            session.scan_progress = f"0/{len(indices)}"
            session.scan = asyncio.create_task(finish_scans(
                request.app.state.worker, key, session, session.generation, indices))
        response.set_cookie("doc_session", key, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https", max_age=manager.TTL)
        return metadata(session)
    finally:
        if not session.pages and ticket == session.pending:
            manager.sessions.pop(key, None)




@router.delete("/api/documents/current", status_code=204)
async def delete_current_document(request: Request) -> Response:
    """Clear this session and its PDF. Repeated deletes also return 204."""
    key = request.cookies.get("doc_session")
    if key:
        # Uploads check session identity before publishing their results.
        session = manager.sessions.pop(key, None)
        if session:
            session.cancel_scan()
            session.citations.clear()
            session.index = session.last_ranking = None
            session.pdf = b""
            session.pages = ()
            session.filename = ""
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie("doc_session", httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return response

@router.get("/api/documents/current/pdf", response_class=Response)
async def current_pdf(request: Request):
    """Return the current session PDF for local display."""
    manager.expire()
    session = manager.sessions.get(request.cookies.get("doc_session"))
    if not session or not session.pdf:
        raise HTTPException(404, "No active document")
    if request.headers.get("if-match", session.version) != session.version:
        raise HTTPException(412, "Document changed")
    return Response(session.pdf, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "ETag": session.version,
        "Content-Disposition": "attachment; filename=document.pdf",
        "X-Content-Type-Options": "nosniff",
    })
