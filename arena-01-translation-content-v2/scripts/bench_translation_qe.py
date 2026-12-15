#!/usr/bin/env python3
"""Bench + hostile probes for translation_qe.py; all text is synthetic."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
SPEC = importlib.util.spec_from_file_location("translation_qe", HERE.with_name("translation_qe.py"))
QE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QE)


def pair(src, tgt, p=1, s=1):
    return "[P%03d-S%02d] [p.1] %s || %s" % (p, s, src, tgt)


def codes(report):
    return {f["code"] for f in report["error_spans"]}


def main():
    rows = []

    def check(name, src, tgt, required=(), forbidden=(), expected_status=None):
        report = QE.audit(pair(src, tgt))
        got = codes(report)
        missing = set(required) - got
        spurious = got & set(forbidden)
        status = expected_status or ("review" if required else "clean")
        ok = not missing and not spurious and report["status"] == status
        rows.append({"name": name, "pass": ok, "required": list(required),
                     "missing": sorted(missing), "spurious": sorted(spurious),
                     "fired": sorted(got), "status": report["status"]})
        print(("PASS" if ok else "FAIL") + " " + name + " " + json.dumps(sorted(got), ensure_ascii=False))

    check("clean_en_zh_logic_numbers",
          "Although the coating improved activity by only three-fold at 90 C under test conditions, "
          "it did not outperform control [2-4].",
          "尽管该涂层在测试条件下于 90 C 仅使活性提高 3 倍，但没有超过对照 [2-4]。")
    check("clean_formula_citation_eq",
          "Eq. (2) gives $E=mc^2$ at 3.37 eV [12], approximately as reported.",
          "式（2）给出 $E=mc^2$，在 3.37 eV 时约如文献 [12] 所述。")
    check("clean_cn_en_limits_and_relation",
          "误差不超过 0.5 eV，且结果可能只是相关，并非因果。",
          "The error was at most 0.5 eV, and the result may only be correlational, not causal.")
    check("upper_bound_does_not_require_double_negation",
          "No more than 5 samples were used.", "最多使用 5 个样品。")
    check("not_exceed_matches_chinese_upper_bound",
          "The error did not exceed 0.5 eV.", "误差未超过 0.5 eV。")
    check("number_missing", "The gap was 3.37 eV.", "带隙是多少未知。", ["number_missing"])
    check("number_added", "The gap was 3.37 eV.", "带隙为 5.0 eV。", ["number_added"])
    check("english_word_number_bridge", "Activity increased three-fold.", "活性提高了 3 倍。")
    check("chinese_word_number_bridge", "活性提高了三倍。", "Activity increased 3-fold.")
    check("unit_missing", "The gap was 3.37 eV.", "带隙为 3.37。", ["unit_concept_missing"])
    check("citation_mismatch", "Prior work [2-4] reported this.", "先前工作 [5] 报告了这一点。",
          ["citation_mismatch"])
    check("equation_label_mismatch", "Eq. (2) describes this.", "式（3）描述了这一点。",
          ["equation_label_mismatch"])
    check("formula_missing", "The relation is $E=mc^2$.", "该关系无法显示。",
          ["protected_literal_missing"])
    check("negation_lost", "The treatment did not improve activity.", "该处理提高了活性。",
          ["negation_lost"], expected_status="clean")
    check("negation_added", "The treatment improved activity.", "该处理未提高活性。",
          ["negation_added"], expected_status="clean")
    check("exclusive_scope_lost", "Only the annealed sample improved.", "退火样品提高了。",
          ["exclusive_limit_lost"], expected_status="clean")
    check("upper_limit_lost", "The error was at most 0.5 eV.", "误差为 0.5 eV。",
          ["upper_limit_lost"], expected_status="clean")
    check("lower_limit_lost", "At least 6 samples were tested.", "测试了 6 个样品。",
          ["lower_limit_lost"], expected_status="clean")
    check("approximation_lost", "Approximately 12 samples were tested.", "测试了 12 个样品。",
          ["approximation_lost"], expected_status="clean")
    check("condition_lost", "Under UV conditions, activity increased.", "活性提高了。",
          ["condition_lost"], expected_status="clean")
    check("hedge_lost", "The result may indicate a change.", "结果显示了变化。",
          ["hedge_lost"], expected_status="clean")
    check("concession_lost", "Although noisy, the result held.", "结果成立。",
          ["concession_lost"], expected_status="clean")
    check("causation_strengthened", "Activity was associated with coating thickness.",
          "涂层厚度导致活性变化。", ["correlation_lost", "causation_strengthened"],
          expected_status="clean")
    check("proof_strengthened", "The data may support the model.", "数据证明了该模型。",
          ["hedge_lost", "certainty_strengthened"], expected_status="clean")
    check("unsure_is_explicit_not_silent", "The charge density was 2 C.",
          "电荷密度为 2 C [UNSURE: C 可能指库仑或浓度单位]。", [], expected_status="clean")
    check("not_translated_is_explicit", "$\\int_0^1 x dx = 0.5$",
          "[NOT_TRANSLATED: 图片型公式，公式编号另核]", [], expected_status="clean")

    # Source quote integrity uses the original paragraph, not only a claimed ID.
    anchored = pair("The gap was 3.37 eV.", "带隙为 3.37 eV。")
    report = QE.audit(anchored, "[P001] A different sentence.")
    ok = "source_quote_mismatch" in codes(report)
    rows.append({"name": "source_quote_mismatch", "pass": ok, "fired": sorted(codes(report))})
    print(("PASS" if ok else "FAIL") + " source_quote_mismatch")

    # CLI malformed-input refusal, deterministic reruns and no traceback.
    with tempfile.TemporaryDirectory(prefix="translation_qe_bench_") as tmp:
        tmp = Path(tmp)
        good = tmp / "pairs.txt"
        good.write_text(pair("The gap was 3.37 eV.", "带隙为 3.37 eV。"), encoding="utf-8")
        bad = tmp / "bad.txt"
        bad.write_text("[P001-S01] malformed ||", encoding="utf-8")
        output1, output2 = tmp / "one.json", tmp / "two.json"
        command = [sys.executable, "-I", str(HERE.with_name("translation_qe.py"))]
        runs = [subprocess.run(command + ["--anchors", str(good), "--json", str(out)],
                               capture_output=True, text=True) for out in (output1, output2)]
        deterministic = all(r.returncode == 0 for r in runs) and output1.read_bytes() == output2.read_bytes()
        hostile = subprocess.run(command + ["--anchors", str(bad), "--json", str(tmp / "bad.json")],
                                 capture_output=True, text=True)
        structured = hostile.returncode == 1 and (tmp / "bad.json").exists() and not hostile.stderr
        missing = subprocess.run(command + ["--anchors", str(tmp / "missing"), "--json", str(tmp / "missing.json")],
                                 capture_output=True, text=True)
        refusal = missing.returncode == 1 and json.loads((tmp / "missing.json").read_text(
            encoding="utf-8"))["status"] == "undetermined" and "Traceback" not in missing.stderr

        # The pre-existing glossary audit now enforces the locked target per
        # aligned paragraph, not merely once somewhere in the whole document.
        glossary = tmp / "glossary.tsv"
        source = tmp / "source_paras.md"
        aligned_ok = tmp / "aligned_ok.md"
        aligned_drift = tmp / "aligned_drift.md"
        glossary.write_text("band gap = 带隙\n", encoding="utf-8")
        source.write_text("[P001] Band gap of Film A\n[P002] The band gap changed.\n",
                          encoding="utf-8")
        aligned_ok.write_text("[P001] 薄膜 A 的带隙\n[P002] 带隙发生变化。\n", encoding="utf-8")
        aligned_drift.write_text("[P001] 薄膜 A 的带隙\n[P002] 能隙发生变化。\n", encoding="utf-8")
        term_cmd = [sys.executable, "-I", str(HERE.with_name("term_consistency.py")),
                    "--glossary", str(glossary), "--source", str(source)]
        term_ok = subprocess.run(term_cmd + ["--translation", str(aligned_ok)],
                                 capture_output=True, text=True)
        term_bad = subprocess.run(term_cmd + ["--translation", str(aligned_drift)],
                                  capture_output=True, text=True)
        per_paragraph = term_ok.returncode == 0 and term_bad.returncode == 1 and \
            "逐段术语锁定" in term_bad.stdout

        for name, ok in (("deterministic_cli", deterministic), ("malformed_structured_review", structured),
                         ("missing_input_structured_refusal", refusal),
                         ("per_paragraph_glossary_lock", per_paragraph)):
            rows.append({"name": name, "pass": ok})
            print(("PASS" if ok else "FAIL") + " " + name)

    passed = sum(bool(r["pass"]) for r in rows)
    print("%d/%d pass" % (passed, len(rows)))
    print(json.dumps({"passed": passed, "of": len(rows), "scenarios": rows},
                     ensure_ascii=False, sort_keys=True))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
