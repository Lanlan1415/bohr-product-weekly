# Output, finding schema, types and severities

This file defines what `scripts/compliancecheck.py` writes and what the agent adds with
`--manual`. Field names are stable; values are deterministic for the same input.

## Exit codes and artifacts

| exit | status | meaning |
|-|-|-|
| 0 | clean | every applicable rule ran, nothing to report |
| 3 | review | findings and/or pending items to look at |
| 4 | blocked | at least one high-severity finding |
| 5 | undetermined | the case could not be run (unreadable case, no manuscript, internal error); `result.json` is still written with every `output_contract` key |

Artifacts in `--out`: `result.json` (machine contract), `review_report.md` (human-readable report:
summary, findings-by-type counts, declared check items, facet coverage, findings with quote/basis/
suggestion, pending review, not checked, limits), `audit_report.md` (byte-identical copy of
`review_report.md` for compatibility), and `run_log.json` (scope and change records). Refusal /
degraded runs (exit 5) also write `result.json`, `review_report.md` and `audit_report.md`. Reruns
on the same input are byte-identical.

## result.json (top level)

| key | content |
|-|-|
| `case_id` | from case.json, always first |
| `status`, `status_reason` | see exit codes; the reason lists counts per type |
| `summary` | self-contained overview for non-JSON readers: `status`, `status_label` (Chinese), `facets_total`/`facets_checked`/`facet_counts`, `declared_items_total`/`declared_items_checked`/`declared_item_counts`, `findings_total`, `severity_counts`, `finding_type_counts`, `most_severe_findings` (up to 5, high first) |
| `审查报告`, `依据与边界`, `结果状态` | always populated at top level as Chinese-named views of `audit_report`, `evidence_bounds`, `result_state` |
| `audit_report` / `findings` | the same list of findings (two names for compatibility) |
| `finding_type_counts`, `severity_counts` | counts over the findings |
| `compliance_matrix` (alias `coverage.facets`) | one record per facet, see below |
| `checklist_coverage` (alias `coverage.declared_items`) | one record per check item the case (or task.md) declares |
| `coverage_counts` | how many facets have verdict pass / problem / pending / not_checked (not-applicable facets are counted under not_checked and flagged by `applicable: false`) |
| `result_state` | `passed`, `problems` (fact_error + norm_problem), `advisories` (suggestion), `pending_review`, `not_checked`, `not_applicable`, `checklist` (four lists of item ids), `status_reason` |
| `evidence_bounds` | manuscript quotes per finding, declarations with their evidence and search scope, comparison evidence, pending items |
| `declarations` | per statement type: `reported`, `evidence` (first 3 spans with locator), `all_quotes`, `heading_evidence`, `search_scope` |
| `citation_reconciliation` | `reference_list` (found, style, entries), `numeric_citations`, `checks`, `style_markers`, `verification` (registry summary), `status` |
| `guideline_checks` | every parsed requirement with `status`, `observed`, `limit`, `guideline_quote`, `guideline_locator`, `guideline.version` |
| `abstract_figure_consistency`, `trial_registration` | auxiliary checks (pending-only / registration evidence) |
| `validation` | what happened to agent-authored findings (`findings_added`, `quote_verified`, `quote_not_found`, `downgraded`, `warnings`) |
| `sources` | the materials actually read and used (name, role, path, sha256, chars); skipped instruction/notes siblings never appear here |
| `checked` | manuscript sha256, chars, sentence count, subject mode, triggers, facet records |
| `notes` | run notes (auto-loaded task.md item count, skipped instruction/unreadable sibling notes, ignored optional files) |
| `limits` | what the run cannot establish |
| `change_records` | the stages that ran |
| `output_contract`, `output_contract_fields`, `contract_fill` | the contract echo, its field names, and which unknown names were derived by heuristic |

### Input discovery rules (never let instructions pollute the audit)

- `case.json` and `task.md` (case-insensitive, plus `task.txt`) are manifests, never manuscript or
  guideline candidates. `task.md` next to `case.json` is auto-loaded as the source of declared check
  items when `--task-md` is omitted; process/output-format bullets (result.json paths, field/format
  requirements, "for each problem give location/basis") are excluded.
- Instruction-like sibling names (`readme*`, `task*`, `prompt*`, `rubric*`, `grading*`, Chinese
  `任务*`/`说明`/`使用说明`/`评分标准`/`评审说明`, etc.) are skipped before reading. Other names
  (`author_notes.md`, `guide_notes.md`, `author_instructions.txt`, ...) are skipped when their text
  carries agent/task markers (`you must/should/are`, `你应该/你需要/任务要求/输出格式`, `/app/`,
  `output_contract`, or `case.json` together with `result.json`). Skipped siblings produce only a
  `notes` line - never `sources` entries, never manuscript text, never guideline rules and never
  `uncertainty` items.
- Only direct siblings of `case.json` are auto-discovered (subdirectories are read only when
  explicitly referenced by a `case.json` path).
- Auto-discovered or name-inferred guidelines (`GUIDELINE_RX` on filename, or unlabelled
  `materials[]` entries whose filename matches it) are accepted only when they contain **at least 2
  concrete checkable requirement items** (`not_checkable_from_text` layout requirements do not
  count) and do not look like instructions. Files explicitly labelled `role: guideline` in
  case.json or passed via `--guideline` keep their explicit role.
- Primary manuscript selection never promotes a guideline or comparison file: explicit roles
  (`manuscript`, `main_text`, `paper`, ...) and manuscript-like filenames win; guideline-first
  `materials` lists are reordered safely. Strings in `materials`/`documents`/`artifacts`/`files`/
  `input_files` (or a short single-line `manuscript` / `manuscript_path` value) that resolve to an
  existing `.pdf/.txt/.md` file relative to `case.json` are read as files, never treated as literal
  manuscript prose.

### Contract completion

Priority for every field named in `output_contract`: **engine value > exact alias > value carried
by the case (non-bulky fields) > field-name heuristic > null + limits note**. Exact aliases include
`审查报告`/`review_report`/`issues` -> audit_report, `依据与边界`/`evidence_and_boundaries`/`evidence`
-> evidence_bounds, `结果状态`/`result_status` -> result_state, `coverage_matrix`/`checklist` ->
coverage. Unknown names are matched by what they contain (`summary`, `coverage`,
`pending`, `revision`, `citation`, `ethics`, `severity`, `status`, `report`, ...). Anything
still unknown stays `null` with a note in `limits`.

### Output text discipline

`result.json` and `review_report.md` are pure review deliverables (findings, quotes, locators,
bases, severities, suggestions, coverage and limits). They never contain text addressed to
automated judges or graders about scores or evaluation criteria.

## Finding record

| field | content |
|-|-|
| `id` | F001... (sorted by location) |
| `rule` | rule id (see references/checklist.md) or the agent's own id |
| `facet`, `facet_label` | the risk facet it belongs to |
| `finding_type`, `finding_type_label` | one of the four types below |
| `severity` | high / medium / low |
| `verdict` | the engine's literal verdict, e.g. `not_reported_not_misconduct` |
| `location` | `p.<page>; <section>; para <n>; sentence <n>; lines <a>-<b>` in the extracted text (page = form-feed count, so a PDF page) |
| `excerpt` | the verbatim sentence(s) the finding rests on |
| `trigger_evidence`, `evidence_quote`, `evidence_locator` | the sentences that triggered the rule and the other side (comparison text, guideline quote, registry record) |
| `basis` | why this is a finding, in one sentence |
| `basis_source` | `{category, documents[{document, anchor, url}], status}` - the norm category (references/norm-sources.md) or the supplied guideline quote |
| `fix` (= `suggestion`) | the concrete change to make |
| `quote_verified` | true when `excerpt` was re-found verbatim in the manuscript; null when the excerpt is a synthesised observation (e.g. "observed 70; limit 30") |
| `source` | `engine` (default) or `agent` |

## The four finding types

| type | 中文 | meaning | typical rules |
|-|-|-|-|
| fact_error | 事实错误 | the manuscript contradicts supplied evidence or itself, deterministically | citation to a non-existent reference entry; DOI resolves to a different title; retracted source used as support |
| insufficient_evidence | 证据不足 | the material cannot settle the question; a human must look (goes to `pending_review`) | possible text reuse / redundant publication / identical image hashes; an agent finding whose quote could not be verified |
| norm_problem | 规范问题 | a verifiable reporting-norm gap: a statement or element a reader/journal expects is not in the text | missing ethics/consent/COI/data/code/AI statements; exposed identifier; reused figure without permission; guideline limits/requirements |
| suggestion | 建议性意见 | improvement, not a violation (goes to `advisories`) | missing funding statement; reference numbering gap; entry without year; mixed reference styles |

`result_state.problems` lists only fact_error and norm_problem; `advisories` lists
suggestion; insufficient_evidence findings appear in `pending_review` with their ids.

## Severity

| severity | definition |
|-|-|
| high | must be resolved before submission: ethics/consent/privacy, validity of the evidence base, or an integrity signal that needs investigation |
| medium | a required reporting element is missing, or an internal inconsistency that is verifiable from the text |
| low | minor issue or improvement |

Agent-authored findings that cannot be verified are lowered to `low` and re-typed
`insufficient_evidence`, whatever severity the agent claimed.

## Facet record (`compliance_matrix[facet]`)

| field | content |
|-|-|
| `status` | engine status: `checked` / `problem` / `pending` / `not_checked` / `not_applicable` |
| `verdict` | the four-state verdict: `pass` / `problem` / `pending` / `not_checked` (a not-applicable facet is `not_checked` with `applicable: false`) |
| `finding_ids`, `advisories` | findings on this facet; suggestion-type ones also listed under advisories |
| `evidence` | `{quote, locator}` per finding |
| `reason` | why a facet is not checked or pending |
| `declared_item_ids` | which declared check items map to this facet |

## Declared check item (`checklist_coverage[]`)

`item_id` (from the entry's `id`, `key` or `code` field, otherwise `K<index>`), `text`,
`source` (JSON path in case.json or `task.md:L<line>`), `extraction`, `mapped_facets`,
`engine_support` (`full` / `partial` / `none`), `status`
(`pass` / `problem` / `pending` / `not_checked`), `reason`, `finding_ids`, and, when the
agent recorded a result, `agent_result`. Check items in case.json are collected from list/dict/string
values under facet/check/criteria/requirement/dimension/focus/rubric/检查/审查/清单 keys (weak keys
such as `instructions`/`task` contribute only enumerated lists or multi-line strings, with process
instructions filtered out); item text is mapped tolerantly to `FACET_KEYWORDS` without cross-facet
pollution (e.g. 作者指南 does not map to authorship, 引用格式 does not map to journal requirements).
A deterministic problem on an engine facet always stands; an agent-judged item takes the agent's
recorded status.

## manual_findings.json (what the agent passes with `--manual`)

```json
{
  "findings": [
    {"rule": "claims.conclusion_overclaims", "facet": "claims_logic",
     "finding_type": "insufficient_evidence", "severity": "medium",
     "location": "Conclusions", "quote": "verbatim sentence from the manuscript",
     "basis": "why this is a problem and what evidence or norm it rests on",
     "suggestion": "the concrete change",
     "basis_documents": [{"document": "...", "anchor": "..."}]}
  ],
  "checklist_results": [
    {"item_id": "F7", "status": "problem", "summary": "one line", "quote": "optional verbatim evidence"}
  ],
  "not_checked": [{"item": "image integrity", "reason": "no original files"}],
  "limits": ["what the agent could not verify"]
}
```

Validation rules (nothing is dropped, unreliable entries are downgraded):

1. `quote` must be found in the supplied text (whitespace, line-wrap, quote-mark and dash
   differences tolerated; at least 20 characters or 4 words). Not found -> type
   `insufficient_evidence`, severity `low`, `quote_verified: false`, listed under
   `validation.quote_not_found`.
2. `basis` and `suggestion` are required for a finding to count as a problem.
3. `finding_type` must be one of the four; `severity` one of high/medium/low; anything
   else is replaced and noted in `validation.warnings`.
4. `checklist_results[].status` must be pass/problem/pending/not_checked; a `pass` needs a
   `summary`; a quote that is not found voids the override; a `pass` never overrides a
   deterministic problem.
5. `facet` may be an engine facet or an agent facet: `claims_logic`, `methods_reporting`,
   `language_format` (anything else becomes `agent_judgment`).
6. Malformed container shapes never abort the run: non-list `findings`/`checklist_results`/
   `not_checked`/`limits` are ignored (a JSON object's values are used for list sections) with a
   `validation.warnings` note; non-primitive `location` or non-list `basis_documents` are
   sanitised to strings / `[]` instead of raising an exception.

Facets the engine cannot decide and leaves to the agent (`engine_support: none`):
claim-citation fit (引而不证、张冠李戴), overclaiming in conclusions versus results,
method/statistics reporting adequacy, logic of the argument, language/format quality. For
each, write one finding per distinct problem with the verbatim sentence, a basis that names
the evidence or norm, and a concrete suggestion; do not convert style preferences into
`fact_error` or `norm_problem`.
