# claim-condition-extractor-opt-v1 — usage

## What it does
Extracts conclusions/metrics/conditions into a quote-verified field table.
Deliverable: /app/output/result.json (fields + evidence_ledger + audit).
The new `target_guard.py` checks target coverage, declared state/value/evidence
consistency, condition binding, and two-sided source-conflict locations. It
does not infer meaning or certify scientific correctness.

## Commands (eval sandbox; $SKILL = install root)
```bash
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# you write /app/work/fields.json (schema in SKILL.md)
python3 -I $SKILL/scripts/hedge_guard.py --source /app/work/source.txt --fields /app/work/fields.json --json /app/work/guard.json
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --source /app/work/source.txt --fields /app/work/fields.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# quote won't hit? nearest-position suggestions:
python3 -I $SKILL/scripts/note_check.py --source /app/work/source.txt --cards /app/work/fields.json --out /app/work/nc.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | text written | no text layer | usage |
| hedge_guard.py | clean (warnings allowed) | errors listed | usage |
| assemble_result.py | result.json written | — | case/args unreadable |
| validate_result.py | ok | violations | inputs unreadable |
| run_example.py | all green incl. 2 negatives | failure | — |
| target_guard.py | no structural target/status errors | errors listed | usage/inputs |
| regression_opt.py | 13 EXAMPLE ONLY checks green | failure | — |
| smoke_chain.py | 3 EXAMPLE ONLY integration checks green | failure | — |

## Assumptions and limits
- Quotes ≤80 chars, verified exact/ws (nfc = weak → rework).
- Hedge markers (en+zh list in hedge_guard.py) detected in the quote's
  sentence; neighbouring-sentence hedges → warning only.
- not_reported entries need a search note; they do not downgrade status.
- source_conflict needs conflict_note plus both exact quotes at two distinct
  source locations; the checker does not decide which side is scientifically right.
- reported/hedged still require value_quote/evidence; quote matching is not
  semantic validation, endpoint validation, causal validation, or a score.
- No network, stdlib only, Python ≥ 3.10 (3.14.2 tested).

## Self-check
```bash
python3 -I $SKILL/scripts/run_example.py
python3 -I $SKILL/scripts/regression_opt.py
python3 -I $SKILL/scripts/smoke_chain.py
```
