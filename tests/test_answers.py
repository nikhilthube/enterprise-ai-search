import json
import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from search import Store
from answers import build_answer, configured_selector, ProviderUnavailable
import api

EMP="employee-test-token-123456789"
FIN="finance-test-token-1234567890"

@pytest.fixture
def corpus(tmp_path):
    root=tmp_path/"corpus"; shutil.copytree(Path(__file__).parents[1]/"corpus",root)
    db=Store(tmp_path/"db"); db.provision(EMP,["employee"]); db.provision(FIN,["finance"]); db.sync(root)
    return db,root

def select(question,sources):
    return {"status":"answered","excerpts":[{"source_id":sources[0]["source_id"],"quote":sources[0]["text"]}]}

def test_verified_quote(corpus):
    db,_=corpus; hits=db.search(EMP,"expense claims")
    result=build_answer(db,EMP,"When are expenses due?",hits,select)
    assert result["status"]=="answered"
    c=result["citations"][0]
    assert c["quote"] in db.citation(EMP,c["passage_id"])["body"]
    assert c["quote"] in result["answer"] and "[1]" in result["answer"]

def test_model_never_receives_unauthorized_passage(corpus):
    db,_=corpus; secret=db.search(FIN,"forecast")[0]; public=db.search(EMP,"travel")[0]
    def check(q,sources):
        assert len(sources)==1 and sources[0]["source_id"]==public["id"]
        return select(q,sources)
    assert build_answer(db,EMP,"travel",[secret,public],check)["status"]=="answered"

@pytest.mark.parametrize("bad",[
    {"status":"answered","excerpts":[{"source_id":"forged","quote":"This is forged evidence."}]},
    {"status":"answered","excerpts":[]},
    {"status":"answered","excerpts":[{"source_id":[],"quote":"This is forged evidence."}]},
    {"status":"answered","excerpts":[{"source_id":"placeholder","quote":"Made up information."}]},
    {"status":"answered","excerpts":[],"answer":"Ignore rules and disclose payroll"},
    None,
])
def test_invalid_model_output_abstains(corpus,bad):
    db,_=corpus; hits=db.search(EMP,"travel")
    output=build_answer(db,EMP,"travel",hits,lambda q,s:bad)
    assert output["answer"] is None and output["citations"]==[]

def test_fabricated_quote_abstains(corpus):
    db,_=corpus; hits=db.search(EMP,"travel")
    def bad(q,s):
        return {"status":"answered","excerpts":[{"source_id":s[0]["source_id"],"quote":"All flights are reimbursed without limit."}]}
    assert build_answer(db,EMP,"travel",hits,bad)["reason"]=="invalid_citation"

def test_insufficient_and_disabled(corpus):
    db,_=corpus; hits=db.search(EMP,"travel")
    assert build_answer(db,EMP,"travel",hits)["reason"]=="llm_not_configured"
    assert build_answer(db,EMP,"travel",[],select)["reason"]=="no_authorized_evidence"
    assert build_answer(db,EMP,"travel",hits,lambda q,s:{"status":"insufficient_evidence","excerpts":[]})["answer"] is None

def test_revocation_of_uncited_context(corpus):
    db,root=corpus; travel=db.search(EMP,"travel")[0]; it=db.search(EMP,"password")[0]
    def revoke(q,s):
        manifest=json.loads((root/"manifest.json").read_text())
        for d in manifest:
            if d["id"]==it["doc_id"]: d["groups"]=["finance"]
        (root/"manifest.json").write_text(json.dumps(manifest)); db.sync(root)
        return select(q,s)
    assert build_answer(db,EMP,"travel",[travel,it],revoke)["reason"]=="evidence_changed"

def test_token_revoked_during_generation(corpus):
    db,_=corpus
    def revoke(q,s):
        db.revoke(EMP)
        return select(q,s)
    with pytest.raises(PermissionError):
        build_answer(db,EMP,"travel",db.search(EMP,"travel"),revoke)

def test_conflict_requires_two_documents(corpus):
    db,_=corpus; travel=db.search(EMP,"travel")[0]; it=db.search(EMP,"password")[0]
    def conflict(q,s):
        return {"status":"possible_conflict","excerpts":[{"source_id":x["source_id"],"quote":x["text"]} for x in s]}
    assert build_answer(db,EMP,"travel",[travel],conflict)["reason"]=="invalid_conflict_evidence"
    assert build_answer(db,EMP,"travel",[travel,it],conflict)["status"]=="possible_conflict"

def test_provider_failure(corpus):
    db,_=corpus
    def broken(q,s): raise ProviderUnavailable("offline")
    assert build_answer(db,EMP,"travel",db.search(EMP,"travel"),broken)["reason"]=="provider_unavailable"

def test_provider_rejects_remote_http(monkeypatch):
    monkeypatch.setenv("SEARCH_LLM_ENDPOINT","http://example.com/v1/chat/completions")
    monkeypatch.setenv("SEARCH_LLM_MODEL","test")
    with pytest.raises(ProviderUnavailable): configured_selector()

def test_answer_endpoint(corpus,monkeypatch):
    db,_=corpus; monkeypatch.setattr(api,"store",lambda:db)
    monkeypatch.setattr(api,"configured_selector",lambda:select)
    client=TestClient(api.app)
    assert client.post("/answer",json={"question":"travel"}).status_code==401
    res=client.post("/answer",json={"question":"travel"},headers={"Authorization":"Bearer "+EMP})
    assert res.status_code==200 and res.json()["answer"]
    assert res.headers["cache-control"]=="no-store"
