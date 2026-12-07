# Portfolio release readiness

This checklist separates implemented behavior, verified evidence, and open risks. The project is a prototype for a controlled local environment.

| Area | Evidence | Remaining |
|---|---|---|
| Local retrieval and synchronization | Unit and regression tests, benchmark | Larger corpus and background incremental ingestion |
| Distributed search | Real-service CI with fixture vectors, incremental refresh and cleanup passed | Real-model smoke passed; coalescing durable worker implemented (CI pending);, automated generation retention, concurrent load |
| Document access | ACL, citation, token revocation, stale-index checks | SSO, tenant isolation, tamper-evident audit and race analysis; token expiry and local admin events implemented (CI pending) |
| Parsing | Format-specific test files | OCR accuracy, sandboxing, complex structure and malformed-file tests |
| AI answers | Exact-quote, invalid citation, abstention and revocation fixtures | Live local 0.5B baseline measured 25% case accuracy; larger model exploratory comparison pending; independent entailment and provider-specific evaluation |
| Browser | TypeScript compilation, Playwright against actual FastAPI, real screenshot capture | Accessibility audit, dependency lockfile, broader browser coverage |
| Offline retrieval | Full four-way SciFact ablation, 300 queries | Independent enterprise-specific passage benchmark and development-set optimization |
| HTTP performance | 200 synthetic documents, 160 requests, 8 workers | Distributed and LLM load, production SLOs |
| Deployment | Local Docker Compose build/startup/search smoke passed | TLS, secret management, backups and monitoring |

## Acceptance criteria

- Best measured Recall@10 84.84% and nDCG@10 0.7247: below original targets of 85% and 0.75. Dense has a stronger quality/latency trade-off; CPU reranking P95 exceeds 10 seconds.
- P95 below one second: achieved for the documented local HTTP workload only.
- Zero unauthorized passages: observed in the documented workload and tested cases; not a security guarantee.
- Citation correctness, faithfulness and abstention accuracy thresholds: not yet measured on an independent answer dataset.
- Reproducible local deployment: Docker keyword-mode smoke test passed; full-model deployment validation remains outstanding.

## Design choices

Use a modular monolith, keep SQLite for a cheap baseline, choose explicit index generations instead of incremental outbox for this initial version, and restrict AI answers to verified extracts rather than claiming paraphrase entailment. Choose a public independent test split and keep it out of tuning. These decisions favor testability and an honest portfolio demonstration over production feature breadth.

Do not deploy with real confidential data until security and operational gaps are resolved.

Optional signed access-token verification, bounded request bodies, per-process model concurrency and readiness checks are implemented, with new CI pending. Actual organization identity provider configuration, browser sign-in, automated JWKS rotation, tenant isolation, immediate external revocation and production gateway controls remain deployment-specific.
