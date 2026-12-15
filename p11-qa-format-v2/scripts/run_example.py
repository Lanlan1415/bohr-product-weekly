#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy case, plus a negative test.

Positive path: assemble -> audit -> validate must all pass on
examples/minimal (a six-paragraph toy paper, three questions).

Negative test: one evidence quote is swapped for an invented sentence; the
quote audit MUST flag it (exit 1) -- proving the ledger actually catches
hallucinated citations. Not an official case result.

Usage:  python3 run_example.py
Exit 0 only when every check is green.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EX = PKG / "examples" / "minimal"
PY = sys.executable or "python3"


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, "-I"] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        result = work / "result.json"

        code, out = run([str(HERE / "assemble_result.py"),
                         "--case", str(EX / "case.json"),
                         "--input-root", str(EX),
                         "--answers", str(EX / "answers.json"),
                         "--work", str(work / "work"),
                         "--output", str(result)])
        print("[assemble]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("assemble exit %d" % code)

        code, out = run([str(HERE / "quote_audit.py"),
                         "--case", str(EX / "case.json"),
                         "--result", str(result)])
        print("[audit]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("quote_audit flagged the clean example: exit %d" % code)

        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)

        payload = json.loads(result.read_text(encoding="utf-8"))
        if payload.get("status") != "success":
            failures.append("toy case should be success, got %s" % payload.get("status"))

        # Negative test: an invented quote must be caught.
        dirty = json.loads((EX / "answers.json").read_text(encoding="utf-8"))
        dirty["answers"][0]["claims"][0]["evidence"][0]["quote"] = \
            "RecogNet reaches 99.9 percent accuracy on every benchmark ever published"
        dirty_result = json.loads(result.read_text(encoding="utf-8"))
        dirty_result["answers"] = dirty["answers"]
        dirty_path = work / "result_dirty.json"
        dirty_path.write_text(json.dumps(dirty_result, ensure_ascii=False), encoding="utf-8")
        code, out = run([str(HERE / "quote_audit.py"),
                         "--case", str(EX / "case.json"),
                         "--result", str(dirty_path)])
        caught = code == 1
        print("[negative] invented quote", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("quote_audit failed to catch an invented quote")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
