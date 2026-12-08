# Local validation and CI blocker — 8 December 2026

Repository source checked at commit 3bd70759f09400bd57988b3e546dce292252cea0. The following three files were copied into a local Python environment and their Git blob IDs independently matched the GitHub source:

| File | Git blob ID |
|---|---|
| identity.py | f57550ac895c5fc7ccd2c7b3c820ef7fb6a4ceda |
| answers.py | c7dbfd276fe6f77d8f4d0946577c95f8f7c335f8 |
| model_config.py | d928e830b5ac65d06d2269f1abdd424ab192217a |

Command: python -m pytest -q test_release_smoke.py
Result: 19 passed in 0.70s (Python 3.13 local environment; suite now committed as tests/test_release_smoke.py).

Checks cover valid signed group claims; invalid audience, issuer, group format, subject, expiry, signer and token type; immutable model configuration; exact compact choices; invalid, duplicate and fabricated evidence IDs; revoked context; attempted unauthorized citation; unconfigured or insecure provider. The authority in these targeted answer tests is a controlled fixture, not a database. No live LLM, Docker, distributed service or current browser test was executed locally.

GitHub Actions startup failures with empty job lists were observed at runs 47900207350, 47900211607, 47900215768, 47899591041 and 47899591913. Retrying run 47900207350 returned 403: This workflow run cannot be retried. The underlying cause was not exposed. Direct GitHub clone was unavailable in the local sandbox; Docker and downloaded BGE/Qwen models were unavailable.

The main CI workflow now includes worker integration and local load validation rather than automatically running duplicate standalone workflows on every push. Standalone worker and validation workflows remain available manually; main CI supports manual dispatch. This reduces duplicate work but is not a verified fix for the startup failure.

Earlier verified results remain linked in the project documentation. The full current release cannot be declared verified until fresh CI completes and quality gates are addressed.
