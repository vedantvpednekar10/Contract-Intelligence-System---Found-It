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

    async def test_hybrid(self):
        if app.state.encoder is None:
            self.skipTest("Download BGE first")
        from app.session import manager
        await self.upload("Apple trees grow fruit.", "Lease termination under section ZX42.")
        body = dict(query="ZX42", mode="hybrid", limit=1)
        result = (await self.client.post("/api/search", json=body)).json()
        self.assertEqual(result["mode"], "hybrid")
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["results"][0]["page"], 2)
        session = manager.sessions[self.client.cookies["doc_session"]]
        lexical = session.index.lexical
        self.assertEqual((await self.other.post("/api/search", json=body)).status_code, 404)
        await self.client.post("/api/search", json=body)
        self.assertIs(session.index.lexical, lexical)
        await self.upload("Another file")
        result = (await self.client.post("/api/search", json=body)).json()
        self.assertEqual(result["results"][0]["snippet"], "Another file")
        self.assertEqual(session.index.lexical.rank("ZX42"), [])
        await self.client.delete("/api/documents/current")
        self.assertIsNone(session.index)
        self.assertEqual((await self.client.post("/api/search", json=body)).status_code, 404)

    def test_bm25_and_fusion(self):
        from app.services.hybrid_search import BM25, fuse
        index = BM25([(1, "rent paid"), (2, "rent rent"), (3, "other")])
        self.assertEqual(index.rank("How is RENT paid?"), [0, 1])
        self.assertEqual(index.rank("rent"), [1, 0])
        self.assertEqual(index.rank("absent"), [])
        coverage = BM25([(1, "safe " * 5), (2, "king safe " + "x " * 80), (3, "king")])
        self.assertEqual(coverage.rank("how can the king be safe")[0], 1)
        self.assertEqual(fuse([0, 1], [2, 1], 1), [(1, 2 / 62)])
        self.assertEqual(fuse([1, 2], [], 1), [(1, 1 / 61)])

    async def test_cross_encoder(self):
        if not app.state.encoder or not app.state.reranker:
            self.skipTest("Install both models")
        body = dict(query="When is rent due?", mode="hybrid", rerank=True, limit=1)
        hits = [dict(page=1, snippet="Apples grow on trees.", score=1.0),
                dict(page=2, snippet="Rent is due on the first of every month.", score=0.1)]
        with patch.object(app.state.encoder, "search", return_value=hits) as retrieve:
            result = await self.client.post("/api/search", json=body)
            self.assertIsNone(retrieve.call_args.args[2])
            self.assertTrue(result.json()["reranked"])
            self.assertEqual([h["page"] for h in result.json()["results"]], [2])

    async def test_rerank_options(self):
        body = dict(query="rent", rerank=True)
        self.assertEqual((await self.client.post("/api/search", json=body)).status_code, 422)
        with patch.object(app.state, "reranker", None):
            body["mode"] = "hybrid"
            self.assertEqual((await self.client.post("/api/search", json=body)).status_code, 503)
            if app.state.encoder:
                body["rerank"] = False
                self.assertFalse((await self.client.post("/api/search", json=body)).json()["reranked"])

    async def test_replace_during_rerank(self):
        if not app.state.encoder or not app.state.reranker:
            self.skipTest("Install both models")

        async def replace(func, query, hits):
            await self.upload("Replacement document")
            return [1.0] * len(hits)

        body = dict(query="rent", mode="hybrid", rerank=True)
        with patch("app.services.reranker.asyncio", wraps=asyncio) as runtime:
            runtime.to_thread = replace
            result = await self.client.post("/api/search", json=body)
            self.assertEqual(result.status_code, 409)

    async def test_all_exact_matches(self):
        await self.upload(*(["Term"] * 306))
        pages = []
        for offset in (0, 100, 200, 300, 400):
            result = await self.client.post("/api/search", json={
                "query": "term", "limit": 100, "offset": offset})
            self.assertEqual(result.json()["total_matches"], 306)
            pages.extend(hit["page"] for hit in result.json()["results"])
        self.assertEqual(pages, list(range(1, 307)))

    async def test_ranked_pagination(self):
        if not app.state.encoder or not app.state.reranker:
            self.skipTest("Install both models")
        await self.upload(*[f"Lease section {i}" for i in range(105)])
        for mode, rerank in [("semantic", False), ("hybrid", False), ("hybrid", True)]:
            hits = []
            for offset in (0, 40, 80, 120):
                result = await self.client.post("/api/search", json={
                    "mode": mode, "rerank": rerank, "query": "lease",
                    "limit": 40, "offset": offset})
                data = result.json()
                self.assertEqual(data["total_passages"], 105)
                self.assertEqual(data["indexed_pages"], 105)
                hits.extend(data["results"])
            self.assertEqual(sorted(h["page"] for h in hits), list(range(1, 106)))
            scores = [hit["score"] for hit in hits]
            cut = 30 if rerank else len(scores)
            self.assertEqual(scores[:cut], sorted(scores[:cut], reverse=True))
            self.assertEqual(scores[cut:], sorted(scores[cut:], reverse=True))
            if mode == "hybrid" and not rerank:
                original = hits
            if rerank:
                self.assertEqual(data["reranked_count"], 30)
                self.assertEqual(hits[30:], original[30:])

    async def test_highlight_locations(self):
        await self.upload("rent rent")
        first, second = (await self.search("rent")).json()["results"]
        self.assertGreater(second["boxes"][0][0], first["boxes"][0][0])
        self.assertEqual(second["match_offset"], 5)
        self.assertEqual(len((await self.search("rent rent")).json()["results"][0]["boxes"]), 2)
        from app.services.highlights import highlights
        from app.services.parser import Page
        rotated = Page(100, 200, 90, "word", ((10, 20, 30, 60, "word"),))
        for actual, expected in zip(highlights(rotated, 0, 1)[0], (.7, .1, .2, .2)):
            self.assertAlmostEqual(actual, expected)
