import json
import shutil
from pathlib import Path
import pytest
from search import Store, fuse, evidence_answer
from fastapi.testclient import TestClient
import api

EMP='employee-test-token-123456789'; FIN='finance-test-token-1234567890'
@pytest.fixture
def fixture(tmp_path):
    root=tmp_path/'corpus'; shutil.copytree(Path(__file__).parents[1]/'corpus',root)
    db=Store(tmp_path/'search.db'); db.provision(EMP,['employee']); db.provision(FIN,['finance']); db.sync(root)
    return db,root
def test_permissions(fixture):
    db,_=fixture
    assert db.search(EMP,'confidential quarterly forecast')==[]
    hit=db.search(FIN,'quarterly forecast')[0]
    assert db.citation(EMP,hit['id']) is None
    assert db.citation(FIN,hit['id'])==hit
    with pytest.raises(PermissionError): db.search('bad','forecast')
def test_sync_idempotence_and_revocation(fixture):
    db,root=fixture
    assert db.sync(root)=={'changed':0,'deleted':0,'unchanged':4}
    old=db.search(EMP,'expense claims')[0]
    data=json.loads((root/'manifest.json').read_text()); data[0]['groups']=['finance']; (root/'manifest.json').write_text(json.dumps(data))
    assert db.sync(root)['changed']==1
    assert db.citation(EMP,old['id']) is None
    assert db.search(EMP,'expense claims')==[]
    assert db.search(FIN,'expense claims')[0]['version']!=old['version']
    data.pop(0); (root/'manifest.json').write_text(json.dumps(data)); assert db.sync(root)['deleted']==1
    assert db.search(FIN,'expense claims')==[]
def test_bad_manifest_no_partial_write(fixture):
    db,root=fixture
    data=json.loads((root/'manifest.json').read_text()); data[0]['path']='../outside.md'; (root/'manifest.json').write_text(json.dumps(data))
    with pytest.raises(ValueError): db.sync(root)
    assert db.search(EMP,'expense claims')
def test_fusion():
    assert fuse(['a','b'],['b','c'])[0]=='b'
def test_evidence_abstains(fixture):
    db,_=fixture
    assert evidence_answer('unicorn',db.search(EMP,'unicorn'))['status']=='insufficient_evidence'
    assert evidence_answer('travel',db.search(EMP,'travel'))['answer'] is None
def test_token_revocation(fixture):
    db,_=fixture; db.revoke(EMP)
    with pytest.raises(PermissionError): db.search(EMP,'travel')
def test_api(fixture,monkeypatch):
    db,_=fixture; monkeypatch.setattr(api,'store',lambda:db); client=TestClient(api.app)
    assert client.get('/search',params={'q':'travel'}).status_code==401
    h={'Authorization':'Bearer '+EMP}; r=client.get('/search',params={'q':'expense'},headers=h)
    assert r.status_code==200 and r.json()['results']
    hit=db.search(FIN,'forecast')[0]
    assert client.get('/passages/'+hit['id'],headers=h).status_code==404
def test_dense_only_sees_authorized_text(fixture):
    db,_=fixture
    def embed(texts):
        assert not any('confidential quarterly forecast' in t for t in texts)
        return [[1.,0.] for _ in texts]
    assert db.search(EMP,'travel',mode='hybrid',embed=embed)
def test_modified_content_removes_old_citation(fixture):
    db,root=fixture; old=db.search(EMP,'expense claims')[0]
    (root/'travel.md').write_text('# Travel reimbursement\nClaims must be submitted within 15 days.\n')
    assert db.sync(root)['changed']==1
    assert db.citation(EMP,old['id']) is None
    assert '15 days' in db.search(EMP,'claims')[0]['body']
def test_reranker_only_authorized(fixture):
    db,_=fixture
    def rerank(pairs):
        assert not any('confidential quarterly forecast' in p[1] for p in pairs)
        return [1.0 for _ in pairs]
    assert db.search(EMP,'travel',rerank=rerank)
def test_revocation_during_rerank(fixture):
    db,_=fixture
    def rerank(pairs):
        db.revoke(EMP)
        return [1.0 for _ in pairs]
    with pytest.raises(PermissionError): db.search(EMP,'travel',rerank=rerank)
