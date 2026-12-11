# Portfolio release readiness — 11 December 2026

**Release classification: tested research/portfolio prototype; some acceptance gates and production requirements remain open.** Do not use confidential company data or describe this as a production-ready enterprise deployment.

## Verified evidence

| Area | Verified result and scope |
|---|---|
| Core search, ingestion, permissions, incremental indexing | Prior CI passed, including 54 backend tests, 6 real-service tests with fixture embeddings, 4 browser tests at commit 3818747. |
| Latest core CI | [Run 48110370770](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/48110370770) passed the test, frontend, distributed, and Docker smoke jobs at `bf7b467`. |
| Model-backed distributed search | Real pinned BGE models and real PostgreSQL/Elasticsearch/Qdrant smoke passed at 48a5ce3. |
| Deployment and UI | Prior Docker keyword-mode startup/search smoke passed; browser screenshots captured on synthetic corpus. |
| Retrieval | Full SciFact ablation measured on 5,183 documents and 300 judged queries. |
| HTTP load | SQLite BM25 on 200 synthetic documents, 160 requests, 8 workers: P95 162.22 ms, 52.77 requests/s, zero observed unauthorized passages. |
| Live answer baseline | 16 author-labelled cases; 25% case accuracy, 29.63% citation relevance, 60% abstention accuracy, zero observed unauthorized citations and marker exposures. |
| Latest targeted local smoke | 19 tests passed using the exact GitHub blobs of identity.py, answers.py and model_config.py at 3bd7075; RSA verification, compact evidence ID validation, permission-change fixtures, immutable model configuration. No distributed services or live model involved in this run. |

## Gates

| Original acceptance criterion | Result |
|---|---|
| Recall@10 ≥ 85% | NOT MET: best 84.84% on SciFact. |
| nDCG@10 ≥ 0.75 | NOT MET: best 0.7247 on SciFact. |
| Citation correctness ≥ 95% | NOT MET on label-based relevance proxy (29.63%); exact quote fidelity 100% is a different measure. |
| Faithfulness ≥ 90% | NOT ESTABLISHED by independent entailment evaluation. |
| Abstention accuracy ≥ 90% | NOT MET: 60% in authored baseline. |
| Zero unauthorized exposure | Zero observed in documented tests; not a general security guarantee. |
| P95 search < 1 second | MET only on documented local HTTP workload; distributed load unverified; offline CPU reranked P95 10.45 s. |
| P95 answer < 8 seconds | NOT MET: 27.86 seconds on CPU baseline. |
| Synchronization within 60 seconds | NOT MEASURED on a defined workload; polling/worker implemented. |

## Additional implementation and checks still needed

- Durable PostgreSQL indexing worker with retry, persisted status and source polling.
- Expiring local tokens and coarse administrative audit events.
- Optional signed JWT access-token verifier (static public key, group mapping; not browser SSO).
- Request-body bounds, capacity limits and readiness endpoint.
- Distributed real-model HTTP load runner.
- Compact evidence selection and larger-model exploratory comparison.

Some earlier workflow runs failed before starting jobs. The later core run above passed, so the failed startup is no longer a blocker for core verification. It does not establish live answer quality, measured sync time, or readiness for production deployment.

## Reproduce and close verification

From a fresh checkout with Python 3.12 and dependencies:

    pip install -r requirements-dev.txt
    python -m pytest -q tests/test_release_smoke.py
    python -m pytest -q
    python scripts/load_test.py

Use the [Actions page](https://github.com/nikhilthube/enterprise-ai-search/actions) for core CI and separate real-model runs. Before choosing a production answer model, compare results on a separate, independently labelled set that was not used for tuning.

## Check what evidence reaches the model

Run these from the repository root. They use the bundled fictional examples and need no model or API key.

    python -m evaluation.answer_quality --retrieval-only --depth 2 --output evaluation-results/evidence-2
    python -m evaluation.answer_quality --retrieval-only --depth 8 --output evaluation-results/evidence-8

Both depths found all 13 labelled facts across 11 cases, and all 13 reached the quote selector's context. The other five cases are labelled unanswerable and are excluded from evidence coverage. The report separates retrieved passages, text left after context limits, and evidence offered to the selected protocol. With `--protocol choice`, offered evidence is measured after the app splits the text into numbered quotes.

This measures available evidence, not whether a model answers correctly. The [earlier live answer baseline](answer-baseline.md) got none of the 10 answerable cases correct. These are the same authored examples, not an independent evaluation. The app's retrieval depth and live defaults are unchanged.

## Production prerequisites (not provisioned)

Actual identity provider and SSO flow, tenant isolation, TLS/network controls, managed secrets, automated key rotation and revocation, backup/restore, monitored supervision, retention, audit export, parser sandboxing, dependency lockfiles/scanning, accessibility review, external connector authorization and independent security and workload assessment. See [operations](operations.md), [architecture](design.md), [retrieval results](full-evaluation.md) and [answer baseline](answer-baseline.md).
