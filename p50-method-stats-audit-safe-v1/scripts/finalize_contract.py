"""Optional, non-default postprocessing of an existing secrun result.json.

This module never imports or invokes an audit engine. It only assembles the
three nullable output-contract sections from findings already present in the
input. Original fields, finding order and objects, status, grade, severity
counts and limits are left untouched. Existing non-null contract sections are
left untouched, making repeated runs idempotent.

Usage (manual only; not part of the default workflow):
    python -B scripts/finalize_contract.py RESULT.json
    python -B scripts/finalize_contract.py RESULT.json --output FINAL.json

Exit codes: 0 = assembled (including an already finalized input), 2 =
structured degradation for unreadable/malformed/incomplete input. The engine's
own exit code is not interpreted or reproduced.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile
from pathlib import Path

SECTIONS = ("audit_report", "evidence_and_boundaries", "result_status")
METADATA = "_contract_finalization"


def _text(value):
    return value if isinstance(value, str) else str(value)


def _finding_parts(finding):
    """Read a finding without changing its severity or inferring new rules."""
    if isinstance(finding, dict):
        rule = finding.get("rule")
        severity = finding.get("severity")
        message = finding.get("message")
        return rule, severity, message
    return None, None, finding


def _empty_audit(errors):
    return [{"finalization_status": "degraded", "errors": list(errors),
             "finding_count": 0}]


def _empty_evidence(errors):
    return {"manuscript_quotes": [], "field_evidence": [],
            "pending_review": [], "errors": list(errors),
             "boundary": "No engine finding supplied evidence; no quote or locator was invented."}


def _empty_status(errors):
    return {"engine_status": None, "pass": [], "problems": [],
            "pending": list(errors), "not_checked": [],
            "boundary": "No findings were available; no pass or defect claim was inferred."}


def finalize_result(data):
    """Return (result, errors). Mutate only a deep copy of the input."""
    errors = []
    if not isinstance(data, dict):
        errors.append("input JSON root is not an object; no original fields were available")
        result = {"_note": "EXAMPLE ONLY: structured degradation of an invalid engine result."}
        result.update({key: None for key in SECTIONS})
        result[METADATA] = {"tool": "finalize_contract", "version": 1,
                            "mode": "optional_postprocessing", "errors": errors}
        result["audit_report"] = _empty_audit(errors)
        result["evidence_and_boundaries"] = _empty_evidence(errors)
        result["result_status"] = _empty_status(errors)
        return result, errors

    result = copy.deepcopy(data)
    findings = result.get("findings")
    if "findings" not in result:
        errors.append("required field 'findings' is missing")
        findings = None
    elif not isinstance(findings, list):
        errors.append("field 'findings' is not a list; it was preserved without reinterpretation")
        findings = None

    # Keep an earlier degradation record stable on repeated runs.
    previous = result.get(METADATA)
    prior_errors = previous.get("errors", []) if isinstance(previous, dict) else []
    for error in prior_errors:
        if isinstance(error, str) and error not in errors:
            errors.append(error)

    audit = _empty_audit(errors)
    evidence = {"manuscript_quotes": [], "field_evidence": [],
                "pending_review": [], "errors": list(errors),
                "boundary": "Evidence is copied only from finding fields; no manuscript quote is invented."}
    status = {"engine_status": result.get("status"), "pass": [], "problems": [],
              "pending": list(result.get("limits", [])) if isinstance(result.get("limits"), list) else [],
              "not_checked": [], "finding_count": 0,
              "boundary": "Problem states mirror existing findings only; no severity is recomputed."}

    if isinstance(findings, list):
        status["finding_count"] = len(findings)
        if not findings:
            audit = [{"finalization_status": "no_findings", "errors": list(errors),
                      "finding_count": 0}]
        for index, finding in enumerate(findings):
            rule, severity, message = _finding_parts(finding)
            item = {"index": index, "rule": rule, "severity": severity,
                    "message": message}
            if isinstance(finding, dict):
                # A verbatim nested copy provides all extra locators/basis fields.
                item["finding"] = copy.deepcopy(finding)
                for key, value in finding.items():
                    if key in {"rule", "severity", "message"}:
                        continue
                    evidence["field_evidence"].append(
                        {"finding_index": index, "rule": rule, "field": key, "value": copy.deepcopy(value)})
                    if key in {"quote", "manuscript_quote"} and isinstance(value, str) and value.strip():
                        evidence["manuscript_quotes"].append(
                            {"finding_index": index, "rule": rule,
                             "locator": finding.get("location", finding.get("locator", "not supplied")),
                             "quote": value})
                    if key in {"location", "locator", "field"}:
                        evidence["field_evidence"].append(
                            {"finding_index": index, "rule": rule, "field": key, "value": copy.deepcopy(value)})
                if rule is None:
                    errors.append(f"finding[{index}] has no string 'rule'; original finding is preserved")
            elif not isinstance(finding, (str, int, float, bool)) and finding is not None:
                errors.append(f"finding[{index}] is not an object or scalar; original finding is preserved")
            problem = {"index": index, "rule": rule, "severity": severity, "state": "problem"}
            status["problems"].append(problem)
            audit.append(item)

    for key, value in zip(SECTIONS, (audit, evidence, status)):
        if result.get(key) is None:
            result[key] = value

    if errors:
        result[METADATA] = {"tool": "finalize_contract", "version": 1,
                            "mode": "optional_postprocessing", "errors": errors}
    return result, errors


def _write_json(path, result):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=str(path.parent), prefix=".finalize-",
                                         suffix=".tmp", delete=False) as handle:
            temporary = handle.name
            handle.write(text)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", help="existing engine result.json (read only)")
    parser.add_argument("--output", "-o", help="write finalized JSON here instead of stdout")
    args = parser.parse_args(argv)
    try:
        raw = Path(args.input).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        result, errors = finalize_result(None)
        result[METADATA]["errors"].append(f"input is not readable UTF-8 JSON: {exc}")
        result["audit_report"][0]["errors"] = list(result[METADATA]["errors"])
        result["evidence_and_boundaries"]["errors"] = list(result[METADATA]["errors"])
        result["result_status"]["pending"] = list(result[METADATA]["errors"])
    else:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            result, errors = finalize_result(None)
            message = f"input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}"
            result[METADATA]["errors"].append(message)
            result["audit_report"][0]["errors"] = list(result[METADATA]["errors"])
            result["evidence_and_boundaries"]["errors"] = list(result[METADATA]["errors"])
            result["result_status"]["pending"] = list(result[METADATA]["errors"])
        else:
            result, errors = finalize_result(data)
    try:
        if args.output:
            _write_json(args.output, result)
        else:
            sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    except (OSError, TypeError, ValueError) as exc:
        sys.stdout.write(json.dumps({"finalization_status": "degraded",
                                     "error": f"could not write finalized JSON: {exc}"},
                                    ensure_ascii=False, indent=2) + "\n")
        return 2
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
