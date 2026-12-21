# December submission package: p62-search-crosslang-dec-fill-v1

Challenge: `challenge-802a7115` (跨语言文献检索)
Status: candidate only; not submitted, not scored, no Git operation performed.

## Baseline and historical evidence

- Historical best: attempt `97294`, final score `68.6667`, submitted
  `2026-11-22T05:14:49Z` / `13:14:49+08:00`.
- Public repository initial commit `e4893e4b717814ec4d351b809777fae06e3bdf71` was authored
  `2026-11-22T05:10:12Z` / `13:10:12+08:00`, before that submission. Its
  `p62-search-crosslang/scripts/search.py` and `bench_crosslang.py` match the stable core
  retained here (CRLF/LF normalization only).
- The local attempt list records 97294's score, but there is no 97294 bundle hash, native trace,
  or complete scored-era submission archive. **Exact whole-package identity with attempt 97294
  is not proven and must not be claimed.**

## December failure diagnosis

- `139431`: only submission receipt and attempt-list metadata are present. The referenced
  `playground/status_139431_latest.json` is absent. Scoring state is `failed`; the underlying
  cause cannot be established from the available evidence. Its submitted v1-era bundle contains
  no unsupported JSONL runtime artifacts, so the later JSONL preflight failure should not be
  retroactively attributed to it.
- `154599`: failed before sandbox evaluation because `multilingual_queries.jsonl` and
  `original_evidence.jsonl` were included under both `outputs/_run_example` and
  `results/_run_example`; JSONL is an unsupported Skill resource. This attempt did not consume
  quota. This package embeds both ledgers in `result.json` and emits no JSONL.
- `154766`: standalone ingress succeeded, then evaluation failed with `JudgeUnavailable`;
  `harbor_status=evaluation_error`, score null. No package-code root cause is demonstrated.

## What this candidate changes

- Keeps the stable old `search.py` matching/evidence core and generic compatibility CLI.
- Adds a case-mode adapter that reads caller-supplied materials, routes controlled queries by
  language, preserves source-field offsets/quotes, and reconciles work/view counts.
- Does not include the unverified v2 engine, RRF/PRF, or inflection changes.
- Emits only `result.json` and `concept_alignment.json`; no runtime JSONL, caches, archives,
  prepared official answers, or generated formal outputs are included.
- `GITHUB_URL.txt` currently points to the historical public directory. The main agent must
  formalize/publish this exact candidate and verify the URL in a signed-out browser before use;
  the existing URL is not evidence that this new directory is public.

## Verification scope

Only synthetic examples and hostile/interface cases are run locally. They do not establish
official-case accuracy, base-agent improvement, reviewer score, or December quota validity.

Actual run on 2026-12-21 with Python 3.14.2:

- `bench_crosslang.py`: 8/8 pass.
- `bench_dec_fill.py`: 13/13 pass.
- Minimal CLI smoke: exit 0, stderr empty, 6 input views -> 5 unique views -> 3 works,
  2/3 -> 3/3 recall, gain 1, 6 non-empty controlled queries, 48 evidence records.
- Two cold output directories: `result.json` and `concept_alignment.json` byte-identical.
- Every evidence quote was checked against its original supplied field slice.
