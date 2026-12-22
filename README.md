# Document AI · Upload

From this folder in PowerShell, use the existing environment.

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For a fresh setup, create a Python 3.14 virtual environment in backend with
`py -3.14 -m venv .venv` and run
`.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.

Open http://127.0.0.1:8000/docs and use Try it out on POST /api/documents/upload.
Choose a PDF in the file field. Upload a second PDF in the same browser
to see generation increase. Let the first upload establish the session cookie
before sending concurrent requests. A private window starts a separate session.

One process only. Restarting clears all sessions. Each successful upload
resets the 30-minute timeout. The original PDF and extracted pages stay in session memory for the viewer.
Word coordinates use PDF page points in PyMuPDF's unrotated page space.
Scans may return zero words if recognition fails. Limits are 25 MiB per PDF,
64 KiB multipart overhead, 500 pages and 200,000 words. Use trusted local
samples during development. Parser memory and total sessions are uncapped.


## Clear the active PDF

In the same browser, use GET /api/documents/current to check the filename.
DELETE /api/documents/current clears the session and returns 204 with an empty
body, even if already cleared. GET then returns 404 until the next upload.
The original file on your computer is unaffected.

## Exact search

Upload a text PDF first. In the same Swagger session, execute POST /api/search
with `{"query":"payment terms","limit":5}`. The response counts all non-overlapping
matches and returns up to 5 snippets in PDF order, numbered from page 1.
The default limit is 10 and the maximum is 100. Search ignores case and
collapses whitespace. Punctuation is literal. A phrase cannot cross pages.
Run `.\.venv\Scripts\python.exe download_evidence.py` from backend before starting
the server to install English OCR data and the local chat verifier. Pages with
fewer than eight words and a large image trigger OCR. This can slow uploads.
The workspace lists recognized pages and incomplete attempts. Mixed layouts
can still omit text. Verify important details against the original PDF.

## Semantic search

From backend run `.\.venv\Scripts\python.exe download_model.py` before starting
the server. This installs the Xenova quantized ONNX export of BAAI/bge-small-en-v1.5.
The model is loaded once at startup. Inference runs locally on CPU.

Upload a PDF and POST /api/search with
`{"mode":"semantic","query":"How can I end my rental agreement?","limit":3}`.
The first request embeds page-local passages of up to 100 words using clause and sentence boundaries. Hard splits overlap by 20 words.
Semantic and hybrid queries include selected contract synonyms. Exact search stays literal. Vectors stay in session memory until replacement, expiry or deletion.
Cosine scores rank passages and are not probabilities. Even unrelated questions
can return passages. Omit mode to use exact search.

## Hybrid search

POST /api/search with `{"mode":"hybrid","query":"how can the king be safe","limit":5}`.
Requires the same model as semantic search. BM25 ranks words in the same passages,
ignoring common English question words. Each result in each ranking
contributes 1/(60 + rank). Higher sums rank first. Scores are neither probabilities
nor directly comparable to cosine scores. With no keyword hits, semantic order wins.
Both indexes are in memory and cleared together on replacement, deletion or expiry.
Keyword ranking favors more distinct query terms before using BM25 to break ties.

## Optional cross-encoder

With BGE installed, run `.\.venv\Scripts\python.exe download_reranker.py` from
backend and restart the server. For POST /api/search try
`{"mode":"hybrid","rerank":true,"query":"When is rent due?","limit":5}`.
Interactive search rescores the first 30 hybrid candidates before pagination
using MS MARCO MiniLM L6 v2 on CPU. The response includes reranked=true.
Scores up to reranked_count are raw model logits. Later results keep their original hybrid order and fusion scores. Higher ranks first, negative scores are valid,
and scores cannot be compared to hybrid or semantic scores. Omit rerank or
use false for the original order. Exact and semantic modes reject rerank=true.

## Gemini answers

Set GEMINI_API_KEY in backend/.env and optionally GEMINI_MODEL (default gemini-3.1-flash-lite).
Keep .env private. Install BGE, the reranker and the evidence files above. Each POST /api/chat with
`{"question":"When is rent due?"}` sends the question and up to five reranked
text passages to Google Gemini. Only use documents authorized for this service.
Chat history stays in the tab until cleared, refreshed or the document changes.
The backend checks claims against cited sentences using number and unit rules
and a local DeBERTa entailment model. If a claim fails verification, the whole
answer is withheld. This can reject valid paraphrases and cannot guarantee accuracy.
Select a citation to see the source quote and its PDF highlight.

For offline functional checks run `python -m unittest discover -s tests` in the
backend virtual environment. With both servers running and LIVE_CHAT unset,
run `npm.cmd test -- upload.spec.js` in frontend. These checks simulate Gemini.

## Follow-up questions

By default, chat reuses the first citation from the last answer, or the source
you selected on that answer. Uncheck the option for a separate question.
The optional `previous_citation` field on POST /api/chat must belong to this
session and PDF. Up to 320 characters of the cited text go to Gemini as context.
Answers still require fresh retrieval and verified citations. Clear chat, reload,
or change documents to reset the selection. No conversation transcript is sent.

## Citation coordinates

After POST /api/chat, copy a citation's string `id` (not its numeric source_id).
In the same browser session, GET /api/citations/{id} returns the cited passage
and one rectangle per word. Coordinates are unrotated PDF points from the top
left, with x increasing right and y increasing down. Apply page rotation and
viewer scale when drawing. Page numbers start at 1. These rectangles cover the
retrieved passage, not a selected sentence. After replacement, deletion or
expiry, the link returns 404. Previous answers keep their IDs until then.

## React upload screen

With FastAPI running on 127.0.0.1:8000, open a separate terminal in frontend.
Run `npm ci` then `npm run dev` and open http://127.0.0.1:5173.
Vite forwards /api requests to the local backend. Swagger and the frontend
share a session when opened on 127.0.0.1 in the same browser profile.
Run `npm run build` to type-check and bundle. On Windows with Chrome installed,
run `npm test` with both servers running to test uploads in an isolated session.
