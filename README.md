# Found It

**Search a PDF, ask a question and jump to the words behind the answer.** Found It keeps the document and its sources side by side. Click a search result or a citation to open the matching page and highlight the passage.

[Run locally](#run-locally) · [Try the sample](#try-the-sample) · [How it works](#how-it-works) · [API](#api) · [Testing](#testing)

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

- **Functional checks** — 64 backend tests passed at this checkpoint. The browser suite covers upload, replacement, search, viewer controls, citations and scan status.
- **Development check** — On 10 previously used chess questions, 8 answers were fully supported, 1 was partial, and 1 unsupported request was correctly refused. Five requests used local Qwen and five used direct extraction. The set informed development, so these results do not estimate live Gemini accuracy or performance on unseen documents.
- **Earlier baseline** — The [offline evaluation report](backend/evaluation/REPORT.md) covers a separate set of 150 synthetic development questions. It predates the latest OCR and chat changes.

For a local trace, install Ollama, make `qwen3:1.7b` available and start the local Ollama service. From `backend/`, run the command below. The diagnostic uses a separate in-process app and prints answers and verification decisions to the terminal. Add `--full` only when it is safe to display retrieved text.

```powershell
.\.venv\Scripts\python.exe diagnose_chat.py ..\frontend\public\reading-room.pdf "When does the reading room open?"
```
