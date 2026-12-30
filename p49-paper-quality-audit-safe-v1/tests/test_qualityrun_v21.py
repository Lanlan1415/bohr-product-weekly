"""Regression tests for source-bound audit defects fixed in v2.1.

Run: python -I -m unittest discover -s tests -v
Fixtures are synthetic local tests, not official challenge cases or answers.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import qualityrun as Q  # noqa: E402
import secrun  # noqa: E402
import bench_quality as B  # noqa: E402
ASSESSMENTS, BASE, assessment, d = B.ASSESSMENTS, B.BASE, B.assessment, B.d


class QualityrunV21Tests(unittest.TestCase):
    def audit(self, spec):
        return Q.audit(spec)

    def rules(self, result):
        return [f["rule"] for f in result["findings"]]

    def test_latex_section_headings_are_recognized(self):
        text = BASE["manuscript_text"]
        for title in ("Introduction", "Methods", "Results", "Discussion", "Conclusion"):
            import re
            text = re.sub(rf"(?m)^\d {title}$", rf"\\section{{{title}}}", text)
        result = self.audit(d(manuscript_text=text))
        self.assertNotIn("pqa.full_article_sections_missing", self.rules(result))
        self.assertEqual(result["status"], "clean")

    def test_markdown_section_headings_are_recognized(self):
        text = BASE["manuscript_text"]
        for title in ("Introduction", "Methods", "Results", "Discussion", "Conclusion"):
            import re
            text = re.sub(rf"(?m)^\d {title}$", rf"## {title}", text)
        result = self.audit(d(manuscript_text=text))
        self.assertNotIn("pqa.full_article_sections_missing", self.rules(result))

    def test_results_continuation_remains_body_text(self):
        result = self.audit(d(manuscript_text=BASE["manuscript_text"].replace(
            "3 Results\n", "Results continuation\n", 1)))
        self.assertIn("pqa.full_article_sections_missing", self.rules(result))

    def test_invalid_rating_is_process_gap_not_clean(self):
        result = self.audit(d(quality_assessments=assessment("design", rating="excellent")))
        self.assertIn("pqa.invalid_review_schema", self.rules(result))
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["overall_assessment"]["grade"], "review_incomplete")
        self.assertEqual(result["severity_counts"], {"high": 0, "medium": 0, "low": 0})
        design = next(r for r in result["dimension_reviews"] if r["dimension"] == "design")
        self.assertEqual(design["status"], "review_incomplete")
        self.assertIn(design["dimension"], result["evidence_and_boundaries"]["not_checked"])

    def test_invalid_severity_is_not_silently_downgraded(self):
        concerns = [{"finding": "Specific concern", "severity": "critical", "defect_class": "method_defect",
                     "evidence_quote": "The randomized parallel design used a sham-feedback control group."}]
        result = self.audit(d(quality_assessments=assessment("design", concerns=concerns)))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])
        self.assertEqual(result["severity_counts"]["high"], 0)

    def test_invalid_defect_class_is_rejected(self):
        concerns = [{"finding": "Specific concern", "severity": "high", "defect_class": "fatal_error",
                     "evidence_quote": "The randomized parallel design used a sham-feedback control group."}]
        result = self.audit(d(quality_assessments=assessment("design", concerns=concerns)))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])

    def test_empty_concern_is_rejected_instead_of_disappearing(self):
        concerns = [{"finding": "  ", "severity": "high", "defect_class": "method_defect",
                     "evidence_quote": "The randomized parallel design used a sham-feedback control group."}]
        result = self.audit(d(quality_assessments=assessment("design", concerns=concerns)))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])

    def test_unknown_and_duplicate_dimensions_are_rejected(self):
        supplied = copy.deepcopy(ASSESSMENTS)
        supplied.append({"dimension": "unknown", "rating": "adequate"})
        supplied.append(copy.deepcopy(supplied[0]))
        result = self.audit(d(quality_assessments=supplied))
        self.assertEqual(self.rules(result).count("pqa.invalid_review_schema"), 2)

    def test_non_numeric_tolerance_is_not_zero(self):
        values = [{"name": "effect", "value": 12.0, "comparator_value": 10.0,
                   "tolerance": "NaN", "quote": "The estimated mean difference was 12.0 ms"}]
        result = self.audit(d(reported_values=values))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])
        calc = next(c for c in result["recomputations"] if c["check"] == "reported_value_comparison")
        self.assertEqual(calc["status"], "not_computable")
        self.assertNotIn("consistent", calc)

    def test_negative_tolerance_is_rejected(self):
        values = [{"name": "effect", "value": 12.0, "comparator_value": 10.0,
                   "tolerance": -1, "quote": "The estimated mean difference was 12.0 ms"}]
        result = self.audit(d(reported_values=values))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])

    def test_negative_sample_count_is_process_gap(self):
        result = self.audit(d(recruited_n=-1, analysed_n=0))
        self.assertEqual(self.rules(result), ["pqa.invalid_review_schema"])
        self.assertFalse(any(c["check"] == "sample_accounting" for c in result["recomputations"]))

    def test_fractional_sample_count_is_rejected(self):
        result = self.audit(d(recruited_n=10.5))
        self.assertIn("pqa.invalid_review_schema", self.rules(result))
        self.assertNotIn("pqa.sample_accounting_impossible", self.rules(result))

    def test_hypothesis_causal_wording_is_not_conclusion(self):
        text = BASE["manuscript_text"].replace(
            "The intervention changed reaction time in this randomized sample.",
            "The intervention was associated with faster reaction times.").replace(
            "A statistician generated the allocation sequence and outcome assessors were blinded.",
            "We hypothesize that the intervention causes faster reaction time.")
        result = self.audit(d(design="observational", research_question_type="descriptive",
                              controls="comparison cohort", manuscript_text=text))
        self.assertNotIn("pqa.causal_conclusion_exceeds_design", self.rules(result))

    def test_methods_therefore_is_not_conclusion(self):
        text = BASE["manuscript_text"].replace(
            "The intervention changed reaction time in this randomized sample.",
            "The intervention was associated with faster reaction times.").replace(
            "A statistician generated the allocation sequence and outcome assessors were blinded.",
            "A statistician generated the allocation sequence; therefore the allocation was concealed.")
        result = self.audit(d(design="observational", research_question_type="descriptive",
                              controls="comparison cohort", manuscript_text=text))
        self.assertNotIn("pqa.causal_conclusion_exceeds_design", self.rules(result))

    def test_real_discussion_causal_overreach_still_detected(self):
        text = BASE["manuscript_text"].replace(
            "The intervention changed reaction time in this randomized sample.",
            "The intervention was associated with faster reaction times.").replace(
            "The observed estimate addresses the stated question and supports the proposed protocol within this sample.",
            "These findings show that the intervention causes faster reaction times.")
        supplied = copy.deepcopy(ASSESSMENTS)
        for item in supplied:
            if item["dimension"] == "argumentation":
                item["evidence"] = ["These findings show that the intervention causes faster reaction times."]
        result = self.audit(d(design="observational", research_question_type="descriptive",
                              controls="comparison cohort", manuscript_text=text,
                              quality_assessments=supplied))
        self.assertIn("pqa.causal_conclusion_exceeds_design", self.rules(result))

    def test_unheaded_explicit_causal_conclusion_still_detected(self):
        text = "Abstract\nWe conducted a cross-sectional study.\nIn conclusion, the intervention causes faster reaction times.\n"
        result = self.audit(d(design="cross_sectional", research_question_type="descriptive",
                              source_scope="excerpt", manuscript_text=text))
        self.assertIn("pqa.causal_conclusion_exceeds_design", self.rules(result))

    def test_refusal_keeps_contract_and_receipt(self):
        result = Q.audit({"case_id": "missing", "manuscript_version": "v1",
                          "output_contract": {"audit_report": "array", "reviewer_note": "string"},
                          "reviewer_note": "keep"})
        self.assertEqual(result["status"], "undetermined")
        self.assertEqual(result["case_id"], "missing")
        self.assertEqual(result["manuscript_version"], "v1")
        self.assertEqual(result["reviewer_note"], "keep")
        self.assertIn("audit_report", result)
        self.assertIn("review_receipt", result)

    def test_cli_bad_arguments_exit_five_with_result(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            code = Q.main(["--out", str(Path(tmp) / "out")])
            self.assertEqual(code, 5)
            self.assertTrue((Path(tmp) / "out" / "result.json").is_file())

    def test_secrun_refused_run_preserves_contract(self):
        spec = d(section="not_a_section")
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(json.dumps(spec), encoding="utf-8")
            result = secrun.build_and_audit(path, Path(tmp) / "out")
            self.assertEqual(result["status"], "undetermined")
            self.assertIn("reviewer_note", result)
            self.assertEqual(result["reviewer_note"], "preserve-this-contract-value")


if __name__ == "__main__":
    unittest.main()
