# Architecture and threat model

SQLite is the current authoritative store, not PostgreSQL. Search only receives authorized passages, including dense and reranking stages. Citation lookups recheck ACLs. Search revalidates the current passage IDs after model execution; a revocation between final check and delivery remains possible. Source updates and ACL changes invalidate versioned citation IDs. Sync is atomic for the local manifest, which must be trusted and stable during ingestion.

Threats tested by the suite: guessed citation IDs, missing credentials, unauthorized retrieval, stale versions, manifest traversal, token revocation and revocation during reranking. Remaining: token expiration, centralized identity, rate limits, audit logs, tenant separation, adversarial documents in LLM context and distributed index consistency.

The next architecture should use PostgreSQL as authority with an outbox, Elasticsearch and Qdrant as derived indexes, ACL filters at both indexes and final authoritative revalidation. No external services or LLM are implemented yet. Evaluate against held-out qrels before optimizing. The four-document corpus is not a production benchmark.
