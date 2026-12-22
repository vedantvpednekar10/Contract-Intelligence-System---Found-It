"""From backend, run python evaluation/search_benchmark.py. No external calls."""
import csv
import json
import math
import sys
from statistics import mean
from fastapi.testclient import TestClient
from fixtures import ROOT, build

sys.path.insert(0, str(ROOT.parent))
from app.main import app

modes = ["exact", "semantic", "hybrid", "reranked"]
gold = json.loads((ROOT / "gold.json").read_text())
rows = []
with TestClient(app) as client:
    for i, doc in enumerate(gold):
        generated, pdf = build(i)
        assert generated["cases"] == doc["cases"]
        upload = client.post("/api/documents/upload", files={"file": ("test.pdf", pdf, "application/pdf")})
        upload.raise_for_status()
        for case in doc["cases"]:
            for mode in modes:
                rerank = mode == "reranked"
                response = client.post("/api/search", json=dict(query=case["query"], limit=10,
                    mode="hybrid" if rerank else mode, rerank=rerank))
                response.raise_for_status()
                pages = list(dict.fromkeys(hit["page"] for hit in response.json()["results"]))
                rows.append(dict(split=doc["split"], id=case["id"], mode=mode,
                                 gold=case["gold"], pages=pages))
        client.delete("/api/documents/current").raise_for_status()
        print(doc["name"], len(rows), flush=True)

assert len(rows) == 800
with (ROOT / "search_ranks.csv").open("w", newline="") as file:
    writer = csv.DictWriter(file, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
for split in ["dev", "holdout", "combined"]:
    for mode in modes:
        pairs = [(set(r["gold"]), r["pages"]) for r in rows if r["mode"] == mode
                 and r["gold"] and split in (r["split"], "combined")]
        top = sum(bool(g.intersection(p[:1])) for g, p in pairs)
        recalls = [len(g.intersection(p[:5])) / len(g) for g, p in pairs]
        rmse = math.sqrt(mean((1 - x)**2 for x in recalls))
        print(split, mode, top, len(pairs), f"{top/len(pairs):.2%}", f"{mean(recalls):.2%}", round(rmse, 4))
