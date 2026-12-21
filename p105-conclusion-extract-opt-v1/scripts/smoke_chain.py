#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EXAMPLE ONLY integration smoke: baseline legacy regression + new target gate."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def main():
    checks = []
    with tempfile.TemporaryDirectory(prefix="p105-chain-example-") as tmp:
        root = Path(tmp)
        source = root / "source.txt"
        source.write_text(
            "EXAMPLE ONLY. The trial enrolled 30 adults for four weeks.\n"
            "Treatment X may reduce the marker by 4 units versus standard care.\n"
            "Cost was not reported.\n"
            "The abstract reports 4 units; Table 1 reports 5 units for the same endpoint.\n",
            encoding="utf-8")
        targets = root / "target-fields.json"
        targets.write_text(json.dumps({"fields": [
            {"field_id": "sample"}, {"field_id": "effect"},
            {"field_id": "cost"}, {"field_id": "conflict"},
            {"field_id": "missing"}]}), encoding="utf-8")
        case = root / "case.json"
        case.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-chain",
            "output_contract": {"fields": ["fields", "evidence_ledger", "extraction_audit"]}}),
            encoding="utf-8")
        fields = root / "fields.json"
        fields.write_text(json.dumps({"fields": [
            {"field_id": "sample", "topic": "sample_size", "status": "reported",
             "value": "30 adults", "value_quote": "enrolled 30 adults",
             "conditions": [{"text": "adult trial", "quote": "trial enrolled 30 adults"}]},
            {"field_id": "effect", "topic": "conclusion_metric", "status": "hedged",
             "value": "may reduce marker by 4 units versus standard care",
             "value_quote": "may reduce the marker by 4 units versus standard care",
             "conditions": [{"text": "standard care", "quote": "versus standard care"}]},
            {"field_id": "cost", "topic": "cost", "status": "not_reported", "value": "",
             "value_quote": "", "conditions": [],
             "conditions_note": "EXAMPLE ONLY: searched abstract, Methods and Results."},
            {"field_id": "conflict", "topic": "effect", "status": "source_conflict", "value": None,
             "conflict_note": "EXAMPLE ONLY: abstract and table differ.",
             "conflicts": [
                 {"source_document_id": "P1", "paragraph_id": "A1", "quote": "abstract reports 4 units"},
                 {"source_document_id": "P1", "paragraph_id": "T1", "quote": "Table 1 reports 5 units"}]}
        ]}, ensure_ascii=False), encoding="utf-8")
        out = root / "result.json"
        proc = subprocess.run([sys.executable, "-I", str(HERE / "assemble_result.py"),
            "--case", str(case), "--input-root", str(root), "--source", str(source),
            "--fields", str(fields), "--work", str(root / "work"), "--output", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        payload = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        checks.append(("assembler integrates target gate", proc.returncode == 0
                       and payload.get("status") == "partial"
                       and any("missing: requested field is missing" in x.get("reason", "")
                               for x in payload.get("uncertainty", []))))
        proc = subprocess.run([sys.executable, "-I", str(HERE / "validate_result.py"),
            str(out), "--contract", str(PKG / "resources" / "output_contract.json"),
            "--case", str(case)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        checks.append(("partial artifact passes envelope contract", proc.returncode == 0))
        proc = subprocess.run([sys.executable, "-I", str(HERE / "run_example.py")],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        checks.append(("legacy example remains green", proc.returncode == 0 and "ALL PASSED" in proc.stdout))
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
    passed = sum(ok for _, ok in checks)
    print(json.dumps({"example_only": True, "passed": passed, "total": len(checks)}))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
