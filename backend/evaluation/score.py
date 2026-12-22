"""Score the saved synthetic outputs. No inference or network needed."""
import json, re, math, csv
from pathlib import Path
import numpy as np
from statistics import mean
from collections import Counter
R=Path(__file__).resolve().parent
read=lambda path:json.loads((R/path).read_text())
docs=read("gold.json")[:8]
runs=[read(f"results/dev{i}.json") for i in range(8)]
pairs=[]
for doc,run in zip(docs,runs,strict=True):
    for gold,row in zip(doc["cases"],run["rows"],strict=True):
        assert gold["id"]==row["id"]
        pairs.append((doc,gold,row))
assert len(pairs)==150
def rank_scores(items):
    out=[]
    for gold,hits in items:
        g=set(gold)
        if not g:continue
        gain=[int(h in g) for h in hits[:10]]
        recall=[len(g.intersection(hits[:k]))/len(g) for k in [1,3,5,10]]
        dcg=sum(v/math.log2(i+2) for i,v in enumerate(gain))
        ideal=sum(1/math.log2(i+2) for i in range(min(10,len(g))))
        out.append([*recall,1/(gain.index(1)+1) if 1 in gain else 0,dcg/ideal,
                    int(bool(gain and gain[0])),(1-recall[2])**2,int(recall[2]==1)])
    scores=np.mean(out,axis=0)
    scores[-2]=math.sqrt(scores[-2])
    return dict(n=len(out),**dict(zip("R1 R3 R5 R10 MRR10 nDCG10 Top1 RMSE Complete5".split(),scores)))
def cuts(values):
    return dict(zip(["p50","p95","p99"],np.percentile(values,[50,95,99])))
modes=["bge","bm25","hybrid","reranked","qwen"]
ret={m:rank_scores((g["gold"],r["ranks"][m]) for d,g,r in pairs) for m in modes}
ret["literal-phrases"]=rank_scores((g["gold"],r["ranks"]["literal"]) for d,g,r in pairs if g["kind"]=="phrase")
stress=read("stress.json")
long={m:rank_scores(([r["page"]],r["pages"]) for r in stress if r["mode"]==m) for m in ["exact","semantic","bm25","hybrid","reranked","qwen"]}
timing={m:cuts([r["ms"][m] for d,g,r in pairs]) for m in ["literal",*modes,"chat"]}
# Human-readable review notes are tied to THIS local batch, not automatically
# assigned to future answers. They flag unsupported relationships and qualifiers.
notes={
"D01-07":"Priority resignation notice was called probation.",
"D02-05":"Mixes return, breach and priority confidentiality deadlines.",
"D02-06":"Adds an unsupported maximum to a fixed penalty.",
"D02-07":"Several unrelated terms were called inspection periods.",
"D02-11":"Claims varying retention periods without supporting evidence.",
"D06-07":"Adds a condition from the adjacent administrative column.",
"D07-15":"Invents a parking price from the activation fee.",
"D08-01":"Mistakes the maintenance interval for repair time.",
"D08-03":"Calls current values obsolete and misidentifies the allowance.",
"D08-07":"Uses the renewal window for coverage.",
"D08-08":"Equates escalation and response deadlines.",
"D08-12":"Substitutes a renewal window for the maintenance interval.",
"D08-13":"Uses the approval deadline for the response deadline.",
"D08-17":"Answers priority repair with the escalation period."}
# D08-09 accurately states an unrelated fact. It fails answer accuracy and relevance.
review_file=R/"review.json"
if not review_file.exists():
    review_file.write_text(json.dumps({r["id"]:dict(answer=r["answer"],issue=notes.get(r["id"],"")) for d,g,r in pairs},indent=2))
review=read("review.json")
def ratio(vals):
    return dict(value=mean(vals) if vals else None,n=len(vals),count=sum(vals))
def grade(doc,g,r):
    answer=r["answer"]
    pred=set(re.findall(r"\d+",re.sub(r"(?i)section\s+\d+","",answer)))
    target=set(g["values"])
    cs=r["citations"]
    refused=not r["error"] and not cs and "enough evidence" in answer
    entry=review[r["id"]]
    reviewed=entry["answer"]==answer
    issue=entry["issue"] if reviewed else "Needs review"
    correct=bool(cs and pred==target and not issue) if target else refused
    pages={c["page"] for c in cs}
    gold=set(g["gold"])
    def tokens(page,words):
        return Counter((page,w) for w in words)
    truth=Counter()
    found=Counter()
    for n in gold:truth+=tokens(n,doc["pages"][n-1]["text"].split())
    for c in cs:found+=tokens(c["page"],[w["text"] for w in c["words"]])
    tp=sum((truth&found).values())
    f1=2*tp/max(1,sum(truth.values())+sum(found.values()))
    supported=[c["page"] in gold and doc["pages"][c["page"]-1]["text"] in c["text"] for c in cs]
    return dict(id=g["id"],kind=g["kind"],question=g["query"],reference=g["reference"],answer=answer,
        correct=correct,issue=issue,abstain=g["abstain"],refused=refused,reviewed=reviewed,
        faithful=not issue if cs and reviewed else None,
        cites=supported,pages=sorted(pages),gold=sorted(gold),page_correct=pages==gold,
        recall5=len(gold.intersection(r["ranks"]["reranked"][:5]))/max(1,len(gold)),
        complete=len(target&pred)/max(1,len(target)),relevant=bool(pred&target),
        span_f1=f1,exact_span=truth==found,chat_ms=r["ms"]["chat"])
grades=[grade(*p) for p in pairs]
supported=[x for x in grades if not x["abstain"]]
days=[]; eligible=0
for d,g,r in pairs:
    if len(g["gold"])!=1 or "days" not in g["reference"]:continue
    eligible+=1
    vals=re.findall(r"(\d+)\s+days?\b",r["answer"],re.I)
    if len(vals)==1:days.append((int(vals[0])-int(g["values"][0]))**2)
chat=dict(accuracy=ratio([x["correct"] for x in grades]),
 factual=ratio([x["correct"] for x in supported]),
 numeric_relevance=ratio([x["relevant"] for x in supported]),
 completeness=ratio([x["complete"] for x in supported]),
 faithfulness=ratio([x["faithful"] for x in grades if x["faithful"] is not None]),
 rejection=ratio([x["refused"] for x in grades if x["abstain"]]),
 citation=ratio([ok for x in grades for ok in x["cites"]]),
 page=ratio([x["page_correct"] for x in supported]),
 span_f1=ratio([x["span_f1"] for x in supported]),
 exact_highlight=ratio([x["exact_span"] for x in supported]))
browser=read("browser.json")
ious=[v for case in browser for v in case.get("ious",[])]
privacy=read("isolation.json")
perf={key:cuts([t for k,u,t in privacy["timings"] if k==key]) for key,_,_ in privacy["timings"]}
data=dict(retrieval=ret,stress=long,timing=timing,chat=chat,day_rmse=dict(value=math.sqrt(mean(days)),n=len(days),eligible=eligible),
    categories={k:ratio([x["correct"] for x in grades if x["kind"]==k]) for k in sorted({x["kind"] for x in grades})},
    overlay=ratio([v>=.8 for v in ious]),min_iou=min(ious),mean_iou=mean(ious),isolation=privacy["checks"],ingest=perf,
    peak=max(r["peak"] for r in runs),release=[round(r["active"]-r["after"],2) for r in runs],
    errors=sum(bool(r["error"]) for d,g,r in pairs))
(R/"metrics.json").write_text(json.dumps(data,indent=2))
with (R/"cases.csv").open("w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=list(grades[0]))
    w.writeheader()
    w.writerows(grades)
if __name__=="__main__":
    print("Local Qwen3 chat",chat["accuracy"],"days",data["day_rmse"])
    for key,r in ret.items(): print(key,round(r["R5"],4),round(r["MRR10"],4))
