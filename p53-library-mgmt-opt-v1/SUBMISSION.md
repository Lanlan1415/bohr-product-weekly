# Submission — p53-library-mgmt-opt-v1

Challenge: `challenge-2bfd9194` (科研资料库与文件管理)

## Scope and gap selection

- Additive copy of `p53-library-mgmt-v2` in this new stage directory only.
  `github_export/p53-library-mgmt` and `github_export/p53-library-mgmt-v2` were not modified.
- Confirmed the existing implementation already covers full original-byte SHA-256,
  exact duplicates, declared version relationships, missing attachments and
  metadata conflicts. These mechanisms were retained, not duplicated.
- Added only the reproducible naming/rollback gap: destinations are checked against
  the real tree with case-folded occupancy; collisions receive deterministic
  hash-derived suffixes; unchanged same-path recommendations become `review_keep`.
  `rollback_plan` validates reversal preconditions without executing anything.
- Existing output fields, case/contract passthrough, plan-only behavior and exit
  meanings 0/4/5 remain. Schema is `library-filecare/v4-opt1`; operation IDs use a
  new v4 domain and are no longer byte-identical to v2 IDs.
- New collision/rollback tests are synthetic **EXAMPLE ONLY** smoke tests. They are
  not official cases, hidden cases, prepared answers or score evidence.

## Actual verification (2026-12-21)

- `python -I -X utf8 scripts/bench_filecare.py`: **19/19 PASS** (17 retained + 2 new).
- `python -I -X utf8 scripts/bench_library.py`: **25/25 PASS**.
- Real-library example CLI: exit **0** on two runs; `status=ok`, 3 files, 1 duplicate
  set, `executed_moves=0`, rollback status `ready`; `result.json` was byte-identical
  across runs and every source-file hash remained unchanged.
- Old-v2/new-package comparison on a synthetic partial case: both exited **4** and
  produced identical core document, duplicate, version, attachment and metadata
  conflict data (excluding intentionally changed plan/ID/schema fields).
- Both historical receipts were inspected: attempts `154556` and `154760` were
  submitted/queued records, not evidence of a final score. December best 67
  (`151242`), historical 68.3333 and public 75.3333 are user-supplied context only.

## Delivery and integrity

- `GITHUB_URL.txt` names the intended public opt-v1 path and the submission-relative
  directory. This file is a local delivery pointer, not a claim that the path has
  already been published; public availability was not verified.
- No submission, push, Git command or hidden-case access was performed.
- No new platform score is claimed. Local regression results are not a score forecast.
- Caches and `.pyc` files are removed from the new package. Synthetic comparison
  fixtures under `p3work/stage/p53-library-mgmt` are temporary and removed.

## Remaining risks

- Destination and rollback checks are point-in-time reads; an authorized operator
  must revalidate immediately before any separately approved application.
- Case-folded collision avoidance is conservative on case-sensitive filesystems.
- Binary/no-text files remain inventoried and hashed but may lack extractable text.
- The rollback plan never performs a reversal; blocked conflicts remain explicit.
