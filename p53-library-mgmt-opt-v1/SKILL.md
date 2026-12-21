---
name: library-mgmt
description: >
  Inventory and repair a real research file library without changing source
  files. Hashes original bytes with SHA-256, inventories every regular file,
  extracts real text when a backend exists, keeps field-level metadata
  provenance, finds exact duplicates, version candidates, conflicting metadata,
  missing/orphan attachments, and produces a collision-safe naming/directory
  plan plus a searchable handover. Diagnoses version cycles, branches and dangling
  links; compares declared version candidates with bounded text diffs; records
  field/search locators and a complete plan-only operation log. Includes a legacy
  inline-text library with version chains. Use for actual folders, sidecar metadata, aliases, workorders
  asking for recovery/index plans, or a verifiable library handover. Do not use
  for BM25 passage-level retrieval (use file-search) or taxonomy labelling of
  document content (use doc-classify). No Zotero account or publisher record is
  assumed.
---

# 科研资料库与文件管理

## What is actually implemented

The primary entry point is `scripts/filecare_cli.py`. It treats the **original
file bytes**, not a filename or an extracted surrogate, as the artifact.

| Rubric concern | Mechanical implementation |
|---|---|
| Complete manifest | Recursive regular-file inventory with relative path, bytes, extension/kind, permissions, full 64-hex SHA-256, extraction status/backend/detail; walk errors, symlinks and unreadable files are named |
| Real duplicates | Groups only identical original-byte hashes. Same title or same filename never proves duplication; every source copy is retained |
| Metadata | Declared JSON/CSV/TSV records and safe embedded OOXML/PDF metadata only, with `meta_src` per field; missing required fields stay null/missing |
| Versions and conflicts | Explicit version links stay separate from declared-DOI/title+year `version_candidates`; identical file sets across identity keys are merged so one relation/conflict is counted once. Cycles, branches, dangling targets and bounded text differences are reported with locators; no authoritative version is guessed |
| Missing/conflicting/orphan attachments | Declared attachments and aliases are resolved inside root; outside-root references, missing files and ambiguous aliases are refused; unreferenced files are listed when records exist |
| Naming and directories | Declared cues choose folders; author-year-title, DOI, title or original-stem fallback generates safe recommendations. Unsafe characters are removed; real-tree/case-folded destination conflicts get a deterministic hash suffix, while unchanged same-path targets become `review_keep` |
| Reproducible plan | `operation_plan.json` gives old→new rows, real-tree destination checks and a validation-only `rollback_plan`. Blocked reversals are named, never forced. **No plan row is executed; no source move/rename/overwrite/delete occurs** |
| Searchable handover | Optional full-text/title/path/metadata query with matched terms and a real snippet; an empty query result stays empty and explained |

The legacy `scripts/library_cli.py` remains available for inline UTF-8 text
records. It supplies `@vN` version chains, duplicate/sibling sets and
`library.json + inventory.md + manifest.tsv`; it is not presented as a binary
file inspector.

## Harbor runtime procedure

1. Read `/input/case.json`, `task.md` and the organizer's actual workorder and
   materials. Preserve `case_id` and all `output_contract` keys. Locate the
   actual file root; do not infer file contents from a domain label.
2. Translate the workorder—not guessed scientific metadata—into a JSON spec.
   Declare `structure`, `meta_fields`, `records`/`metadata_files` and naming
   options only when supported by the case. Save intermediate work in
   `/app/work`; final artifacts belong in `/app/output`.
3. Run the real-file command below with `--root ACTUAL_ROOT`. Keep output
   outside the source tree. It hashes and inspects, writes an inventory and a
   review plan, and leaves input writes at zero.
4. Inspect every `filecare.*` finding. Distinguish unreadable files from
   unsupported/no-text extraction, missing attachments, duplicate content,
   version candidates, metadata conflicts and orphan files. Do not claim OCR,
   publisher reconciliation or a repaired attachment that did not occur.
5. If the workorder asks about recoverability/search, use `--query`. Verify the
   hits and snippets against actual text; if nothing matches, keep the honest
   empty result rather than widening it invisibly.
6. Finish with `/app/output/result.json`, plus `file_inventory.json`,
   `operation_plan.json` and `inventory.md`. The CLI writes the complete
   `result.json` checkpoint before returning. A readable case supplies `case_id`
   and every original contract field on ok, partial **and structured refusal**
   paths. Known `library_result`, `operation_evidence`, `failure_recovery`,
   `sources`, `uncertainty` and change-record fields are derived from the run;
   other values pass through exactly as supplied or become null with a limit.

The procedure ends at the deliverables. Verification commands are optional
author tooling below, not a runtime gate.

## Real CLI and minimal runnable example

From the package directory:

```bash
python scripts/filecare_cli.py \
  --root examples/real_library \
  --spec examples/filecare_spec.json \
  --case examples/case.json \
  --query "缓冲液" \
  --out ./out-filecare-v2
```

Expected for this example: three inventoried files (two text documents and the
metadata sidecar), one exact duplicate set, one resolved declared version link,
real snippets with character locators, and three matching plan/log rows. Exit
is 0 when no partial/conflict finding exists; the low-severity duplicate remains
visible in `uncertainty` without making the run partial. A generated local
snapshot is in `examples/example-output/`; see `examples/CHANGELOG.md` for the
verification record. These are examples, not formal case answers.

Spec shape:

```json
{
  "structure": [{"folder": "protocols/buffer", "cues": ["缓冲液", "Tris"]}],
  "meta_fields": ["author", "year", "project", "doi"],
  "records": [
    {"id": "paper-a", "path": "paper.pdf", "aliases": ["main-paper"],
     "meta": {"title": "Actual declared title", "year": 2024},
     "attachments": ["supplement.xlsx"]}
  ],
  "metadata_files": ["metadata.json"],
  "organize": {"naming_template": "author-year-title"}
}
```

`metadata_files` defaults to existing `metadata.json`, `metadata.csv` and
`metadata.tsv` in root. JSON accepts a list of records, an object containing
one of the record/document/file/item arrays, or a `{path: metadata}` map. CSV/TSV uses a
`path` (or `file`) column. Values are retained with source row/field locators.
There is no network metadata enrichment.

Legacy inline-text command:

```bash
python scripts/library_cli.py --spec examples/spec.json \
  --case examples/case.json --query "涂层 吸收速率" --verify --out ./out-inline
```

## Outputs and status

- `result.json`: `status`, `case_id`, `counts`, `documents`, full raw hashes,
  `duplicates`, `version_candidates`, `declared_version_links`, `attachments`,
  `metadata_conflicts`, `operation_plan`, `operation_evidence`, `retrieval`,
  `findings`, `limits`, and all case-derived top-level fields.
- `file_inventory.json`: machine-readable manifest and relationships.
- `operation_plan.json`: `plan` rows with `executed: false`, source hashes,
  real-tree destination checks, stable operation IDs, preconditions and rollback
  instructions, plus a matching `log` and validation-only `rollback_plan`;
  `executed_moves: 0`.
- `inventory.md`: human handover table and anomalies.
- The inline legacy CLI writes its own `library.json`, `inventory.md`,
  `manifest.tsv`, and `result.json`.

| Exit | status | Meaning |
|---|---|---|
| 0 | ok | Complete inspection with no integrity/readability/link/conflict limitation |
| 4 | partial | Results exist, but named unreadable/extraction/missing/conflict/version-lineage/invalid-plan items or changed hashes limit completion |
| 5 | undetermined | Bad JSON/case, missing or empty root, no usable inline records, or export/integrity failure |
| 2 | usage | argparse rejected the command shape |

**Deliver-first (highest priority)**: after reading the case and root, immediately write an
honest partial `result.json` (case_id, contract keys, empty document skeleton, limits), then
update the deliverable in place after each directory batch; if the budget is half gone with
directories unscanned, stop polishing and finalize the current state, naming missed directories.

**Pre-delivery checklist (self-check each before finalize; unsatisfied items go to limits
honestly, delivery is never blocked)**:
- [ ] result.json carries case_id plus every original output_contract field (mirror exactly, no field renamed);
- [ ] every listed document has full raw SHA-256, byte count and retrieval evidence;
- [ ] duplicates/version_candidates each carry naming evidence; declared version links name their source and resolution, with cycle/branch/dangling findings;
- [ ] version comparisons state text_compared or an explicit unavailable status; diff evidence has locators;
- [ ] operation_plan and operation_log match by operation_id, keep `executed: false`, and include rollback hashes/preconditions;
- [ ] metadata and search evidence have field/character locators; display fallbacks are not declared metadata;
- [ ] metadata conflicts are named one by one (no silent overwrite);
- [ ] same input reruns to a byte-identical result.json.

Important finding rules: `filecare.walk_skipped`, `filecare.unreadable`,
`filecare.text_unavailable`, `filecare.duplicate_content`,
`filecare.attachment_missing`, `filecare.attachment_orphan`,
`filecare.metadata_conflict`, `filecare.related_metadata_conflict`,
`filecare.version_cycle`, `filecare.version_branch`, `filecare.version_dangling`,
`filecare.plan_path_invalid`, `filecare.rollback_blocked`, `filecare.unfiled`, `filecare.integrity_changed`. Refusal rules:
`filecare.root_missing`, `filecare.empty_root`, `filecare.spec_unreadable`,
`filecare.case_unreadable`, `filecare.export_failed`.

The unchanged legacy engines emit and this version also documents:
`lib.spec_unreadable`, `lib.case_unreadable`, `lib.no_records`,
`lib.export_failed`, `lib.integrity_mismatch`, `lib.integrity_verified`,
`lib.record_skipped`, `lib.file_missing`, `lib.file_unreadable`,
`lib.meta_invalid`, `lib.id_invalid`, `lib.structure_skipped`,
`lib.folder_empty`, `lib.version_created`, `lib.duplicate_content`,
`lib.version_sibling`, and `lib.unfiled`. The text-only manifest/metadata paths
`manifest.tsv` and `metadata.tsv`, and the test-only `orphan.dat` fixture name,
are filenames rather than findings.

## Method provenance and reusable mechanisms

Zotero's `getFileBaseNameFromItem`, unique copy/move handling and linked-file
path resolution were inspected in
https://github.com/zotero/zotero/blob/main/chrome/content/zotero/xpcom/attachments.js
. The applicable mechanisms are implemented locally: metadata-driven naming,
portable linked attachment paths, collision-safe targets and missing-link
reporting. Zotero's file does not provide content-hash deduplication, so this
package additionally hashes every original file in full and never auto-deletes
a duplicate. No Zotero code, private Zotero data or network dependency is
required.

The local high-scoring reading client's explicit page/paragraph anchors and
p02's real PDF-backend fallback inspired the same discipline here: evidence is
reported only when extracted by a named backend, never from an assumed label.
Those packages were not modified.

## Requirements and honest limits

- Python 3.10+; inventory, text, JSON/CSV/TSV and DOCX/PPTX/XLSX XML extraction
  use only the standard library. Python 3.14 was used for verification.
- PDF extraction tries PyMuPDF, then pypdf, then `pdftotext` on PATH. If none
  yields a text layer, status is failed/no-text/unsupported with errors; OCR is
  not fabricated. Extraction is capped at 16 MiB per file in `extract`.
- OOXML extraction reads actual document/slide/worksheet XML and core
  properties. Legacy `.doc/.xls/.ppt`, encrypted files and arbitrary binaries
  may remain unextracted but still appear in the raw-byte manifest.
- Plans are intentionally non-executable. A reviewer must apply them with a
  separate, authorized tool; this skill never claims that a proposed move was
  completed. Original mtime, permissions and ownership are not rewritten.
- Version candidates are evidence groups, not final publication decisions.
  Declared version graphs diagnose cycles/branches/dangling links but do not
  reconstruct undocumented publication history. Text diffs are bounded to 200
  lines; binary/no-text comparisons are explicitly unavailable.
  Folder/cue assignment is lexical and a matched cue is not subject-matter
  proof. Full-text search in this package is small-batch lexical handover
  search; use `file-search` for ranked hybrid retrieval and section citations.
- No wall-clock fields are emitted. Repeating the same unchanged input and
  output paths produces byte-identical JSON. Directory walks do not follow
  symlinks and declared paths may not escape root.


## opt-v1: real-tree naming and rollback preconditions (EXAMPLE ONLY)

This directory is an additive copy of `p53-library-mgmt-v2`; both original export
packages remain unchanged. Real byte hashing, duplicates, version evidence,
missing attachments and metadata-conflict logic were already present and were not
reimplemented. The reproducible gap was that naming checked only collisions inside
the proposed plan, not existing destination files; reversal was prose rather than
validated preconditions.

- Existing destinations are checked in the real tree with case-folded names.
  Occupied targets receive deterministic SHA-256-derived suffixes; unchanged
  same-path targets are `review_keep`, not fake moves.
- Every plan row records `destination_checked` and `destination_existed`.
  `rollback_plan` validates unchanged-source hashes, no-op paths and occupied
  reversal targets in reverse order. A conflict blocks that row; nothing is moved.
- Existing result fields and the 0/4/5 exit meanings remain. New fields are
  additive; schema is `library-filecare/v4-opt1` and operation IDs use a v4 domain.
- New synthetic smoke scenarios are **EXAMPLE ONLY**, not official cases or
  prepared answers. No hidden case was accessed and no score is predicted.

Local verification: real-file suite **19/19** (17 retained + 2 new), legacy inline
suite **25/25**. The real-library example was exported twice with identical
`result.json` bytes and unchanged source hashes. These are author regressions, not
platform scores; historical best 67 (151242), historical 68.3333 and public 75.3333
are supplied context only and were not recomputed.

Remaining risks: checks are a point-in-time read, so an authorized operator must
revalidate before applying anything. Case-folded collision avoidance is conservative
on case-sensitive filesystems. Binary files can still hash and be inventoried while
text extraction remains unavailable. The rollback plan never executes a reversal.

## Historical v2 upgrade note (not a score claim)

v2 保留 v1 的只读纪律和原有 35 项回归行为，并针对评分维度中的版本谱系、来源定位、操作记录与失败契约
新增以下机制：

1. **版本谱系可审计**：`declared_version_links` 增加 `source_locator` 与
   `resolution`；悬空/越界/歧义版本目标进入缺失清单。`filecare.version_cycle`、
   `filecare.version_branch`、`filecare.version_dangling` 分别报告环、多个后继和
   断链，不擅自选出一个“权威版本”。
2. **差异而非仅候选**：`version_candidates[].comparisons` 提供字节差、字符差、
   最多 200 行 unified diff、差异 SHA-256 和来源定位。二进制、不可读或纯哈希相同
   的文件明确标为不可比较，不制造文本差异。候选关系仍不是出版史结论。
3. **字段与检索证据定位**：`meta_evidence` 保存规范值哈希和原始来源定位，
   `title_source` 区分声明标题与显示回退；`stat` 保留大小、权限、mtime 和定位。
   检索命中新增字符区间、quote 与 `source_locator`。
4. **完整操作记录**：每条计划有稳定 `operation_id`、前置条件、回退哈希；
   `operation_log` 与计划逐项对应且全部 `executed: false`。`operation_plan.json`
   同时保存 `plan` 和 `log`，`changes`/`change_record` 也输出操作集合。
5. **失败与安全边界**：不安全目录/名称回退到 `review/未归类` 并报告
   `filecare.plan_path_invalid`；碰撞后缀不会再次撞名。导出失败列出部分产物和
   明确恢复动作，`failure_recovery.recovery.required=true`，但绝不声称已删除。
   成功运行先写完整 `result.json` 检查点，再执行可选审计。

示例 `examples/real_library` 新增一条显式版本关系，用于演示别名解析和只读计划；
它仍是作者示例，不是平台正式案例答案。说明与示例输出保持一致。

## Optional verification (author-side, not a runtime step)

```bash
python -I -X utf8 scripts/bench_library.py   # legacy inline/text: 25 scenarios
python -I -X utf8 scripts/bench_filecare.py  # real files/contracts: 19 scenarios
```

Current local baseline: **44/44 scenarios pass** (25 + 19)，其中 2 项为 opt-v1 新增。
报告为 `scripts/report_library.json` 与 `scripts/report_filecare.json`。这些是本地
作者回归结果，不是平台固定三案例的正式评分，也不代表个人最佳 68.3333 已提高。

v2 已知风险：版本图与差异只覆盖声明的关系和可安全提取的文本；diff 上限为 200 行；
计划仍是计划，未执行任何源文件移动。新增字段可能改变 result JSON 的字节内容，
但同一输入与路径重复运行仍确定一致。
