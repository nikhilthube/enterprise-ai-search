# Measured baseline: BEIR SciFact

Run: https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47871075351
Commit: 58a48d63a2a9fe4e2def77865d78c798b9bf3149
Dataset: BEIR SciFact, official test split, 5,183 documents and 300 queries.
Archive SHA-256: 536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165
Host: GitHub Actions Linux, 4 logical CPUs, Python 3.12.16.
Candidate depth 100; offline document-level retrieval.

| Metric | BM25 |
|---|---:|
| Recall@5 | 0.707222 |
| Recall@10 | 0.772833 |
| Precision@5 | 0.152667 |
| MRR@10 | 0.614493 |
| nDCG@10 | 0.649755 |
| P50 ms | 2.07391 |
| P95 ms | 4.795739 |
| P99 ms | 6.012881 |
| Queries with zero Recall@10 | 62 |

Targets Recall@10 >= 0.85 and nDCG@10 >= 0.75 were not met. Zero-recall queries represent 20.67% of the test set. These results justify evaluating semantic retrieval, but do not prove why specific misses occurred or that dense retrieval improves them. The full report includes per-query rankings. This is not an enterprise passage-level, answer-quality, security, or end-to-end service benchmark.

Dense, hybrid and reranking scores are not yet measured in this report. No scores are extrapolated. Keep test labels out of tuning decisions.

Artifact: https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47871075351/artifacts/16081384429
