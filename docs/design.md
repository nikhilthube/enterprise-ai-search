# Architecture and threat model

SQLite is the current authoritative store, not PostgreSQL. Search only receives authorized passages, including dense and reranking stages. Citation lookups recheck ACLs. Search revalidates the current passage IDs after model execution; a revocation between final check and delivery remains possible. Source updates and ACL changes invalidate versioned citation IDs. Sync is atomic for the local manifest, which must be trusted and stable during ingestion.

Threats tested by the suite: guessed citation IDs, missing credentials, unauthorized retrieval, stale versions, manifest traversal, token revocation and revocation during reranking. Remaining: token expiration, centralized identity, rate limits, audit logs, tenant separation, adversarial documents in LLM context and distributed index consistency.

The next architecture should use PostgreSQL as authority with an outbox, Elasticsearch and Qdrant as derived indexes, ACL filters at both indexes and final authoritative revalidation. No external services or LLM are implemented yet. Evaluate against held-out qrels before optimizing. The four-document corpus is not a production benchmark.

## Ingestion boundary

Parsers process local files without fetching external assets or executing macros/formulas/scripts. Office archive expansion, input sizes and extracted characters are bounded. These are defense-in-depth, not a parser sandbox. Use isolated workers and resource limits before ingesting untrusted files in production. OCR is opt-in and time-bounded per page. Source locations are extracted lines or rows, not visual coordinates. HTTP responses are marked no-store. Failed sync retains the previous snapshot, so administrators must revoke permissions independently when a malformed source blocks synchronization.

## Distributed authority and derived indexes

Optional PostgreSQL is now the source of truth. Synchronization and rebuild publication acquire the same transaction advisory lock; sync invalidates the generation transactionally. Rebuild creates a uniquely named Elasticsearch index and Qdrant collection, verifies counts, then publishes the generation. Search reads the ACL snapshot and generation in one repeatable-read transaction; both search services receive exact authorized IDs as filters; returned IDs are intersected with authority before reranking. Current permission and generation are rechecked immediately before delivery. A revocation between final read and network delivery remains possible. Trusted index infrastructure stores confidential data; restrict network access and secure backups. Generations are not automatically deleted; operational cleanup, encrypted storage, audit, outbox-based incremental updates, bounded worker concurrency and production authentication remain future work. The local baseline remains independently runnable.

## Extractive answer boundary

The model has no tools, receives bounded authorized source text, and returns a strict status plus source IDs and exact quotes. All other output is rejected. No free-form model claims are exposed. Revalidate every context passage against the authority after the provider returns; if an uncited passage changes or is revoked, abstain. No provider is enabled by default. The approved endpoint is server-configured and redirects are disabled; HTTPS is required for remote hosts. The provider receives confidential authorized context if enabled, so vendor data handling and network policy require explicit approval. Exact quotation verification does not establish relevance or entailment, and prompt injection can still manipulate quote selection. Possible conflicts are model signals, not independently established contradictions. Token revocation after the last authorization read remains a narrow race. Production evaluation, rate limits, identity lifecycle, and audited provider egress remain outstanding.

## Browser interface

React is served same-origin by FastAPI after a Vite build. Access tokens are held in component memory; changing or clearing identity aborts active requests and clears rendered search results, answers and previews. Epoch guards prevent stale responses from overwriting a new identity. Source previews reauthorize using the backend; revoked or changed citations clear displayed evidence. React renders source text as text, never raw HTML. Filter controls apply only to returned passages. Diagnostics are client timing and requested options, not invented server scores. Browser memory and already delivered text cannot be retroactively erased. Production authentication, CSP, audited frontend dependencies and broader accessibility testing remain outstanding.

## Independent evaluation

BEIR SciFact provides external relevance judgments. Default depth 100 and rerank depth 20, exact cosine rather than approximate vector search, and a common query set for all methods. Report graded nDCG, precision, recall, MRR, serial offline CPU latency and failure cases. The benchmark is distinct from deployed passage search and cannot establish end-to-end latency or answer quality. Keep test data out of tuning decisions. No dataset content or model weights are committed.

## Explicit generation cleanup

`cli.py prune` defaults to a dry run and requires exact names matching the generated UUID pattern; `--apply` is needed to delete. It rejects the current published generation before any deletion. Search holds a shared PostgreSQL advisory transaction lock across derived search and final authorization; cleanup holds the exclusive lock and the existing publication/sync lock. The order avoids deletion while a search or rebuild is using an index. Search still rechecks generation and ACL after retrieval. Cleanup is idempotent across missing resources and reports a partial failure rather than claiming success. This assumes dedicated index services and all processes sharing the same database and lock protocol; do not use it against indexes shared by separate authorities or older clients. There is no automated retention schedule, incremental outbox, or backup policy. New regression and real-service tests are included; their results are not yet verified.

## Incremental index reconciliation

Sync preserves the retired generation ID and embedding model identifier while invalidating publication. Explicit refresh takes the same exclusive cleanup lease and publication lock, enumerates actual passage IDs in both derived services, removes stale IDs and embeds only IDs missing from either service. Both ID sets must equal the authority before publication. A partial failure leaves search unavailable and retry re-enumerates actual IDs. The retired generation is protected from cleanup. This is synchronous delta reconciliation, not an outbox or zero-downtime indexing. Model changes require full rebuild; model ID does not prove immutable weights. Refresh assumes dedicated trusted index services, 10,000 passage cap, and unchanged passage IDs imply unchanged content. Tests cover ACL changes, retained IDs, injected failure and retry; new CI results are pending. Qdrant deletion retry now verifies absence after a false result rather than treating all false results as an error.

## Model revision and measured trade-off

The complete SciFact evaluation succeeded. See [full analysis](full-evaluation.md). Runtime now pins measured model revisions and includes the embedding revision in the index identity; older name-only indexes require rebuilding. Custom weights require an immutable revision. Reranking remains opt-in because measured CPU cost was high. These changes are not test-set parameter tuning. The distributed real-model smoke checks ACL filtering, revision mismatch and API wiring on synthetic documents; its CI result is pending.
