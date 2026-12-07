import api
from fastapi.testclient import TestClient
from search import Store

def test_body_limit_and_readiness(tmp_path,monkeypatch):
    db=Store(tmp_path/"db")
    monkeypatch.setattr(api,"store",lambda:db)
    client=TestClient(api.app)
    assert client.get("/ready").json()=={"status":"ready"}
    assert client.post("/search",content=b"x"*20000,headers={"Content-Type":"application/json"}).status_code==413

def test_model_capacity_guard(tmp_path,monkeypatch):
    db=Store(tmp_path/"db")
    token="synthetic-capacity-token-123456"
    db.provision(token,["employee"])
    monkeypatch.setattr(api,"store",lambda:db)
    client=TestClient(api.app)
    with api.model_capacity(True),api.model_capacity(True):
        r=client.post("/search",json={"q":"travel","mode":"dense"},headers={"Authorization":"Bearer "+token})
        assert r.status_code==503 and r.headers["retry-after"]=="2"
        assert client.post("/search",json={"q":"travel"},headers={"Authorization":"Bearer "+token}).status_code==200
