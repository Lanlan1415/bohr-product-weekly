#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- EXAMPLE ONLY end-to-end self-check on the toy formula
chain, plus negative tests.

Positive path: assemble (embeds the formula_check audit) -> validate must pass
on examples/minimal: 1 restored formula + 1 not_available formula.  The toy
case stays partial because its not_available gap is intentional.

Negative tests (each MUST be CAUGHT):
  1 unbalanced latex braces                          -> balance floor
  2 invented variable definition quote               -> verbatim floor
  3 reported_result off by an order of magnitude     -> recompute floor
  4 restored formula without --formulas-source        -> no reverse-engineering
  5 source_id absent from formula id attributes      -> exact XML index
  6 balanced but wrong fraction numerator            -> MathML structure floor
  7 computable formula missing recheck               -> mandatory recheck
  8 unsupported structure is unknown, never pass     -> fail-closed unknown
  9 id text appearing only outside an id attribute    -> no substring matching

Not an official case result. Usage:  python3 -I -B run_example.py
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
            return json.loads(out_path.read_text(encoding="utf-8"))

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
        # 6 balanced LaTeX, wrong fraction structure: no balance-only escape.
        fraction_payload = negative(
            "fraction-structure-wrong",
            lambda d: d["formulas"][0].update(
                latex="E_{\\mathrm{k}} = \\frac{2}{1}mv^{2}"),
            "规范化结构不一致")
        if fraction_payload["formula_audit"].get("structure_fail") != 1:
            failures.append("fraction fixture must record structure_fail=1")
        # 7 published numeric RHS makes this computable; recheck is mandatory.
        recheck_payload = negative(
            "missing-recheck-computable",
            lambda d: d["formulas"][0].pop("recheck"),
            "可计算公式缺 recheck")
        if recheck_payload["formula_audit"].get("rechecks") != 0:
            failures.append("missing-recheck fixture must not count a recheck")
        # 8 unsupported matrix structure is blocking unknown, never pass.
        unknown_payload = negative(
            "unsupported-structure-unknown",
            lambda d: d["formulas"][0].update(
                source_id="EQ-MATRIX",
                latex="\\begin{matrix}a&b\\\\c&d\\end{matrix}",
                vars=[{"symbol": "a", "definition_quote": "a is a matrix entry",
                       "unit": "1", "provenance": "defined_in_source", "note": ""}]),
            "unknown")
        unknown_check = unknown_payload["evidence_ledger"][0].get("structure_check") or {}
        if unknown_check.get("structure_verdict") != "unknown":
            failures.append("unsupported matrix structure must remain unknown")
        # A genuinely non-computable restored formula must explain the gap.
        availability_payload = negative(
            "missing-recheck-with-availability-note",
            lambda d: (d["formulas"][0].pop("recheck"),
                       d["formulas"][0].update(
                           availability_note="EXAMPLE ONLY: source gives no complete numeric inputs for an independent recomputation")),
            "未证明可计算")
        availability_entry = availability_payload["evidence_ledger"][0]
        if availability_entry.get("computability") != "unknown" \
                or not availability_entry.get("availability_note"):
            failures.append("non-computable fixture must retain unknown + availability_note")
        # 9 fake id must be caught even when injected as harmless XML text.
        text_id_payload = negative(
            "source-id-text-only",
            lambda d: d["formulas"][0].update(source_id="EQ-TEXT-ONLY"),
            "不是 source-formulas.xml 的 formula 节点 id")
        if text_id_payload["evidence_ledger"][0].get("source_id_found"):
            failures.append("text-only source id must not be marked found")

    # Structural positive/negative matrix, including limits and radicals.
    sys.path.insert(0, str(HERE))
    from mathml_structure import FormulaCatalog
    catalog = FormulaCatalog((EX / "source-formulas.xml.txt").read_text(encoding="utf-8"))
    structure_cases = [
        ("fraction", "EQ-3", r"E_{\mathrm{k}} = \frac{1}{2}mv^{2}", "pass"),
        ("fraction-swapped", "EQ-3", r"E_{\mathrm{k}} = \frac{2}{1}mv^{2}", "fail"),
        ("sqrt", "EQ-5", r"\sqrt{x}", "pass"),
        ("sqrt-missing-radical", "EQ-5", "x", "fail"),
        ("indexed-root", "EQ-8", r"\sqrt[3]{x}", "pass"),
        ("root-index-wrong", "EQ-8", r"\sqrt[2]{x}", "fail"),
        ("sub-sup", "EQ-6", r"x_{i}^{j}", "pass"),
        ("sub-sup-wrong", "EQ-6", r"x_{j}^{i}", "fail"),
        ("upper-lower-limit", "EQ-7", r"\sum_{i}^{n}x", "pass"),
        ("upper-lower-limit-wrong", "EQ-7", r"\sum_{n}^{i}x", "fail"),
        ("subscript", "EQ-9", r"x_{i}", "pass"),
        ("superscript", "EQ-10", r"x^{2}", "pass"),
        ("lower-limit", "EQ-11", r"\sum_{i}x", "pass"),
        ("upper-limit", "EQ-12", r"x^{2}", "fail"),
        ("greek", "EQ-13", r"\pi r^{2}", "pass"),
        ("greek-wrong", "EQ-13", r"p r^{2}", "fail"),
        ("simple-fraction", "EQ-14", r"\frac{a}{b}", "pass"),
        ("simple-fraction-wrong", "EQ-14", r"\frac{b}{a}", "fail"),
    ]
    for name, sid, latex, expected in structure_cases:
        got = catalog.compare(sid, latex)["structure_verdict"]
        print("[structure] %s %s (expected %s)" % (name, got, expected))
        if got != expected:
            failures.append("structure %s expected %s got %s" % (name, expected, got))

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
