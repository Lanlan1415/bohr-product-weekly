#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy formula chain, plus 5
negative tests.

Positive path: assemble (embeds the formula_check triple audit) -> validate
must pass on examples/minimal: 1 restored formula (balanced latex, every
symbol quote-bound with unit, recompute within tolerance) + 1 not_available
formula (honest missing branch riding in uncertainty, status=partial per the
organizer's controlled scope).

Negative tests (each MUST be CAUGHT):
  1 unbalanced latex braces ("...v^{2")                -> balance floor
  2 invented variable definition quote                  -> verbatim floor
  3 reported_result off by an order of magnitude        -> recompute floor
  4 restored formula without --formulas-source          -> no reverse-engineering
  5 source_id that does not exist in source-formulas.xml -> id must resolve

Not an official case result. Usage:  python3 run_example.py
Exit 0 only when every check is green.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EX = PKG / "examples" / "minimal"
PY = sys.executable or "python3"
FS = str(EX / "source-formulas.xml.txt")


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, "-I"] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def assemble(work: Path, formulas_obj: dict, out: Path,
             with_fs: bool = True) -> tuple[int, str]:
    f = work / "formulas_tmp.json"
    f.write_text(json.dumps(formulas_obj, ensure_ascii=False), encoding="utf-8")
    args = [str(HERE / "assemble_result.py"),
            "--case", str(EX / "case.json"),
            "--input-root", str(EX),
            "--formulas", str(f),
            "--source", str(EX / "publisher-source.xml.txt"),
            "--work", str(work / "w"), "--output", str(out)]
    if with_fs:
        args += ["--formulas-source", FS]
    return run(args)


def reasons(result_path: Path) -> list[str]:
    d = json.loads(result_path.read_text(encoding="utf-8"))
    return [str(u.get("reason") or "") for u in d.get("uncertainty", [])]


def main() -> int:
    failures: list[str] = []
    clean = json.loads((EX / "formulas.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        result = work / "result.json"

        code, out = assemble(work, copy.deepcopy(clean), result)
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
        fa = payload.get("formula_audit", {})
        # 受控范围：审计全绿但存在 not_available -> 诚实 partial（非缺陷）
        if payload.get("status") != "partial":
            failures.append("toy case should be honest partial (1 not_available), got %s (%s)"
                            % (payload.get("status"), payload.get("status_reason")))
        if fa.get("errors"):
            failures.append("clean toy should have 0 audit errors: %s" % fa.get("errors"))
        if fa.get("restored") != 1 or fa.get("not_available") != 1:
            failures.append("expected 1 restored + 1 not_available, got %s/%s"
                            % (fa.get("restored"), fa.get("not_available")))
        if fa.get("quotes_checked") != 5 or fa.get("rechecks") != 1:
            failures.append("expected 5 quotes checked / 1 recheck, got %s/%s"
                            % (fa.get("quotes_checked"), fa.get("rechecks")))
        if not any("not_available" in r for r in reasons(result)):
            failures.append("honest not_available finding missing from uncertainty")
        recheck = payload["evidence_ledger"][0].get("recheck") or {}
        if not recheck.get("pass"):
            failures.append("recheck chain should pass on the clean draft: %s" % recheck)

        def negative(name: str, mutate, expect: str, with_fs: bool = True) -> None:
            dirty = copy.deepcopy(clean)
            mutate(dirty)
            out_path = work / ("r_%s.json" % name)
            assemble(work, dirty, out_path, with_fs=with_fs)
            hit = any(expect in r for r in reasons(out_path))
            print("[negative] %s %s" % (name, "CAUGHT" if hit else "MISSED"))
            if not hit:
                failures.append("%s not caught (expected %r in uncertainty)"
                                % (name, expect))

        # 1 unbalanced latex -> balance floor.
        negative("brace-imbalance",
                 lambda d: d["formulas"][0].update(
                     latex="E_{\\mathrm{k}} = \\frac{1}{2}\\,m\\,v^{2"),
                 "不平衡")
        # 2 invented variable quote -> verbatim floor.
        negative("var-quote-invented",
                 lambda d: d["formulas"][0]["vars"][1].update(
                     definition_quote="m is the cart mass of 900 kilograms"),
                 "逐字命中")
        # 3 order-of-magnitude error -> recompute floor.
        negative("recompute-mismatch",
                 lambda d: d["formulas"][0]["recheck"].update(reported_result=90),
                 "复算不匹配")
        # 4 restored on the missing branch -> no reverse-engineering.
        negative("restored-on-missing-branch",
                 lambda d: None, "不得反推", with_fs=False)
        # 5 fake formula node id -> id must resolve in the supplied formula source.
        negative("fake-source-id",
                 lambda d: d["formulas"][0].update(source_id="EQ-99"),
                 "source_id")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
