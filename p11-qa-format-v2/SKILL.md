---
name: evidence-qa
description: >
  Paragraph-indexed literature QA: answer every question from the given
  paragraph-numbered paper, bind each claim to a verbatim quote the audit can
  find in its cited paragraph, and keep reported vs inferred honest. Use for
  文献智能问答/逐题回答/证据定位 (答得全/对得上原文/查得回).
---

# Evidence-bound QA on a paragraph-indexed paper

Challenge: `challenge-15c85674` (reading-02｜文献智能问答). Input is a
paragraph-numbered English paper plus three Chinese questions per case; no
PDF parsing, no image reading, no web access — the provided text is the whole
world.

Sharp sub-problem: a machine-checkable claim ledger. Every claim carries
`paragraph_id` + a `quote` that `quote_audit.py` must find verbatim inside
that exact paragraph; `kind` is `reported` vs `inferred`; and no question
(or sub-question) is left unaddressed.

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. Read the case once: `cat /input/case.json`. Record `case_id`, `paper_id`,
   `material_version`, the question list (`questions[]` with `question_id`),
   and the paragraphs (`materials.paragraphs` — a list of `{id, text}`). Read
   every paragraph before answering; note section boundaries for coverage.
2. Write `/app/work/answers.json`: one entry per question, same order —
   `{question_id, answer, conditions[], status, claims[], unanswered_parts[]}`.
   Each claim: `{claim_id, text, kind: reported|inferred, evidence:
   [{paragraph_id, quote}]}` — quote ≤220 chars copied **verbatim** from that
   paragraph (spacing may differ, wording may not). Numbers, units, comparison
   objects and conditions stay exactly as printed; hedge words survive.
3. Assemble the deliverable (you only write answers.json; the script builds
   the rest, mirrors every case output_contract field, and embeds the audit):

```bash
python3 -I $SKILL/scripts/assemble_result.py \
  --case /input/case.json --input-root /input \
  --answers /app/work/answers.json \
  --work /app/work --output /app/output/result.json
```

4. Fix what the audit flags, then rerun step 3:

```bash
python3 -I $SKILL/scripts/quote_audit.py --case /input/case.json --result /app/output/result.json
```

   Every "quote not found in paragraph" is a hallucinated citation — replace
   it with the words the paragraph actually has, or delete the claim. Never
   answer a question the material cannot support: use
   `status=insufficient_evidence` and say what is missing in
   `unanswered_parts[]`.
5. Validate — exit 0 is the delivery license:

```bash
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## result.json

Envelope (`case_id`, `status`, `status_reason`, `sources`, `uncertainty`,
`change_records`, `limits`) plus `paper_id`, `material_version`, `answers[]`,
`coverage`, and the machine verdict `quote_audit`.
`answers[i]`: question_id, answer, conditions[], status (`answered` |
`partial` | `insufficient_evidence` | `input_error`), claims[],
unanswered_parts[]. `coverage`: read[] (every cited paragraph_id), unread[]
with reasons.

Overall status: `success` when every question is answered with audit-clean
verbatim evidence; `partial` when any answer is partial/insufficient or the
audit found problems; `refused` only when paper and questions are unreadable.
Stating "the material does not report X" with its paragraph is a full-credit
`answered`, never a blank.

## Gotchas

- The audit matches the quote against the **cited** paragraph only: a true
  sentence from P5 cited as P3 still fails. Cite where the words actually
  live; cross-paragraph support needs a second evidence entry.
- Multi-part questions: answer every sub-part inside `answer` (mark ①②③) and
  split `unanswered_parts[]` per missing part — one merged "answered" row over
  a multi-part question is the classic lost point.
- Do not upgrade evidence: a single-dataset result stays single-dataset,
  "may/suggests" stays hedged, and numbers never get rounded or merged.

## Example

`examples/minimal/` — six-paragraph toy paper, three questions.
`python3 -I $SKILL/scripts/run_example.py` proves the chain green and that an
invented quote is flagged. Not an official case result.

Runtime contract: skill → `/app/submission/SKILL.md` (package installed at
`/skills/weekly-skill`); case → `/app/output/result.json`; work in `/app/work`;
64 requests / 900 s / 16k tokens per response. Every case `output_contract`
field must appear in result.json — the assembler mirrors them, the validator
blocks the delivery otherwise.
