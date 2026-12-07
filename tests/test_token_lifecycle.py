import pytest
from search import Store

def test_expiry_and_admin_events(tmp_path,monkeypatch):
    import search
    clock=[1000]
    monkeypatch.setattr(search.time,"time",lambda:clock[0])
    store=Store(tmp_path/"db")
    token="a-long-synthetic-token-for-tests"
    store.provision(token,["employee"],ttl_seconds=60)
    with store.connect() as db: assert store.authorized(db,token)==[]
    clock[0]=1060
    with store.connect() as db:
        with pytest.raises(PermissionError):store.authorized(db,token)
    store.provision(token,["finance"],ttl_seconds=90)
    with store.connect() as db: assert store.authorized(db,token)==[]
    clock[0]=1061
    store.revoke(token)
    assert [r["event"] for r in store.audit_events()][:1]==["token_revoked"]
    assert token not in str(store.audit_events())
    with store.connect() as db:
        with pytest.raises(PermissionError):store.authorized(db,token)

def test_invalid_expiry(tmp_path):
    store=Store(tmp_path/"db")
    with pytest.raises(ValueError):store.provision("x"*32,["employee"],ttl_seconds=0)
