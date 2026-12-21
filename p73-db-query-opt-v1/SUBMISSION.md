# Submission — p73-db-query-opt-v1

Challenge: `challenge-9ec929fe` (科研代码生成与执行)

## Scope and lineage

- New package only: `p3work/stage/p73-db-query-opt-v1`. Existing stage packages and GitHub exports were not edited; no Git or submission command was run.
- Runtime lineage is the surviving `p73-db-query` (attempt 102209) → `p73-db-query-v2` → `p73-db-query-content-v2`, with only one additional fix in `scripts/scicode.py`.
- Independent descriptive/group/Pearson recomputation, SQLite `mode=ro` + `PRAGMA query_only=ON` + read-only SQL validation, golden/row/column-presence checks, isolated execution and `case_id`/`output_contract` behavior are retained.
- The selected gap was early stale-artifact survival: content-v2 cleaned old fixed artifacts only immediately before execution. A successful run followed by an invalid spec left `analysis.json`, `cleaned.csv` and `execution-log.json` beside the refusal. Baseline reproduction confirmed this; opt-v1 removes all five fixed scientific artifacts at the start of every invocation, including generate-only and early refusal.
- Inputs, `result.json` and unrelated output files are not deleted. Generated analysis behavior and successful example outputs are unchanged.

Entry point:

```bash
python -I -B /skills/weekly-skill/scripts/scicode.py \
  --case /input/case.json --spec /app/work/scicode-spec.json \
  --out /app/output --mode execute
```

Only Python 3.9+ standard library is required. Exit codes: `clean/generated=0`, `review=3`, `blocked=4`, `undetermined=5`.

## Historical evidence boundary

- Local receipt `submission_receipts/p73-db-query-challenge-9ec929fe-receipt.json` proves attempt **102209** was submitted for this challenge using `p73-db-query`; its recorded state is `submitted`, `scoring_state=queued`, `score=null`.
- The historical **71**, December **69 (139552)** and public leaderboard **75** values are requester-supplied context. No local final-score receipt for 102209, 139552 payload/status evidence, or leaderboard snapshot was found. These values were not independently rescored or used as test targets.
- The historical stage and GitHub export have byte-identical runtime scripts. Documentation/example reports differ. This proves a reproducible script lineage, not byte-identical restoration of the unavailable original submission bundle.
- The current package is based on content-v2, which itself descended from the historical package. Local synthetic tests cannot prove official-score equivalence.

## Actual local verification (2026-12-21, Windows, Python 3.14.2)

All tests use synthetic EXAMPLE ONLY inputs in temporary directories; no official/hidden case, hidden whiteboard or precomputed official answer was accessed.

| Verification | Actual result |
|---|---|
| `scripts/test_scicode.py` | **38/38 passed** |
| `scripts/bench_scicode.py` | **27/27 scenarios passed** |
| `scripts/verify_scicode.py` | **22/22 independent checks**, **4/4 cold imports**; example validation 35 passed / 0 failed |
| `scripts/smoke_opt_v1.py` | **8/8 targeted checks passed**: tampered mean rejected, tampered cleaned.csv rejected, refusal/generate-only clear old artifacts, no old analysis promoted, unrelated file preserved, case_id/contract preserved, generate-only honest |
| Baseline gap reproduction | content-v2 retained old analysis/cleaned/log after invalid spec; opt-v1 retained none |
| Baseline vs opt at identical absolute package/output paths | `result.json`, `analysis.json`, `cleaned.csv`, `figure.svg` **byte-identical** for the synthetic example |
| Package audit after final cleanup | **passed**: 21 UTF-8 text files, 248,493 bytes; no issues, caches, binaries or symlinks |

Reports: `examples/bench-report.json`, `examples/verification-report.json`, `examples/opt-v1-smoke-report.json`, `examples/opt-v1-change-report.json`.

One test-authoring issue was found and corrected during verification: subtests deleted the synthetic input without restoring it between cases. The fixture now resets its input; the runtime fix was not changed to accommodate that test bug. Initial targeted tamper attempts also used an imprecise generated-code replacement and were replaced by direct payload/cleaned-data tampering; only successful checks are reported.

## Delivery and remaining risks

- `GITHUB_URL.txt` points to the prepared `p73-db-query-opt-v1` directory on the existing December branch. The directory has **not** been published or anonymously checked; replace/verify the link before relying on the GitHub bonus.
- No platform score was earned or predicted. Judge availability and official fixed-case performance remain unknown.
- `expected_columns` is a required-presence check, not exact source-header equality; extra source columns are allowed by design.
- Welch t/p is still generator-computed with golden anchors, not independently recomputed; quartile checks share the generator's inclusive convention.
- This is a bounded generator, not an OS sandbox. Fixed-name cleanup is not transactional under external termination; inspect logs/files if final result writing is interrupted.
- No cache, `.pyc`, SQLite scratch file, symlink or prepared formal answer is intended for delivery.
