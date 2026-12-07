import time
import json
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from search import Store
import api
from fastapi.testclient import TestClient

@pytest.fixture
def identity(tmp_path,monkeypatch):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    path=tmp_path/"key.pem"
    path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    settings={"SEARCH_AUTH_MODE":"oidc","SEARCH_OIDC_ISSUER":"https://identity.example.test","SEARCH_OIDC_AUDIENCE":"knowledge-search","SEARCH_OIDC_PUBLIC_KEY_FILE":str(path),"SEARCH_OIDC_GROUP_MAP":json.dumps({"directory-employees":"employee","directory-finance":"finance"})}
    for k,v in settings.items():monkeypatch.setenv(k,v)
    store=Store(tmp_path/"db")
    root=tmp_path/"corpus";root.mkdir()
    (root/"a.txt").write_text("Travel policy is available to employees.")
    (root/"b.txt").write_text("Finance forecast SECRET-MARKER.")
    (root/"manifest.json").write_text(json.dumps([{"id":"a","title":"Travel","path":"a.txt","groups":["employee"]},{"id":"b","title":"Finance","path":"b.txt","groups":["finance"]}]))
    store.sync(root)
    def issue(overrides=None,signer=key):
        now=int(time.time())
        claims={"sub":"synthetic-user","iss":settings["SEARCH_OIDC_ISSUER"],"aud":"knowledge-search","iat":now,"exp":now+300,"groups":["directory-employees"]}
        claims.update(overrides or {})
        return jwt.encode(claims,signer,algorithm="RS256",headers={"typ":"at+jwt"})
    monkeypatch.setattr(api,"store",lambda:store)
    return store,issue,TestClient(api.app)

def test_oidc_group_mapping_and_exclusive_mode(identity):
    store,issue,client=identity
    token=issue()
    assert [r["doc_id"] for r in store.search(token,"policy forecast")]==["a"]
    secret=store.search(issue({"groups":["directory-finance"]}),"forecast")[0]
    assert store.citation(token,secret["id"]) is None
    assert client.post("/search",json={"q":"policy"},headers={"Authorization":"Bearer "+token}).status_code==200
    local="local-test-token-that-is-long-enough"
    store.provision(local,["finance"])
    with pytest.raises(PermissionError):store.search(local,"forecast")

def test_reject_invalid_tokens(identity):
    store,issue,_=identity
    now=int(time.time())
    other=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    for token in [issue({"aud":"different"}),issue({"iss":"https://wrong.example"}),issue({"exp":now-1,"iat":now-300}),issue({"exp":now+3600}),issue({"groups":["employee"]}),issue({"groups":"directory-employees"}),issue(signer=other)]:
        with pytest.raises(PermissionError):store.search(token,"travel")
