# Usage — methods-from-config

Formal mapping: `product-arena-05-64faa4a2`（写作09｜方法与实验章节写作）.
The December package root is `p3work/stage/p09-methods-writing-dec-fill-v1/`. It derives from the
tested `p09-methods-writing` export. The historical 63063 bundle is not locally available; this is
a reproducible stable-baseline recovery, not a claim to reproduce that bundle or its score.

## Primary command

The Agent writes an editable chapter from the supplied records; the engine does deterministic
extraction and auditing, not scientific invention.

```bash
SKILL="${SKILL:-/skills/weekly-skill}"
python3 -I "$SKILL/scripts/methodflow.py" \
  --case /input/case.json --input-root /input \
  --prose /app/work/methods.md \
  --work /app/work --out /app/output
```

Add `--spec /app/work/method-spec.json` only when that file exists and `coverage_overrides` records
a sourced, case-specific `not_applicable` decision. The primary command intentionally omits it so an
absent optional file cannot abort execution. Do not use `&&` between audit and validation: exits
`3`, `4` and `5` are expected partial/refusal signals. Validate the structured result separately:

```bash
SKILL="${SKILL:-/skills/weekly-skill}"
python3 -I "$SKILL/scripts/validate_result.py" /app/output/result.json \
  --contract "$SKILL/resources/output_contract.json" --case /input/case.json
```

Exit codes are `0` success, `3` partial with named gaps, `4` partial with unsupported numbers or
parameter conflicts, and `5` structured refusal/undetermined. Inspect `coverage.json`,
`gap_analysis.json`, `parameter_table.json`, `evidence_map.json`, and `methods.md` alongside
`result.json`. Every rerun replaces these files wholesale.

## Recovery behavior

If prose is absent, unreadable or empty, the engine writes a source-located methods/settings draft
to the selected path or `methods-recovery.md`, and always includes it in output `methods.md` and
`result.json`. The draft remains `partial` (exit `3`) with `methods.prose_missing` and explicit
`TODO-confirm(author)` markers. A work-directory SHA-256 marker prevents an unchanged recovery
draft from being mistaken for authored prose on the next run. If `output/methods.md` itself cannot
be written, the JSON result is retained and the failure is recorded as a limit. A `RuntimeError`
at the processing boundary becomes structured refusal (exit `5`) without a traceback.

The 139505 and 173775 receipts contain only `Standalone evaluation failed: RuntimeError` and no stack
trace. Attempt 173775 was verified to package the v1 scripts, but the failure occurred before any
structured run receipt. The server-side root cause is therefore unconfirmed. In v2, refusal persistence
is contained when the output path is unusable (exit 5, `wrote=false`, no traceback), and the validator
rejects a non-object contract cleanly. These are minimal fixes for locally reproduced defects, not proof
of the platform root cause or a guarantee of a December score.

## Optional numeric-only check

```bash
SKILL="${SKILL:-/skills/weekly-skill}"
python3 -I "$SKILL/scripts/numeric_consistency.py" \
  --prose /app/work/methods.md --table /app/output/result.json
```

Exit 0 means supported, 1 means unsupported/unit mismatch, 3 means unreadable input. The primary
pipeline also checks actual protocol/log excerpts, not only the parameter table.

## Tests

```bash
SKILL="${SKILL:-/skills/weekly-skill}"
python3 -B -I "$SKILL/scripts/bench_methodflow.py"
python3 -B -I "$SKILL/scripts/run_example.py"
```

The fixtures are synthetic examples, not official cases. The suite retains all 17 previous checks and
adds two CLI regressions (19 total): unusable-output refusal containment and non-object-contract
validation. `assemble_result.py` remains a historical
compatibility script; its shallow nested-JSON/contract handling is not used by the primary workflow.
See `SKILL.md` for the complete field contract, 13 coverage categories, output precedence, failure
handling, and limits.
