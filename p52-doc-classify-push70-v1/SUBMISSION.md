# Submission — p52-doc-classify-push70-v1

Challenge: `challenge-666fefb0` (文献与资料自动分类)

## Scope and evidence-based fix

- Additive copy of `github_export/p52-doc-classify-content-v2`; the original
  package was not modified. No new classification features were added.
- Confirmed `scripts/filebatch.py:323` used `warnings` before initialization.
  The original CLI returned exit 5 / `status=undetermined` with
  `filebatch.run_failed: UnboundLocalError` for `metadata_files` containing
  `../escape.json`; no valid document was classified.
- Initialize the warning list before validating declared sidecar paths. Keep
  `_declared_records` warnings by extending rather than overwriting it. Invalid
  sidecar paths are now isolated: one warning is emitted, valid sidecars still
  provide metadata, and legal files still classify and receive copy plans.

## Actual verification (2026-12-24)

Commands run from the workspace root:

```text
python -I -X utf8 github_export/p52-doc-classify-push70-v1/scripts/bench_classify.py
python -I -X utf8 github_export/p52-doc-classify-push70-v1/scripts/bench_filebatch.py
```

- `bench_classify.py`: **34/34 PASS** (34 retained scenarios).
- `bench_filebatch.py`: **20/20 PASS** (18 retained + 2 new).
- Combined: **54/54 PASS**. Both JSON reports carry
  `"evidence_label": "EXAMPLE ONLY"`; these are local regressions, not official
  case results or platform scores.
- New negative CLI regression `invalid_sidecar_path_keeps_valid_files` creates a
  real temporary library with `method.txt`, `results.txt`, and valid
  `metadata.json`, then declares `../escape.json` before it. It verifies exit 3 /
  `review` (not refusal), the exact warning, method and result classifications,
  declared title/year provenance, both copy-plan entries, source hashes
  unchanged, `source_writes=0`, and case/contract passthrough.
- New positive control `valid_sidecar_path_unchanged` verifies the same metadata
  with only `metadata.json`: no warnings, expected classification/provenance,
  document planned, sidecar-control file unplanned.
- The original bug was reproduced before the fix using the original package:
  exit 5, `status=undetermined`, and `UnboundLocalError` in `result.json`.
- Real packaged example CLI (plan plus `--materialize`): exit 3 / `review`,
  `case_id=case-demo-52`, 2 files, 1 classified document planned/copied, 1
  sidecar-control file unplanned, `source_writes=0`, and all source hashes
  unchanged. The verified copy was
  `研究/实验方法/2024/Example-Author-2024-Buffer-uptake-protocol.txt`.

## Delivery review

- Checked `p4all_full/challenge-666fefb0.json`: it contains challenge metadata
  only and has no `content` field. The requested
  `p3all/challenge-666fefb0.md` is absent in this workspace; the available
  matching requirements file is
  `p3work/av_accept/rubrics/challenge-666fefb0.md`, which was used for review.
- The package provides the required root `SKILL.md`, runnable scripts/resources,
  invocation and limits, a real input/call/output example, source hashes and
  provenance, plan/copy evidence, failure recovery and explicit unknowns. This
  is a repair submission, not a claim that the platform's three official cases
  were run or scored.
- `GITHUB_URL.txt` points to the requested `december-push70-20261224` package
  path. Public availability was not verified and no upload was performed.
- Package audit command:
  `python -I -X utf8 playground/audit_skill_package.py github_export/p52-doc-classify-push70-v1`.
  Result: `valid=true`, `errors=[]`, 24 UTF-8 text files, 243,389 bytes,
  largest file 53,077 bytes. No `__pycache__`, `.pyc`, `.jsonl` or symlink is
  present in the delivered package.
- No platform submission, git commit, push, or credential access was performed.
