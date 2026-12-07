import os
from functools import lru_cache
from contextlib import contextmanager
from threading import BoundedSemaphore
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from search import Store, evidence_answer
from distributed import make_store, IndexUnavailable, PostgresStore
from answers import configured_selector, build_answer, abstain, ProviderUnavailable
from pydantic import BaseModel, Field
from model_config import embedding_spec, reranker_spec

app=FastAPI(title='Enterprise AI Search',version='0.3.0')
web_dir=Path(__file__).parent/'web'
react_dir=web_dir/'dist'
if (react_dir/'assets').is_dir():
    app.mount('/assets',StaticFiles(directory=react_dir/'assets'),name='frontend-assets')
bearer=HTTPBearer(auto_error=False)
model_slots=BoundedSemaphore(2)
@contextmanager
def model_capacity(required):
    if not required:
        yield
        return
    if not model_slots.acquire(blocking=False):
        raise HTTPException(503,'Model capacity busy; retry later',headers={'Retry-After':'2'})
    try: yield
    finally: model_slots.release()
class RequestBodyLimit:
    """Pure ASGI middleware: consume at most 16 KiB and replay once."""
    def __init__(self,app): self.app=app
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope["method"]!="POST" or scope["path"] not in ("/search","/answer"):
            await self.app(scope,receive,send)
            return
        chunks=[]; total=0
        while True:
            message=await receive()
            if message["type"]=="http.disconnect": return
            chunk=message.get("body",b"")
            total+=len(chunk)
            if total>16384:
                response=JSONResponse(status_code=413,content={"detail":"Request body too large"},headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})
                await response(scope,receive,send)
                return
            chunks.append(chunk)
            if not message.get("more_body",False):break
        body=b"".join(chunks)
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True
                return {"type":"http.request","body":body,"more_body":False}
            return await receive()
        await self.app(scope,replay,send)
app.add_middleware(RequestBodyLimit)

@app.middleware("http")
async def protect_responses(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path == "/":
        script_policy = "'self'" if (react_dir/'index.html').is_file() else "'self' 'unsafe-inline'"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src " + script_policy +
            "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'; object-src 'none'"
        )
    return response
@lru_cache
def store(): return make_store()
@app.exception_handler(IndexUnavailable)
async def index_unavailable(request, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=503,content={'detail':'Search index unavailable; rebuild or retry'},headers={'Cache-Control':'no-store'})
@lru_cache
def model():
    from sentence_transformers import SentenceTransformer
    spec=embedding_spec()
    return SentenceTransformer(spec.name,revision=spec.revision,trust_remote_code=False)
@lru_cache
def cross_encoder():
    from sentence_transformers import CrossEncoder
    spec=reranker_spec()
    return CrossEncoder(spec.name,revision=spec.revision,trust_remote_code=False,max_length=512)
def auth(cred: HTTPAuthorizationCredentials|None=Depends(bearer)):
    if cred is None: raise HTTPException(401,'Bearer token required')
    return cred.credentials
@app.get('/',include_in_schema=False)
def home(): return FileResponse(react_dir/'index.html' if (react_dir/'index.html').is_file() else web_dir/'index.html')
@app.get('/health')
def health(): return {'status':'ok'}
@app.get('/ready')
def ready():
    try:
        db=store()
        with db.connect() as conn:
            if isinstance(db,PostgresStore):
                state=conn.execute('SELECT generation,model_id FROM index_state WHERE singleton=1').fetchone()
                if not state["generation"] or state["model_id"]!=db.model_id:
                    raise IndexUnavailable("Index generation not ready")
                if db.indexes is None:
                    raise IndexUnavailable("Derived indexes unavailable")
                # Bounded health probe; no corpus data or configuration is exposed.
                name=state["generation"]
                for client,path in ((db.indexes.elastic,"/"+name),(db.indexes.qdrant,"/collections/"+name)):
                    response=client.get(path,timeout=2)
                    response.raise_for_status()
            else:
                conn.execute('SELECT 1').fetchone()
        return {'status':'ready'}
    except Exception:
        return JSONResponse(status_code=503,content={'status':'not_ready'},headers={'Cache-Control':'no-store'})
@app.get('/search',deprecated=True)
def search(q: str=Query(min_length=1,max_length=500),limit:int=Query(10,ge=1,le=50),mode:Literal['bm25','dense','hybrid']='bm25',rerank:bool=False,token:str=Depends(auth)):
    try:
        with store().connect() as db: store().authorized(db,token)
        embed=(lambda texts:model().encode(texts,normalize_embeddings=True)) if mode!='bm25' else None
        rank=(lambda pairs:cross_encoder().predict(pairs)) if rerank else None
        with model_capacity(mode!='bm25' or rerank):
            return {'results':store().search(token,q,limit,mode,embed,rank)}
    except PermissionError: raise HTTPException(401,'Invalid token')
    except (ImportError,OSError): raise HTTPException(503,'Model unavailable')
class SearchRequest(BaseModel):
    q: str = Field(min_length=1,max_length=500)
    limit: int = Field(default=10,ge=1,le=50)
    mode: Literal['bm25','dense','hybrid'] = 'bm25'
    rerank: bool = False

@app.post('/search')
def search_post(request: SearchRequest,token: str=Depends(auth)):
    return search(request.q,request.limit,request.mode,request.rerank,token)

@app.get('/evidence',deprecated=True)
def evidence(q: str=Query(min_length=1,max_length=500),token:str=Depends(auth)):
    try: return evidence_answer(q,store().search(token,q,5))
    except PermissionError: raise HTTPException(401,'Invalid token')
class AnswerRequest(BaseModel):
    question: str = Field(min_length=1,max_length=500)
    mode: Literal['bm25','dense','hybrid'] = 'bm25'
    rerank: bool = False

@app.post('/answer')
def answer(request: AnswerRequest,token: str=Depends(auth)):
    try:
        db=store()
        with db.connect() as conn:
            db.authorized(conn,token)
        try:
            selector=configured_selector()
        except ProviderUnavailable:
            return abstain('provider_unavailable')
        if selector is None:
            return abstain('llm_not_configured')
        embed=(lambda texts:model().encode(texts,normalize_embeddings=True)) if request.mode!='bm25' else None
        rank=(lambda pairs:cross_encoder().predict(pairs)) if request.rerank else None
        with model_capacity(True):
            results=db.search(token,request.question,8,request.mode,embed,rank)
            return build_answer(db,token,request.question,results,selector)
    except PermissionError:
        raise HTTPException(401,'Invalid token')
    except (ImportError,OSError):
        raise HTTPException(503,'Model unavailable')

@app.get('/passages/{passage_id}')
def citation(passage_id:str,token:str=Depends(auth)):
    try: result=store().citation(token,passage_id)
    except PermissionError: raise HTTPException(401,'Invalid token')
    if result is None: raise HTTPException(404,'Passage not found')
    return result
