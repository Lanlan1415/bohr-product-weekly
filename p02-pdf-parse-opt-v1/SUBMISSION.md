# Submission — p02-pdf-parse-opt-v1

Challenge: `01-61456272` (阅读01｜文献文档解析)

## Scope

- Independent copy of `p02-pdf-parse-format-v2`; original packages and public official
  task metadata were not modified.
- Minimal deterministic fix for native cross-page continuation ownership: primary
  `cells` now stays aligned with merged `rows`, and continuation cells retain
  `row_offset`, `source_row`, `source_table_id`, and `source_locator` (page/bbox).
- A first row is skipped only when an explicit continued caption and an identical
  repeated first row are both present. A caption alone never deletes a data row.
- Existing per-page/per-block bbox, reading-order, table, reference, scan-gap and
  contract behavior remains in place. This is not a complete OCR implementation.

## Reproduced baseline gap

A generated two-page native table with 3 initial rows and 1 continuation row produced
`row_count=4` but only 6 primary cells; the two continuation data cells were absent.
Continuation cells also reused local row numbers without page/table provenance. A second
synthetic case showed that explicit continued plus a repeated header appended the header
again as a data row. Both cases now have EXAMPLE ONLY regression checks.

## Actual verification (2026-12-21, Windows, PyMuPDF 2.1)

- Baseline before editing: `bench_pdf_v2.py` 12/12, `bench_pdf.py` 12/12,
  `probe_pdf.py` 22/22; all exit 0.
- Optimized `bench_pdf_opt_v1.py`: 4/4, exit 0. Covers repeated-header continuation,
  caption continuation with a different header, two-column order plus image-only scan
  without OCR, and numbered-reference bbox/char locators.
- Inherited `bench_pdf_v2.py`: 12/12, exit 0, including five-artifact byte replay.
- Inherited `bench_pdf.py`: 12/12, exit 0.
- Inherited `probe_pdf.py`: 22/22, exit 0.
- Fresh cold import of all engine modules: exit 0.
- Reports are synthetic regression receipts, not official answers or scores.

## Remaining risks

- No official platform score was earned or predicted; local tests are not a score.
- Native table detection still depends on `lines` geometry. Borderless/image tables,
  complex multi-level headers, and ambiguous cross-page table identity remain limited.
- Scan pages remain explicit unverified gaps; authorized OCR and re-parsing are required.
- Reference segmentation, reading order and continuation linkage are heuristics; retained
  locators must be reviewed when layout evidence is weak.

## Integrity and delivery

- No hidden cases, whiteboards, prepared official answers, fabricated scores, Git
  operations, or submission commands were used.
- Cache directories and bytecode files were removed before the final package audit.
- Final package audit: **valid**, 21 UTF-8 text files, 182,008 bytes, largest 21,114 bytes;
  no binary files, symlinks, cache directories, or oversized files.
- Protected-hash comparison confirms both original parser packages are unchanged. Only
  six new-package paths differ: `GITHUB_URL.txt`, `SKILL.md`, `SUBMISSION.md`,
  `scripts/bench_pdf_opt_v1.py`, `scripts/report_pdf_opt_v1.json`, and
  `scripts/tables_pdf.py`.
- `GITHUB_URL.txt` points to the independent optimized package path.
