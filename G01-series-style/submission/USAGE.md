# series-style-bind — usage

## What it does
Unifies a series of scientific figures under one style-token library, with a
machine-audited asset ledger. Deliverable: editable SVG per figure + reusable
style_tokens.json + asset_map.json + result.json.

## Commands (eval sandbox; $SKILL = install root)
```bash
# 1) you write: source_inventory.json, style_tokens.json, asset_map.json, figures.json
# 2) render
python3 -I $SKILL/scripts/svg_series.py --tokens /app/work/style_tokens.json \
  --figures /app/work/figures.json --assets /app/work/asset_map.json --out-dir /app/output
# 3) audit (fix and re-render until clean, max 3 rounds)
python3 -I $SKILL/scripts/style_audit.py --out-dir /app/output \
  --tokens /app/work/style_tokens.json --assets /app/work/asset_map.json \
  --inventory /app/work/source_inventory.json --json /app/output/style_audit.json
# 4) assemble + licence
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --out-dir /app/output --tokens /app/work/style_tokens.json \
  --assets /app/work/asset_map.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| svg_series.py | figures written | — | spec/token errors listed |
| style_audit.py | clean | violations | inputs unreadable |
| assemble_result.py | result.json written | — | case missing |
| validate_result.py | ok | violations | inputs unreadable |
| run_example.py | all green incl. 3 negatives | failure | — |

## Assumptions and limits
- Renderer emits SVG only (deterministic, editable, text-as-text). PNG/PDF
  previews are produced by the environment's render tool from the SVG; if
  unavailable, record export_unavailable and keep the SVG (honest partial).
- Tokens are the only allowed style source: raw hex in figures.json is
  rejected at render time; off-token values in delivered SVGs are caught by
  the audit (A1).
- Asset counts: count_required is the per-series total across all figures.
- Content preservation: every source entity label must re-appear verbatim
  (A4); new entities may only come from the case object descriptions.
- No network, stdlib only, Python >= 3.8.

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
