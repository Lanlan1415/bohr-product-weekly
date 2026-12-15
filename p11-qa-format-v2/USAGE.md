# evidence-qa — usage

## What it does
Answers every question in `/input/case.json` from the paragraph-numbered paper
in the same case, with a per-claim evidence ledger whose quotes are verified
verbatim against the cited paragraphs. Deliverable: `/app/output/result.json`.

## Commands (run inside the eval sandbox; `$SKILL` = install root)

```bash
# 1) you write /app/work/answers.json (one entry per question, see SKILL.md)
python3 -I $SKILL/scripts/assemble_result.py \
  --case /input/case.json --input-root /input \
  --answers /app/work/answers.json \
  --work /app/work --output /app/output/result.json

# 2) audit (fix and rerun 1-2 until clean)
python3 -I $SKILL/scripts/quote_audit.py \
  --case /input/case.json --result /app/output/result.json

# 3) delivery licence
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| assemble_result.py | result.json written (partial is valid) | — | case/args unreadable |
| quote_audit.py | clean | problems listed | case/args unreadable |
| validate_result.py | ok | violations listed | inputs unreadable |
| run_example.py | all checks green (incl. negative test) | any failure | — |

## Assumptions and limits
- Question list is read from `questions[]` (or `materials.questions`); answers
  beyond the declared list are kept but flagged.
- Paragraph index is harvested from `materials.paragraphs` / `paragraphs` /
  `sections` (list of `{id,text}` or id→text map); a flat markdown fallback
  splits on `Px:` / `[Px]` markers. If no index exists the audit says so and
  does not block.
- Quotes are compared after whitespace/punctuation normalisation only — wording
  changes are always flagged.
- No network, stdlib only, Python ≥ 3.8.

## Self-check
`python3 -I $SKILL/scripts/run_example.py` — toy case green + invented quote
caught.
