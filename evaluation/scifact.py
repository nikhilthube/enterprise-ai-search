"""Independent document-level retrieval evaluation on BEIR SciFact."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import html
import importlib.metadata
from io import TextIOWrapper
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import time
from zipfile import ZipFile
import httpx
from search import fuse, tokens

URL="https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"
MD5="5f7d1de60b170fc8027bb7898e2efca1"
METHODS=("bm25","dense","hybrid","hybrid_rerank")

def digest(path, algorithm):
    h=hashlib.new(algorithm)
    with path.open("rb") as f:
        for part in iter(lambda:f.read(1024*1024),b""): h.update(part)
    return h.hexdigest()

def download(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if digest(path,"md5")!=MD5: raise ValueError("Archive checksum mismatch")
        return
    tmp=path.with_suffix(".partial")
    try:
        with httpx.stream("GET",URL,follow_redirects=True,timeout=90) as response:
            response.raise_for_status(); size=0
            with tmp.open("wb") as f:
                for chunk in response.iter_bytes():
                    size+=len(chunk)
                    if size>80*1024*1024: raise ValueError("Archive exceeds size limit")
                    f.write(chunk)
        if digest(tmp,"md5")!=MD5: raise ValueError("Archive checksum mismatch")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def load(path):
    if digest(path,"md5")!=MD5: raise ValueError("Archive checksum mismatch")
    with ZipFile(path) as z:
        def records(name):
            with z.open("scifact/"+name) as raw,TextIOWrapper(raw,encoding="utf-8") as f:
                yield from (json.loads(line) for line in f)
        corpus={str(d["_id"]):" ".join((d.get("title",""),d["text"])).strip() for d in records("corpus.jsonl")}
        queries={str(d["_id"]):d["text"] for d in records("queries.jsonl")}
        qrels=defaultdict(dict)
        with z.open("scifact/qrels/test.tsv") as raw,TextIOWrapper(raw,encoding="utf-8") as f:
            for row in csv.DictReader(f,delimiter="\t"):
                qrels[row["query-id"]][row["corpus-id"]]=int(row["score"])
    if not qrels or any(q not in queries or any(d not in corpus for d in r) for q,r in qrels.items()):
        raise ValueError("Inconsistent dataset")
    return corpus,queries,dict(qrels)

class Sparse:
    """Inverted index with the local baseline tokenizer and BM25 formula."""
    def __init__(self,corpus):
        self.postings=defaultdict(list); self.length={}
        for doc,text in corpus.items():
            counts=Counter(tokens(text)); self.length[doc]=sum(counts.values())
            for term,tf in counts.items(): self.postings[term].append((doc,tf))
        self.n=len(corpus); self.avg=sum(self.length.values())/max(self.n,1) or 1
    def rank(self,query,depth):
        scores=defaultdict(float)
        for term in sorted(set(tokens(query))):
            posting=self.postings.get(term,[])
            idf=math.log(1+(self.n-len(posting)+.5)/(len(posting)+.5))
            for doc,tf in posting:
                scores[doc]+=idf*tf*2.2/(tf+1.2*(.25+.75*self.length[doc]/self.avg))
        return sorted(scores,key=lambda d:(-scores[d],d))[:depth]

def metrics(rank,relevance):
    rel={d:r for d,r in relevance.items() if r>0}
    if not rel: raise ValueError("No positive judgments")
    rank=list(dict.fromkeys(rank))
    def recall(k): return sum(d in rel for d in rank[:k])/len(rel)
    def dcg(values): return sum((2**v-1)/math.log2(i+2) for i,v in enumerate(values))
    return {"recall@5":recall(5),"recall@10":recall(10),"precision@5":sum(d in rel for d in rank[:5])/5,
        "mrr@10":next((1/i for i,d in enumerate(rank[:10],1) if d in rel),0.0),
        "ndcg@10":dcg([rel.get(d,0) for d in rank[:10]])/dcg(sorted(rel.values(),reverse=True)[:10])}

def percentile(values,q):
    v=sorted(values)
    return v[max(0,math.ceil(len(v)*q)-1)] if v else 0

def run(corpus,queries,qrels,full=False,limit=None,seed=42,depth=100,rerank_depth=20,embed_revision="main",rerank_revision="main"):
    if depth<10 or not 10<=rerank_depth<=depth or (limit is not None and limit<1):
        raise ValueError("Invalid evaluation settings")
    qids=sorted(q for q,r in qrels.items() if any(v>0 for v in r.values()))
    if limit is not None and limit<len(qids): qids=sorted(random.Random(seed).sample(qids,limit))
    if not qids: raise ValueError("No judged queries")
    start=time.perf_counter(); sparse=Sparse(corpus)
    indexing={"bm25_seconds":time.perf_counter()-start}; model_info={}; versions={}
    if full:
        import numpy as np
        from sentence_transformers import SentenceTransformer,CrossEncoder
        from huggingface_hub import snapshot_download
        em="BAAI/bge-small-en-v1.5"; rm="BAAI/bge-reranker-base"
        patterns=["*.json","*.txt","*.safetensors","*.model","*.bin","1_Pooling/*"]
        ep=snapshot_download(em,revision=embed_revision,allow_patterns=patterns)
        rp=snapshot_download(rm,revision=rerank_revision,allow_patterns=patterns)
        model=SentenceTransformer(ep,trust_remote_code=False,device="cpu")
        reranker=CrossEncoder(rp,trust_remote_code=False,device="cpu",max_length=512)
        docids=sorted(corpus); start=time.perf_counter()
        vectors=model.encode([corpus[d] for d in docids],batch_size=32,normalize_embeddings=True,show_progress_bar=False,convert_to_numpy=True)
        indexing["dense_seconds"]=time.perf_counter()-start
        model_info={"embedding":em,"embedding_revision":Path(ep).name,"reranker":rm,"reranker_revision":Path(rp).name,"device":"cpu","query_instruction":"none"}
        versions={p:importlib.metadata.version(p) for p in ("sentence-transformers","torch","numpy","transformers")}
    per=[]
    for qid in qids:
        query=queries[qid]; rel=qrels[qid]; start=time.perf_counter()
        b=sparse.rank(query,depth); bt=(time.perf_counter()-start)*1000
        rankings={"bm25":(b,bt)}
        if full:
            start=time.perf_counter()
            v=model.encode([query],normalize_embeddings=True,show_progress_bar=False,convert_to_numpy=True)[0]
            d=[docids[int(i)] for i in np.argsort(-(vectors@v),kind="stable")[:depth]]
            dt=(time.perf_counter()-start)*1000
            start=time.perf_counter(); h=fuse(b,d)[:depth]; ht=(time.perf_counter()-start)*1000
            start=time.perf_counter(); head=h[:rerank_depth]
            pred=reranker.predict([(query,corpus[i]) for i in head],show_progress_bar=False)
            rr=[i for i,_ in sorted(zip(head,pred),key=lambda x:-float(x[1]))]+h[rerank_depth:]
            rt=(time.perf_counter()-start)*1000
            rankings.update(dense=(d,dt),hybrid=(h,bt+dt+ht),hybrid_rerank=(rr,bt+dt+ht+rt))
        per.append({"id":qid,"query":query,"relevant":sorted(d for d,r in rel.items() if r>0),
            "methods":{name:{"metrics":metrics(rank,rel),"top10":rank[:10],"latency_ms":ms} for name,(rank,ms) in rankings.items()}})
    aggregate={}
    for name in per[0]["methods"]:
        rows=[q["methods"][name] for q in per]
        aggregate[name]={k:statistics.mean(r["metrics"][k] for r in rows) for k in rows[0]["metrics"]}
        times=[r["latency_ms"] for r in rows]
        aggregate[name].update(p50_ms=percentile(times,.5),p95_ms=percentile(times,.95),p99_ms=percentile(times,.99),
            missed_queries=sum(r["metrics"]["recall@10"]==0 for r in rows))
    return {"schema":1,"dataset":"BEIR SciFact","split":"test","scope":"offline document-level retrieval; not deployed latency, security or answer quality",
        "corpus_size":len(corpus),"query_count":len(qids),"seed":seed,"depth":depth,"rerank_depth":rerank_depth,
        "hardware":{"platform":platform.platform(),"processor":platform.processor(),"logical_cpus":os.cpu_count(),"python":platform.python_version()},
        "models":model_info,"versions":versions,"indexing":indexing,"aggregate":aggregate,"per_query":per}

def render(report):
    esc=lambda s:html.escape(str(s))
    keys=("recall@5","recall@10","precision@5","mrr@10","ndcg@10","p50_ms","p95_ms","p99_ms","missed_queries")
    rows=[]
    for method,scores in report["aggregate"].items():
        cells="".join("<td>"+(str(scores[k]) if k=="missed_queries" else f"{scores[k]:.3f}")+"</td>" for k in keys)
        rows.append("<tr><th>"+esc(method)+"</th>"+cells+"</tr>")
    failure=[]
    for q in report["per_query"]:
        misses=[m for m,r in q["methods"].items() if r["metrics"]["recall@10"]==0]
        if misses: failure.append("<tr><td>"+esc(q["id"])+"</td><td>"+esc(q["query"])+"</td><td>"+esc(", ".join(misses))+"</td><td>"+esc(", ".join(q["relevant"]))+"</td></tr>")
    pending=[m for m in METHODS if m not in report["aggregate"]]
    return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Retrieval evaluation</title><style>body{font:16px system-ui;background:#f4f8f5;color:#173329;padding:24px}main{max-width:1200px;margin:auto}table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:10px;border-bottom:1px solid #dce8df;font-size:13px}thead{background:#e0eee5}section{background:white;padding:20px;border-radius:12px;margin:20px 0;overflow:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><main>'+f"<h1>Retrieval evaluation</h1><p>{esc(report['dataset'])} · {report['corpus_size']} documents · {report['query_count']} queries · {esc(report['scope'])}</p><p>Not measured: {esc(', '.join(pending) or 'none')}</p><section><h2>Measured metrics</h2><table><thead><tr><th>Method</th>"+"".join("<th>"+esc(k)+"</th>" for k in keys)+"</tr></thead><tbody>"+"".join(rows)+"</tbody></table></section><section><h2>Queries with zero recall@10</h2><table><thead><tr><th>ID</th><th>Query</th><th>Failed methods</th><th>Expected IDs</th></tr></thead><tbody>"+"".join(failure)+"</tbody></table></section><section><h2>Run configuration</h2><pre>"+esc(json.dumps({k:v for k,v in report.items() if k not in ("aggregate","per_query")},indent=2))+"</pre></section></main></html>"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,default=Path(".evaluation-data/scifact.zip"))
    p.add_argument("--output",type=Path,default=Path("evaluation-results"))
    p.add_argument("--full",action="store_true"); p.add_argument("--limit",type=int); p.add_argument("--seed",type=int,default=42)
    p.add_argument("--depth",type=int,default=100); p.add_argument("--rerank-depth",type=int,default=20)
    p.add_argument("--embed-revision",default="main"); p.add_argument("--rerank-revision",default="main")
    a=p.parse_args(); download(a.archive); corpus,queries,qrels=load(a.archive)
    r=run(corpus,queries,qrels,a.full,a.limit,a.seed,a.depth,a.rerank_depth,a.embed_revision,a.rerank_revision)
    r["dataset_sha256"]=digest(a.archive,"sha256")
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"report.json").write_text(json.dumps(r,indent=2),encoding="utf-8")
    (a.output/"index.html").write_text(render(r),encoding="utf-8")
    print(json.dumps({k:v for k,v in r.items() if k!="per_query"},indent=2))
if __name__=="__main__":main()
