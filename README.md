# Enterprise AI Search

An evidence-first enterprise knowledge search project inspired by Glean. This is a local prototype, not a production deployment.

## Quick start

    python -m venv .venv
    # Activate your virtual environment
    pip install -r requirements-dev.txt
    python cli.py sync corpus
    python cli.py provision employee
    uvicorn api:app --reload

Choose a unique random token (24+ characters) at provisioning. Open http://127.0.0.1:8000 for the search interface or /docs for API documentation. Try "travel expense claims". Provision a separate finance token to test authorization.

## Search architecture

Manifest → atomic document sync → versioned SQLite passages and group ACLs → authorized snapshot → BM25 / optional dense retrieval → reciprocal rank fusion → optional cross-encoder → authorization recheck → results and citation verification.

- Markdown, plain text, PDF, DOCX, XLSX and HTML ingestion, incremental updates and deletion.
- Exact BM25, optional BGE embeddings and cross-encoder via sentence-transformers.
- Deny-by-default group permissions; hashed bearer tokens.
- React + TypeScript search workspace, source preview, light/dark appearance and optional retrieval details; HTML fallback when not built. Tokens remain in memory.
- Optional LLM-selected extractive answers with exact source quotations, permission rechecks and abstention.
- Install requirements-dense.txt for semantic and reranking modes; model downloads required. The Docker image supports keyword mode only.
- Local Docker Compose: docker compose up --build -d, then docker compose exec api python cli.py sync corpus and docker compose exec api python cli.py provision employee.

## Tests and evaluation

    python -m pytest -q
    python benchmark.py

The previous 11-test retrieval suite passed GitHub Actions. The 19-test retrieval and parser suite also passed GitHub Actions. The real-service distributed CI workflow also passed (using fixture embeddings). The answer pipeline CI also passed. The React build and browser integration workflow also passed. Independent evaluation runs in a separate workflow; see Actions for measured results. The four-document synthetic benchmark contains eight easy questions; it is not an independent benchmark. Real embedding/reranking models, browser and Docker have not been exercised in the development environment.

## Remaining work

Distributed index lifecycle/cleanup and incremental outbox, scanned-PDF OCR quality evaluation, server-side retrieval diagnostics and evaluation dashboard, free-form grounded synthesis, independent citation relevance/entailment evaluation, full measured ablation and held-out enterprise dataset, load tests and security hardening. See docs/design.md. Do not deploy this prototype with sensitive company data.

## Ingestion and citations

PDF citations identify page and extracted line, DOCX heading and paragraph/table row, XLSX visible sheet and row, HTML extracted line. Formulas are indexed as written; hidden worksheets are skipped. Document permissions do not imply cell-level permissions. Input limits: 15 MiB, 250 PDF pages, 20,000 spreadsheet rows and 2 million extracted characters. Empty or invalid files abort sync atomically. OCR requires local Tesseract English language data and `SEARCH_OCR_ENABLED=1` during sync; Docker includes Tesseract. Text-empty PDF pages require explicit OCR, including blank pages. Mixed image/text pages and complex layout reconstruction are not supported. OCR accuracy has not been benchmarked. Parser revisions invalidate prior citation IDs.

## Distributed search (experimental)

Keep SQLite for the baseline or start three loopback-only services:

    docker compose -f compose.search.yaml up -d
    pip install -r requirements-dense.txt
    export SEARCH_POSTGRES_DSN=postgresql://search:local-search-only@localhost:5432/search
    python cli.py sync corpus
    python cli.py provision employee
    python cli.py rebuild
    uvicorn api:app --reload

Set the same environment in each shell. In PowerShell use `$env:SEARCH_POSTGRES_DSN = 'postgresql://search:local-search-only@localhost:5432/search'`. PostgreSQL stores the authoritative current documents, passages and group ACLs. Elasticsearch executes BM25; Qdrant executes vector search. Both receive authorized passage ID filters and return only IDs. PostgreSQL rechecks results before delivery. A sync with changes invalidates the published index generation; rebuild explicitly before searching again. Index publication is serialized and only occurs after both services report matching counts. Failed builds may leave orphan generations; removal is manual and must not delete a generation used by in-flight requests. Full derived-index rebuilds are intentionally used in this prototype; no incremental outbox yet. No TLS or service authentication is enabled in the local Compose file; never expose it publicly. Corpus capped at 10,000 passages. Distributed CI exercises real services using deterministic fixture embeddings, not real-model quality. Real-model, load and operational security evaluation remain outstanding.

## AI-selected cited answers (optional)

The default search works without an LLM. To enable `POST /answer` and the Ask AI button, set `SEARCH_LLM_ENDPOINT` to an administrator-approved OpenAI-compatible chat completions endpoint (full URL, e.g. `http://127.0.0.1:11434/v1/chat/completions` for a locally running compatible provider), `SEARCH_LLM_MODEL` to its installed model name, and optionally `SEARCH_LLM_API_KEY` in your environment. No secrets belong in Git. Remote endpoints must use HTTPS. This sends the user's question and authorized document passages to the configured provider; use only synthetic data or an approved private endpoint. The service does not send anything to an LLM by default. Answers consist only of model-selected verbatim quotes; the server validates exact substrings, source IDs, and all context permissions again after generation. The model may mark possible conflicts; the server requires quotations from two documents but does not verify that they logically contradict. Quote fidelity is not semantic relevance, completeness, or factual correctness. No live LLM or prompt injection benchmark has been run; tests use controlled selector fixtures. The existing `/evidence` endpoint remains available without an LLM.

## React frontend

The Docker build compiles and serves the React interface automatically. For local development with Node 22:

    cd frontend
    npm install
    npm run build
    cd ..
    uvicorn api:app --reload

Build before starting FastAPI so `/assets` is mounted. Alternatively run `npm run dev` from frontend while the backend runs on port 8000. Search, Ask AI, source preview, returned-document filtering and theme switching use the existing APIs. Retrieval details display requested mode, returned order and measured browser round-trip only; backend scores and evaluation metrics are not yet exposed. Tokens are not persisted. Browser tests use a disposable local SQLite database and real FastAPI endpoints; AI abstention is tested with no provider configured. Test commands: `python scripts/seed_ui.py`, then `cd frontend && npx playwright install chromium && npm test` after building. A lockfile is not included yet; npm resolves allowed dependency ranges on install. No screenshot or frontend CI result is claimed until verified.

## Independent retrieval evaluation

Run the official [BEIR SciFact](https://github.com/beir-cellar/beir/wiki/Datasets-available) test split using the complete public corpus. The downloader checks the published archive MD5 and records SHA-256. BM25 uses the local tokenizer and formula; full ablation adds BGE-small dense vectors, reciprocal rank fusion and BGE cross-encoder reranking. This is offline document-level retrieval, not deployed Elasticsearch/Qdrant latency, chunk-level evaluation, ACL or answer quality.

    python -m evaluation.scifact
    pip install -r requirements-dense.txt
    python -m evaluation.scifact --full

Use `--limit 30` for a deterministic subset (seed 42); compare identical query sets only. The report records downloaded model revisions, hardware, per-query results, Recall@5/10, Precision@5, MRR, nDCG, latency percentiles and missed queries. Open `evaluation-results/index.html` for the standalone dashboard or inspect `report.json`. Missing methods are explicitly not measured. The evaluation workflow automatically runs BM25 on pushes that change evaluation code; manually run it with full enabled to measure the four-way ablation. The run uploads both report files. No target attainment is assumed. Avoid tuning on test data.

## Verified baseline and validation

See [measured SciFact baseline](docs/baseline-results.md): 5,183 documents, 300 judged queries, BM25 Recall@10 0.7728, nDCG@10 0.6498, and 62 zero-recall queries. Neither original accuracy target was met. These are offline results, not API timings. A commit marked `[full-eval]` that changes the evaluation workflow triggers the full CPU model evaluation; manual dispatch also remains available. Check the Actions run before citing full-model results.

The React UI and HTML fallback use POST /search to keep queries out of URLs. Legacy GET /search and GET /evidence remain deprecated for compatibility; avoid them with sensitive questions. Docker disables Uvicorn access logs; configure upstream logging and TLS separately. The home page has CSP and frame-denial headers (the legacy fallback permits inline scripts). Run `python scripts/load_test.py` for a bounded, local-only concurrent HTTP benchmark against synthetic data. CI uploads measured latency, throughput, failures and permission leakage counts. This is not a production security audit; rate limits, SSO, tenant isolation, audit logs, distributed load tests and operational index cleanup remain outstanding.
