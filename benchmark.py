"""Synthetic smoke benchmark; not independent relevance judgments."""
import json, math, tempfile, time, statistics
from pathlib import Path
from search import Store
QUERIES=[('travel expense claims','travel','employee'),('phishing incident reporting','security','employee'),('password reset portal','it','employee'),('quarterly forecast approval','finance','finance'),('vendor payment runs','finance','finance'),('replacement laptop','it','employee'),('domestic airfare','travel','employee'),('multi-factor authentication','security','employee')]
def main():
    with tempfile.TemporaryDirectory() as tmp:
        db=Store(Path(tmp)/'bench.db'); db.sync(Path(__file__).parent/'corpus')
        keys={g:'benchmark-token-long-enough-'+g for g in ('employee','finance')}
        for g,t in keys.items(): db.provision(t,[g])
        results=[]; durations=[]
        for q,expected,g in QUERIES:
            start=time.perf_counter(); rows=db.search(keys[g],q,10); durations.append((time.perf_counter()-start)*1000)
            ranked=list(dict.fromkeys(r['doc_id'] for r in rows)); rank=ranked.index(expected)+1 if expected in ranked else None
            results.append({'query':q,'expected':expected,'rank':rank})
        ranks=[r['rank'] for r in results]; n=len(ranks)
        report={'scope':'synthetic smoke corpus; document-level rankings; BM25 only','queries':n,'recall@10':sum(r is not None and r<=10 for r in ranks)/n,'mrr@10':sum(1/r if r and r<=10 else 0 for r in ranks)/n,'ndcg@10':sum(1/math.log2(r+1) if r and r<=10 else 0 for r in ranks)/n,'median_ms':round(statistics.median(durations),3),'per_query':results}
        print(json.dumps(report,indent=2))
if __name__=='__main__': main()
