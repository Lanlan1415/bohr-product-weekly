---
name: claim-condition-extractor-opt-v1
description: >
  Structured extraction of conclusions, metrics and experimental conditions
  from a paper: every value and condition quote-verified against the source,
  target-field coverage and status consistency checked, source conflicts kept
  two-sided, hedge-aware status. Use for 文献结论与数据提取/实验条件表/结论卡片.
---

# Claim-condition extraction with quote verification

Challenge: `challenge-105b70ee` (reading-05｜文献结论与数据提取). The goal is
not a shorter paper — it is a field table where every value carries its
conditions and every claim can be checked against its paragraph in 30
seconds.

Sharp sub-problem: **quote-verified fields with target-complete, consistent status**.
`hedge_guard.py` remains the value/condition quote and hedge authority.
`target_guard.py` adds one deterministic gate: every `/input/target-fields.json`
ID has exactly one row, state/value/evidence declarations do not contradict,
structured conditions are bound, and `source_conflict` has quote-verified
sides at distinct source locations. The assembler runs both gates; a finding
produces `partial`, never a silently dropped field.

**Boundary:** literal quote matching and structural consistency do not establish
semantic or scientific correctness. Read the source before accepting a value;
do not turn a passed quote check into a correctness claim.

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. Read the case (`cat /input/case.json`); locate the paper material
   (`materials.*`). If PDF, textify first:
   `python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt`.
2. Read `/input/target-fields.json` when present and write `/app/work/fields.json`
   — exactly one entry per requested `field_id`. Legacy topics still use:
   `{field_id, topic, value, status: reported|hedged|not_reported,
   value_quote (verbatim ≤80 chars), conditions: [{text, quote}],
   conditions_note}`. Copy quotes from source.txt — never retype.
   Target-v2 rows may instead carry `scalar` plus `evidence`, but
   `reported/hedged` still need a value, quote evidence, and either quoted
   `conditions` or an honest `conditions_note`. Use `source_conflict` only with
   `conflict_note` and both sides in `conflicts` (or `evidence`), each with an
   exact quote and distinct source-document/paragraph/page/table locator.
   Use `extraction_failed` with `failure_note`, never a guessed value.
3. Audit and fix until clean:

```bash
python3 -I $SKILL/scripts/hedge_guard.py --source /app/work/source.txt \
  --fields /app/work/fields.json --json /app/work/guard.json
```

   "not found in source" → re-copy the exact slice; "hedges but
   status=reported" → set hedged; >80 chars → cut to a complete short
   sentence. `note_check.py --source ... --cards ...` gives nearest-position
   suggestions when a quote will not hit.
4. Assemble (embeds both audits, locates every legacy quote to line coordinates,
   mirrors every case output_contract field, and records target coverage):

```bash
python3 -I $SKILL/scripts/assemble_result.py \
  --case /input/case.json --input-root /input \
  --source /app/work/source.txt --fields /app/work/fields.json \
  --work /app/work --output /app/output/result.json
```

5. Validate — exit 0 is the delivery license:

```bash
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## result.json

Envelope (`case_id`, `status`, `status_reason`, `sources`, `uncertainty`,
`change_records`, `limits`) plus `fields[]`, `evidence_ledger[]` (every
quote with level/line/char span), `extraction_audit`, `limitations`.
`status` is `success` when all entries verify — not_reported findings and
absent-in-source conditions ride in `uncertainty` (they are complete
answers, not defects); `partial` only while audit errors remain.

## Gotchas

- Hedge words govern status, not politeness: "may reduce X by 12%" is
  `hedged` even though 12% is exact; conversely a plain reported number
  stays `reported` — do not hedge-dilute facts either.
- Conditions are part of the value: "6.5 points" without "under the same
  splits on the test set" is a different (weaker) claim. Bind conditions as
  quotes; when the source names none, write the note — never import a
  condition from memory.
- Ranges and units: "18-65", "0.2 NTU", "p = 0.04" are copied as printed;
  no rounding, no unit conversion, no "approximately" added by you.

## Example

`examples/minimal/` — 3-paragraph toy paper with one hedged conclusion and
one unreported field; `python3 -I $SKILL/scripts/run_example.py` proves the
chain green and that a hedge upgrade and an invented quote are both CAUGHT.
`python3 -I $SKILL/scripts/regression_opt.py` and `smoke_chain.py` add 16
EXAMPLE ONLY checks for missing/duplicate targets, contradictory states,
unbound conditions, one-sided/same-location/wrong-quote conflicts, and
assembler downgrade. None is an official case result or score.

Runtime contract: skill → `/app/submission/SKILL.md` (package installed at
`/skills/weekly-skill`); case → `/app/output/result.json`; work in `/app/work`;
64 requests / 900 s / 16k tokens per response. Every case `output_contract`
field must appear in result.json — the assembler mirrors them, the validator
blocks the delivery otherwise.
