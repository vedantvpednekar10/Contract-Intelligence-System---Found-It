"""Generate an offline interactive HTML scorecard and Markdown report."""
from score import *
import html

pct=lambda x:f"{x*100:.1f}%"
def table(header,rows):
    return "\n".join(["| "+" | ".join(header)+" |","|"+"---|"*len(header)]+["| "+" | ".join(str(v) for v in row)+" |" for row in rows])

def ranking(results):
    return table(["Configuration","n","R@1","R@3","R@5","R@10","MRR@10","nDCG@10","Top-1 accuracy","RMSE","All gold @5"],
        [[k,v["n"]]+[f"{value:.3f}" for value in list(v.values())[1:]] for k,v in results.items()])

targets=[
 ("Retrieval Recall@5",ret["reranked"]["R5"],.9,.97),
 ("MRR@10",ret["reranked"]["MRR10"],.85,.95),
 ("Factual correctness",chat["factual"]["value"],.9,.97),
 ("Answer faithfulness",chat["faithfulness"]["value"],.95,.99),
 ("Citation precision",chat["citation"]["value"],.95,.99),
 ("Exact highlight",chat["exact_highlight"]["value"],.95,.99),
 ("Unsupported rejection",chat["rejection"]["value"],.95,.99),
 ("Isolation probes",mean(v for _,v in data["isolation"]),1,1),
 ("Page set accuracy",chat["page"]["value"],.99,.99),
 ("Text span F1",chat["span_f1"]["value"],.95,.95),
 ("Overlay IoU ≥ 0.8",data["overlay"]["value"],.99,.99)]
def times(t):
    return table(["Configuration","P50 ms","P95 ms","P99 ms"],[[k]+[f"{n:.2f}" for n in v.values()] for k,v in t.items()])
report=f"""# Found It | Offline evaluation

**Decision: keep BGE + hybrid + reranking. Prioritize evidence selection and abstention before model changes.**
This is a development baseline on synthetic English documents. No Gemini traffic, no private documents, no change to the production provider. Local Ollama Qwen3 1.7B answered all 150 questions. Its accuracy cannot be transferred to Gemini.

## Findings

- {sum(x['correct'] for x in grades)}/150 questions passed the strict answer rubric. Direct questions passed 30/32 and paraphrases 16/32.
- Reranked search recovered all required pages in 125/133 answerable cases. Of the eight misses, seven required text on image-only pages. D06-08 missed a deposit refund paraphrase. Exact phrases passed 23/24.
- D07-15 asked for an absent parking price. The local model used the activation fee of 1146 USD. Reject answers that bind a correct number to the wrong subject. D01-07 confused priority notice with probation. D06-07 imported a condition from another column.
- Exact question-level highlights scored zero because the cited passage includes surrounding text. The browser positioned 84/84 measured word boxes correctly. The two checks measure different failures. Narrow the citation to the supporting sentence before drawing it.
- On 306 similar invoice pages, exact and lexical lookups found every ID first. Prefer literal retrieval for identifiers. Both reranked pipelines reached 30/30 Recall@5 and 29/30 Top-1. The alternative embedding did not improve that test. Keep the installed BGE pipeline.
- Do not tune on the holdout. Repeat on longer clauses, unrelated layouts and reviewed contracts after OCR and evidence changes. These fixtures are deliberately simple and template-related.

## Acceptance checks

Targets come from the supplied brief. Passing a probe is limited to the scenarios run.

{table(["Metric","Measured","MVP","Higher target","MVP result"],[[n,pct(v),pct(a),pct(b),"Pass" if v>=a else "Miss"] for n,v,a,b in targets])}

## Retrieval on the development set

{ranking(ret)}

R@k is mean per-question fraction of gold pages present by rank k. Each page holds one short passage. All-gold@5 requires every gold page. Missing evidence including scans counts as missed. MRR uses reciprocal rank of the first gold item through rank 10, zero for misses. nDCG uses binary gains with log2(rank+1) discount and ideal ordering. Top-1 accuracy accepts any gold page. Retrieval RMSE is sqrt(mean((1 - Recall@5)^2)), a unitless coverage error, not a calibrated probability error. Unsupported prompts are excluded. Literal mode uses only phrase queries. BM25 uses the app's coverage-first tie policy. Qwen denotes Qwen3-Embedding-0.6B + the same BM25, fusion and MiniLM reranker. With ten or fewer candidates both rerankers see the same pool. R@10 mostly measures extraction on these short documents.

## Separate 306-page stress test

{ranking(long)}

30 identifiers spread across the PDF, including pages 88 and 306. Literal uses the ID alone. Other configurations receive a question containing the ID. The document has repeated language with changing codes. This is an identifier task, not a broad semantic test.

## Local chat

{table(["Question type","Passed","Total","Accuracy"],[[k,v["count"],v["n"],pct(v["value"])] for k,v in data["categories"].items()])}

{table(["Measure","Score","Denominator"],[[k,pct(v["value"]),v["n"]] for k,v in chat.items()])}

- Answer accuracy uses the exact set of reference numeric values ignoring section numbers, with assistant review of unsupported claims and qualifiers. Unsupported questions require the app's explicit fallback. Factual correctness uses answerable cases only. Faithfulness uses assistant review of 127 emitted answers versus cited text, excluding abstentions. This is a single AI review, with no independent human validation. See review.json and cases.csv. Relevance is a proxy for including at least one required number. Completeness averages the fraction of required numbers present. These proxies cannot detect every swapped label or incorrect unit.
- Day RMSE = **{data['day_rmse']['value']:.2f} days** across {data['day_rmse']['n']}/{data['day_rmse']['eligible']} single-duration prompts with exactly one returned day count. Missing or ambiguous predictions are excluded here but remain in accuracy. No mixing days and money. No RMSE threshold was supplied.
- Citation precision checks for a cited gold page containing the reference sentence. Page set accuracy requires the exact gold page set for an answerable question. Neither proves the generated interpretation. Span F1 uses overlap of page-tagged word counts, preserving multiplicity, averaged across answerable prompts with missing evidence scored zero. Exact highlight requires identical page-tagged word counts. These are proxies for text alignment; word order is not measured.
- Browser geometry compares actual overlay DOM rectangles to independently laid out text positions relative to the canvas, not pixel segmentation. Minimum IoU {data['min_iou']:.4f}, mean {data['mean_iou']:.4f}. Four fixtures cover multi-line, 90-degree rotation, columns and a table at three scales each. The image-only case correctly produced no text result but fails coverage. Repeated words are tested in the API suite.

## Timings and memory

{times(timing)}

Warm 10-page fixtures, 150 observations per method. Search and chat include in-process FastAPI requests via ASGI. Chat includes local generation, excludes later citation fetch. BM25 is timed in process directly. Qwen retrieval includes local embedding RPC, retrieval and reranking. These paths have different overheads. Reranked search P95 is below 500 ms and warm local chat P95 is below 8 s. The initial local model warmup took about 44 seconds on this run. No external Gemini latency was measured.

Upload through first hybrid response including indexing, three runs per type:

{times(perf)}

The 10-page text fixture meets 10 seconds. Sparse synthetic PDFs have far fewer tokens than real contracts. Three samples do not establish reliable tail latency. GPU RTX 5060 Laptop, CPU Ryzen 9 9955HX, roughly 16 GB RAM. Peak sampled Python evaluator RSS {data["peak"]:.2f} MiB excludes Ollama and GPU memory. RSS decreases by document after deletion and GC in MiB: {data['release']}. Median {np.median(data['release']):.2f} MiB. Allocator retention is not evidence of physical erasure. The measurement includes benchmark objects.

## Privacy probes

{table(["Probe","Outcome"],[[n,"Pass" if v else "FAIL"] for n,v in data["isolation"]])}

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
"""
(R/"REPORT.md").write_text(report,encoding="utf8")
template="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Found It | Evaluation</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4ecdb;color:#282118;font:16px Georgia,serif}
main{max-width:1180px;margin:auto;padding:36px 4vw}header{display:flex;justify-content:space-between;align-items:center;border-bottom:3px double #bcae96;padding-bottom:18px}
b{font-size:26px}small,label,th,button,select,input,.tag{font:13px system-ui,sans-serif}small,.tag{color:#7b3328;letter-spacing:.08em}
h1{font-size:clamp(36px,6vw,70px);font-weight:400;letter-spacing:-.05em;margin:34px 0 10px}p{line-height:1.55;margin:10px 0}
h2{font-size:27px;margin:34px 0 12px}section{border-top:1px solid #bcad94;margin-top:25px;padding-top:4px}
.cards{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));margin:26px 0}
article{padding:18px;background:#fff9eb;border:1px solid #dbceb6;border-radius:6px}article strong{display:block;font-size:34px;margin-top:10px}
input,select,button{color:inherit;background:#fff9eb;border:1px solid #b4a389;padding:9px;border-radius:5px;max-width:100%}
button,select{cursor:pointer}button{background:#762c25;color:white}table{width:100%;border-collapse:collapse;text-align:left;font-variant-numeric:tabular-nums}
td,th{padding:10px 7px;border-bottom:1px solid #dbcdb6}th{font-weight:bold}td input{width:85px}
.scroll{overflow:auto}.pass{color:#196241}.fail{color:#972416}.filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
details{border-bottom:1px solid #cdbda3;padding:14px 0}summary{cursor:pointer;line-height:1.5}
a{color:#762c25}footer{margin:32px 0}
</style><main><header><b>Found It.</b><small>OFFLINE EVALUATION</small></header>
<h1>Search finds the clause.<br><em>Does chat get it right?</em></h1>
<p>150 synthetic development questions · 8 documents · 50 questions reserved · Local Qwen3 1.7B · No Gemini requests</p>
<div class="cards" id="cards"></div>
<p>Review paraphrases and missing evidence first. Page coordinates aligned, but citations frequently selected the entire passage.</p>
<section><h2>Acceptance checks</h2><div class="filters"><select id="level" aria-label="Target profile"><option>MVP</option><option>Higher confidence</option></select>
<button id="reset">Reset thresholds</button><span id="count"></span></div><p>Edit percentage targets to explore tradeoffs. Measured values stay fixed. Isolation must always pass.</p>
<div class="scroll"><table><thead><tr><th>Measure</th><th>Observed</th><th>Target %</th><th>Result</th></tr></thead><tbody id="gates"></tbody></table></div></section>
<section><h2>Retrieval comparison</h2><select id="suite" aria-label="Benchmark"><option>Development</option><option>306-page stress test</option></select>
<div class="scroll"><table id="ranks"></table></div><p>Top-1 accuracy counts a relevant first passage. RMSE is the shortfall from full evidence coverage at five. Lower is better.</p></section>
<section><h2>Answer audit</h2>
<div class="filters"><select id="kind" aria-label="Category"><option value="">All categories</option></select><select id="status" aria-label="Status"><option>Failures</option><option>All cases</option><option>Passes</option></select><input id="filter" placeholder="Question or ID" aria-label="Question or ID"><span id="matches"></span></div>
<div id="cases"></div></section>
<footer><a href="REPORT.md">Method and timing report</a> · <a href="cases.csv">Case data</a> · <a href="metrics.json">Metrics JSON</a></footer>
</main><script>
const {data,targets,grades}=PAYLOAD;
const el=id=>document.getElementById(id),pct=v=>(v*100).toFixed(1)+'%';
el('cards').innerHTML=[['Recall @ 5',pct(data.retrieval.reranked.R5)],['Local chat accuracy',pct(data.chat.accuracy.value)],['Day RMSE',data.day_rmse.value.toFixed(2)+' d'],['Citation precision',pct(data.chat.citation.value)],['Span F1',pct(data.chat.span_f1.value)]].map(([k,v])=>'<article>'+k+'<strong>'+v+'</strong></article>').join('');
function gates(){
 el('gates').innerHTML=targets.map(([k,v,a,b],i)=>'<tr><td>'+k+'</td><td>'+pct(v)+'</td><td><input type="number" aria-label="'+k+'" min="0" max="100" step=".1" value="'+(100*(el('level').selectedIndex?b:a)).toFixed(1)+'" '+(i===7?'disabled':'')+'></td><td></td></tr>').join('');
 check()
}
function check(){
 let pass=0
 Array.from(el('gates').rows).forEach((tr,i)=>{const field=tr.querySelector('input'),ok=field.validity.valid&&field.value!==''&&targets[i][1]*100>=Number(field.value)
 tr.cells[3].className=ok?'pass':'fail';tr.cells[3].textContent=ok?'Pass':'Miss';pass+=Number(ok)})
 el('count').textContent=pass+' of '+targets.length+' met'
}
el('gates').oninput=check;el('reset').onclick=el('level').onchange=gates;gates()
function compare(){
 const rows=Object.entries(el('suite').selectedIndex?data.stress:data.retrieval)
 el('ranks').innerHTML='<tr><th>Method</th>'+Object.keys(rows[0][1]).map(k=>'<th>'+k+'</th>').join('')+'</tr>'+rows.map(([m,v])=>'<tr><td>'+m+'</td>'+Object.values(v).map((x,i)=>'<td>'+(i?x.toFixed(3):x)+'</td>').join('')+'</tr>').join('')
}
el('suite').onchange=compare;compare()
Object.keys(data.categories).forEach(k=>el('kind').add(new Option(k,k)))
function audit(){
 let list=el('cases');list.replaceChildren()
 for(const g of grades){
  if(el('kind').value&&g.kind!==el('kind').value)continue
  if([g.correct,false,!g.correct][el('status').selectedIndex])continue
  if(!(g.id+' '+g.question).toLowerCase().includes(el('filter').value.toLowerCase()))continue
  const item=document.createElement('details'),title=document.createElement('summary')
  title.textContent=(g.correct?'Pass':'Miss')+'  ·  '+g.id+'  ·  '+g.question
  title.className=g.correct?'pass':'fail';item.append(title)
  for(const s of ['Expected — '+g.reference,'Local answer — '+g.answer,'Gold pages '+(g.gold.join(', ')||'none')+' · Cited pages '+(g.pages.join(', ')||'none'),g.issue]){
   if(s){let p=document.createElement('p');p.textContent=s;item.append(p)}
  }
  list.append(item)
 }
 el('matches').textContent=list.children.length+' cases'
}
for(const k of ['kind','status','filter'])el(k).oninput=audit
audit()
</script></html>"""
payload=json.dumps(dict(data=data,targets=targets,grades=grades)).replace("<",r"\u003c")
(R/"dashboard.html").write_text(template.replace("PAYLOAD",payload),encoding="utf8")
