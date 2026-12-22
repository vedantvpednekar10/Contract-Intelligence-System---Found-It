"""Offline, single-process diagnostic. Never enabled in the web server."""
import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import httpx

from app.main import app
from app.services import answer_engine as ae
from app.services.evidence import Verifier


async def run(args):
    verify = Verifier.verify
    model = "qwen3:1.7b"

    def inspect(self, *params):
        return verify(self, *params, trace=report["claims"])

    async def generate(question, passages, *_):
        sources = [dict(id=i, page=p.page, text=p.snippet) for i, p in enumerate(passages, 1)]
        report["retrieved"] = sources if args.full else [p.page for p in passages]
        prompt = dict(question=question, passages=[dict(id=s["id"], text=s["text"]) for s in sources])
        result = await local.post("/api/chat", json=dict(
            model=model, stream=False, think=False, format=ae.Draft.model_json_schema(),
            options=dict(temperature=0, seed=42, num_ctx=4096, num_predict=360),
            messages=[dict(role="system", content=ae.INSTRUCTIONS),
                      dict(role="user", content=json.dumps(prompt))]))
        result.raise_for_status()
        draft = ae.Draft.model_validate_json(result.json()["message"]["content"])
        report["draft"] = draft.model_dump()
        return draft

    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as api, httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False, timeout=160) as local:
        with patch.object(ae, "settings", return_value=("", model)), patch.object(
            ae, "generate", generate
        ), patch.object(Verifier, "verify", inspect):
            upload = await api.post("/api/documents/upload", files={"file": ("book.pdf", args.pdf.read_bytes())})
            upload.raise_for_status()
            for question in args.questions:
                report = dict(model=model, question=question, claims=[])
                result = await api.post("/api/chat", json={"question": question})
                result.raise_for_status()
                reply = result.json()
                report["final"] = reply["answer"]
                report["cited_pages"] = [c["page"] for c in reply["citations"]]
                report["related_pages"] = [c["page"] for c in reply["related"]]
                for citation in reply["citations"] + reply["related"]:
                    response = await api.get("/api/citations/" + citation["id"])
                    response.raise_for_status()
                    data = response.json()
                    assert data["page"] == citation["page"] and data["snippet"] == citation["snippet"]
                    assert data["words"] and all(w["x1"] > w["x0"] for w in data["words"])
                print(json.dumps(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--full", action="store_true", help="Print retrieved text in the terminal")
    asyncio.run(run(parser.parse_args()))
