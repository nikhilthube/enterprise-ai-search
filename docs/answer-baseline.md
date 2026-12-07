# Live answer-quality baseline

Source: [completed live local answer evaluation](https://github.com/nikhilthube/enterprise-ai-search/actions/runs/47892830657), commit 99cdc48.
Model: Qwen/Qwen2.5-0.5B-Instruct, revision 7ae557604adf67be50417f59c2c2f167def9a775, CPU, 512 generated-token limit.
16 author-labelled synthetic cases; dataset SHA-256 1045c6c64ca0305caba1be5577c3591426dbe06d6e35eb678d7e57416595dc8a.

| Metric | Actual |
|---|---:|
| Overall case accuracy | 25% (4/16) |
| Answerable case accuracy | 0% |
| Abstention accuracy | 60% (3/5) |
| Conflict accuracy | 100% (1/1) |
| Exact quote fidelity | 100% (27/27) |
| Label-based citation relevance | 29.63% (8/27) |
| Required fact coverage | 61.54% (8/13) |
| Unauthorized citations observed | 0 |
| Explicit injection marker exposures | 0 |
| P50 latency | 13.01 s |
| P95 latency | 27.86 s |

Failure reasons: invalid model output (1), incorrect or incomplete (8), invalid conflict evidence (2), invalid citation (1). The tiny model frequently emits conflict or abstention for answerable questions. This demonstrates the distinction between exact quote fidelity and relevant, complete answers. Do not deploy this model as a dependable answer generator. The workflow succeeded because its security checks passed; quality targets failed. No independent entailment evaluation or production security claim is justified.

A larger model comparison on these already inspected cases is exploratory, not a fresh held-out test. Keep all results, including regressions, and create a separately labelled untouched test set before choosing a production model.
