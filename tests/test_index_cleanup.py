import httpx
import pytest
from distributed import SearchIndexes, IndexUnavailable

NAME="knowledge-"+"a"*32

def indexes(es,qd):
    obj=SearchIndexes.__new__(SearchIndexes)
    obj.elastic=httpx.Client(base_url="http://local",transport=httpx.MockTransport(es))
    obj.qdrant=httpx.Client(base_url="http://local",transport=httpx.MockTransport(qd))
    return obj

def test_exact_names_and_missing_indexes():
    seen=[]
    def es(request):
        seen.append(str(request.url.path))
        return httpx.Response(404)
    def qd(request):
        seen.append(str(request.url.path))
        return httpx.Response(200,json={"status":"ok","result":True})
    obj=indexes(es,qd)
    with pytest.raises(ValueError):
        obj.delete_generation("knowledge-*")
    assert seen==[]
    assert obj.delete_generation(NAME)=={"elasticsearch":"missing","qdrant":"deleted"}
    assert seen==["/"+NAME,"/collections/"+NAME]

def test_partial_delete_is_not_success():
    obj=indexes(lambda r:httpx.Response(200,json={"acknowledged":True}),lambda r:httpx.Response(503))
    with pytest.raises(IndexUnavailable,match="cleanup incomplete"):
        obj.delete_generation(NAME)

def test_unacknowledged_delete_is_not_success():
    obj=indexes(lambda r:httpx.Response(200,json={"acknowledged":False}),lambda r:httpx.Response(200,json={"status":"ok","result":True}))
    with pytest.raises(IndexUnavailable):
        obj.delete_generation(NAME)
