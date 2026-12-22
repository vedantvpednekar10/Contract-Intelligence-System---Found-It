import asyncio
import unittest
from unittest.mock import patch
import httpx
import pymupdf
from app.main import app
from app.session import manager
from app.api.documents import LIMIT

URL = "/api/documents/upload"


def pdf(name):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), name)
        return doc.tobytes()


async def send(client, data):
    return await client.post(URL, files={"file": ("contract.pdf", data, "application/pdf")})


class Upload(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.client, self.other = [
            await self.enterAsyncContext(httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"))
            for _ in range(2)]
        self.a, self.b = pdf("Alpha"), pdf("Beta")
        result = await send(self.client, self.a)
        self.assertEqual(result.status_code, 200, result.text)
        self.session = manager.sessions[self.client.cookies["doc_session"]]

    async def start_scan(self):
        with pymupdf.open() as pdf_doc:
            page = pdf_doc.new_page()
            page.insert_text((40, 90), "Library membership is free.", fontsize=25)
            pix = page.get_pixmap()
            page = pdf_doc.new_page()
            page.insert_image(page.rect, pixmap=pix)
            pdf_doc.delete_page(0)
            data = pdf_doc.tobytes(deflate=True)
        result = await self.client.post(URL, headers={"X-Background-OCR": "1"},
                                        files={"file": ("scan.pdf", data)})
        self.assertEqual(result.json()["word_count"], 0)
        return self.session.scan

    async def test_background_scan(self):
        job = await self.start_scan()
        current = "/api/documents/current"
        before = await self.client.get(current)
        self.assertEqual(before.headers["X-PDF-progress"], "0/1")
        self.assertEqual((await self.client.get(current + "/pdf")).status_code, 200)
        query = {"query": "membership"}
        self.assertEqual((await self.client.post("/api/search", json=query)).status_code, 409)
        await job
        after = await self.client.get(current)
        self.assertEqual(after.headers["ETag"], before.headers["ETag"])
        self.assertFalse(after.headers["X-PDF-progress"])
        self.assertEqual(after.headers["X-PDF-ocr"], "1")
        self.assertEqual((await self.client.post("/api/search", json=query)).json()["total_matches"], 1)

    async def test_cancel_scan(self):
        for action in ("replace", "delete"):
            job = await self.start_scan()
            if action == "replace":
                await send(self.client, self.b)
                self.assertEqual(self.session.pages[0].text.strip(), "Beta")
            else:
                await self.client.delete("/api/documents/current")
                self.assertFalse(self.session.pages)
            await asyncio.gather(job, return_exceptions=True)
            self.assertTrue(job.cancelled())
            self.assertIsNone(self.session.scan)

    async def test_replace_and_isolate(self):
        await send(self.other, self.a)
        word = self.session.pages[0].words[0]
        self.assertEqual(word[4], "Alpha")
        self.assertGreater(word[2], word[0])
        self.assertGreater(word[3], word[1])
        result = await send(self.client, self.b)
        self.assertEqual(result.json(), dict(generation=2, page_count=1, word_count=1))
        self.assertEqual(self.session.pages[0].text.strip(), "Beta")
        self.assertNotIn("Alpha", repr(self.session))
        self.assertIn("Alpha", manager.sessions[self.other.cookies["doc_session"]].pages[0].text)

    async def test_rejected_replacements(self):
        for data, status in [(b"fake", 422), (b"%PDF-broken", 422), (bytes(LIMIT+1), 413)]:
            self.assertEqual((await send(self.client, data)).status_code, status)
            self.assertIn("Alpha", self.session.pages[0].text)

    async def start_delayed_upload(self):
        from app.api.documents import read_file
        started, release = asyncio.Event(), asyncio.Event()

        async def delay(request):
            data = await read_file(request)
            started.set()
            await release.wait()
            return data

        with patch("app.api.documents.read_file", delay):
            old = asyncio.create_task(send(self.client, self.a))
            await asyncio.wait_for(started.wait(), 3)
        return old, release

    async def test_late_upload(self):
        old, release = await self.start_delayed_upload()
        await send(self.client, self.b)
        release.set()
        self.assertEqual((await old).status_code, 409)
        self.assertIn("Beta", self.session.pages[0].text)

    async def test_expiry(self):
        self.session.expires = 0
        manager.expire()
        self.assertFalse(manager.sessions)

    async def test_large_book(self):
        with pymupdf.open() as doc:
            for _ in range(306):
                doc.new_page()
            doc.embfile_add("padding", __import__("os").urandom(11 * 1024 * 1024))
            data = doc.tobytes()
        result = await send(self.client, data)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["page_count"], 306)

    async def test_current(self):
        url = "/api/documents/current"
        self.assertEqual((await self.other.get(url)).status_code, 404)
        first = await self.client.get(url)
        self.assertEqual(first.headers["cache-control"], "no-store")
        self.assertEqual(first.json(), dict(filename="contract.pdf", generation=1,
                                            page_count=1, word_count=1))
        await self.client.post(URL, files={"file": ("second.pdf", pdf("Beta Gamma"))})
        await send(self.client, b"invalid")
        self.assertEqual((await self.client.get(url)).json(),
                         dict(filename="second.pdf", generation=2, page_count=1, word_count=2))
        self.session.expires = 0
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_delete(self):
        url = "/api/documents/current"
        await send(self.other, self.b)
        key = self.client.cookies["doc_session"]
        result = await self.client.delete(url)
        self.assertEqual((result.status_code, result.content), (204, b""))
        self.assertNotIn(key, manager.sessions)
        self.assertNotIn("doc_session", self.client.cookies)
        self.assertEqual((await self.client.get(url)).status_code, 404)
        self.assertEqual((await self.client.delete(url)).status_code, 204)
        self.assertEqual((await self.other.get(url)).status_code, 200)
        self.assertEqual((await send(self.client, self.b)).json()["generation"], 1)
        self.assertNotEqual(key, self.client.cookies["doc_session"])

    async def test_delete_during_replacement(self):
        url = "/api/documents/current"
        old, release = await self.start_delayed_upload()
        await self.client.delete(url)
        release.set()
        self.assertEqual((await old).status_code, 409)
        self.assertFalse(manager.sessions)
        self.assertEqual((await self.client.get(url)).status_code, 404)

    async def test_viewer(self):
        path = "/api/documents/current/pdf"
        version = (await self.client.get("/api/documents/current")).headers["etag"]
        result = await self.client.get(path, headers={"If-Match": version})
        self.assertEqual(result.content, self.a)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual((await self.other.get(path)).status_code, 404)
        await send(self.client, self.b)
        self.assertEqual((await self.client.get(path, headers={"If-Match": version})).status_code, 412)
        self.assertEqual((await self.client.get(path)).content, self.b)
        await self.client.delete("/api/documents/current")
        self.assertEqual((await self.client.get(path)).status_code, 404)
