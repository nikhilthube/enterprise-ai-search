"""Durable, coalescing indexing job; run as a separate supervised CLI process.

PostgreSQL persists pending work, attempts, retry deadlines and error categories.
The worker lock is held on a dedicated connection, so process death releases it.
A crashed job is retried on the next worker invocation. No provider or user
credentials are logged. Only one worker per authority may own the job.
"""
import time
import json
from distributed import PostgresStore, IndexUnavailable

WORKER_LOCK=832416074
MAX_ATTEMPTS=5

def status(store):
    with store.connect() as db:
        row=db.execute("SELECT j.*,s.generation,s.retired_generation,s.model_id FROM indexing_job j CROSS JOIN index_state s WHERE j.singleton=1 AND s.singleton=1").fetchone()
        result=dict(row)
    result["ready"]=bool(result["generation"] and result["model_id"]==store.model_id)
    return result

def reset(store):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE indexing_job SET revision=revision+1,status='pending',attempts=0,next_attempt=0,error_code=NULL,updated_at=? WHERE singleton=1",(time.time(),))
        store.audit(db,"index_retry_requested")

def step(store,embed,now=None,folder=None):
    if not isinstance(store,PostgresStore): raise ValueError("Worker requires PostgreSQL")
    now=time.time() if now is None else now
    with store.connect() as lease:
        if not lease.execute("SELECT pg_try_advisory_xact_lock(?) AS acquired",(WORKER_LOCK,)).fetchone()["acquired"]:
            return {"status":"busy"}
        # The watched folder is trusted local administration input. Never accept
        # it through the HTTP API. A failed scan never publishes partial data.
        if folder is not None:
            try:
                store.sync(folder)
            except (OSError,ValueError,KeyError,TypeError):
                with store.connect() as db:
                    db.execute("UPDATE indexing_job SET last_scan_status='failed',last_scan_at=? WHERE singleton=1",(now,))
                return {"status":"source_scan_failed"}
            with store.connect() as db:
                db.execute("UPDATE indexing_job SET last_scan_status='ok',last_scan_at=? WHERE singleton=1",(now,))
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job=db.execute("SELECT * FROM indexing_job WHERE singleton=1").fetchone()
            idx=db.execute("SELECT * FROM index_state WHERE singleton=1").fetchone()
            rev=job["revision"]
            if idx["generation"] and idx["model_id"]==store.model_id:
                db.execute("UPDATE indexing_job SET status='ready',attempts=0,next_attempt=0,error_code=NULL,updated_at=? WHERE singleton=1",(now,))
                return {"status":"ready","generation":idx["generation"]}
            if job["status"]=="failed":
                return {"status":"failed","attempts":job["attempts"]}
            if job["status"]=="retry" and job["next_attempt"]>now:
                return {"status":"retry","next_attempt":job["next_attempt"]}
            attempts=job["attempts"]+1
            # A process that died on its last attempt must not loop forever.
            if attempts>MAX_ATTEMPTS:
                db.execute("UPDATE indexing_job SET status='failed',error_code='attempt_limit',updated_at=? WHERE singleton=1",(now,))
                return {"status":"failed","attempts":job["attempts"]}
            db.execute("UPDATE indexing_job SET status='running',attempts=?,updated_at=?,error_code=NULL WHERE singleton=1",(attempts,now))
        try:
            if idx["retired_generation"] and idx["retired_model_id"]==store.model_id:
                try:
                    generation=store.refresh(embed)["generation"]
                except IndexUnavailable:
                    # Reconciliation can be impossible after external index loss.
                    # First let retry reconcile partial writes; only the final
                    # attempt falls back to a full, verified generation.
                    if attempts<MAX_ATTEMPTS: raise
                    generation=store.rebuild(embed)
            else:
                generation=store.rebuild(embed)
        except Exception as exc:
            error_code=type(exc).__name__[:80]
            next_time=now+min(300,2**attempts*5)
            state="failed" if attempts>=MAX_ATTEMPTS else "retry"
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE indexing_job SET status=?,next_attempt=?,updated_at=?,error_code=? WHERE singleton=1 AND revision=?",(state,next_time,now,error_code,rev))
            return {"status":state,"attempts":attempts,"error_code":error_code}
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current=db.execute("SELECT generation,model_id FROM index_state WHERE singleton=1").fetchone()
            if current["generation"]==generation and current["model_id"]==store.model_id:
                changed=db.execute("UPDATE indexing_job SET status='ready',attempts=0,next_attempt=0,updated_at=?,error_code=NULL WHERE singleton=1 AND revision=?",(now,rev)).rowcount
                if changed:
                    store.audit(db,"index_worker_published")
                    return {"status":"ready","generation":generation}
        return {"status":"superseded"}

def work(store,embed,interval=15,folder=None,once=False):
    if not 2<=interval<=3600: raise ValueError("Polling interval must be 2–3600 seconds")
    while True:
        result=step(store,embed,folder=folder)
        print(json.dumps(result),flush=True)
        if once:return result
        time.sleep(interval)
