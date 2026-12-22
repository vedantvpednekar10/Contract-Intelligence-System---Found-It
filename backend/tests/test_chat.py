import json
import unittest
from unittest.mock import patch

import httpx
import pymupdf

from app.main import app
from app.services import answer_engine

QUESTION = {"question": "When is rent due?"}


class Chat(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"))
        self.other = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"))
        self.enterContext(patch.object(answer_engine, "settings", return_value=("fake", "gemini-test")))
        self.provider = self.enterContext(patch("app.services.answer_engine.httpx.AsyncClient"))
        self.post = self.provider.return_value.__aenter__.return_value.post
        self.reply([1, 1])

    def reply(self, ids):
        text = json.dumps({"answer": "Rent is due on Friday.", "source_ids": ids})
        self.post.return_value = httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": text}]}}]})

    async def upload(self, text="Rent is due on Friday."):
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page().insert_text((72, 72), text)
            result = await self.client.post("/api/documents/upload",
                files={"file": ("private.pdf", pdf.tobytes())})
            self.assertEqual(result.status_code, 200)

    async def ask(self):
        return await self.client.post("/api/chat", json=QUESTION)

    async def test_sentence_coordinates(self):
        await self.upload("Pets are welcome. Rent is due on Friday. Parking is separate.")
        citation, = (await self.ask()).json()["citations"]
        self.assertEqual(citation["snippet"], "Rent is due on Friday.")
        data = (await self.client.get("/api/citations/" + citation["id"])).json()
        self.assertEqual([w["text"] for w in data["words"]], citation["snippet"].split())

    async def test_follow_up(self):
        await self.upload()
        ref = (await self.ask()).json()["citations"][0]["id"]
        body = {"question": "When is it due?", "previous_citation": ref}
        reply = await self.client.post("/api/chat", json=body)
        self.assertNotEqual(reply.json()["citations"][0]["id"], ref)
        payload = self.post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertEqual(json.loads(payload)["previous_source"], "Rent is due on Friday.")
        await self.ask()
        self.assertNotIn("previous_source", self.post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"])
        await self.upload()
        count = self.post.call_count
        self.assertEqual((await self.client.post("/api/chat", json=body)).status_code, 409)
        self.assertEqual(self.post.call_count, count)

    async def test_wrong_day(self):
        await self.upload("Rent is due on Monday.")
        self.assertEqual((await self.ask()).json()["citations"], [])

    async def test_citations(self):
        await self.upload()
        result = await self.ask()
        self.assertEqual(result.status_code, 200)
        ref = result.json()["citations"][0]["id"]
        self.assertTrue(ref)
        self.assertEqual(result.json()["citations"], [
            dict(id=ref, page=2, snippet="Rent is due on Friday.", source_id=1)])
        self.assertNotIn("private.pdf", str(self.post.call_args))
        for ids in [[], [0], [2]]:
            self.reply(ids)
            self.assertEqual((await self.ask()).json()["citations"], [])

    async def test_citation_lifecycle(self):
        from app.session import manager
        await self.upload()

        async def link():
            return "/api/citations/" + (await self.ask()).json()["citations"][0]["id"]

        url = await link()
        other_url = await link()
        self.assertNotEqual(url, other_url)
        result = await self.client.get(url)
        self.assertEqual(result.headers["cache-control"], "no-store")
        evidence = result.json()
        self.assertEqual((evidence["page"], evidence["generation"]), (2, 1))
        self.assertEqual(evidence["snippet"], "Rent is due on Friday.")
        self.assertAlmostEqual(evidence["words"][0]["x0"], 72)
        self.assertEqual((await self.other.get(url)).status_code, 404)
        await self.upload()
        self.assertEqual((await self.client.get(url)).status_code, 404)
        url = await link()
        await self.client.delete("/api/documents/current")
        self.assertEqual((await self.client.get(url)).status_code, 404)
        await self.upload()
        url = await link()
        manager.sessions[self.client.cookies["doc_session"]].expires = 0
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_duplicate_passages_rotated(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=500, height=700)
            for line in range(18):
                page.insert_text((32, 30 + line*20), "Rent " * 10)
            page.set_rotation(90)
            await self.client.post("/api/documents/upload", files={"file": ("a.pdf", pdf.tobytes())})
        # Exercise location mapping independently of the model: these two
        # identical spans contain only the word Rent, not a factual answer.
        from app.services.evidence import Span
        self.reply([1, 2])
        def duplicate(q, a, passages, ids):
            return [Span(i, 1, p.word_start, p.word_start+100, p.snippet)
                    for i, p in enumerate(passages, 1)]
        self.enterContext(patch("app.api.chat.verifier")).return_value.verify.side_effect = duplicate
        refs = (await self.ask()).json()["citations"]
        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0]["snippet"], refs[1]["snippet"])
        tops = []
        for ref in refs:
            data = (await self.client.get("/api/citations/" + ref["id"])).json()
            self.assertEqual((data["width"], data["height"], data["rotation"]), (500, 700, 90))
            self.assertEqual(data["snippet"], ref["snippet"])
            self.assertEqual(len(data["words"]), 100)
            tops.append(data["words"][0]["y0"])
        self.assertAlmostEqual(abs(tops[1]-tops[0]), 160, places=3)

    async def test_missing_document_and_key(self):
        self.assertEqual((await self.ask()).status_code, 404)
        await self.upload()
        from fastapi import HTTPException
        with patch.object(answer_engine, "settings", side_effect=HTTPException(503)):
            self.assertEqual((await self.ask()).status_code, 503)
        self.post.assert_not_called()

    async def test_stale_browser(self):
        await self.upload()
        result = await self.client.post("/api/chat", json=QUESTION, headers={"If-Match": "stale"})
        self.assertEqual(result.status_code, 409)
        self.post.assert_not_called()

    async def test_replacement(self):
        await self.upload()
        async def replace(*args, **kwargs):
            await self.upload()
            return self.post.return_value
        self.post.side_effect = replace
        self.assertEqual((await self.ask()).status_code, 409)

    async def test_provider_errors(self):
        await self.upload()
        for code, expected in [(429, 429), (403, 502), (200, 502)]:
            self.post.return_value = httpx.Response(code, text="private error")
            result = await self.ask()
            self.assertEqual(result.status_code, expected)
            self.assertNotIn("private error", result.text)


class KeyFormat(unittest.TestCase):
    def test_dotted_key(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": "AQ.fake-key_1"}), patch.object(
            answer_engine, "dotenv_values", return_value={}
        ):
            self.assertEqual(answer_engine.settings()[0], "AQ.fake-key_1")
