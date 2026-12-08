# Knowledge — Enterprise AI Search

A Glean-inspired search engine that finds company documents and selects evidence for AI answers while respecting document-level permissions.

Built with FastAPI, PostgreSQL, Elasticsearch, Qdrant, BGE embedding and reranking models, React and TypeScript. A SQLite baseline is available for a simple local demo. This is a tested portfolio prototype, **not a production-ready deployment**.

## What it does

- Search with BM25 keyword matching, dense semantic retrieval, reciprocal rank fusion (RRF), and optional cross-encoder reranking.
- Index Markdown, text, PDF, DOCX, XLSX and HTML. Optional local Tesseract OCR handles text-empty PDF pages.
- Restrict results and source previews to documents the user may access.
- Select verbatim, source-linked excerpts using an optional LLM; reject invented quotes and abstain when evidence is unavailable.
- Synchronize local files, track versions, and invalidate deleted or changed passages.
- Provide a responsive search interface with source previews and light/dark themes.

## Try it locally

Requirements: Python 3.12. For the React interface, Node 22. For the distributed setup, Docker Compose.

```bash
python -m venv .venv
# Activate .venv (Windows PowerShell: .venv\Scripts\Activate.ps1)
# Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python cli.py sync corpus
python cli.py provision employee
uvicorn api:app --no-access-log
```

Choose a random token of at least 24 characters when prompted. Open http://127.0.0.1:8000 and enter that token. Search for "travel expense claims". Create a separate finance token with `python cli.py provision finance` to compare access. All bundled documents are fictional. API docs: http://127.0.0.1:8000/docs.

For the React UI, build before starting FastAPI:

```bash
cd frontend
npm install
npm run build
cd ..
uvicorn api:app --no-access-log
```

Alternatively, `docker compose up --build -d` builds the React UI and backend together. Seed with `docker compose exec api python cli.py sync corpus` and provision using `docker compose exec api python cli.py provision employee`. The default image supports keyword retrieval only. For development, run `npm run dev` from frontend while FastAPI runs on port 8000.

## Architecture

```mermaid
flowchart TD
    A[Local documents and ACL manifest] --> B[Parse, chunk, hash, version]
    B --> P[(PostgreSQL authority)]
    P --> E[(Elasticsearch BM25)]
    P --> Q[(Qdrant vectors)]
    U[React search workspace] --> F[FastAPI]
    F --> P
    F --> E
    F --> Q
    E --> R[RRF and optional reranker]
    Q --> R
    R --> V[Recheck authorized IDs in PostgreSQL]
    V --> L[Optional LLM excerpt selection]
    L --> C[Validate quotations and recheck all evidence]
    V --> U
    C --> U
```

PostgreSQL is the authority for current document content and ACLs. Both indexes receive filters containing only authorized passage IDs. The server intersects returned IDs with authoritative results before reranking and checks authorization again before returning content. Full index generations are built and verified before publication. A changed document invalidates the current generation until an explicit incremental refresh or rebuild. SQLite provides a separate baseline.

## Verified results

These numbers come from actual GitHub Actions logs, not estimates.

Independent SciFact test split: **5,183 documents / 300 queries**, all four methods measured in the same CPU run.

| Retrieval method | Recall@10 | nDCG@10 | MRR@10 | Offline P95 | Zero-recall queries |
|---|---:|---:|---:|---:|---:|
| BM25 | 77.28% | 0.6498 | 0.6145 | 5.25 ms | 62 |
| Dense | 84.52% | 0.7200 | 0.6845 | 20.60 ms | 43 |
| Hybrid RRF | 81.93% | 0.6981 | 0.6675 | 25.13 ms | 49 |
| Hybrid + reranking | 84.84% | 0.7247 | 0.6926 | 10,446 ms | 41 |

Best recall improved by 9.78% relative to BM25; neither 85% Recall@10 nor 0.75 nDCG@10 was reached. Dense is the better latency/quality trade-off in this run. Reranking remains optional. See [complete analysis](docs/full-evaluation.md). These are offline document-level timings, not deployed passage search.

| Local HTTP benchmark | Result |
|---|---:|
| Synthetic documents / concurrent workers | 200 / 8 |
| Successful requests | 160 / 160 |
| Throughput | 52.77 requests/s |
| P95 / P99 latency | 162.22 / 166.17 ms |
| Unauthorized passages observed | 0 |

The HTTP workload used SQLite keyword retrieval, not distributed search or LLM generation.

**Verified CI at commit 3818747:** 54 backend tests passed (6 service tests skipped in that job), 6/6 real-service integration tests passed separately with deterministic embeddings, 4/4 Playwright tests passed, Docker smoke and HTTP validation passed. Real-model distributed smoke passed in [CI](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47890124717).

Sources: [baseline report](docs/baseline-results.md) · [validation report](docs/validation-results.md) · [full retrieval evaluation](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47876050771) · [all CI runs](https://github.com/nikhilthube/enterprise-ai-search/actions).

## Reproduce the evaluation

```bash
python -m pytest -q
python benchmark.py
python -m evaluation.scifact
python scripts/load_test.py
pip install -r requirements-dense.txt
python -m evaluation.scifact --full
```

The independent [BEIR SciFact](https://github.com/beir-cellar/beir/wiki/Datasets-available) runner checks the archive MD5 and records SHA-256. It compares BM25, dense, RRF and reranked retrieval on the same judged queries. Results include hardware, model revisions, per-query metrics, latency percentiles and zero-recall cases. Open `evaluation-results/index.html` for the dashboard and `report.json` for the data. The load test writes `evaluation-results/load.json`. Use the same query set for comparisons; avoid tuning on test labels. The GitHub evaluation workflow supports manual full-model dispatch. The browser CI job uploads real screenshots from synthetic-data tests. [Download verified screenshots](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47877127669/artifacts/16086710300) (light, dark, mobile and source preview). The Docker build/startup/search smoke test passed in [the same CI run](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47877127669).

## Distributed search (experimental)

```bash
docker compose -f compose.search.yaml up -d
pip install -r requirements-dense.txt
export SEARCH_POSTGRES_DSN=postgresql://search:local-search-only@localhost:5432/search
python cli.py sync corpus
python cli.py provision employee
python cli.py rebuild
uvicorn api:app --no-access-log
```

In PowerShell, use `$env:SEARCH_POSTGRES_DSN = 'postgresql://search:local-search-only@localhost:5432/search'`. After the first full rebuild, run sync and then `python cli.py refresh` for changed documents. Refresh reconciles actual IDs in both services and embeds only IDs absent from either index; search stays unavailable while the retired generation is reconciled. If no compatible generation exists, run rebuild. A failed refresh can be retried; use rebuild for changed model configuration or missing/corrupt index services. Incremental reconciliation and retry tests passed in [CI](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47883542960). The services bind to loopback, use development credentials and do not enable TLS/service authentication. Never expose them publicly. The corpus is capped at 10,000 passages. A new explicit cleanup command supports exact obsolete generation names; it defaults to dry run, rejects the active generation, and coordinates with in-flight searches and rebuild publication. Use only on dedicated derived index services with all clients sharing the same PostgreSQL authority and cleanup lock. Inspect obsolete names before running:

    python cli.py prune knowledge-<exact-32-hex-generation>
    python cli.py prune knowledge-<exact-32-hex-generation> --apply

Replace the placeholder with an actual obsolete generation name. Cleanup is operator-initiated, not scheduled; failed builds may leave orphan names. Retry the same exact names after a partial failure. Cleanup retry and safety tests passed in the same CI run.

## Optional AI answers

Set `SEARCH_LLM_ENDPOINT` to an approved OpenAI-compatible chat completions URL (for example, a compatible local provider at `http://127.0.0.1:11434/v1/chat/completions`), `SEARCH_LLM_MODEL` to its model name, and optionally `SEARCH_LLM_API_KEY` in your environment. Remote endpoints must use HTTPS. The default system makes no LLM requests. Enabling the provider sends the question and authorized source passages to that provider; use synthetic data or an approved private service.

The model selects exact excerpts, not unrestricted summaries. Server checks validate citations, quoted text, and current permissions for all supplied context. Possible conflicts are model signals, not proven contradictions. Exact quotations do not establish relevance or truth. Tests use controlled selector fixtures. A separate live-model synthetic answer evaluation has now been added; the measured 0.5B baseline failed quality targets; see [answer baseline](docs/answer-baseline.md).

## Ingestion and security

The trusted local manifest maps documents to explicit permission groups. PDF locations are page/extracted line, DOCX heading and paragraph/table row, XLSX visible sheet/row, and HTML extracted line. Workbook formulas are indexed without execution. OCR is opt-in via `SEARCH_OCR_ENABLED=1` during sync and requires local Tesseract English language data. Input and archive expansion limits apply; complex layout, mixed image/text pages and OCR accuracy remain limitations.

Use POST /search and POST /answer rather than the deprecated query-string endpoints. The React app keeps tokens in memory. Source text is rendered as text, not executable HTML. Responses are marked no-store, and the home page has CSP and frame-denial headers. These protections are not a security audit.

See [architecture and threat model](docs/design.md) and [release readiness](docs/release-readiness.md). Remaining work includes SSO, tenant isolation, tamper-evident audit logging, distributed load testing and automated index retention, live answer evaluation, independent enterprise-specific test data, OCR quality and dependency lockfiles. Do not use sensitive company data in this prototype.

## Project layout

- `api.py`, `cli.py` — HTTP API and local administration.
- `search.py`, `distributed.py` — local and distributed retrieval.
- `ingestion.py`, `answers.py` — document parsing and verified extractive answers.
- `frontend/` — React/TypeScript UI and browser tests.
- `evaluation/`, `scripts/` — benchmark and test utilities.
- `tests/`, `docs/`, `.github/workflows/` — validation and reproducibility.

## Model compatibility

Runtime defaults now pin the exact embedding and reranker revisions measured in the full evaluation. A custom `EMBED_MODEL` or `RERANK_MODEL` requires the matching `EMBED_REVISION` or `RERANK_REVISION` (40-character lowercase Git commit). Rebuild existing distributed indexes once after upgrading because old model-name-only identities are no longer sufficient; rebuild again whenever the embedding revision changes. Restart the API after configuration changes. This pins model weights, not all dependencies or hardware. The real-model distributed smoke passed separately from the offline study.

## Answer-quality evaluation

The frozen [synthetic answer cases](evaluation/answer_cases.json) contain 16 labelled scenarios covering direct and multi-document answers, conflicting policies, unavailable information, permission restrictions and injected instructions. `python -m evaluation.answer_quality` runs the real retrieval and quote-validation pipeline with Qwen2.5-0.5B-Instruct on CPU (install CPU PyTorch and transformers first); `--provider configured` explicitly uses your approved HTTP provider instead. The local run resolves and records the downloaded model revision. Only fictional data is used. The report measures exact quote fidelity, label-based citation relevance, required fact coverage, case accuracy, abstention, conflict accuracy, observed leakage and latency. A valid quotation can still fail relevance. Null metrics indicate no denominator, not perfect scores. The evaluation is author-labelled, not independent; results do not establish production quality or paraphrase entailment. CI runs the local model and uploads JSON/HTML; see the measured baseline above.

## Background indexing and token lifecycle

With the distributed services and `SEARCH_POSTGRES_DSN` configured, run `python cli.py worker --folder corpus --interval 15` in a separate supervised process. The trusted local folder is scanned periodically; sync transactionally queues a coalesced indexing job. The worker performs incremental reconciliation or initial rebuild, persists status and retry attempts in PostgreSQL, and serializes workers via advisory lock. Use `python cli.py index-status`, `python cli.py index-retry` after resolving a terminal failure, or `worker --once` for one pass. Search fails closed while a changed generation is unpublished. A failed folder scan preserves the last committed snapshot; revoke access independently if an ACL change cannot be ingested. No external connectors or zero-downtime indexing. CLI-created tokens now expire after 30 days by default (`--ttl-hours` overrides; maximum 366 days); previously provisioned tokens and direct programmatic tokens without TTL retain compatibility and must be rotated manually. `python cli.py audit` shows coarse administrative event types and timestamps, not user-identifying details or a tamper-evident audit trail. New worker/token tests are awaiting CI.

The larger Qwen2.5-1.5B comparison runs on the same already examined cases and is explicitly exploratory. No improvement is assumed.

## Optional signed access-token integration

For an organization-provided RS256 access token, set `SEARCH_AUTH_MODE=oidc`, `SEARCH_OIDC_ISSUER` (HTTPS), `SEARCH_OIDC_AUDIENCE`, `SEARCH_OIDC_PUBLIC_KEY_FILE` (trusted RSA public PEM, at least 2048 bits) and `SEARCH_OIDC_GROUP_MAP` (JSON mapping external group IDs to local groups, e.g. `{"directory-employees":"employee"}`). Restart after changes or key rotation. Only correctly signed tokens with expected issuer, audience, subject, issue and expiration times, lifetime at most 15 minutes, and mapped groups are accepted. OIDC mode disables local bearer fallback. Paste an externally issued access token into the UI; there is no browser SSO redirect or automatic JWKS discovery. IdP revocation and group changes take effect on token expiry unless an upstream identity gateway enforces earlier revocation. The integration is tested using generated RSA keys, not a live corporate IdP; never treat this as a complete SSO deployment.

`/health` is liveness, `/ready` checks the database and published distributed generation/service availability without exposing details. POST search/answer bodies are bounded to 16 KiB. Expensive model-backed work is limited to two concurrent operations per API process; overload yields 503 and Retry-After. This is a local capacity guard, not a distributed rate limiter. New tests are pending CI.

## Operations and experimental answer improvements

[Local operations runbook](docs/operations.md) covers background indexing, recovery, identity configuration and deployment gates. The distributed HTTP workload uses the pinned real embedding model and disposable loopback services; it replaces the test corpus and requires `--confirm-disposable`. Never run it on a working database. Results are pending CI.

The original `quote` protocol remains the default and its poor measured answer baseline is preserved. Set `SEARCH_LLM_PROTOCOL=choice` to experiment with compact evidence IDs instead of reproducing long source hashes and quotations. The server generates exact candidate sentences and maps selected IDs back to authorized passages before the normal citation validation. Use `python -m evaluation.answer_quality --protocol choice` to measure it. The choice protocol and larger model comparison reuse inspected authored scenarios; they are exploratory, not held-out results. A valid selection is not proof of relevance or conflict. No accuracy improvement is claimed before testing. The external identity verifier additionally requires RFC 9068 `at+jwt` access-token type.

## Release status (8 December 2026)

The prototype's main feature set is implemented. The exact identity, answer and model-configuration modules passed 19 targeted local tests; run `python -m pytest -q tests/test_release_smoke.py` without external services. [Local validation evidence](docs/final-validation.md) records the verified blob IDs and scope. The most recent full GitHub Actions runs failed before starting jobs, and a retry was refused. The reason is not available through the connector. Main CI includes worker integration and local HTTP load tests; standalone duplicates are manual. This is not a proven fix for runner access. See the [release gates](docs/release-readiness.md) for measured unmet targets and remaining deployment prerequisites. **Do not interpret the historical passing runs as validation of every newer feature or as proof of production readiness.**
