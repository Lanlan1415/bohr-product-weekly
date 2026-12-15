#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy verdict chain, plus 6
negative tests.

Positive path: assemble (embeds the verdict_check audit) -> validate must
pass on examples/minimal: 4 claims -> 5 subclaims, every quote verbatim in
its cited source, stance-consistent verdicts, one honest
insufficient_evidence finding and one recorded conflict riding in
uncertainty with status=success.

Negative tests (each MUST be CAUGHT):
  1 "did not change" sentence delivered as supported  -> stance violation
  2 "in part" sentence upgraded to supported          -> should be partially_supported
  3 an invented quote                                  -> not verbatim in source
  4 compound claim collapsed to one subclaim           -> decomposition floor
  5 conflicting sources delivered as supported         -> qualified verdict required
  6 an input claim dropped entirely                    -> coverage floor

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
SRC = ["S1=" + str(EX / "source_A.txt"), "S2=" + str(EX / "source_B.txt")]


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, "-I"] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def assemble(work: Path, claims_obj: dict, out: Path) -> tuple[int, str]:
    f = work / "claims_tmp.json"
    f.write_text(json.dumps(claims_obj, ensure_ascii=False), encoding="utf-8")
    return run([str(HERE / "assemble_result.py"),
                "--case", str(EX / "case.json"),
                "--input-root", str(EX),
                "--claims", str(f),
                "--input-claims", str(EX / "claims-to-verify.json"),
                "--source"] + SRC +
               ["--work", str(work / "w"), "--output", str(out)])


def reasons(result_path: Path) -> list[str]:
    d = json.loads(result_path.read_text(encoding="utf-8"))
    return [str(u.get("reason") or "") for u in d.get("uncertainty", [])]


def main() -> int:
    failures: list[str] = []
    clean = json.loads((EX / "claims.json").read_text(encoding="utf-8"))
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
        if payload.get("status") != "success":
            failures.append("toy case should be success, got %s (%s)"
                            % (payload.get("status"), payload.get("status_reason")))
        va = payload.get("verdict_audit", {})
        if va.get("subclaims_total") != 5 or va.get("quotes_checked") != 5:
            failures.append("expected 5 subclaims / 5 quotes checked, got %s/%s"
                            % (va.get("subclaims_total"), va.get("quotes_checked")))
        if not any("insufficient_evidence" in r for r in reasons(result)):
            failures.append("honest insufficient_evidence finding missing from uncertainty")

        def negative(name: str, mutate, expect: str) -> None:
            dirty = copy.deepcopy(clean)
            mutate(dirty)
            out_path = work / ("r_%s.json" % name)
            assemble(work, dirty, out_path)
            hit = any(expect in r for r in reasons(out_path))
            print("[negative] %s %s" % (name, "CAUGHT" if hit else "MISSED"))
            if not hit:
                failures.append("%s not caught (expected %r in uncertainty)"
                                % (name, expect))

        # 1 "did not change" delivered as supported -> stance violation.
        negative("stance-negation",
                 lambda d: d["claims"][0]["subclaims"][1].update(verdict="supported"),
                 "立场违规")
        # 2 "in part" upgraded to supported -> partially_supported required.
        negative("partial-upgrade",
                 lambda d: d["claims"][1]["subclaims"][0].update(verdict="supported"),
                 "应为 partially_supported")
        # 3 invented quote -> verbatim floor.
        negative("invented-quote",
                 lambda d: d["claims"][0]["subclaims"][0].update(
                     quote="yield increased by 40 percent in every region"),
                 "逐字命中")
        # 4 compound claim collapsed -> decomposition floor.
        def collapse(d):
            d["claims"][0]["subclaims"] = [d["claims"][0]["subclaims"][0]]
        negative("compound-not-split", collapse, "须拆")
        # 5 conflicting sources delivered as supported -> qualified verdict.
        negative("conflict-unqualified",
                 lambda d: d["claims"][2]["subclaims"][0].update(verdict="supported"),
                 "限定判定")
        # 6 an input claim dropped -> coverage floor.
        def drop_c4(d):
            d["claims"] = [c for c in d["claims"] if c["claim_id"] != "C4"]
        negative("coverage-missing", drop_c4, "未被拆解")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
