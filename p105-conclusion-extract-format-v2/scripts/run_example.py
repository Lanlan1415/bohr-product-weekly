#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy extraction, plus negatives.

Positive path: assemble (embeds hedge_guard audit) -> validate must pass on
examples/minimal (hedged conclusion correctly marked, unreported field
honest, conditions quote-bound).

Negative tests: (1) upgrading the hedged conclusion to status=reported must
be CAUGHT; (2) an invented value_quote must be CAUGHT. Not an official case
result.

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


def assemble(work: Path, fields_obj: dict, out: Path) -> tuple[int, str]:
    fields_file = work / "fields_tmp.json"
    fields_file.write_text(json.dumps(fields_obj, ensure_ascii=False), encoding="utf-8")
    return run([str(HERE / "assemble_result.py"),
                "--case", str(EX / "case.json"),
                "--input-root", str(EX),
                "--source", str(EX / "source.txt"),
                "--fields", str(fields_file),
                "--work", str(work / "w"),
                "--output", str(out)])


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        result = work / "result.json"

        code, out = assemble(work, json.loads((EX / "fields.json").read_text(encoding="utf-8")), result)
        print("[assemble]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("assemble exit %d" % code)

        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)

        payload = json.loads(result.read_text(encoding="utf-8"))
        if payload.get("status") != "success":
            failures.append("toy case should be success, got %s (%s)"
                            % (payload.get("status"), payload.get("status_reason")))

        # Negative 1: hedged -> reported must be flagged.
        dirty = json.loads((EX / "fields.json").read_text(encoding="utf-8"))
        dirty["fields"][1]["status"] = "reported"
        code, out = assemble(work, dirty, work / "r_hedge.json")
        d = json.loads((work / "r_hedge.json").read_text(encoding="utf-8"))
        caught_hedge = any("hedges" in (u.get("reason") or "")
                           for u in d.get("uncertainty", []))
        print("[negative] hedge upgrade", "CAUGHT" if caught_hedge else "MISSED")
        if not caught_hedge:
            failures.append("hedge upgrade not caught")

        # Negative 2: invented quote must be flagged.
        dirty = json.loads((EX / "fields.json").read_text(encoding="utf-8"))
        dirty["fields"][0]["value_quote"] = "we recruited 500 participants across ten hospitals"
        code, out = assemble(work, dirty, work / "r_quote.json")
        d = json.loads((work / "r_quote.json").read_text(encoding="utf-8"))
        caught_quote = any("not found in source" in (u.get("reason") or "")
                           for u in d.get("uncertainty", []))
        print("[negative] invented quote", "CAUGHT" if caught_quote else "MISSED")
        if not caught_quote:
            failures.append("invented quote not caught")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
