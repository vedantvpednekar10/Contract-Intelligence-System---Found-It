import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from app.api.citations import router as citations_router
from app.api.chat import router as chat_router
from app.api.documents import router
from app.api.search import router as search_router
from app.session import manager
from app.services.reranker import Reranker, ROOT as RANK_ROOT
from app.services.semantic import Encoder, ROOT


async def cleanup():
    while True:
        await asyncio.sleep(30)
        manager.expire()


@asynccontextmanager
async def lifespan(app):
    app.state.encoder = Encoder() if (ROOT / 'model_quantized.onnx').is_file() and (ROOT / 'tokenizer.json').is_file() else None
    app.state.reranker = None
    if all((RANK_ROOT / f).is_file() for f in ("model.onnx", "tokenizer.json")):
        app.state.reranker = Reranker()
    # Serialize PyMuPDF calls while keeping the HTTP loop available.
    with ThreadPoolExecutor(max_workers=1) as worker:
        app.state.worker = worker
        task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            scans = [s.scan for s in manager.sessions.values() if s.scan]
            for scan in scans:
                scan.cancel()
            await asyncio.gather(*scans, return_exceptions=True)
            manager.sessions.clear()


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(search_router)
app.include_router(chat_router)
app.include_router(citations_router)
