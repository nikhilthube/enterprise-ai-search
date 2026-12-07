# Full SciFact retrieval ablation — measured results

[Completed GitHub Actions run](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47876050771) · [Report and per-query artifact](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47876050771/artifacts/16089613198)

Commit e1ab656870a48b690cb488282dd263095cac9ccc; December 7, 2026.
Official BEIR SciFact test split: 5,183 documents, 300 queries. Depth 100; rerank depth 20. SHA-256 536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165.
GitHub Actions Linux runner, 4 logical CPUs, Python 3.12.16, CPU only.

| Method | Recall@5 | Recall@10 | Precision@5 | MRR@10 | nDCG@10 | P50 ms | P95 ms | P99 ms | Zero-recall queries |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BM25 | .707222 | .772833 | .152667 | .614493 | .649755 | 2.55 | 5.25 | 6.54 | 62 |
| Dense | .765278 | .845222 | .170000 | .684471 | .720004 | 15.84 | 20.60 | 24.81 | 43 |
| Hybrid RRF | .748222 | .819278 | .164000 | .667530 | .698120 | 18.47 | 25.13 | 28.41 | 49 |
| Hybrid + rerank | .769056 | .848444 | .168667 | .692649 | .724726 | 10130.14 | 10446.13 | 10555.59 | 41 |

Embedding: BAAI/bge-small-en-v1.5 @ 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a.
Reranker: BAAI/bge-reranker-base @ 2cfc18c9415c912f9d8155881c133215df768a70.
Dependencies: sentence-transformers 5.7.0, torch 2.15.0+cpu, numpy 2.5.5, transformers 5.27.0.
Sparse indexing 0.4102 s; dense encoding 595.0174 s.

## Interpretation

- Hybrid + reranking improved recall by 7.56 percentage points (9.78% relative) over BM25 and reduced complete misses from 62 to 41.
- Dense alone achieved nearly identical accuracy with substantially lower CPU latency; hybrid without reranking underperformed dense on this dataset.
- Reranking added about 0.32 percentage points of recall over dense while P95 was about 507x higher. Keep reranking opt-in.
- Neither the 85% recall nor 0.75 nDCG target was met. CPU reranked retrieval also exceeds a one-second interactive target. Avoid tuning on the test split; use separate development data and evaluate on untouched data.
- This is offline document-level evaluation, not deployed passage retrieval, security validation, LLM accuracy or end-to-end service latency.

## Reproduction

    python -m evaluation.scifact --full --embed-revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a --rerank-revision 2cfc18c9415c912f9d8155881c133215df768a70

The artifact contains per-query rankings and failures. No unobserved failure causes are asserted.
