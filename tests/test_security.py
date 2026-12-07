"""Security regressions for local HTTP endpoints; not a penetration test."""
import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import api
from search import Store

EMP="employee-security-test-token-12345"
FIN="finance-security-test-token-123456"

@pytest.fixture
def workspace(tmp_path,monkeypatch):
    root=tmp_path/"corpus"
    shutil.copytree(Path(__file__).parents[1]/"corpus",root)
    db=Store(tmp_path/"db")
    db.provision(EMP,["employee"]); db.provision(FIN,["finance"])
    db.sync(root)
    monkeypatch.setattr(api,"store",lambda:db)
    return TestClient(api.app),db

def headers(token): return {"Authorization":"Bearer "+token}

def test_post_search_parity(workspace):
    client,_=workspace
    q={"q":"travel expense claims","limit":5}
    get=client.get("/search",params=q,headers=headers(EMP))
    post=client.post("/search",json=q,headers=headers(EMP))
    assert get.status_code==post.status_code==200
    assert get.json()==post.json()
    assert post.headers["cache-control"]=="no-store"

def test_post_auth_and_acl(workspace):
    client,db=workspace
    q={"q":"quarterly forecast"}
    assert client.post("/search",json=q).status_code==401
    assert client.post("/search",json=q,headers=headers("invalid")).status_code==401
    assert client.post("/search",json=q,headers=headers(EMP)).json()["results"]==[]
    hit=client.post("/search",json=q,headers=headers(FIN)).json()["results"][0]
    assert client.get("/passages/"+hit["id"],headers=headers(EMP)).status_code==404
    db.revoke(FIN)
    assert client.get("/passages/"+hit["id"],headers=headers(FIN)).status_code==401

@pytest.mark.parametrize("body",[{"q":""},{"q":"x"*501},{"q":"travel","limit":51},{"q":"travel","limit":0},{"q":"travel","mode":"bad"}])
def test_invalid_inputs(workspace,body):
    client,_=workspace
    assert client.post("/search",json=body,headers=headers(EMP)).status_code==422

def test_browser_headers(workspace):
    client,_=workspace
    response=client.get("/")
    assert response.status_code==200
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "connect-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"]=="DENY"
    assert response.headers["x-content-type-options"]=="nosniff"
    assert response.headers["referrer-policy"]=="no-referrer"
    assert response.headers["cache-control"]=="no-store"
    assert "geolocation=()" in response.headers["permissions-policy"]

def test_no_cross_origin_authorization(workspace):
    client,_=workspace
    res=client.options("/search",headers={"Origin":"https://example.invalid","Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"authorization,content-type"})
    assert "access-control-allow-origin" not in res.headers
