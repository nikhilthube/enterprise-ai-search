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
- Same-origin HTML search interface with no persisted tokens; not React.
- Evidence endpoint deliberately abstains from generated answers.
- Install requirements-dense.txt for semantic and reranking modes; model downloads required. The Docker image supports keyword mode only.
- Local Docker Compose: docker compose up --build -d, then docker compose exec api python cli.py sync corpus and docker compose exec api python cli.py provision employee.

## Tests and evaluation

    python -m pytest -q
    python benchmark.py

The previous 11-test retrieval suite passed GitHub Actions. This revision adds eight parser and security regression tests; check Actions for current results. The four-document synthetic benchmark contains eight easy questions; it is not an independent benchmark. Real embedding/reranking models, browser and Docker have not been exercised in the development environment.

## Remaining work

PostgreSQL, Elasticsearch and Qdrant integration, scanned-PDF OCR quality evaluation, a React UI, grounded LLM generation and citation entailment evaluation, independent held-out dataset, load tests and security hardening. See docs/design.md. Do not deploy this prototype with sensitive company data.

## Ingestion and citations

PDF citations identify page and extracted line, DOCX heading and paragraph/table row, XLSX visible sheet and row, HTML extracted line. Formulas are indexed as written; hidden worksheets are skipped. Document permissions do not imply cell-level permissions. Input limits: 15 MiB, 250 PDF pages, 20,000 spreadsheet rows and 2 million extracted characters. Empty or invalid files abort sync atomically. OCR requires local Tesseract English language data and `SEARCH_OCR_ENABLED=1` during sync; Docker includes Tesseract. Text-empty PDF pages require explicit OCR, including blank pages. Mixed image/text pages and complex layout reconstruction are not supported. OCR accuracy has not been benchmarked. Parser revisions invalidate prior citation IDs.
