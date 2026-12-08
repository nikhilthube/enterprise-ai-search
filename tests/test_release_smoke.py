import json, time
from contextlib import contextmanager
import pytest, jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from identity import external_groups, auth_mode
from answers import evidence_choices, adapt_choice_selector, build_answer, configured_selector, ProviderUnavailable
from model_config import embedding_spec, reranker_spec, DEFAULT_EMBED_REVISION, DEFAULT_RERANK_REVISION

@pytest.fixture
def issue(tmp_path, monkeypatch):
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    pem=tmp_path/'key.pem'; pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    for k,v in {'SEARCH_AUTH_MODE':'oidc','SEARCH_OIDC_ISSUER':'https://issuer.example.test','SEARCH_OIDC_AUDIENCE':'knowledge','SEARCH_OIDC_PUBLIC_KEY_FILE':str(pem),'SEARCH_OIDC_GROUP_MAP':json.dumps({'staff':'employee','fin':'finance'})}.items():monkeypatch.setenv(k,v)
    def make(overrides=None, typ='at+jwt', signer=key):
        now=int(time.time()); claims={'sub':'test','iss':'https://issuer.example.test','aud':'knowledge','iat':now,'exp':now+300,'groups':['staff']}; claims.update(overrides or {})
        return jwt.encode(claims,signer,algorithm='RS256',headers={'typ':typ})
    return make

def test_identity_success(issue):
    assert auth_mode()=='oidc'
    assert external_groups(issue())==['employee']
    assert external_groups(issue({'groups':['staff','fin','unmapped']}))==['employee','finance']

@pytest.mark.parametrize('overrides',[{'aud':'wrong'},{'iss':'https://other.example'},{'groups':['employee']},{'groups':'staff'},{'sub':''},{'exp':1}])
def test_identity_denial(issue,overrides):
    with pytest.raises(PermissionError):external_groups(issue(overrides))

def test_wrong_type_and_signer(issue):
    with pytest.raises(PermissionError):external_groups(issue(typ='JWT'))
    wrong=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    with pytest.raises(PermissionError):external_groups(issue(signer=wrong))

def test_pinned_models(monkeypatch):
    for k in ['EMBED_MODEL','EMBED_REVISION','RERANK_MODEL','RERANK_REVISION']:monkeypatch.delenv(k,raising=False)
    assert embedding_spec().revision==DEFAULT_EMBED_REVISION
    assert reranker_spec().revision==DEFAULT_RERANK_REVISION
    monkeypatch.setenv('EMBED_MODEL','other/model')
    with pytest.raises(ValueError):embedding_spec()
    monkeypatch.setenv('EMBED_REVISION','a'*40)
    assert embedding_spec().identity=='other/model@'+'a'*40

SOURCE={'source_id':'a','title':'Policy','text':'Expense claims are due in thirty days. Itemized receipts must be provided.'}

def test_choices():
    choices,lookup=evidence_choices([SOURCE]); assert len(choices)==2
    assert all(x['text'] in SOURCE['text'] for x in choices)
    assert lookup['E1']=={'source_id':'a','quote':'Expense claims are due in thirty days.'}

@pytest.mark.parametrize('bad',[{'status':'answered','evidence':['E999']},{'status':'answered','evidence':['E1','E1']},{'status':'insufficient_evidence','evidence':['E1']},{'status':'answered','evidence':[]},{'status':'answered','evidence':['E1'],'answer':'fake'},{'status':'answered','evidence':[{}]}])
def test_invalid_choices(bad):
    assert adapt_choice_selector(lambda q,s:bad)('q',[SOURCE]) is None

class Authority:
    def __init__(self):self.rows=[{'id':'a','doc_id':'travel','title':'Policy','body':SOURCE['text'],'heading':'Page 1','version':'v1','start_line':1,'end_line':1}]
    @contextmanager
    def connect(self):yield self
    def execute(self,*a):pass
    def authorized(self,db,token):return self.rows

def test_valid_choice_and_authority_recheck():
    store=Authority(); result=build_answer(store,'token','When are claims due?',[{'id':'a'}],adapt_choice_selector(lambda q,s:{'status':'answered','evidence':['E1']}))
    assert result['status']=='answered' and result['citations'][0]['quote']==SOURCE['text'].split('. ')[0]+'.'
    def revoke(q,s):
        store.rows=[]
        return {'status':'answered','evidence':['E1']}
    result=build_answer(store,'token','When?',[{'id':'a'}],adapt_choice_selector(revoke))
    assert result['reason']=='evidence_changed' and result['citations']==[]

def test_no_unauthorized_context():
    store=Authority()
    def select(q,s):
        assert len(s)==1 and s[0]['source_id']=='a'
        return {'status':'answered','excerpts':[{'source_id':'private','quote':'This is an unauthorized quotation.'}]}
    assert build_answer(store,'token','q',[{'id':'private'},{'id':'a'}],select)['reason']=='invalid_citation'

def test_unconfigured_and_insecure_provider(monkeypatch):
    monkeypatch.delenv('SEARCH_LLM_ENDPOINT',raising=False);monkeypatch.delenv('SEARCH_LLM_MODEL',raising=False)
    assert configured_selector() is None
    monkeypatch.setenv('SEARCH_LLM_ENDPOINT','http://example.test/api');monkeypatch.setenv('SEARCH_LLM_MODEL','test')
    with pytest.raises(ProviderUnavailable):configured_selector()
