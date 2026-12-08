# Local operations and release boundary

This is a runnable, tested research/portfolio system. Use fictional data.

## Start, index and search

1. Start the disposable PostgreSQL, Elasticsearch and Qdrant services using compose.search.yaml.
2. Install Python dependencies including requirements-dense.txt. Set SEARCH_POSTGRES_DSN to the development database. Configure approved model revisions.
3. Seed trusted local corpus using cli.py sync corpus and create a random access token via cli.py provision employee --ttl-hours 720.
4. Start the separate supervised process: python cli.py worker --folder corpus --interval 15. For a single step, add --once. The worker builds or refreshes indexes and retries persisted failures.
5. Check python cli.py index-status; the /ready endpoint also checks readiness. Start FastAPI using uvicorn api:app --no-access-log and use the built React UI.
6. On a terminal indexing failure, inspect the error category and service health; fix the cause and run python cli.py index-retry. Never bypass ACLs to recover search. If a source scan fails and a revocation was intended, revoke the user's access separately. For stale or changed embedding revisions, rebuild.

## Identity

Local tokens are hashed at rest and new CLI tokens expire by default. Rotate older non-expiring tokens. Optional external access-token verification requires a trusted organization-provided RSA PEM, explicit HTTPS issuer/audience, mapped group claims, and RFC 9068 at+jwt token type. Tokens must be short lived. This is not a browser SSO flow. Confirm issuer, audience, key and token format with the identity administrator; use a reverse proxy or gateway for live SSO, automated rotation and revocation. No external identity service is configured by this repository. Do not use actual company tokens in the public demo.

## Performance and evaluation

- Independent SciFact retrieval results: see full-evaluation.md. Best recall and nDCG missed original targets; CPU reranking is optional.
- The small local answer model failed quality targets; see answer-baseline.md. Do not rely on it for enterprise decisions. A larger-model run is exploratory on the already inspected labelled cases.
- Local HTTP performance: see validation-results.md. Distributed load scripts run only on disposable loopback services and **replace the test corpus**. They require an explicit flag. Never point at a working or production database. Distributed real-vector and keyword load results are pending.
- For a full answer evaluation, configure an approved provider and run the synthetic case suite; select and independently label a separate untouched enterprise test set before claiming generalization.

## Production gates that need an actual deployment

- Provision dedicated network, TLS, managed secret store, separate service credentials and identity gateway.
- Confirm the tenant boundary and isolation model; this prototype is single-authority, not a multi-tenant SaaS.
- Configure backups, restore drills, monitored worker supervision, storage retention and audit export.
- Run dependency scanning, parser sandboxing, a security assessment and workload-specific capacity tests with approved data.
- Establish quality and latency SLOs on independent enterprise data. Do not claim the original acceptance thresholds were met.

The optional compact evidence-selection protocol is an experimental alternative to the original quote-selection interface. Use only after evaluating relevance and abstention with an approved model. The original weak model results remain documented; no answer quality improvement has been verified yet.

## Verification recovery

Use `python -m pytest -q tests/test_release_smoke.py` for the targeted no-service checks. The full validation procedure and original acceptance gates are listed in [release-readiness.md](release-readiness.md). Recent Actions startup failures had no job logs and a retry was refused. Inspect the run banner and repository Actions settings as the owner before manually dispatching the consolidated Retrieval checks workflow. Standalone worker and HTTP validations can also be dispatched manually. A startup failure is not a passing test.
