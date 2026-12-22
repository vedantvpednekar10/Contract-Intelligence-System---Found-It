# Found It | Offline evaluation

**Decision: keep BGE + hybrid + reranking. Prioritize evidence selection and abstention before model changes.**
This is a development baseline on synthetic English documents. No Gemini traffic, no private documents, no change to the production provider. Local Ollama Qwen3 1.7B answered all 150 questions. Its accuracy cannot be transferred to Gemini.

## Findings

- 125/150 questions passed the strict answer rubric. Direct questions passed 30/32 and paraphrases 16/32.
- Reranked search recovered all required pages in 125/133 answerable cases. Of the eight misses, seven required text on image-only pages. D06-08 missed a deposit refund paraphrase. Exact phrases passed 23/24.
- D07-15 asked for an absent parking price. The local model used the activation fee of 1146 USD. Reject answers that bind a correct number to the wrong subject. D01-07 confused priority notice with probation. D06-07 imported a condition from another column.
- Exact question-level highlights scored zero because the cited passage includes surrounding text. The browser positioned 84/84 measured word boxes correctly. The two checks measure different failures. Narrow the citation to the supporting sentence before drawing it.
- On 306 similar invoice pages, exact and lexical lookups found every ID first. Prefer literal retrieval for identifiers. Both reranked pipelines reached 30/30 Recall@5 and 29/30 Top-1. The alternative embedding did not improve that test. Keep the installed BGE pipeline.
- Do not tune on the holdout. Repeat on longer clauses, unrelated layouts and reviewed contracts after OCR and evidence changes. These fixtures are deliberately simple and template-related.

## Acceptance checks

Targets come from the supplied brief. Passing a probe is limited to the scenarios run.

| Metric | Measured | MVP | Higher target | MVP result |
|---|---|---|---|---|
| Retrieval Recall@5 | 94.0% | 90.0% | 97.0% | Pass |
| MRR@10 | 91.7% | 85.0% | 95.0% | Pass |
| Factual correctness | 82.0% | 90.0% | 97.0% | Miss |
| Answer faithfulness | 89.0% | 95.0% | 99.0% | Miss |
| Citation precision | 80.4% | 95.0% | 99.0% | Miss |
| Exact highlight | 0.0% | 95.0% | 99.0% | Miss |
| Unsupported rejection | 94.1% | 95.0% | 99.0% | Miss |
| Isolation probes | 100.0% | 100.0% | 100.0% | Pass |
| Page set accuracy | 83.5% | 99.0% | 99.0% | Miss |
| Text span F1 | 30.7% | 95.0% | 95.0% | Miss |
| Overlay IoU ≥ 0.8 | 100.0% | 99.0% | 99.0% | Pass |

## Retrieval on the development set

| Configuration | n | R@1 | R@3 | R@5 | R@10 | MRR@10 | nDCG@10 | Top-1 accuracy | RMSE | All gold @5 |
|---|---|---|---|---|---|---|---|---|---|---|
| bge | 133 | 0.767 | 0.925 | 0.932 | 0.947 | 0.904 | 0.914 | 0.880 | 0.260 | 0.932 |
| bm25 | 133 | 0.624 | 0.737 | 0.737 | 0.737 | 0.737 | 0.737 | 0.737 | 0.513 | 0.737 |
| hybrid | 133 | 0.729 | 0.917 | 0.932 | 0.947 | 0.881 | 0.898 | 0.842 | 0.260 | 0.932 |
| reranked | 133 | 0.789 | 0.925 | 0.940 | 0.947 | 0.917 | 0.924 | 0.902 | 0.245 | 0.940 |
| qwen | 133 | 0.789 | 0.925 | 0.940 | 0.947 | 0.917 | 0.924 | 0.902 | 0.245 | 0.940 |
| literal-phrases | 24 | 0.958 | 0.958 | 0.958 | 0.958 | 0.958 | 0.958 | 0.958 | 0.204 | 0.958 |

R@k is mean per-question fraction of gold pages present by rank k. Each page holds one short passage. All-gold@5 requires every gold page. Missing evidence including scans counts as missed. MRR uses reciprocal rank of the first gold item through rank 10, zero for misses. nDCG uses binary gains with log2(rank+1) discount and ideal ordering. Top-1 accuracy accepts any gold page. Retrieval RMSE is sqrt(mean((1 - Recall@5)^2)), a unitless coverage error, not a calibrated probability error. Unsupported prompts are excluded. Literal mode uses only phrase queries. BM25 uses the app's coverage-first tie policy. Qwen denotes Qwen3-Embedding-0.6B + the same BM25, fusion and MiniLM reranker. With ten or fewer candidates both rerankers see the same pool. R@10 mostly measures extraction on these short documents.

## Separate 306-page stress test

| Configuration | n | R@1 | R@3 | R@5 | R@10 | MRR@10 | nDCG@10 | Top-1 accuracy | RMSE | All gold @5 |
|---|---|---|---|---|---|---|---|---|---|---|
| exact | 30 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| semantic | 30 | 0.100 | 0.133 | 0.133 | 0.267 | 0.137 | 0.167 | 0.100 | 0.931 | 0.133 |
| bm25 | 30 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.000 |
| hybrid | 30 | 0.567 | 0.700 | 0.767 | 0.867 | 0.660 | 0.708 | 0.567 | 0.483 | 0.767 |
| reranked | 30 | 0.967 | 1.000 | 1.000 | 1.000 | 0.983 | 0.988 | 0.967 | 0.000 | 1.000 |
| qwen | 30 | 0.967 | 1.000 | 1.000 | 1.000 | 0.983 | 0.988 | 0.967 | 0.000 | 1.000 |

30 identifiers spread across the PDF, including pages 88 and 306. Literal uses the ID alone. Other configurations receive a question containing the ID. The document has repeated language with changing codes. This is an identifier task, not a broad semantic test.

## Local chat

| Question type | Passed | Total | Accuracy |
|---|---|---|---|
| direct | 30 | 32 | 93.8% |
| edge | 20 | 21 | 95.2% |
| multi | 22 | 24 | 91.7% |
| paraphrase | 16 | 32 | 50.0% |
| phrase | 21 | 24 | 87.5% |
| unsupported | 16 | 17 | 94.1% |

| Measure | Score | Denominator |
|---|---|---|
| accuracy | 83.3% | 150 |
| factual | 82.0% | 133 |
| numeric_relevance | 87.2% | 133 |
| completeness | 86.8% | 133 |
| faithfulness | 89.0% | 127 |
| rejection | 94.1% | 17 |
| citation | 80.4% | 184 |
| page | 83.5% | 133 |
| span_f1 | 30.7% | 133 |
| exact_highlight | 0.0% | 133 |

- Answer accuracy uses the exact set of reference numeric values ignoring section numbers, with assistant review of unsupported claims and qualifiers. Unsupported questions require the app's explicit fallback. Factual correctness uses answerable cases only. Faithfulness uses assistant review of 127 emitted answers versus cited text, excluding abstentions. This is a single AI review, with no independent human validation. See review.json and cases.csv. Relevance is a proxy for including at least one required number. Completeness averages the fraction of required numbers present. These proxies cannot detect every swapped label or incorrect unit.
- Day RMSE = **10.74 days** across 75/86 single-duration prompts with exactly one returned day count. Missing or ambiguous predictions are excluded here but remain in accuracy. No mixing days and money. No RMSE threshold was supplied.
- Citation precision checks for a cited gold page containing the reference sentence. Page set accuracy requires the exact gold page set for an answerable question. Neither proves the generated interpretation. Span F1 uses overlap of page-tagged word counts, preserving multiplicity, averaged across answerable prompts with missing evidence scored zero. Exact highlight requires identical page-tagged word counts. These are proxies for text alignment; word order is not measured.
- Browser geometry compares actual overlay DOM rectangles to independently laid out text positions relative to the canvas, not pixel segmentation. Minimum IoU 0.9933, mean 0.9976. Four fixtures cover multi-line, 90-degree rotation, columns and a table at three scales each. The image-only case correctly produced no text result but fails coverage. Repeated words are tested in the API suite.

## Timings and memory

| Configuration | P50 ms | P95 ms | P99 ms |
|---|---|---|---|
| literal | 1.23 | 1.65 | 1.83 |
| bge | 5.65 | 6.86 | 7.70 |
| bm25 | 0.03 | 0.05 | 0.08 |
| hybrid | 5.01 | 6.56 | 7.36 |
| reranked | 28.17 | 35.05 | 36.68 |
| qwen | 38.25 | 45.78 | 51.74 |
| chat | 210.31 | 311.76 | 456.24 |

Warm 10-page fixtures, 150 observations per method. Search and chat include in-process FastAPI requests via ASGI. Chat includes local generation, excludes later citation fetch. BM25 is timed in process directly. Qwen retrieval includes local embedding RPC, retrieval and reranking. These paths have different overheads. Reranked search P95 is below 500 ms and warm local chat P95 is below 8 s. The initial local model warmup took about 44 seconds on this run. No external Gemini latency was measured.

Upload through first hybrid response including indexing, three runs per type:

| Configuration | P50 ms | P95 ms | P99 ms |
|---|---|---|---|
| 1 page | 6.96 | 7.86 | 7.94 |
| 10 pages | 21.40 | 22.93 | 23.06 |
| 10 mixed | 27.07 | 27.58 | 27.62 |
| 100 pages | 83.82 | 84.01 | 84.02 |
| 306 pages | 222.64 | 236.92 | 238.19 |

The 10-page text fixture meets 10 seconds. Sparse synthetic PDFs have far fewer tokens than real contracts. Three samples do not establish reliable tail latency. GPU RTX 5060 Laptop, CPU Ryzen 9 9955HX, roughly 16 GB RAM. Peak sampled Python evaluator RSS 303.06 MiB excludes Ollama and GPU memory. RSS decreases by document after deletion and GC in MiB: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 12.06]. Median 0.00 MiB. Allocator retention is not evidence of physical erasure. The measurement includes benchmark objects.

## Privacy probes

| Probe | Outcome |
|---|---|
| Parallel users | Pass |
| Foreign citation blocked | Pass |
| Cleared vectors, ranking and citations | Pass |
| Old PDF blocked | Pass |
| Old citation invalidated | Pass |
| Old question context blocked | Pass |
| Old evidence absent in exact | Pass |
| Old evidence absent in semantic | Pass |
| Old evidence absent in hybrid | Pass |
| New answer only | Pass |
| Session removed | Pass |
| Deleted document inaccessible | Pass |
| No spool rollover through 1.2 MB | Pass |
| Sentinel absent from captured Python logs | Pass |

Run the 32-test backend suite as a separate gate for late uploads, stale searches, chat replacement, deletion, expiry and old IDs. The isolation harness uses a deterministic fake provider for canary checks. Logs checked are Python logging events in this process only. The 1.2 MB upload detects spool rollover. OS swap, crash dumps, browser caches, server access logs and storage internals were not forensically inspected. No assertion of secure erasure. Any observed cross-session leak blocks acceptance.

## Reproduce

Use the backend virtual environment with the existing BGE and MiniLM downloads, psutil, and local Ollama models qwen3:1.7b (8f68893c685c) and qwen3-embedding:0.6b (ac6da0dfba84). Never substitute a cloud model. The runner patches both provider functions, uses in-process FastAPI, and sends synthetic text only to 127.0.0.1. No .env key required. Model temperature 0, seed 42, thinking off, num_ctx 2048. Synthetic labels are authored before scoring, not from retrieval outputs.

From backend in PowerShell with the venv activated:

1. python evaluation/fixtures.py generates gold.json (200 questions, 10 PDFs generated in memory). D01–D08 development, D09–D10 reserved and not evaluated. Total types: 40 direct, 40 paraphrases, 30 phrases, 30 multi, 25 unsupported, 35 edges.
2. python evaluation/run.py generates results/dev0.json through dev7.json. Completed files are skipped. Archive the results directory before rerunning inference. Keep review.json with the baseline. Review changed outputs independently before comparing scores.
3. python evaluation/stress.py and python evaluation/isolation.py create the supplemental measurements. Run python -m unittest discover -s tests for regressions.
4. With both local servers running, from frontend run npm test -- evaluation.spec.js for browser.json. Do not enable LIVE_CHAT.
5. From backend run python evaluation/report.py to rescore, write metrics.json, cases.csv and dashboard.html. This last step works with saved results without running the models.

This is a local evaluation artifact, not a change to the app's live session or production chat behavior.
