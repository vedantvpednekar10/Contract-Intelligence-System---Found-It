import asyncio, sys, time, json
from fixtures import ROOT
sys.path.insert(0,str(ROOT.parent))
from app.main import app
import pymupdf,httpx,numpy as np
from app.session import manager
from app.services.hybrid_search import fuse
from run import E,elapsed

async def main():
    rows=[]
    pdf=pymupdf.open()
    for i in range(1,307):
        p=pdf.new_page()
        p.insert_text((30,50),f"Account ORBIT{i:03} | The invoice payment deadline is {10+i} days.")
        p.insert_text((30,85),"The audit period is seven years. Payments by bank transfer are accepted.")
    async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
        await c.post("/api/documents/upload",files={"file":("stress.pdf",pdf.tobytes())})
        async with httpx.AsyncClient(base_url="http://127.0.0.1:11434",trust_env=False,timeout=180) as local:
            async def embed(text):
                r=await local.post("/api/embed",json=dict(model=E,input=text))
                r.raise_for_status()
                return np.array(r.json()["embeddings"])
            await c.post("/api/search",json=dict(mode="hybrid",query="warm up"))
            passages,_,lex=manager.sessions[c.cookies["doc_session"]].index
            vecs=np.vstack([await embed([p[1] for p in passages[k:k+24]]) for k in range(0,len(passages),24)])
            await compare(c,passages,lex,vecs,embed,rows)
    (ROOT/"stress.json").write_text(json.dumps(rows))

async def compare(c,passages,lex,vecs,embed,rows):
        for n in [1,7,16,24,40,61,80,88,99,101,127,146,155,170,181,195,205,215,231,242,255,267,277,288,292,296,300,304,305,306]:
            for mode,rerank in [("exact",False),("semantic",False),("hybrid",False),("hybrid",True)]:
                code=f"ORBIT{n:03}"
                q=code if mode=="exact" else f"When is payment due for account {code}?"
                t=time.perf_counter()
                r=await c.post("/api/search",json=dict(mode=mode,rerank=rerank,query=q))
                r.raise_for_status()
                rows.append(dict(page=n,mode="reranked" if rerank else mode,ms=round((time.perf_counter()-t)*1000,2),pages=[h["page"] for h in r.json()["results"]]))
            t=time.perf_counter()
            keywords=lex.rank(q)
            rows.append(dict(page=n,mode="bm25",ms=elapsed(t),pages=[passages[j][0] for j in keywords[:10]]))
            t=time.perf_counter()
            v=(await embed(["Instruct: Given a question, retrieve passages that answer the question\nQuery: "+q]))[0]
            ids=np.argsort(-(vecs@v),kind="stable").tolist()
            pool=[dict(page=passages[j][0],snippet=passages[j][1]) for j,_ in fuse(ids,lex.rank(q),30)]
            reranked=await app.state.reranker.rank(q,pool,10,lambda:None)
            rows.append(dict(page=n,mode="qwen",ms=elapsed(t),pages=[h["page"] for h in reranked]))
if __name__=="__main__":asyncio.run(main())
