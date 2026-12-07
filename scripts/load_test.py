"""Bounded local HTTP benchmark; never targets external servers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import platform
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from search import Store

def percentile(values,p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)]

def run(documents,requests,workers,distributed=False,mode="bm25"):
    if distributed:
        from urllib.parse import urlsplit
        from psycopg.conninfo import conninfo_to_dict
        dsn=os.environ.get("TEST_DISTRIBUTED_LOAD_DSN","")
        if not dsn: raise ValueError("TEST_DISTRIBUTED_LOAD_DSN required")
        info=conninfo_to_dict(dsn)
        if info.get("host") not in ("localhost","127.0.0.1","::1") or info.get("dbname")!="search":
            raise ValueError("Only disposable loopback search database supported")
        for key,default in (("ELASTIC_URL","http://localhost:9200"),("QDRANT_URL","http://localhost:6333")):
            if urlsplit(os.getenv(key,default)).hostname not in ("localhost","127.0.0.1","::1"):
                raise ValueError("Only disposable loopback index services supported")
    elif mode!="bm25":
        raise ValueError("Local benchmark supports BM25 only")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); corpus=root/"corpus"; corpus.mkdir(); manifest=[]
        for n in range(documents):
            group="employee" if n%2==0 else "finance"
            marker="publictravel" if group=="employee" else "secretforecast"
            filename=f"document-{n}.txt"
            (corpus/filename).write_text(f"{marker} reimbursement policy reference {n}. Submit documents for manager approval.")
            manifest.append({"id":str(n),"title":f"Policy {n}","path":filename,"groups":[group]})
        (corpus/"manifest.json").write_text(json.dumps(manifest))
        dbpath=root/"load.db"
        if distributed:
            from distributed import PostgresStore,SearchIndexes
            from api import model
            db=PostgresStore(dsn,SearchIndexes(os.getenv("ELASTIC_URL","http://localhost:9200"),os.getenv("QDRANT_URL","http://localhost:6333")))
            db.sync(corpus)
            db.rebuild(lambda texts:model().encode(texts,normalize_embeddings=True,show_progress_bar=False))
        else:
            db=Store(dbpath); db.sync(corpus)
        emp=secrets.token_urlsafe(32); fin=secrets.token_urlsafe(32)
        db.provision(emp,["employee"]); db.provision(fin,["finance"])
        with socket.socket() as s:
            s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
        env={**os.environ,"SEARCH_DB":str(dbpath),"SEARCH_POSTGRES_DSN":dsn if distributed else "","SEARCH_LLM_ENDPOINT":"","SEARCH_LLM_MODEL":"","SEARCH_AUTH_MODE":"local"}
        process=subprocess.Popen([sys.executable,"-m","uvicorn","api:app","--host","127.0.0.1","--port",str(port),"--no-access-log"],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}",timeout=60 if distributed else 15,trust_env=False,limits=httpx.Limits(max_connections=workers,max_keepalive_connections=workers)) as client:
                for _ in range(100):
                    if process.poll() is not None: raise RuntimeError("Server exited")
                    try:
                        if client.get("/health",timeout=.5).status_code==200: break
                    except httpx.HTTPError: pass
                    time.sleep(.1)
                else: raise RuntimeError("Server not ready")
                def query(i):
                    employee=i%2==0; token=emp if employee else fin
                    term="publictravel" if employee else "secretforecast"
                    start=time.perf_counter()
                    try:
                        response=client.post("/search",json={"q":term,"limit":10,"mode":mode},headers={"Authorization":"Bearer "+token})
                        elapsed=(time.perf_counter()-start)*1000
                        if response.status_code!=200: return elapsed,False,0
                        hits=response.json()["results"]
                        leaks=sum(int(r["doc_id"])%2!=(0 if employee else 1) for r in hits)
                        return elapsed,bool(hits) and leaks==0,leaks
                    except (httpx.HTTPError,ValueError,KeyError,TypeError):
                        return (time.perf_counter()-start)*1000,False,0
                for i in range(10):
                    _,ok,leaks=query(i)
                    if not ok or leaks: raise RuntimeError("Warmup failed")
                start=time.perf_counter()
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    rows=list(pool.map(query,range(requests)))
                duration=time.perf_counter()-start
                times=[r[0] for r in rows]; failures=sum(not r[1] for r in rows); leaks=sum(r[2] for r in rows)
                return {"scope":("Distributed HTTP "+mode+", PostgreSQL + Elasticsearch + Qdrant, pinned BGE model, synthetic documents, single Uvicorn process, warmed requests; not LLM latency") if distributed else "local HTTP BM25, synthetic documents, SQLite, single Uvicorn process, warmed requests; not distributed or LLM latency",
                    "mode":mode,"distributed":distributed,
                    "documents":documents,"requests":requests,"workers":workers,"seconds":duration,
                    "requests_per_second":requests/duration,"p50_ms":percentile(times,.5),"p95_ms":percentile(times,.95),"p99_ms":percentile(times,.99),
                    "failed_requests":failures,"unauthorized_passages":leaks,"hardware":{"platform":platform.platform(),"logical_cpus":os.cpu_count(),"python":platform.python_version()}}
        finally:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: process.kill(); process.wait()
            if distributed:
                db.indexes.elastic.close(); db.indexes.qdrant.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--documents",type=int,default=200); p.add_argument("--requests",type=int,default=160); p.add_argument("--workers",type=int,default=8)
    p.add_argument("--output",type=Path,default=Path("evaluation-results/load.json"))
    p.add_argument("--distributed",action="store_true"); p.add_argument("--confirm-disposable",action="store_true")
    p.add_argument("--mode",choices=["bm25","dense","hybrid"],default="bm25")
    a=p.parse_args()
    if a.distributed and not a.confirm_disposable: p.error("Distributed workload REPLACES the corpus; use dedicated disposable services and --confirm-disposable")
    if a.mode!="bm25" and a.workers>2: p.error("Model workload is limited to two workers by the API capacity guard")
    if not 2<=a.documents<=2000 or not 1<=a.requests<=5000 or not 1<=a.workers<=32:
        p.error("Local workload limits exceeded")
    report=run(a.documents,a.requests,a.workers,a.distributed,a.mode); a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
    if report["failed_requests"] or report["unauthorized_passages"]:
        raise SystemExit(1)
if __name__=="__main__":main()
