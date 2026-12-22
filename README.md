# Found It

**Search a PDF, ask a question and jump to the words behind the answer.** Found It keeps the document and its sources side by side. Click a search result or a citation to open the matching page and highlight the passage.

[Run locally](#run-locally) · [Try the sample](#try-the-sample) · [Search modes](#choose-a-search-mode) · [AI chat](#ai-chat-and-citations) · [How it works](#how-it-works) · [API](#api) · [Testing](#testing)

![Found It in Newsprint mode with options to upload a document or try the sample](docs/screenshots/home.png)

## Try the sample

After [starting both servers](#run-locally), open [Found It](http://127.0.0.1:5173) and select **Try a sample**. The included [reading-room PDF](frontend/public/reading-room.pdf) lets you explore the workspace without uploading a private document.

1. In **Search**, select **Exact** and enter `up to 21 days`. Select the result to see the borrowing limit highlighted on page 1.
2. Switch to **Hybrid**, enable **Rerank results** and ask `How long can I borrow books?` to find the same rule using different words.
3. Open **Chat**, enter `reserve a desk` and click **Page 1**. This short topic lookup runs locally. With Gemini configured, try `When does the room open and how long can I reserve a desk?`

![Exact search for the borrowing limit, with the matching words highlighted in the PDF](docs/screenshots/workspace.png)

### Follow a citation

Select a source to read its excerpt and see the corresponding words in the viewer. For a follow-up, the app uses the selected citation from the last answer, or its first citation by default. Uncheck **Use previous source** to change topics. **Clear chat** resets the conversation.

![Local topic lookup for reserve a desk, showing the selected source and matching PDF highlight](docs/screenshots/chat.png)

## Choose a search mode

Use **Exact** when you know the wording, **Semantic** when you know the idea, and **Hybrid** when both matter. For a closer comparison of the best hybrid matches, turn on **Rerank results**.

The semantic search and AI chat examples use a sample service agreement. Both hybrid searches use the same four-page chess guide so you can compare the rankings.

### Semantic search

**Query** — `How do I exit the deal?`

The agreement says “end the agreement” on page 2. Semantic search uses the BGE embedding model to compare the meaning of the question with each passage, so the wording can differ. Select a result to jump to the matching page.

![Semantic search finds the early termination clause on page 2 for the query How do I exit the deal](docs/screenshots/semantic.png)

### Hybrid search

**Query** — `How do I get out of check?`

Choose **Hybrid** and leave **Rerank results** unchecked. BM25 ranks passages by keyword matches and semantic search ranks them by meaning. Reciprocal rank fusion combines the two rankings.

In the sample chess guide, **Escaping check** (page 2) comes first, followed by **Giving check** (page 4) and **Castling restrictions** (page 3).

![Hybrid search highlights Escaping check on page 2 and ranks page 4 above page 3](docs/screenshots/chess-hybrid.png)

### Hybrid search with reranking

Check **Rerank results** and repeat the same question. A MiniLM cross-encoder reads the question alongside each of the top 30 hybrid passages and reorders them by relevance. Remaining results keep their hybrid order.

**Escaping check** stays first. **Castling restrictions** moves from third to second, ahead of **Giving check**. That passage explains why you cannot castle to escape check.

![Hybrid search with reranking keeps page 2 first and moves page 3 above page 4](docs/screenshots/chess-reranked.png)

<details>
<summary>Compare both modes on a service agreement</summary>

For `written notice for termination`, both modes rank the 60-day termination clause above the 45-day renewal clause. The **Top 4 reranked** label confirms that the model rescored all four passages even though the order stayed the same.

![Hybrid search ranks termination above renewal](docs/screenshots/hybrid.png)

![Hybrid search with reranking keeps the same order](docs/screenshots/reranked.png)

</details>

## AI chat and citations

**Question** — When are invoices payable?

**Answer** — Invoices are payable within 30 days of receipt.

The next sentence gives a **10-day** deadline for disputing an invoice. Clicking **Page 1** highlights the payment rule so you can check which deadline applies.

![AI chat answers the invoice question with a clickable page 1 source and highlights the payment deadline](docs/screenshots/ai-chat.png)

*This screenshot uses local Qwen3 1.7B in a test session. The regular app uses Gemini for generated answers. The reading-room example above shows a local phrase lookup.*

| Feature | How to use it |
| --- | --- |
| Multi-page answers | Ask two related questions together, such as `When are invoices due and how much notice is required for early termination?` The app searches each part separately and combines up to five passages. |
| Follow-up questions | Select a citation and leave **Use previous source** checked. Ask `How long do I have to dispute it?` to reuse the selected excerpt as context. |
| Evidence checks | The app checks generated claims against the retrieved text, including numbers, units and conflicting statements. It can also quote a source directly. |
| Missing evidence | If the app cannot verify an answer, it can show related excerpts separately or decline to answer. Verify important details in the highlighted PDF. |


## Run locally

These instructions use Windows PowerShell, Python 3.14 and Node.js 24 with npm. Start from the repository root. The first setup downloads dependencies and local model files.

### 1. Install the backend and local models

```powershell
Set-Location backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe download_model.py
.\.venv\Scripts\python.exe download_reranker.py
.\.venv\Scripts\python.exe download_evidence.py
```

The scripts verify the downloaded files and store them under `backend/models/`. For a minimal viewer with exact search on text PDFs, you can skip the model downloads. Install all three for the full workflow.

### 2. Configure generated answers

For AI chat, create `backend/.env` and add the following line. Replace the placeholder with your own key. Keep this file private.

```dotenv
GEMINI_API_KEY=your_key_here
```

The optional `GEMINI_MODEL` setting defaults to `gemini-3.1-flash-lite`. You can use the viewer, search and matching short topic lookups without a key. Generated requests use your Gemini quota.

### 3. Start FastAPI

In the same backend terminal, run one server process. Sessions live in memory and cannot be shared across workers.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. Start React

Open a second PowerShell terminal at the repository root.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open [the app](http://127.0.0.1:5173) or [the interactive API docs](http://127.0.0.1:8000/docs). Vite forwards `/api` to FastAPI. Use the same hostname and browser profile to share a session. If the app cannot connect, check that both terminals are still running.

## How it works

| Stage | Implementation |
| --- | --- |
| Read | React, TypeScript and PDF.js render a scrollable PDF with zoom, fit-to-width and three reading themes. |
| Extract | FastAPI and PyMuPDF read text and word coordinates. Pages with sparse text and a large image get a background English OCR pass. Reading can begin while search and chat wait for OCR. |
| Search | Exact search finds whole words and phrases in page order. Semantic search uses local BGE embeddings. Hybrid search combines BM25 and semantic rankings with reciprocal rank fusion. |
| Rerank | An optional MiniLM cross-encoder rescores the first 30 hybrid candidates. Later results keep their hybrid order. The first semantic query builds the in-memory index and can take longer. |
| Answer | Short topic matches and some direct quotations can be returned locally. Two-part questions can retrieve evidence separately. The app can also look back one page to resolve references such as “this opening.” |
| Check | Local DeBERTa inference and rules check support, numbers, units and contradictions. When verification fails, the app can show related passages separately or decline to answer. |

**Limits and privacy**

- One active PDF per session, up to 25 MiB, 500 pages and 200,000 extracted words. A successful upload resets the 30-minute lifetime.
- Replacing or removing the PDF invalidates earlier citations. Expiration and server restarts also clear the session. The original file on your device is unchanged.
- Upload, OCR and search run locally. For generated answers, Gemini receives the question, up to five passages and, if enabled, up to 320 characters from the previous source. Only use documents you are authorized to share. The full chat transcript stays in the browser tab.
- OCR can misread scans, tables and notation. Verification can miss contradictions or reject valid answers. Check the highlighted source before relying on an answer.
- This is a local development app. Session count and total parser memory are uncapped. Keep the server on loopback and use trusted PDFs.

## API

Upload first and keep the session cookie for subsequent calls. Page numbers start at 1.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/documents/upload` | Upload a multipart `file`. Send `X-Background-OCR: 1` to begin reading before OCR finishes. |
| GET | `/api/documents/current` | Read filename, generation and counts. Check `X-PDF-progress` for OCR progress and `ETag` for the document version. |
| GET | `/api/documents/current/pdf` | Stream the active PDF to the viewer. |
| POST | `/api/search` | Search with `query`, `mode`, `limit`, `offset` and optional hybrid `rerank`. |
| POST | `/api/chat` | Send a `question` and optional `previous_citation`. Responses distinguish citations from related excerpts. |
| GET | `/api/citations/{id}` | Resolve a citation ID to a page, snippet and word rectangles in unrotated PDF points. |
| DELETE | `/api/documents/current` | Clear the session. Returns HTTP 204 even if already empty. |

Search and chat return HTTP 409 while background OCR is running. Wait for the progress header to clear. For exact search, matching ignores case and repeated whitespace, preserves punctuation and stays within each page.

## Testing

The backend suite uses simulated Gemini responses. Install the local models first, then run from `backend/`.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

For the browser suite, install Chrome and start both servers. Run from `frontend/`. Clearing the live-chat setting keeps provider calls simulated.

```powershell
$env:LIVE_CHAT = ''
$env:VIEWER_TEST_FILE = ''
npm.cmd run build
npm.cmd test -- upload.spec.js
```

### Evaluation and diagnostics

#### Search benchmark

Reranking moved a relevant page into first place on a net **9 additional queries** across the full benchmark. Top-1 accuracy rose from **90.29% to 95.43%** (+5.14 percentage points) over plain hybrid search. On the smaller holdout, reranking matched semantic search and beat plain hybrid by two correct first results.

| Search mode | Development Top-1 | Holdout Top-1 | Combined Top-1 | Recall@5 | Recall RMSE |
|---|---:|---:|---:|---:|---:|
| Exact | 24/133 | 6/42 | 17.14% | 17.14% | 0.9103 |
| Semantic | 125/133 | 40/42 | 94.29% | 99.43% | 0.0756 |
| Hybrid | 120/133 | 38/42 | 90.29% | 99.43% | 0.0756 |
| Hybrid with reranking | 127/133 | 40/42 | 95.43% | 99.43% | 0.0756 |

The local benchmark ran 200 queries in four modes across 10 synthetic PDFs (800 searches). The 150 development and 50 holdout queries share question templates. We excluded 25 unsupported queries from ranking metrics because they have no relevant page. Exact requires literal wording, so natural-language questions often produce no match.

Top-1 counts a hit when the first page is relevant. We deduplicate pages in the first 10 results, then measure the share of each query's relevant pages found in the first five unique pages. The last two columns show mean recall and the root mean square shortfall from perfect recall across all 175 answerable queries. These scores measure retrieval only. Chat quality and long-document performance require separate tests.

Run `python evaluation/search_benchmark.py` from `backend/` with the local models and OCR installed. See the [benchmark script](backend/evaluation/search_benchmark.py) and [per-query rankings](backend/evaluation/search_ranks.csv). No Gemini requests are required.

#### Other checks

- **Functional checks** — 64 backend tests passed at this checkpoint. The browser suite covers upload, replacement, search, viewer controls, citations and scan status.
- **Development check** — On 10 previously used chess questions, 8 answers were fully supported, 1 was partial, and 1 unsupported request was correctly refused. Five requests used local Qwen and five used direct extraction. The set informed development, so these results do not estimate live Gemini accuracy or performance on unseen documents.
- **Earlier baseline** — The [offline evaluation report](backend/evaluation/REPORT.md) covers the same 150 synthetic development questions. It predates the latest OCR and chat changes.

For a local trace, install Ollama, make `qwen3:1.7b` available and start the local Ollama service. From `backend/`, run the command below. The diagnostic uses a separate in-process app and prints answers and verification decisions to the terminal. Add `--full` only when it is safe to display retrieved text.

```powershell
.\.venv\Scripts\python.exe diagnose_chat.py ..\frontend\public\reading-room.pdf "When does the reading room open?"
```
