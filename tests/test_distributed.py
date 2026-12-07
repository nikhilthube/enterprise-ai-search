"""Real-service integration tests, opt-in; embeddings here are deterministic fixtures."""
import hashlib
import json
import os
import shutil
from pathlib import Path
import pytest
from distributed import PostgresStore, SearchIndexes, IndexUnavailable
from search import tokens

DSN=os.getenv("TEST_POSTGRES_DSN")
pytestmark=pytest.mark.skipif(not DSN,reason="Set TEST_POSTGRES_DSN to a disposable integration database")
EMP="employee-test-token-123456789"
FIN="finance-test-token-1234567890"
def fixture_embed(texts):
    vectors=[]
    for text in texts:
        v=[0.0]*32
        for token in tokens(text):
            v[int(hashlib.sha256(token.encode()).hexdigest(),16)%32]+=1
        vectors.append(v if any(v) else [1.0]+[0.0]*31)
    return vectors

@pytest.fixture
def db(tmp_path):
    root=tmp_path/"corpus"; shutil.copytree(Path(__file__).parents[1]/"corpus",root)
    indexes=SearchIndexes(os.getenv("ELASTIC_URL","http://localhost:9200"),os.getenv("QDRANT_URL","http://localhost:6333"))
    store=PostgresStore(DSN,indexes,model_id="fixture-v1")
    store.provision(EMP,["employee"]); store.provision(FIN,["finance"])
    store.sync(root)
    try:
        yield store,root
    finally:
        indexes.elastic.close(); indexes.qdrant.close()

def test_real_services_acl_versions_and_rebuild(db):
    store,root=db
    generation=store.rebuild(fixture_embed)
    assert store.search(EMP,"travel expense")[0]["doc_id"]=="travel"
    assert store.search(EMP,"quarterly forecast")==[]
    fin=store.search(FIN,"quarterly forecast")[0]
    assert store.citation(EMP,fin["id"]) is None
    for mode in ("dense","hybrid"):
        hits=store.search(EMP,"quarterly forecast",mode=mode,embed=fixture_embed)
        assert hits and all(h["doc_id"]!="finance" for h in hits)
    manifest=json.loads((root/"manifest.json").read_text())
    manifest[0]["groups"]=["finance"]
    (root/"manifest.json").write_text(json.dumps(manifest))
    old=store.search(EMP,"expense claims")[0]
    store.sync(root)
    assert store.citation(EMP,old["id"]) is None
    with pytest.raises(IndexUnavailable):
        store.search(EMP,"expense claims")
    assert store.rebuild(fixture_embed)!=generation
    assert store.search(EMP,"expense claims")==[]
    assert store.search(FIN,"expense claims")[0]["doc_id"]=="travel"

def test_untrusted_index_id_never_reaches_reranker(db,monkeypatch):
    store,_=db
    store.rebuild(fixture_embed)
    secret=store.search(FIN,"forecast")[0]
    public=store.search(EMP,"travel")[0]
    monkeypatch.setattr(store.indexes,"keyword",lambda *args:[secret["id"],public["id"]])
    def rerank(pairs):
        assert len(pairs)==1 and "forecast" not in pairs[0][1]
        return [1.0]
    assert store.search(EMP,"travel",rerank=rerank)==[public]

def test_prune_protects_active_and_is_idempotent(db):
    store,_=db
    old=store.rebuild(fixture_embed); active=store.rebuild(fixture_embed)
    with pytest.raises(ValueError,match="active"):
        store.prune([old,active],apply=True)
    with pytest.raises(ValueError):
        store.prune(["knowledge-*"],apply=True)
    assert store.prune([old])["dry_run"] is True
    assert store.indexes.elastic.get("/"+old).status_code==200
    assert store.indexes.qdrant.get("/collections/"+old).status_code==200
    report=store.prune([old],apply=True)
    assert report["active_generation"]==active
    assert report["generations"][0]["elasticsearch"]=="deleted"
    assert report["generations"][0]["qdrant"]=="deleted"
    assert store.prune([old],apply=True)["generations"][0]["elasticsearch"]=="missing"
    assert store.indexes.elastic.get("/"+active).status_code==200
    assert store.indexes.qdrant.get("/collections/"+active).status_code==200
    assert store.search(EMP,"travel")

def test_search_holds_cleanup_lease(db,monkeypatch):
    from distributed import CLEANUP_LOCK
    store,_=db; store.rebuild(fixture_embed)
    original=store.indexes.keyword
    def keyword(*args):
        with store.connect() as probe:
            assert probe.execute("SELECT pg_try_advisory_xact_lock(?) AS acquired",(CLEANUP_LOCK,)).fetchone()["acquired"] is False
        return original(*args)
    monkeypatch.setattr(store.indexes,"keyword",keyword)
    assert store.search(EMP,"travel")
    with store.connect() as probe:
        assert probe.execute("SELECT pg_try_advisory_xact_lock(?) AS acquired",(CLEANUP_LOCK,)).fetchone()["acquired"] is True

def test_incremental_refresh_and_acl(db):
    store,root=db
    generation=store.rebuild(fixture_embed)
    old=store.search(EMP,"expense claims")[0]
    unchanged=store.search(EMP,"password")[0]
    manifest=json.loads((root/"manifest.json").read_text())
    manifest[0]["groups"]=["finance"]
    (root/"manifest.json").write_text(json.dumps(manifest))
    store.sync(root)
    assert store.citation(EMP,old["id"]) is None
    with pytest.raises(IndexUnavailable): store.search(EMP,"travel")
    with pytest.raises(ValueError): store.prune([generation],apply=True)
    calls=[]
    def count_embed(texts):
        calls.extend(texts)
        return fixture_embed(texts)
    report=store.refresh(count_embed)
    assert report["generation"]==generation and report["upserted"]>0 and report["removed"]>0
    assert len(calls)==report["upserted"]
    assert all("password" not in t.lower() for t in calls)
    assert store.search(EMP,"expense claims")==[]
    assert store.search(FIN,"expense claims")[0]["doc_id"]=="travel"
    assert store.citation(EMP,unchanged["id"])==unchanged
    assert store.refresh(count_embed)["status"]=="unchanged"

def test_incremental_partial_failure_and_retry(db,monkeypatch):
    store,root=db
    name=store.rebuild(fixture_embed)
    (root/"travel.md").write_text("# Travel\nNew allowance 12345.\n")
    store.sync(root)
    original=store.indexes.request
    def fail(client,method,path,**kwargs):
        if client is store.indexes.qdrant and method=="PUT" and "/points?" in path:
            raise IndexUnavailable("injected service failure")
        return original(client,method,path,**kwargs)
    monkeypatch.setattr(store.indexes,"request",fail)
    with pytest.raises(IndexUnavailable): store.refresh(fixture_embed)
    with pytest.raises(IndexUnavailable): store.search(EMP,"allowance")
    monkeypatch.setattr(store.indexes,"request",original)
    assert store.refresh(fixture_embed)["generation"]==name
    assert "12345" in store.search(EMP,"allowance")[0]["body"]
