import math
import pytest
from evaluation.scifact import Sparse, metrics, percentile, run, render
from search import bm25

def test_sparse_matches_reference():
    corpus={"a":"travel expense claims","b":"travel travel reimbursements","c":"security password"}
    rows=[{"id":k,"title":"","heading":"","body":v} for k,v in corpus.items()]
    assert Sparse(corpus).rank("travel claims",10)==bm25("travel claims",rows)
    assert Sparse(corpus).rank("unknown",10)==[]

def test_metrics():
    score=metrics(["x","a","a","b"],{"a":2,"b":1})
    assert score["recall@5"]==1 and score["precision@5"]==.4
    assert score["mrr@10"]==.5
    assert score["ndcg@10"]==pytest.approx((3/math.log2(3)+1/math.log2(4))/(3+1/math.log2(3)))
    assert metrics([],{"a":1})["ndcg@10"]==0
    with pytest.raises(ValueError): metrics([],{})

def test_percentile():
    assert percentile([1,2,3,4],.95)==4
    assert percentile([1,2,3,4],.5)==2

def test_run():
    r=run({"a":"travel claim","b":"password reset"},{"1":"travel","2":"unicorn"},{"1":{"a":1},"2":{"b":1}})
    assert r["aggregate"]["bm25"]["recall@10"]==.5
    assert r["aggregate"]["bm25"]["missed_queries"]==1
    assert set(r["aggregate"])=={"bm25"}
    assert "Not measured: dense, hybrid, hybrid_rerank" in render(r)

def test_seed_and_escaping():
    corpus={"a":"test"}; queries={str(i):"<script>alert(1)</script>" for i in range(20)}; rel={q:{"a":1} for q in queries}
    a=run(corpus,queries,rel,limit=4,seed=7)
    b=run(corpus,queries,rel,limit=4,seed=7)
    assert [r["id"] for r in a["per_query"]]==[r["id"] for r in b["per_query"]]
    assert "<script>alert(1)</script>" not in render(a)
    assert "&lt;script&gt;" in render(a)
