# Portfolio release readiness

This checklist separates implemented behavior, verified evidence, and open risks. The project is a prototype for a controlled local environment.

| Area | Evidence | Remaining |
|---|---|---|
| Local retrieval and synchronization | Unit and regression tests, benchmark | Larger corpus and background incremental ingestion |
| Distributed search | Real-service CI with fixture vectors | Model-backed end-to-end tests, outbox, automated generation retention, concurrent load; explicit cleanup implemented, new tests pending |
| Document access | ACL, citation, token revocation, stale-index checks | SSO, token expiry, tenant isolation, audited revocation, race analysis |
| Parsing | Format-specific test files | OCR accuracy, sandboxing, complex structure and malformed-file tests |
| AI answers | Exact-quote, invalid citation, abstention and revocation fixtures | Live provider accuracy, entailment, injection/irrelevance and conflict evaluation |
| Browser | TypeScript compilation, Playwright against actual FastAPI, real screenshot capture | Accessibility audit, dependency lockfile, broader browser coverage |
| Offline retrieval | Independent SciFact BM25, 300 queries | Full model ablation and failure analysis |
| HTTP performance | 200 synthetic documents, 160 requests, 8 workers | Distributed and LLM load, production SLOs |
| Deployment | Local Docker Compose build/startup/search smoke passed | TLS, secret management, backups and monitoring |

## Acceptance criteria

- BM25 Recall@10 77.28% and nDCG@10 0.6498: below original targets of 85% and 0.75.
- P95 below one second: achieved for the documented local HTTP workload only.
- Zero unauthorized passages: observed in the documented workload and tested cases; not a security guarantee.
- Citation correctness, faithfulness and abstention accuracy thresholds: not yet measured on an independent answer dataset.
- Reproducible local deployment: Docker keyword-mode smoke test passed; full-model deployment validation remains outstanding.

## Design choices

Use a modular monolith, keep SQLite for a cheap baseline, choose explicit index generations instead of incremental outbox for this initial version, and restrict AI answers to verified extracts rather than claiming paraphrase entailment. Choose a public independent test split and keep it out of tuning. These decisions favor testability and an honest portfolio demonstration over production feature breadth.

Do not deploy with real confidential data until security and operational gaps are resolved.
