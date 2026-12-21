#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EXAMPLE ONLY regression for the added deterministic target/status gate.

Every input below is synthetic.  This script does not read official cases,
hidden answers, leaderboards, or expected scientific values.  A quote match
is never treated as semantic or scientific correctness.

Usage: python -I scripts/regression_opt.py [--report FILE]
Exit 0 only when all checks pass.
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from target_guard import audit_targets

SOURCE = (
    "EXAMPLE ONLY. The pilot study enrolled 40 adults for eight weeks. "
    "Arm A used 10 mg daily; arm B used placebo.\n"
    "The intervention may improve the marker by 2 units relative to placebo.\n"
    "Energy intake was not measured in this cohort.\n"
    "The abstract reports 2 units; the results table reports 3 units for the same endpoint.\n"
    "Calibration was reviewed manually."
)
TARGETS = {"fields": [
    {"field_id": "sample_size", "field_type": "metric"},
    {"field_id": "effect", "field_type": "metric"},
    {"field_id": "energy", "field_type": "metric"},
    {"field_id": "conflict", "field_type": "metric"},
    {"field_id": "calibration", "field_type": "data"},
]}
BASE = {"fields": [
    {"field_id": "sample_size", "status": "reported", "value": "40 adults",
     "value_quote": "enrolled 40 adults", "conditions": [
         {"text": "adult pilot cohort", "quote": "pilot study enrolled 40 adults"}],
     "conditions_note": ""},
    {"field_id": "effect", "status": "hedged",
     "value": "may improve marker by 2 units relative to placebo",
     "value_quote": "may improve the marker by 2 units relative to placebo",
     "conditions": [{"text": "placebo comparator", "quote": "relative to placebo"}],
     "conditions_note": ""},
    {"field_id": "energy", "status": "not_reported", "value": "",
     "value_quote": "", "conditions": [],
     "conditions_note": "EXAMPLE ONLY: searched Methods and Results; not measured."},
    {"field_id": "conflict", "status": "source_conflict", "value": None,
     "conflict_note": "EXAMPLE ONLY: abstract and results table disagree.",
     "conflicts": [
         {"source_document_id": "P1", "paragraph_id": "A1",
          "quote": "abstract reports 2 units"},
         {"source_document_id": "P1", "paragraph_id": "T1",
          "quote": "results table reports 3 units"}]},
    {"field_id": "calibration", "status": "extraction_failed", "value": None,
     "failure_note": "EXAMPLE ONLY: supplied text lacks a machine-readable calibration value."},
]}


def reasons(report):
    return "\n".join(report["errors"])


def run_audit(fields, targets=TARGETS):
    return audit_targets(SOURCE, fields, targets)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="")
    args = parser.parse_args()
    rows = []

    def check(name, condition, detail=""):
        rows.append({"name": name, "pass": bool(condition), "detail": detail})
        print(("PASS " if condition else "FAIL ") + name)

    clean = run_audit(copy.deepcopy(BASE["fields"]))
    check("EXAMPLE ONLY clean synthetic draft", not clean["errors"], reasons(clean))

    missing = copy.deepcopy(BASE["fields"])
    missing.pop()
    report = run_audit(missing)
    check("missing requested field", "calibration: requested field is missing" in reasons(report), reasons(report))

    duplicate = copy.deepcopy(BASE["fields"])
    duplicate.append(copy.deepcopy(duplicate[0]))
    report = run_audit(duplicate)
    check("duplicate field id", "duplicate field_id" in reasons(report), reasons(report))

    contradiction = copy.deepcopy(BASE["fields"])
    contradiction[2]["value"] = "15 kcal"
    report = run_audit(contradiction)
    check("not_reported with value", "not_reported cannot carry a value/scalar" in reasons(report), reasons(report))

    conflict_bad = copy.deepcopy(BASE["fields"])
    conflict_bad[3]["conflicts"] = [copy.deepcopy(BASE["fields"][3]["conflicts"][0])]
    report = run_audit(conflict_bad)
    check("one-sided conflict", "quotes from both sides" in reasons(report), reasons(report))

    conflict_same = copy.deepcopy(BASE["fields"])
    conflict_same[3]["conflicts"][1]["paragraph_id"] = "A1"
    report = run_audit(conflict_same)
    check("same-location conflict", "two distinct source locations" in reasons(report), reasons(report))

    conflict_quote = copy.deepcopy(BASE["fields"])
    conflict_quote[3]["conflicts"][1]["quote"] = "results table reports 99 units"
    report = run_audit(conflict_quote)
    check("wrong conflict quote", "conflict side 2 quote not found in source" in reasons(report), reasons(report))

    component_bad = copy.deepcopy(BASE["fields"])
    component_bad[0]["experimental_condition"] = {
        "status": "reported", "summary": "", "evidence": []}
    report = run_audit(component_bad)
    check("condition reported but empty", "reported but has no value/summary" in reasons(report), reasons(report))

    component_gap = copy.deepcopy(BASE["fields"])
    component_gap[0]["experimental_condition"] = {
        "status": "not_reported", "summary": "10 mg daily", "search_note": ""}
    report = run_audit(component_gap)
    check("condition state contradiction", "not_reported needs search_note" in reasons(report), reasons(report))

    condition_unbound = copy.deepcopy(BASE["fields"])
    condition_unbound[0].pop("conditions")
    condition_unbound[0]["conditions_note"] = ""
    report = run_audit(condition_unbound)
    check("condition binding absent", "no conditions quoted" in reasons(report), reasons(report))

    wrong_quote = copy.deepcopy(BASE["fields"])
    wrong_quote[0]["value_quote"] = "enrolled 400 adults"
    # The existing hedge_guard is the primary value-quote authority; assert
    # the new gate does not claim to replace it.
    report = run_audit(wrong_quote)
    check("value quote remains hedge_guard responsibility", not report["errors"], reasons(report))

    # Integration: assembler must downgrade to partial for the new findings.
    with tempfile.TemporaryDirectory(prefix="p105-opt-example-") as tmp:
        root = Path(tmp)
        source = root / "source.txt"
        fields = root / "fields.json"
        targets = root / "target-fields.json"
        case = root / "case.json"
        out = root / "result.json"
        source.write_text(SOURCE, encoding="utf-8")
        fields.write_text(json.dumps(missing, ensure_ascii=False), encoding="utf-8")
        targets.write_text(json.dumps(TARGETS, ensure_ascii=False), encoding="utf-8")
        case.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-opt",
                         "output_contract": {"fields": ["fields", "evidence_ledger", "extraction_audit"]}}),
                        encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", str(HERE / "assemble_result.py"),
            "--case", str(case), "--input-root", str(root), "--source", str(source),
            "--fields", str(fields), "--work", str(root / "work"), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        payload = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        check("assembler partial on missing target",
              proc.returncode == 0 and payload.get("status") == "partial"
              and any("requested field is missing" in x.get("reason", "")
                      for x in payload.get("uncertainty", [])), proc.stdout + proc.stderr)

        bad_quote = copy.deepcopy(BASE["fields"])
        bad_quote[0]["value_quote"] = "enrolled 400 adults"
        fields.write_text(json.dumps(bad_quote, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", str(HERE / "assemble_result.py"),
            "--case", str(case), "--input-root", str(root), "--source", str(source),
            "--fields", str(fields), "--work", str(root / "work"), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        payload = json.loads(out.read_text(encoding="utf-8"))
        check("assembler partial on wrong value quote",
              payload.get("status") == "partial"
              and any("value_quote not found in source" in x.get("reason", "")
                      for x in payload.get("uncertainty", [])), proc.stdout + proc.stderr)

    passed = sum(row["pass"] for row in rows)
    result = {"suite": "EXAMPLE ONLY target/status regression",
              "passed": passed, "total": len(rows), "failed": len(rows) - passed,
              "note": "Synthetic checks only; quote pass is not scientific correctness.",
              "checks": rows}
    if args.report:
        path = Path(args.report)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("passed", "total", "failed")}))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
