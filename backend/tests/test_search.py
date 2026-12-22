import asyncio
import unittest
from unittest.mock import patch

import httpx
import pymupdf

from app.main import app
from app.services.exact_search import find_exact


class Search(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client, self.other = [
            await self.enterAsyncContext(httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"))
            for _ in range(2)]
        await self.upload("Rent rental RENT. Net\nprofit (A+B) end", "Start rent")

    async def upload(self, *texts):
        with pymupdf.open() as doc:
            for text in texts:
                doc.new_page().insert_text((72, 72), text)
            result = await self.client.post("/api/documents/upload",
                files={"file": ("sample.pdf", doc.tobytes())})
            self.assertEqual(result.status_code, 200)

    async def search(self, query, limit=10):
        return await self.client.post("/api/search", json=dict(query=query, limit=limit))

    async def test_words_and_pages(self):
        result = await self.search("rent")
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual([h["page"] for h in result.json()["results"]], [1, 1, 2])
        limited = (await self.search("rent", 1)).json()
        self.assertEqual(limited["total_matches"], 3)
        self.assertEqual(len(limited["results"]), 1)

    async def test_phrases(self):
        for query in ["net   profit", "(A+B)"]:
            self.assertEqual((await self.search(query)).json()["total_matches"], 1)
        for query in ["end start", ".*"]:
            self.assertEqual((await self.search(query)).json()["results"], [])

    async def test_invalid(self):
        for query, limit in [("  ", 10), ("x", 101), ("x"*257, 1)]:
            self.assertEqual((await self.search(query, limit)).status_code, 422)

    async def test_lifecycle(self):
        result = await self.other.post("/api/search", json={"query": "rent"})
        self.assertEqual(result.status_code, 404)
        await self.upload("Replacement")
        self.assertEqual((await self.search("rent")).json()["total_matches"], 0)
        self.assertEqual((await self.search("replacement")).json()["generation"], 2)
        await self.client.delete("/api/documents/current")
        self.assertEqual((await self.search("replacement")).status_code, 404)

    async def test_stale_search(self):
        async def replace_before_return(func, *args):
            await self.upload("Replacement")
            return find_exact(*args)

        with patch("app.api.search.to_thread", replace_before_return):
            self.assertEqual((await self.search("rent")).status_code, 409)

    async def test_semantic(self):
        if app.state.encoder is None:
            self.skipTest("Download BGE first")
        from app.session import manager
        await self.upload("An orchard grows apples and pears.",
                          "The tenant may terminate the lease with thirty days written notice.")
        body = dict(mode="semantic", query="How can I end my rental agreement?", limit=1)
        result = await self.client.post("/api/search", json=body)
        self.assertEqual(result.status_code, 200)
        hits = result.json()["results"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["page"], 2)
        session = manager.sessions[self.client.cookies["doc_session"]]
        cache = session.index
        self.assertEqual(cache[1].shape, (2, 384))
        await self.client.post("/api/search", json=body)
        self.assertIs(cache, session.index)
        self.assertEqual((await self.other.post("/api/search", json=body)).status_code, 404)
        await self.upload("New file")
        self.assertIsNone(session.index)
        response = await self.client.post("/api/search", json=body)
        self.assertEqual(response.json()["results"][0]["snippet"], "New file")
        await self.client.delete("/api/documents/current")
        self.assertIsNone(session.index)

    async def test_semantic_unavailable(self):
        with patch.object(app.state, "encoder", None):
            r = await self.client.post("/api/search", json=dict(mode="semantic", query="rent"))
            self.assertEqual(r.status_code, 503)
            self.assertEqual((await self.search("rent")).status_code, 200)
