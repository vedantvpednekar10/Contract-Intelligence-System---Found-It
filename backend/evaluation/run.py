"""Run from backend with the app venv. All outbound model traffic is loopback only."""
import asyncio, time, json, sys, gc, threading, platform
from pathlib import Path
from unittest.mock import patch
import httpx, psutil, numpy as np
from fixtures import ROOT, build
sys.path.insert(0,str(ROOT.parent))
from app.main import app
from app.services import answer_engine as ae
from app.services.hybrid_search import fuse, BM25
from app.session import manager
from app.services.parser import parse_pdf

L="qwen3:1.7b"
E="qwen3-embedding:0.6b"
now=time.perf_counter
def elapsed(t):return round((now()-t)*1000,2)
process=psutil.Process()
def rss():return round(process.memory_info().rss/1048576,2)
peak=0
def monitor():
    global peak
    while True:
        peak=max(peak,rss())
        time.sleep(.05)

async def main():
    threading.Thread(target=monitor,daemon=True).start()
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as api, httpx.AsyncClient(base_url="http://127.0.0.1:11434",trust_env=False,timeout=180) as ollama:
        async def local(question, passages, *_):
            prompt=json.dumps(dict(question=question,passages=[dict(id=i,text=p.snippet) for i,p in enumerate(passages,1)]))
            r=await ollama.post("/api/chat",json=dict(model=L,stream=False,think=False,keep_alive="20m",
                format=ae.Draft.model_json_schema(),options=dict(temperature=0,seed=42,num_ctx=2048,num_predict=180),
                messages=[dict(role="system",content=ae.INSTRUCTIONS),dict(role="user",content=prompt)]))
            r.raise_for_status()
            return ae.Draft.model_validate_json(r.json()["message"]["content"])
        async def embed(text):
            r=await ollama.post("/api/embed",json=dict(model=E,input=text,keep_alive="20m"))
            r.raise_for_status()
            return np.array(r.json()["embeddings"])
        async def call(route,body):
            t=now()
            r=await api.post("/api/"+route,json=body)
            r.raise_for_status()
            return r.json(),elapsed(t)
        async def upload(data):
            t=now()
            r=await api.post("/api/documents/upload",files={"file":("sample.pdf",data,"application/pdf")})
            r.raise_for_status()
            return elapsed(t)
        with patch.object(ae,"settings",return_value=(None,L)),patch.object(ae,"generate",local):
            from types import SimpleNamespace
            t=now()
            print("warmup",await local("How many days?",[SimpleNamespace(snippet="The limit is 5 days.")]),elapsed(t))
            print("embed", (await embed(["test"])).shape)
            out=ROOT/"results"
            out.mkdir(exist_ok=True)
            for i in range(8):
                target=out/f"dev{i}.json"
                if target.exists():continue
                doc,data=build(i)
                m=dict(document=doc["name"],before=rss(),rows=[])
                m["upload"]=await upload(data)
                t=now()
                await call("search",dict(mode="hybrid",query="benchmark warmup"))
                m["index"]=elapsed(t)
                session=manager.sessions[api.cookies["doc_session"]]
                parts=session.index.passages
                m["indexed"]=len(parts)
                assert len({x[0] for x in parts})==len(parts)
                lex=session.index.lexical
                t=now()
                vectors=await embed([x[1] for x in parts])
                m["qindex"]=elapsed(t)
                for case in doc["cases"]:
                    q=case["query"]
                    row=dict(id=case["id"],ms={},ranks={})
                    for name,mode,rerank in [("literal","exact",False),("bge","semantic",False),("hybrid","hybrid",False),("reranked","hybrid",True)]:
                        result,ms=await call("search",dict(mode=mode,query=q,rerank=rerank))
                        row["ms"][name]=ms
                        row["ranks"][name]=list(dict.fromkeys(h["page"] for h in result["results"]))
                    t=now()
                    lexical=lex.rank(q)
                    row["ranks"]["bm25"]=[parts[j][0] for j in lexical]
                    row["ms"]["bm25"]=elapsed(t)
                    t=now()
                    query=(await embed(["Instruct: Given a question, retrieve passages that answer the question\nQuery: "+q]))[0]
                    order=np.argsort(-(vectors@query),kind="stable").tolist()
                    pool=[dict(page=parts[j][0],snippet=parts[j][1]) for j,_ in fuse(order,lex.rank(q),30)]
                    ranked=await app.state.reranker.rank(q,pool,10,lambda:None)
                    row["ms"]["qwen"]=elapsed(t)
                    row["ranks"]["qwen"]=[x["page"] for x in ranked]
                    t=now()
                    try:
                        reply,ms=await call("chat",dict(question=q))
                        row.update(answer=reply["answer"],citations=[],error=False)
                        for c in reply["citations"]:
                            evidence=(await api.get("/api/citations/"+c["id"])).json()
                            row["citations"].append(dict(page=evidence["page"],text=evidence["snippet"],words=evidence["words"]))
                    except Exception as exc:
                        ms=elapsed(t)
                        row.update(answer="",citations=[],error=type(exc).__name__)
                    row["ms"]["chat"]=ms
                    m["rows"].append(row)
                    print(row["id"],ms,row["error"],flush=True)
                m["active"]=rss()
                del session,parts,lex,vectors
                await api.delete("/api/documents/current")
                gc.collect()
                m.update(after=rss(),peak=peak)
                target.write_text(json.dumps(m))
            print("completed",peak)
if __name__=="__main__":asyncio.run(main())
