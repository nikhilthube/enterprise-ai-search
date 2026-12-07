import pytest
from model_config import embedding_spec, reranker_spec, DEFAULT_EMBED_REVISION, DEFAULT_RERANK_REVISION

@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for key in ("EMBED_MODEL","EMBED_REVISION","RERANK_MODEL","RERANK_REVISION"):
        monkeypatch.delenv(key,raising=False)

def test_default_revisions():
    assert embedding_spec().revision==DEFAULT_EMBED_REVISION
    assert reranker_spec().revision==DEFAULT_RERANK_REVISION

def test_custom_model_requires_revision(monkeypatch):
    monkeypatch.setenv("EMBED_MODEL","example/custom")
    with pytest.raises(ValueError):
        embedding_spec()
    monkeypatch.setenv("EMBED_REVISION","a"*40)
    assert embedding_spec().identity=="example/custom@"+"a"*40

def test_moving_revision_rejected(monkeypatch):
    monkeypatch.setenv("RERANK_REVISION","main")
    with pytest.raises(ValueError):
        reranker_spec()
