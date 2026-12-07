"""PostgreSQL authority and disposable, generation-scoped search indexes.

The local baseline is retained for controlled comparisons. Distributed search
fails closed on an absent or stale index generation.
"""
from contextlib import contextmanager
import json
import math
import os
import re
import uuid
from search import Store, digest, fuse, tokens
from model_config import embedding_spec

LOCK = 832416072
CLEANUP_LOCK = 832416073
GENERATION_NAME = re.compile(r'knowledge-[0-9a-f]{32}\Z')
MAX_PASSAGES = 10000
class IndexUnavailable(RuntimeError):
    pass

class PgConnection:
    def __init__(self, conn):
        self.conn = conn
    def execute(self, sql, args=()):
        if sql == "BEGIN":
            sql = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        elif sql == "BEGIN IMMEDIATE":
            sql = f"SELECT pg_advisory_xact_lock({LOCK})"
        return self.conn.execute(sql.replace("?", "%s"),args)
    def executemany(self, sql, rows):
        with self.conn.cursor() as cursor:
            cursor.executemany(sql.replace("?", "%s"),rows)

class PostgresStore(Store):
    def __init__(self, dsn, indexes=None, model_id=None):
        self.dsn=dsn
        self.indexes=indexes
        self.model_id=model_id or embedding_spec().identity
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for sql in (
                "CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, version TEXT NOT NULL, title TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS acl(doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, grp TEXT NOT NULL, PRIMARY KEY(doc_id,grp))",
                "CREATE TABLE IF NOT EXISTS passages(id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, heading TEXT NOT NULL, start_line INTEGER NOT NULL, end_line INTEGER NOT NULL, body TEXT NOT NULL)",
                "CREATE INDEX IF NOT EXISTS passages_doc ON passages(doc_id)",
                "CREATE INDEX IF NOT EXISTS acl_group ON acl(grp,doc_id)",
                "CREATE TABLE IF NOT EXISTS users(token_hash TEXT PRIMARY KEY, groups_json TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS token_expiry(token_hash TEXT PRIMARY KEY REFERENCES users(token_hash) ON DELETE CASCADE, expires_at DOUBLE PRECISION NOT NULL)",
                "CREATE TABLE IF NOT EXISTS admin_audit(id TEXT PRIMARY KEY, event TEXT NOT NULL, event_at DOUBLE PRECISION NOT NULL)",
                "CREATE TABLE IF NOT EXISTS indexing_job(singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision BIGINT NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, next_attempt DOUBLE PRECISION NOT NULL DEFAULT 0, updated_at DOUBLE PRECISION NOT NULL DEFAULT 0, error_code TEXT)",
                "ALTER TABLE indexing_job ADD COLUMN IF NOT EXISTS last_scan_status TEXT",
                "ALTER TABLE indexing_job ADD COLUMN IF NOT EXISTS last_scan_at DOUBLE PRECISION",
                "INSERT INTO indexing_job(singleton) VALUES(1) ON CONFLICT DO NOTHING",
                "CREATE TABLE IF NOT EXISTS index_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), generation TEXT, model_id TEXT)",
                "ALTER TABLE index_state ADD COLUMN IF NOT EXISTS retired_generation TEXT",
                "ALTER TABLE index_state ADD COLUMN IF NOT EXISTS retired_model_id TEXT",
                "INSERT INTO index_state(singleton) VALUES(1) ON CONFLICT DO NOTHING"):
                db.execute(sql)
    @contextmanager
    def connect(self):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(self.dsn,row_factory=dict_row,connect_timeout=5) as conn:
            yield PgConnection(conn)
    def invalidate_indexes(self,db):
        db.execute("UPDATE index_state SET retired_generation=COALESCE(generation,retired_generation), retired_model_id=COALESCE(model_id,retired_model_id), generation=NULL, model_id=NULL WHERE singleton=1")
        db.execute("UPDATE indexing_job SET revision=revision+1,status='pending',attempts=0,next_attempt=0,updated_at=EXTRACT(EPOCH FROM NOW()),error_code=NULL WHERE singleton=1")
    def rebuild(self,embed):
        if self.indexes is None:
            raise IndexUnavailable("Index services not configured")
        # Serializes publication with source sync. Readers see the previous committed
        # authority until commit; no partially built generation is ever published.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows=[dict(r) for r in db.execute("SELECT p.*, d.title FROM passages p JOIN docs d ON d.id=p.doc_id ORDER BY p.id LIMIT ?",(MAX_PASSAGES+1,))]
            if len(rows)>MAX_PASSAGES:
                raise IndexUnavailable("Prototype corpus limit exceeded")
            generation="knowledge-"+uuid.uuid4().hex
            self.indexes.build(generation,rows,embed)
            db.execute("UPDATE index_state SET generation=?, model_id=?, retired_generation=NULL, retired_model_id=NULL WHERE singleton=1",(generation,self.model_id))
        return generation
    def refresh(self,embed):
        """Reconcile only changed passage IDs in an unpublished generation.

        An interrupted refresh is retryable: read actual service IDs each time.
        The authority remains unavailable for search until reconciliation commits.
        """
        if self.indexes is None:
            raise IndexUnavailable("Index services not configured")
        with self.connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(?)",(CLEANUP_LOCK,))
            db.execute("BEGIN IMMEDIATE")
            state=db.execute("SELECT * FROM index_state WHERE singleton=1").fetchone()
            if state["generation"] and state["model_id"]==self.model_id:
                return {"generation":state["generation"],"status":"unchanged","upserted":0,"removed":0}
            name=state["retired_generation"]
            if not name or state["retired_model_id"]!=self.model_id:
                raise IndexUnavailable("No compatible retired generation; run rebuild")
            if not GENERATION_NAME.fullmatch(name):
                raise IndexUnavailable("Invalid retired generation name")
            rows=[dict(r) for r in db.execute("SELECT p.*, d.title FROM passages p JOIN docs d ON d.id=p.doc_id ORDER BY p.id LIMIT ?",(MAX_PASSAGES+1,))]
            if len(rows)>MAX_PASSAGES:
                raise IndexUnavailable("Prototype corpus limit exceeded")
            stats=self.indexes.reconcile(name,rows,embed)
            db.execute("UPDATE index_state SET generation=?, model_id=?, retired_generation=NULL, retired_model_id=NULL WHERE singleton=1",(name,self.model_id))
            return {"generation":name,"status":"refreshed",**stats}
    def prune(self,names,apply=False):
        """Explicitly remove obsolete generation names, never the current one.

        Use only with a dedicated set of derived index services. All clients
        sharing these indexes must use this database and the cleanup lease.
        """
        names=list(dict.fromkeys(names))
        if not names or len(names)>100 or any(not isinstance(n,str) or not GENERATION_NAME.fullmatch(n) for n in names):
            raise ValueError("Supply 1–100 exact knowledge generation names")
        if self.indexes is None:
            raise IndexUnavailable("Index services not configured")
        with self.connect() as db:
            # Take cleanup lease before publication lock to avoid deleting indexes
            # used by an in-flight search, or a generation being built.
            db.execute("SELECT pg_advisory_xact_lock(?)",(CLEANUP_LOCK,))
            db.execute("BEGIN IMMEDIATE")
            state=db.execute("SELECT generation,retired_generation FROM index_state WHERE singleton=1").fetchone()
            active=state["generation"]
            if active in names or state["retired_generation"] in names:
                raise ValueError("Cannot prune the active or pending refresh generation")
            results=[]
            for name in names:
                if not apply:
                    results.append({"generation":name,"status":"eligible_not_deleted"})
                else:
                    results.append({"generation":name,"status":"deleted_or_missing",**self.indexes.delete_generation(name)})
            return {"active_generation":active,"dry_run":not apply,"generations":results}
    def search(self,token,query,limit=10,mode="bm25",embed=None,rerank=None):
        # Keep a separate transaction-scoped shared lease for the whole search.
        # Sync/rebuild may still change the generation; final authority checks
        # reject those responses. Only cleanup waits for in-flight searches.
        with self.connect() as lease:
            lease.execute("SELECT pg_advisory_xact_lock_shared(?)",(CLEANUP_LOCK,))
            return self._search(token,query,limit,mode,embed,rerank)
    def _search(self,token,query,limit=10,mode="bm25",embed=None,rerank=None):
        with self.connect() as db:
            db.execute("BEGIN")
            rows=self.authorized(db,token)
            state=db.execute("SELECT generation,model_id FROM index_state WHERE singleton=1").fetchone()
        if not tokens(query) or not rows:
            return []
        if len(rows)>MAX_PASSAGES or not state["generation"] or self.indexes is None:
            raise IndexUnavailable("Search indexes require rebuilding")
        if mode not in ("bm25","dense","hybrid"):
            raise ValueError("Unknown search mode")
        allowed={r["id"]:r for r in rows}
        generation=state["generation"]
        depth=max(50,limit)
        sparse=[]; dense=[]
        if mode in ("bm25","hybrid"):
            sparse=self.indexes.keyword(generation,query,list(allowed),depth)
        if mode in ("dense","hybrid"):
            if embed is None or state["model_id"]!=self.model_id:
                raise IndexUnavailable("Embedding configuration changed; rebuild indexes")
            vector=vector_list(embed([query])[0])
            dense=self.indexes.semantic(generation,vector,list(allowed),depth)
        # Never trust data or identity returned by a derived index.
        sparse=[p for p in dict.fromkeys(sparse) if p in allowed]
        dense=[p for p in dict.fromkeys(dense) if p in allowed]
        ranking=sparse if mode=="bm25" else dense if mode=="dense" else fuse(sparse,dense)
        if rerank and ranking:
            candidates=ranking[:depth]
            scores=rerank([(query,allowed[p]["title"]+" "+allowed[p]["body"]) for p in candidates])
            if len(scores)!=len(candidates) or not all(math.isfinite(float(s)) for s in scores):
                raise ValueError("Invalid reranker output")
            ranking=[p for p,_ in sorted(zip(candidates,scores),key=lambda item:-float(item[1]))]
        with self.connect() as db:
            db.execute("BEGIN")
            current={r["id"]:r for r in self.authorized(db,token)}
            state=db.execute("SELECT generation FROM index_state WHERE singleton=1").fetchone()
        if state["generation"]!=generation:
            raise IndexUnavailable("Index generation changed during query; retry")
        return [current[p] for p in ranking if p in current][:limit]

def vector_list(vector):
    result=[float(x) for x in vector]
    if not result or not all(math.isfinite(v) for v in result):
        raise ValueError("Invalid embedding vector")
    return result

class SearchIndexes:
    def __init__(self,elastic_url,qdrant_url,elastic_key=None,qdrant_key=None):
        import httpx
        self.elastic=httpx.Client(base_url=elastic_url,timeout=45,headers={"Authorization":"ApiKey "+elastic_key} if elastic_key else {})
        self.qdrant=httpx.Client(base_url=qdrant_url,timeout=45,headers={"api-key":qdrant_key} if qdrant_key else {})
    def request(self,client,method,path,**kwargs):
        import httpx
        try:
            res=client.request(method,path,**kwargs)
            res.raise_for_status()
            return res.json()
        except (httpx.HTTPError,ValueError) as exc:
            raise IndexUnavailable("Derived search service request failed") from exc
    def delete_generation(self,name):
        import httpx
        if not GENERATION_NAME.fullmatch(name):
            raise ValueError("Unsafe generation name")
        result={}
        for label,client,path in (
            ("elasticsearch",self.elastic,"/"+name),
            ("qdrant",self.qdrant,"/collections/"+name)):
            try:
                response=client.delete(path)
                if response.status_code==404:
                    result[label]="missing"
                    continue
                response.raise_for_status()
                data=response.json()
                if label=="elasticsearch" and data.get("acknowledged") is not True:
                    raise ValueError("Elasticsearch deletion not acknowledged")
                if label=="qdrant":
                    if data.get("status")!="ok":
                        raise ValueError("Qdrant deletion not acknowledged")
                    if data.get("result") is False:
                        check=client.get(path)
                        if check.status_code==404:
                            result[label]="missing"
                            continue
                        raise ValueError("Qdrant collection still exists or cannot be verified")
                    if data.get("result") is not True:
                        raise ValueError("Qdrant deletion not acknowledged")
                result[label]="deleted"
            except (httpx.HTTPError,ValueError) as exc:
                # One deletion can succeed before the other fails. Retry is
                # idempotent, and active generations are never eligible.
                raise IndexUnavailable("Generation cleanup incomplete; retry exact names") from exc
        return result
    def indexed_ids(self,name):
        es=self.request(self.elastic,"POST","/"+name+"/_search",json={
            "size":MAX_PASSAGES,"track_total_hits":True,"_source":False,
            "query":{"match_all":{}}})
        hits=es["hits"]
        eids={h["_id"] for h in hits["hits"]}
        if hits["total"]["value"]!=len(eids) or hits["total"]["relation"]!="eq":
            raise IndexUnavailable("Elasticsearch generation exceeds reconciliation limit")
        qids=set(); offset=None
        for _ in range(MAX_PASSAGES//256+2):
            body={"limit":256,"with_payload":["passage_id"],"with_vector":False}
            if offset is not None: body["offset"]=offset
            page=self.request(self.qdrant,"POST","/collections/"+name+"/points/scroll",json=body)["result"]
            for point in page["points"]:
                pid=point["payload"]["passage_id"]
                if not re.fullmatch(r"[0-9a-f]{64}",pid) or str(uuid.UUID(hex=pid[:32]))!=str(point["id"]) or pid in qids:
                    raise IndexUnavailable("Invalid derived vector identity")
                qids.add(pid)
            offset=page["next_page_offset"]
            if offset is None: break
        else:
            raise IndexUnavailable("Qdrant generation exceeds reconciliation limit")
        if len(qids)>MAX_PASSAGES:
            raise IndexUnavailable("Qdrant generation exceeds reconciliation limit")
        return eids,qids
    def reconcile(self,name,rows,embed):
        expected={r["id"]:r for r in rows}
        eids,qids=self.indexed_ids(name)
        removed=(eids|qids)-set(expected)
        for offset in range(0,len(removed),64):
            batch=sorted(removed)[offset:offset+64]
            if any(not re.fullmatch(r"[0-9a-f]{64}",p) for p in batch):
                raise IndexUnavailable("Unexpected derived passage identity; rebuild required")
            operations=[json.dumps({"delete":{"_id":p}}) for p in batch if p in eids]
            if operations:
                result=self.request(self.elastic,"POST","/"+name+"/_bulk",content="\n".join(operations)+"\n",headers={"Content-Type":"application/x-ndjson"})
                if any(item["delete"]["status"] not in (200,404) for item in result["items"]):
                    raise IndexUnavailable("Elasticsearch removal failed")
            points=[str(uuid.UUID(hex=p[:32])) for p in batch if p in qids]
            if points:
                result=self.request(self.qdrant,"POST","/collections/"+name+"/points/delete?wait=true",json={"points":points})
                if result.get("status")!="ok" or result.get("result",{}).get("status")!="completed":
                    raise IndexUnavailable("Qdrant removal failed")
        missing=sorted(set(expected)-(eids&qids))
        for offset in range(0,len(missing),64):
            batch=[expected[p] for p in missing[offset:offset+64]]
            texts=[r["title"]+" "+r["heading"]+" "+r["body"] for r in batch]
            vectors=[vector_list(v) for v in embed(texts)]
            if len(vectors)!=len(batch):
                raise ValueError("Embedding output shape mismatch")
            operations=[]; points=[]
            for row,text,vector in zip(batch,texts,vectors):
                p=row["id"]
                operations.extend([json.dumps({"index":{"_id":p}}),json.dumps({"text":text,"passage_id":p})])
                points.append({"id":str(uuid.UUID(hex=p[:32])),"vector":vector,"payload":{"passage_id":p}})
            result=self.request(self.elastic,"POST","/"+name+"/_bulk",content="\n".join(operations)+"\n",headers={"Content-Type":"application/x-ndjson"})
            if result.get("errors"):
                raise IndexUnavailable("Elasticsearch refresh failed")
            result=self.request(self.qdrant,"PUT","/collections/"+name+"/points?wait=true",json={"points":points})
            if result.get("status")!="ok" or result.get("result",{}).get("status")!="completed":
                raise IndexUnavailable("Qdrant refresh failed")
        self.request(self.elastic,"POST","/"+name+"/_refresh")
        eids,qids=self.indexed_ids(name)
        if eids!=set(expected) or qids!=set(expected):
            raise IndexUnavailable("Reconciled IDs do not match authority")
        return {"upserted":len(missing),"removed":len(removed)}
    def build(self,name,rows,embed):
        self.request(self.elastic,"PUT","/"+name,json={"settings":{"number_of_shards":1,"number_of_replicas":0},"mappings":{"properties":{"text":{"type":"text"},"passage_id":{"type":"keyword"}}}})
        dimension=len(vector_list(embed(["dimension probe"])[0]))
        self.request(self.qdrant,"PUT","/collections/"+name,json={"vectors":{"size":dimension,"distance":"Cosine"}})
        self.request(self.qdrant,"PUT","/collections/"+name+"/index?wait=true",json={"field_name":"passage_id","field_schema":"keyword"})
        for offset in range(0,len(rows),64):
            batch=rows[offset:offset+64]
            texts=[r["title"]+" "+r["heading"]+" "+r["body"] for r in batch]
            vectors=[vector_list(v) for v in embed(texts)]
            if len(vectors)!=len(batch) or any(len(v)!=dimension for v in vectors):
                raise ValueError("Embedding output shape mismatch")
            operations=[]
            points=[]
            for r,text,vector in zip(batch,texts,vectors):
                p=r["id"]
                operations.extend([json.dumps({"index":{"_id":p}}),json.dumps({"text":text,"passage_id":p})])
                points.append({"id":str(uuid.UUID(hex=p[:32])),"vector":vector,"payload":{"passage_id":p}})
            result=self.request(self.elastic,"POST","/"+name+"/_bulk",content="\n".join(operations)+"\n",headers={"Content-Type":"application/x-ndjson"})
            if result.get("errors"):
                raise IndexUnavailable("Elasticsearch bulk indexing failed")
            result=self.request(self.qdrant,"PUT","/collections/"+name+"/points?wait=true",json={"points":points})
            if result.get("status")!="ok" or result.get("result",{}).get("status")!="completed":
                raise IndexUnavailable("Qdrant indexing failed")
        self.request(self.elastic,"POST","/"+name+"/_refresh")
        es=self.request(self.elastic,"GET","/"+name+"/_count")
        qd=self.request(self.qdrant,"POST","/collections/"+name+"/points/count",json={"exact":True})
        if es.get("count")!=len(rows) or qd.get("result",{}).get("count")!=len(rows):
            raise IndexUnavailable("Derived index counts do not match authority")
    def keyword(self,name,query,allowed,limit):
        data=self.request(self.elastic,"POST","/"+name+"/_search",json={"size":limit,"_source":False,"query":{"bool":{"must":[{"match":{"text":query}}],"filter":[{"terms":{"passage_id":allowed}}]}}})
        return [h["_id"] for h in data["hits"]["hits"]]
    def semantic(self,name,vector,allowed,limit):
        data=self.request(self.qdrant,"POST","/collections/"+name+"/points/query",json={"query":vector,"limit":limit,"with_payload":["passage_id"],"with_vector":False,"filter":{"must":[{"key":"passage_id","match":{"any":allowed}}]}})
        return [p["payload"]["passage_id"] for p in data["result"]["points"]]

def make_store(path=None):
    dsn=os.getenv("SEARCH_POSTGRES_DSN")
    if not dsn:
        return Store(path or os.getenv("SEARCH_DB","search.db"))
    return PostgresStore(dsn,SearchIndexes(os.getenv("ELASTIC_URL","http://localhost:9200"),os.getenv("QDRANT_URL","http://localhost:6333"),os.getenv("ELASTIC_API_KEY"),os.getenv("QDRANT_API_KEY")))
