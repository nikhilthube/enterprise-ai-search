# Architecture and threat model

SQLite is the current authoritative store, not PostgreSQL. Search only receives authorized passages, including dense and reranking stages. Citation lookups recheck ACLs. Search revalidates the current passage IDs after model execution; a revocation between final check and delivery remains possible. Source updates and ACL changes invalidate versioned citation IDs. Sync is atomic for the local manifest, which must be trusted and stable during ingestion.

Threats tested by the suite: guessed citation IDs, missing credentials, unauthorized retrieval, stale versions, manifest traversal, token revocation and revocation during reranking. Remaining: token expiration, centralized identity, rate limits, audit logs, tenant separation, adversarial documents in LLM context and distributed index consistency.

The next architecture should use PostgreSQL as authority with an outbox, Elasticsearch and Qdrant as derived indexes, ACL filters at both indexes and final authoritative revalidation. No external services or LLM are implemented yet. Evaluate against held-out qrels before optimizing. The four-document corpus is not a production benchmark.

## Ingestion boundary

Parsers process local files without fetching external assets or executing macros/formulas/scripts. Office archive expansion, input sizes and extracted characters are bounded. These are defense-in-depth, not a parser sandbox. Use isolated workers and resource limits before ingesting untrusted files in production. OCR is opt-in and time-bounded per page. Source locations are extracted lines or rows, not visual coordinates. HTTP responses are marked no-store. Failed sync retains the previous snapshot, so administrators must revoke permissions independently when a malformed source blocks synchronization.

## Distributed authority and derived indexes

Optional PostgreSQL is now the source of truth. Synchronization and rebuild publication acquire the same transaction advisory lock; sync invalidates the generation transactionally. Rebuild creates a uniquely named Elasticsearch index and Qdrant collection, verifies counts, then publishes the generation. Search reads the ACL snapshot and generation in one repeatable-read transaction; both search services receive exact authorized IDs as filters; returned IDs are intersected with authority before reranking. Current permission and generation are rechecked immediately before delivery. A revocation between final read and network delivery remains possible. Trusted index infrastructure stores confidential data; restrict network access and secure backups. Generations are not automatically deleted; operational cleanup, encrypted storage, audit, outbox-based incremental updates, bounded worker concurrency and production authentication remain future work. The local baseline remains independently runnable.
