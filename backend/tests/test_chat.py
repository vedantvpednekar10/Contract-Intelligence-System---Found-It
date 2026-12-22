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
        self.enterContext(patch.object(answer_engine, "settings", return_value=("fake", "gemini-test")))
        self.provider = self.enterContext(patch("app.services.answer_engine.httpx.AsyncClient"))
        self.post = self.provider.return_value.__aenter__.return_value.post
        self.reply([1, 1])

    def reply(self, ids):
        text = json.dumps({"answer": "Rent is due on Friday.", "source_ids": ids})
        self.post.return_value = httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": text}]}}]})

    async def upload(self):
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page().insert_text((72, 72), "Rent is due on Friday.")
            result = await self.client.post("/api/documents/upload",
                files={"file": ("private.pdf", pdf.tobytes())})
            self.assertEqual(result.status_code, 200)

    async def ask(self):
        return await self.client.post("/api/chat", json=QUESTION)

    async def test_citations(self):
        await self.upload()
        result = await self.ask()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["citations"], [
            dict(page=2, snippet="Rent is due on Friday.", source_id=1)])
        self.assertNotIn("private.pdf", str(self.post.call_args))
        for ids in [[], [0], [2]]:
            self.reply(ids)
            self.assertEqual((await self.ask()).json()["citations"], [])

    async def test_missing_document_and_key(self):
        self.assertEqual((await self.ask()).status_code, 404)
        await self.upload()
        from fastapi import HTTPException
        with patch.object(answer_engine, "settings", side_effect=HTTPException(503)):
            self.assertEqual((await self.ask()).status_code, 503)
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
