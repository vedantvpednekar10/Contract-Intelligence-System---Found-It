import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from app.api.documents import router
from app.api.search import router as search_router
from app.session import manager


async def cleanup():
    while True:
        await asyncio.sleep(30)
        manager.expire()


@asynccontextmanager
async def lifespan(app):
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
            manager.sessions.clear()


app = FastAPI(lifespan=lifespan)
app.include_router(router)
app.include_router(search_router)
