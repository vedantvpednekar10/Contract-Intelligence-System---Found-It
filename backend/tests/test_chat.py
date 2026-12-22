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

    async def test_topic_lookup(self):
        await self.upload("Opening notes. RUY LOPEZ. Game No. 30. Ruy Lopez.")
        result = await self.client.post("/api/chat", json={"question": "ruy lopez"})
        self.assertIn("2 exact matches", result.json()["answer"])
        citation, = result.json()["citations"]
        location = await self.client.get("/api/citations/" + citation["id"])
        self.assertEqual(location.json()["snippet"], "RUY LOPEZ.")
        self.assertEqual(location.json()["page"], 2)
        self.post.assert_not_called()

    async def test_related_quote_is_not_a_verified_answer(self):
        await self.upload("Rent is due on Monday under this lease.")
        result = (await self.ask()).json()
        self.assertFalse(result["citations"])
        self.assertNotIn("Friday", result["answer"])
        link, = result["related"]
        quote = (await self.client.get("/api/citations/" + link["id"])).json()
        self.assertEqual(quote["snippet"], "Rent is due on Monday under this lease.")

    async def test_direct_quote_before_generation(self):
        self.reply([])
        text = "In my opinion two good delivery methods are mail and courier."
        await self.upload(text)
        for question in ("Which two delivery methods does the author consider good?",
                         "What does the author say about delivery methods?"):
            body = (await self.client.post("/api/chat", json={"question": question})).json()
            self.assertIn(text, body["answer"])
            link, = body["citations"]
            evidence = (await self.client.get("/api/citations/" + link["id"])).json()
            self.assertEqual(evidence["snippet"], text)
        self.post.assert_not_called()
        for question in ("What does the author say about rent?",
                         "Which three delivery methods does the author consider good?"):
            body = (await self.client.post("/api/chat", json={"question": question})).json()
            self.assertFalse(body["citations"])

    def test_search_phrasing(self):
        from app.services.questions import search_query
        self.assertEqual(search_query("Could you tell me when rent is due?"), "when rent is due?")
        self.assertEqual(search_query("Is it refundable?", "the deposit"), "Is it refundable? the deposit")

    async def test_conflicting_amounts_are_withheld(self):
        await self.upload("The rent is $500. The rent is $650.")
        draft = answer_engine.Draft(answer="The rent is $500. The rent is $650.", source_ids=[1])
        with patch.object(answer_engine, "generate", return_value=draft):
            result = (await self.client.post("/api/chat", json={"question":"How much is rent?"})).json()
        self.assertFalse(result["citations"])
        self.assertNotIn("$", result["answer"])

    async def test_two_pages_one_generation(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Rent is due on Friday.")
            for i in range(6):
                pdf.new_page().insert_text((72, 72), f"Rent invoice number {i} is pending.")
            pdf.new_page().insert_text((72, 72), "Parking costs $80 each month.")
            await self.client.post("/api/documents/upload", files={"file": ("terms.pdf", pdf.tobytes())})
        async def generate(question, passages, *args):
            self.assertLessEqual(len(passages), 5)
            page_ids = [p.page for p in passages]
            return answer_engine.Draft(answer="Rent is due on Friday. Parking costs $80 each month.",
                                       source_ids=[page_ids.index(n)+1 for n in (1, 8)])
        with patch.object(answer_engine, "generate", side_effect=generate) as provider:
            result = await self.client.post("/api/chat", json={
                "question": "When is rent due and how much does parking cost?"})
            provider.assert_awaited_once()
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("couldn't", result.json()["answer"])
        self.assertEqual([c["page"] for c in result.json()["citations"]], [1, 8])
        for ref in result.json()["citations"]:
            data = (await self.client.get("/api/citations/" + ref["id"])).json()
            self.assertEqual((data["page"], data["snippet"]), (ref["page"], ref["snippet"]))

    async def test_mixed_quote_and_answer(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "In my opinion parking should be free.")
            pdf.new_page().insert_text((72, 72), "Rent is due on Friday.")
            await self.client.post("/api/documents/upload", files={"file": ("terms.pdf", pdf.tobytes())})
        async def generate(question, passages, *args):
            self.assertEqual(question, "when is rent due")
            i = next(i for i,p in enumerate(passages, 1) if p.page == 2)
            return answer_engine.Draft(answer="Rent is due on Friday.", source_ids=[i])
        with patch.object(answer_engine, "generate", side_effect=generate):
            reply = await self.client.post("/api/chat", json={
                "question": "What does the author say about parking and when is rent due?"})
        self.assertEqual([c["page"] for c in reply.json()["citations"]], [1, 2])
        self.assertIn("In my opinion", reply.json()["answer"])
        self.assertIn("Friday", reply.json()["answer"])

    def test_year_coverage(self):
        from types import SimpleNamespace
        from app.services.multipart_chat import missing_parts
        pair = ("Where was Game No. 30 played", "what year was Game No. 20 played")
        spans = [SimpleNamespace(text="Game No. 30 played in Glasgow."),
                 SimpleNamespace(text="Game No. 20 played in 1904.")]
        self.assertEqual(missing_parts(pair, spans), [])
        self.assertEqual(missing_parts(pair, spans[:1]), [2])

    async def test_partial_comparison(self):
        await self.upload()
        reply = await self.client.post("/api/chat", json={"question": "Compare rent and parking"})
        self.assertIn("part 2", reply.json()["answer"])
        self.assertEqual(len(reply.json()["citations"]), 1)

    def test_split_questions(self):
        from app.services.multipart_chat import parts
        self.assertEqual(parts("Compare annual leave with sick leave."), ("annual leave", "sick leave"))
        self.assertEqual(parts("Where is the meeting? When does it start?"),
                         ("Where is the meeting", "When does it start"))
        self.assertFalse(parts("What are the terms and conditions?"))

    async def test_reference_across_page_break(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((45, 50), "Parking is free. The recommended course is Botany.")
            pdf.new_page().insert_text((45, 50), "Every student should study this course before graduation.")
            await self.client.post("/api/documents/upload", files={"file": ("guide.pdf", pdf.tobytes())})
        result = (await self.client.post("/api/chat", json={"question": "Which course should I study?"})).json()
        self.assertEqual([c["page"] for c in result["citations"]], [1, 2])
        self.assertIn("Botany", result["answer"])
        self.assertNotIn("Parking", result["answer"])
        for ref in result["citations"]:
            location = (await self.client.get("/api/citations/" + ref["id"])).json()
            self.assertEqual(location["snippet"], ref["snippet"])
        self.post.assert_not_called()

    def test_study_label(self):
        from app.services.adjacent import quotation_intro
        from types import SimpleNamespace
        pages = [SimpleNamespace(text="The focus is on Coastal Ecology courses."),
                 SimpleNamespace(text="Students should study this course.")]
        self.assertIn("Coastal Ecology courses", quotation_intro(pages))
        pages[1].text = "Students should not study this course."
        self.assertNotIn("Suggested", quotation_intro(pages))
        pages[1].text = "Students should study this course."
        pages[0].text += " We also offer Marine Biology courses."
        self.assertNotIn("Coastal", quotation_intro(pages))

    def test_no_unrelated_neighbor(self):
        from app.api.search import Passage
        from app.services.adjacent import expand_boundary
        from types import SimpleNamespace
        prev = SimpleNamespace(words=[(0, 0, 0, 0, "Fees")])
        item = Passage(page=2, word_start=0, snippet="Study this course.", score=1)
        self.assertIsNone(expand_boundary("Which course?", [item], [prev])[1])
        item.page = 1
        self.assertIsNone(expand_boundary("Which course?", [item], [prev])[1])

    async def test_general_method_and_exception(self):
        await self.upload("You can renew your pass by mail. Expired passes cannot be renewed.")
        result = (await self.client.post("/api/chat", json={"question":"How can I renew my pass?"})).json()
        self.assertIn("by mail", result["answer"])
        self.assertIn("cannot be renewed", result["answer"])
        ref, = result["citations"]
        data = (await self.client.get("/api/citations/" + ref["id"])).json()
        self.assertEqual(ref["snippet"], data["snippet"])
        self.post.assert_not_called()

    async def test_method_requires_matching_action(self):
        await self.upload("You can renew your pass by mail.")
        await self.client.post("/api/chat", json={"question":"How can I cancel my pass?"})
        self.post.assert_awaited_once()

    async def test_study_paraphrase(self):
        await self.upload("Students are supposed to learn scales by playing them slowly.")
        reply = await self.client.post("/api/chat", json={"question":"How should I study scales?"})
        self.assertIn("playing them slowly", reply.json()["answer"])
        self.post.assert_not_called()

    async def test_unrelated_fallback(self):
        self.reply([])
        cases = [
            ("The chess club opens every Thursday evening.", "What is the Wi-Fi password for the chess club?"),
            ("The chess club offers free Wi-Fi to members.", "What is the Wi-Fi password for the chess club?"),
            ("Game No. 20. Played in Cambridge Springs during 1904.", "Where was Game No. 30 played?"),
            ("The tenant can rent a garage.", "When is rent due?"),
        ]
        for text, question in cases:
            with self.subTest(text=text):
                await self.upload(text)
                reply = await self.client.post("/api/chat", json={"question": question})
                self.assertEqual(reply.json()["citations"], [])
                self.assertEqual(reply.json()["related"], [])

    async def test_relevant_fallback(self):
        self.reply([])
        for text, question in [
            ("The club Wi-Fi password is printed on the noticeboard.", "What is the Wi-Fi password for the chess club?"),
            ("The trial period lasts six months.", "How long is probation?"),
            ("The rent must be paid each Friday.", "When is rent due?"),
        ]:
            with self.subTest(text=text):
                await self.upload(text)
                reply = await self.client.post("/api/chat", json={"question": question})
                self.assertFalse(reply.json()["citations"])
                self.assertEqual([s["snippet"] for s in reply.json()["related"]], [text])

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
