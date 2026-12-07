# Verified validation report

Commit: e1ab656870a48b690cb488282dd263095cac9ccc
Date: 2026-12-07 (GitHub Actions logs).
[Retrieval checks](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47876050804) · [HTTP load and security validation](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47876050743)

| Job | Measured outcome |
|---|---|
| Backend | 49 passed, 2 skipped, 1 warning |
| Distributed integration | 2 passed (real PostgreSQL, Elasticsearch and Qdrant, deterministic fixture embeddings) |
| Frontend | 3 Playwright tests passed |
| Dedicated security/answer suite | 25 passed, 1 warning (overlaps backend tests; not additive) |

## HTTP workload

Synthetic two-group corpus, 200 documents, 160 warmed requests, eight workers, a single Uvicorn process, local SQLite BM25, Linux GitHub Actions runner, 4 logical CPUs, Python 3.12.16.

| Metric | Measured |
|---|---:|
| Duration (s) | 3.031861 |
| Throughput (requests/s) | 52.772864 |
| P50 (ms) | 151.583540 |
| P95 (ms) | 162.223721 |
| P99 (ms) | 166.166746 |
| Failed requests | 0 |
| Unauthorized passages | 0 |

The original P95 < 1 second target is met **only for this workload**. No unauthorized passages were observed within this workload and tested ACL scenarios. This does not demonstrate an absence of vulnerabilities or general production latency. The two real-service tests use fixture embeddings; they do not establish model retrieval quality. The LLM tests use controlled selectors. Warnings have not been audited in this report.

Reproduce with: `python scripts/load_test.py --documents 200 --requests 160 --workers 8`.
