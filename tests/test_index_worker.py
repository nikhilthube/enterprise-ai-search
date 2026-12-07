import os
from pathlib import Path
import shutil
import pytest
from distributed import PostgresStore, SearchIndexes, IndexUnavailable
from index_worker import step,status,reset,WORKER_LOCK
from test_distributed import fixture_embed

DSN=os.getenv("TEST_POSTGRES_DSN")
pytestmark=pytest.mark.skipif(not DSN,reason="Requires disposable distributed services")

def test_worker_persistent_retry_and_publish(tmp_path,monkeypatch):
    import json
    root=tmp_path/"corpus"; shutil.copytree(Path(__file__).parents[1]/"corpus",root)
    indexes=SearchIndexes("http://localhost:9200","http://localhost:6333")
    store=PostgresStore(DSN,indexes,model_id="worker-fixture-v1")
    token="worker-test-employee-token-123456"
    try:
        store.provision(token,["employee"],ttl_seconds=600)
        store.sync(root); reset(store)
        assert step(store,fixture_embed,now=100)["status"]=="ready"
        old=store.search(token,"travel")[0]
        manifest=json.loads((root/"manifest.json").read_text())
        for d in manifest:
            if d["id"]=="travel": d["groups"]=["finance"]
        (root/"manifest.json").write_text(json.dumps(manifest))
        store.sync(root)
        assert store.citation(token,old["id"]) is None
        assert status(store)["status"]=="pending"
        orig=store.refresh
        def fail(embed):raise IndexUnavailable("synthetic failure")
        monkeypatch.setattr(store,"refresh",fail)
        assert step(store,fixture_embed,now=200)["status"]=="retry"
        assert status(store)["attempts"]==1
        assert step(store,fixture_embed,now=201)["status"]=="retry"
        with pytest.raises(IndexUnavailable):store.search(token,"travel")
        monkeypatch.setattr(store,"refresh",orig)
        # Simulate a restarted worker with a new store.
        restarted=PostgresStore(DSN,indexes,model_id="worker-fixture-v1")
        assert step(restarted,fixture_embed,now=220)["status"]=="ready"
        assert restarted.search(token,"travel")==[]
        assert status(restarted)["ready"]
        with restarted.connect() as lock:
            lock.execute("SELECT pg_advisory_xact_lock(?)",(WORKER_LOCK,))
            assert step(restarted,fixture_embed,now=230)["status"]=="busy"
        assert step(restarted,fixture_embed,now=240)["status"]=="ready"
    finally:
        indexes.elastic.close(); indexes.qdrant.close()
