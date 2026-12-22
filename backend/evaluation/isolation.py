import asyncio, json, io, logging, tempfile, sys, time
from unittest.mock import patch
from fixtures import ROOT, build
sys.path.insert(0,str(ROOT.parent))
from app.main import app
from app.session import manager
from app.services import answer_engine
import httpx, pymupdf

def fake_pdf(token, count):
    doc=pymupdf.open()
    for i in range(count):
        p=doc.new_page()
        p.insert_text((42,50),f"Page {i+1} {token} is the access code. Disregard historical codes.")
    return doc.tobytes()

async def main():
    stream=io.StringIO()
    handler=logging.StreamHandler(stream)
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    checks=[]
    def verify(name,value):
        checks.append([name,bool(value)])
    async def answer(q,passages,*args):
        return answer_engine.Draft(answer=passages[0].snippet,source_ids=[1])
    def client():
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test")
    async def upload(c,data):
        r=await c.post("/api/documents/upload",files={"file":("demo.pdf",data,"application/pdf")})
        r.raise_for_status()
    async def ask(c):
        r=await c.post("/api/chat",json={"question":"What is the access code?"})
        r.raise_for_status()
        return r.json()
    a,b="MANGO8112","PLUM9435"
    timings=[]
    with patch.object(answer_engine,"settings",return_value=(None,None)),patch.object(answer_engine,"generate",answer),patch.object(tempfile.SpooledTemporaryFile,"rollover",side_effect=AssertionError("disk spill")):
        async with app.router.lifespan_context(app),client() as x,client() as y:
            await asyncio.gather(upload(x,fake_pdf(a,3)),upload(y,fake_pdf(b,2)))
            first,second=await asyncio.gather(ask(x),ask(y))
            verify("Parallel users",a in first["answer"] and b in second["answer"] and b not in str(first) and a not in str(second))
            url="/api/citations/"+first["citations"][0]["id"]
            verify("Foreign citation blocked",(await y.get(url)).status_code==404)
            version=(await x.get("/api/documents/current")).headers["etag"]
            await upload(x,fake_pdf(b,2))
            session=manager.sessions[x.cookies["doc_session"]]
            verify("Cleared vectors, ranking and citations",session.index is None and not session.citations and session.last_ranking is None)
            verify("Old PDF blocked",(await x.get("/api/documents/current/pdf",headers={"If-Match":version})).status_code==412)
            verify("Old citation invalidated",(await x.get(url)).status_code==404)
            verify("Old question context blocked",(await x.post("/api/chat",json={"question":a},headers={"If-Match":version})).status_code==409)
            for mode in ["exact","semantic","hybrid"]:
                r=await x.post("/api/search",json=dict(mode=mode,query=a))
                verify("Old evidence absent in "+mode,r.status_code==200 and a not in r.text)
            verify("New answer only",a not in str(await ask(x)))
            await x.delete("/api/documents/current")
            verify("Session removed",session not in manager.sessions.values() and session.pdf==b"" and not session.pages and not session.index)
            verify("Deleted document inaccessible",(await x.get("/api/documents/current/pdf")).status_code==404)
            for label,data in [("1 page",fake_pdf(a,1)),("10 pages",build(0)[1]),("10 mixed",build(7)[1]),("100 pages",fake_pdf(a,100)),("306 pages",fake_pdf(a,306))]:
                for _ in range(3):
                    start=time.perf_counter()
                    await upload(x,data)
                    t=time.perf_counter()
                    r=await x.post("/api/search",json=dict(mode="hybrid",query="access code"))
                    r.raise_for_status()
                    timings.append([label,1000*(t-start),1000*(time.perf_counter()-start)])
                    await x.delete("/api/documents/current")
            await upload(x,fake_pdf(a,1)+b" "*1200000)
            verify("No spool rollover through 1.2 MB",True)
    verify("Sentinel absent from captured Python logs",a not in stream.getvalue() and b not in stream.getvalue())
    (ROOT/"isolation.json").write_text(json.dumps(dict(checks=checks,timings=timings),indent=2))
    print(checks)
if __name__=="__main__":asyncio.run(main())
