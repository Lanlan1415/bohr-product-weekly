# Submission — latex-build-doctor-dec-fill-v1

Challenge: `product-arena-07-865de7e4` (Writing 13 · LaTeX Authoring and Compilation)

## Scope

- Restore the stable pre-regression November compile protocol and execution manual.
- Preserve actual TeX source reading/editing, full log localization, editable deliverables,
  real PDF/PNG previews when tools exist, honest partial/refusal states, contract passthrough,
  source hashes and reproducibility records.
- Add a unified `texcase.py` entry point and regression guards for stale PDF reuse,
  mid-build source drift, stale-log parsing and output/source overlap.
- No official case answers, hidden tests, fabricated scores or prepared scientific outputs.

## Historical comparison

- Historical best: attempt `62996`, 2026-11-04, final score **61/100**.
- Later attempts `63040` and `63059` scored 59; `63156` scored 56; `63439` scored 57.
- December attempt `139506` did not reach a valid score. Available local status evidence reports
  `JudgeUnavailable`, `harbor_status=evaluation_error`, `score_is_final=false`; this is a
  platform evaluation failure, not evidence that an official LaTeX case failed to compile.
- The exact bundle behind attempt `62996` was not found locally. This package uses the surviving
  pre-rebuild `build_loop.py` and `SKILL.md` as the reproducible historical baseline; it does
  not claim byte-identical restoration of an unavailable bundle.

## Actual verification (2026-12-21, Windows + MiKTeX)

- `python -I -B scripts/selftest.py`: **all tests passed**.
- `python -I -B scripts/bench_texcase.py`: **11/11 passed**.
- `python -I -B scripts/bench_texcase.py --real`: **16/16 passed** on an earlier functional
  revision. After the final output-exclusion fix, the non-real suite was rerun: **11/11 passed**.
- Real regression covered pdflatex -> bibtex -> pdflatex -> pdflatex, strict convergence,
  actual PDF and PNG, undefined-control-sequence line localization, and repair/recompile success.
- Separate final unified-entry latexmk smoke: exit 0, `status=success`, `converged=true`,
  2 engine rounds, `stop_reason=strict_convergence`, real `main.pdf` and `main_page-1.png`;
  all 8 synthetic output_contract fields present and unknown `review_note=null` with limits.
- Package audit: **valid**, 19 UTF-8 text files, 198,995 bytes before this file, largest 33,550 bytes.
  After this file the package remains far below 50 files / 2 MB / 500 KB limits.
- Cache directories and `.pyc` files removed. No submission or Git command was executed by this agent.

## Remaining risks

- No new platform score has been earned; local tests are not a score prediction.
- Static checking is heuristic; complex macros, external TEXMF content and visual template
  compliance still require real compilation and human review.
- Restored auto engine selection follows the historical protocol; Unicode/CJK projects should
  explicitly use XeLaTeX/LuaLaTeX as documented rather than assuming auto detection.
- aux label stability alone does not prove BBL/TOC stability; unresolved citations/references,
  rerun warnings or log errors must keep the result partial.
