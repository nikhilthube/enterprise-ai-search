"""Permission-aware local retrieval and versioned citations."""
import hashlib
import json
import math
import re
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from ingestion import SUPPORTED, REVISION, extract_document
from identity import auth_mode, external_groups

TOKEN = re.compile(r"[\w-]+", re.UNICODE)
STOP = set('a an the is are to of in on for and or what which how does do can i we me my our be by with'.split())
def tokens(text):
    return [t.lower() for t in TOKEN.findall(text) if t.lower() not in STOP]
def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()
def chunks(text, max_words=180):
    heading = 'Document'
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith('#'):
            heading = line.strip('# ').strip() or 'Document'
        elif line.strip():
            words = line.split()
            for start in range(0, len(words), max_words):
                yield heading, i, i, ' '.join(words[start:start+max_words])
def fuse(*rankings, k=60):
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(dict.fromkeys(ranking), 1):
            scores[item] += 1 / (k + rank)
    return sorted(scores, key=lambda item: (-scores[item], item))
class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        try: return super().__exit__(*args)
        finally: self.close()
class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, version TEXT NOT NULL, title TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS acl(doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, grp TEXT NOT NULL, PRIMARY KEY(doc_id, grp));
                CREATE TABLE IF NOT EXISTS passages(id TEXT PRIMARY KEY, doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, heading TEXT NOT NULL, start_line INTEGER NOT NULL, end_line INTEGER NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS users(token_hash TEXT PRIMARY KEY, groups_json TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS token_expiry(token_hash TEXT PRIMARY KEY REFERENCES users(token_hash) ON DELETE CASCADE, expires_at DOUBLE PRECISION NOT NULL);
                CREATE TABLE IF NOT EXISTS admin_audit(id TEXT PRIMARY KEY, event TEXT NOT NULL, event_at DOUBLE PRECISION NOT NULL);
            """)
    def connect(self):
        db = sqlite3.connect(self.path, factory=Connection)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db
    def provision(self, token, groups, ttl_seconds=None):
        if len(token) < 24 or not groups or not all(isinstance(g,str) and g for g in groups):
            raise ValueError('Use a strong token and nonempty groups')
        if ttl_seconds is not None and not 1<=ttl_seconds<=366*86400:
            raise ValueError('Token lifetime must be between 1 second and 366 days')
        with self.connect() as db:
            db.execute('INSERT INTO users VALUES (?,?) ON CONFLICT(token_hash) DO UPDATE SET groups_json=excluded.groups_json', (digest(token), json.dumps(sorted(set(groups)))))
            db.execute('DELETE FROM token_expiry WHERE token_hash=?',(digest(token),))
            if ttl_seconds is not None:
                db.execute('INSERT INTO token_expiry VALUES (?,?)',(digest(token),time.time()+ttl_seconds))
            self.audit(db,'token_provisioned')
    def audit(self,db,event):
        db.execute('INSERT INTO admin_audit VALUES (?,?,?)',(uuid.uuid4().hex,event,time.time()))
    def audit_events(self,limit=50):
        if not 1<=limit<=1000: raise ValueError('Invalid audit limit')
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT event,event_at FROM admin_audit ORDER BY event_at DESC,id DESC LIMIT ?',(limit,))]
    def revoke(self, token):
        with self.connect() as db:
            db.execute('DELETE FROM users WHERE token_hash=?', (digest(token),))
            self.audit(db,'token_revoked')
    def sync(self, root):
        root = Path(root).resolve()
        manifest = json.loads((root/'manifest.json').read_text())
        if not isinstance(manifest,list): raise ValueError('Manifest must be a list')
        prepared = {}
        for entry in manifest:
            docid, title, groups = entry['id'], entry['title'], entry['groups']
            source = (root/entry['path']).resolve()
            if not source.is_relative_to(root) or source.suffix.lower() not in SUPPORTED:
                raise ValueError('Invalid source path or format')
            if not isinstance(docid,str) or not docid or docid in prepared or not isinstance(title,str) or not title:
                raise ValueError('Invalid document id/title or duplicate id')
            if not isinstance(groups,list) or not groups or not all(isinstance(g,str) and g for g in groups):
                raise ValueError('ACL must contain explicit groups')
            fingerprint, parts = extract_document(source)
            groups = sorted(set(groups))
            version = digest(json.dumps([REVISION,entry['path'],title,groups,fingerprint,parts],ensure_ascii=False))
            prepared[docid] = (version,title,groups,parts)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = {r['id']:r['version'] for r in db.execute('SELECT id,version FROM docs')}
            removed = set(old)-set(prepared)
            for docid in removed: db.execute('DELETE FROM docs WHERE id=?',(docid,))
            changed = 0
            for docid,(version,title,groups,parts) in prepared.items():
                if old.get(docid)==version: continue
                changed+=1
                db.execute('DELETE FROM docs WHERE id=?',(docid,))
                db.execute('INSERT INTO docs VALUES (?,?,?)',(docid,version,title))
                db.executemany('INSERT INTO acl VALUES (?,?)',[(docid,g) for g in groups])
                db.executemany('INSERT INTO passages VALUES (?,?,?,?,?,?)',[(digest(f'{docid}:{version}:{i}'),docid,*part) for i,part in enumerate(parts)])
            if changed or removed:
                self.invalidate_indexes(db)
                self.audit(db,'corpus_changed')
        return {'changed':changed,'deleted':len(removed),'unchanged':len(prepared)-changed}
    def invalidate_indexes(self, db):
        pass
    def authorized(self, db, token):
        if auth_mode()=="oidc":
            groups=external_groups(token)
        else:
            row = db.execute('SELECT u.groups_json FROM users u LEFT JOIN token_expiry e ON e.token_hash=u.token_hash WHERE u.token_hash=? AND (e.expires_at IS NULL OR e.expires_at>?)',(digest(token),time.time())).fetchone()
            if row is None: raise PermissionError('Invalid token')
            groups = json.loads(row['groups_json'])
        marks=','.join('?' for _ in groups)
        return [dict(r) for r in db.execute(f"""SELECT p.*,d.title,d.version FROM passages p JOIN docs d ON d.id=p.doc_id
          WHERE EXISTS(SELECT 1 FROM acl a WHERE a.doc_id=d.id AND a.grp IN ({marks})) ORDER BY p.id""",groups)]
    def search(self, token, query, limit=10, mode='bm25', embed=None, rerank=None):
        with self.connect() as db:
            db.execute('BEGIN')
            rows=self.authorized(db,token)
        if not tokens(query) or not rows: return []
        sparse=bm25(query,rows) if mode in ('bm25','hybrid') else []
        dense=[]
        if mode in ('dense','hybrid'):
            if embed is None: raise ValueError('Dense retrieval requires a configured embedding model')
            dense=dense_rank(query,rows,embed)
        if mode=='bm25': ranking=sparse
        elif mode=='dense': ranking=dense
        elif mode=='hybrid': ranking=fuse(sparse,dense)
        else: raise ValueError('Unknown search mode')
        by_id={r['id']:r for r in rows}
        if rerank and ranking:
            candidates=ranking[:max(50,limit)]
            scores=rerank([(query,by_id[i]['title']+' '+by_id[i]['body']) for i in candidates])
            if len(scores)!=len(candidates): raise ValueError('Invalid reranker output')
            ranking=[i for i,_ in sorted(zip(candidates,scores), key=lambda pair:-float(pair[1]))]
        # Revalidate after model execution to drop deleted or newly restricted passages.
        with self.connect() as db:
            db.execute('BEGIN')
            current={r['id']:r for r in self.authorized(db,token)}
        return [current[i] for i in ranking if i in current][:limit]
    def citation(self,token,passage_id):
        with self.connect() as db:
            db.execute('BEGIN')
            return next((r for r in self.authorized(db,token) if r['id']==passage_id),None)
def bm25(query, rows, k1=1.2, b=.75):
    q=set(tokens(query)); counts=[Counter(tokens(r['title']+' '+r['heading']+' '+r['body'])) for r in rows]
    n=len(counts); avg=sum(map(lambda x:sum(x.values()),counts))/max(n,1) or 1
    df={t:sum(t in c for c in counts) for t in q}; scored=[]
    for r,c in zip(rows,counts):
        score=0.0
        for t in q:
            if c[t]:
                idf=math.log(1+(n-df[t]+.5)/(df[t]+.5))
                score+=idf*c[t]*(k1+1)/(c[t]+k1*(1-b+b*sum(c.values())/avg))
        if score>0: scored.append((score,r['id']))
    return [i for _,i in sorted(scored,key=lambda x:(-x[0],x[1]))]
def dense_rank(query,rows,embed):
    vectors=embed([query]+[r['title']+' '+r['heading']+' '+r['body'] for r in rows]); q=vectors[0]
    def cosine(a,b):
        denom=math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
        return sum(x*y for x,y in zip(a,b))/denom if denom else 0
    scored=[(cosine(q,v),r['id']) for r,v in zip(rows,vectors[1:])]
    return [i for _,i in sorted(scored,key=lambda x:(-x[0],x[1]))]
def evidence_answer(query,results):
    return {'status':'evidence_only' if results else 'insufficient_evidence',
            'answer':None,'evidence':results[:3]}
