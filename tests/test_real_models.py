"""Opt-in smoke test with real models, real services and fictional documents."""
import os
from pathlib import Path
import shutil
import pytest
import api
from distributed import PostgresStore, SearchIndexes, IndexUnavailable
from model_config import embedding_spec

DSN=os.getenv("TEST_REAL_MODEL_DSN")
pytestmark=pytest.mark.skipif(not DSN,reason="Requires disposable distributed services and model downloads")

def test_real_model_search_and_revision_guard(tmp_path,monkeypatch):
    root=tmp_path/"corpus"
    shutil.copytree(Path(__file__).parents[1]/"corpus",root)
    indexes=SearchIndexes(os.getenv("ELASTIC_URL","http://localhost:9200"),os.getenv("QDRANT_URL","http://localhost:6333"))
    store=PostgresStore(DSN,indexes)
    employee="real-model-employee-test-token-12345"; finance="real-model-finance-test-token-12345"
    try:
        store.provision(employee,["employee"]); store.provision(finance,["finance"])
        store.sync(root)
        embed=lambda texts:api.model().encode(texts,normalize_embeddings=True,show_progress_bar=False)
        rerank=lambda pairs:api.cross_encoder().predict(pairs,show_progress_bar=False)
        assert store.model_id==embedding_spec().identity
        store.rebuild(embed)
        secret=store.search(finance,"quarterly forecast")[0]
        assert store.citation(employee,secret["id"]) is None
        for mode in ("dense","hybrid"):
            hits=store.search(employee,"How do I claim travel expenses?",mode=mode,embed=embed,rerank=rerank)
            assert hits and all(r["doc_id"]!="finance" for r in hits)
            assert any(r["doc_id"]=="travel" for r in hits)
        mismatched=PostgresStore(DSN,indexes,model_id="different-model@revision")
        with pytest.raises(IndexUnavailable):
            mismatched.search(employee,"travel",mode="dense",embed=embed)
        from fastapi.testclient import TestClient
        monkeypatch.setattr(api,"store",lambda:store)
        response=TestClient(api.app).post("/search",json={"q":"travel expenses","mode":"hybrid","rerank":True},headers={"Authorization":"Bearer "+employee})
        assert response.status_code==200
        assert response.json()["results"]
        assert all(r["doc_id"]!="finance" for r in response.json()["results"])
    finally:
        indexes.elastic.close(); indexes.qdrant.close()
