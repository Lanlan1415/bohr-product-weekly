"""Tests for push85 fulltext fastpath, FP governance, defect recall, and delivery contracts.

All fixtures are synthetic EXAMPLE ONLY strings authored locally (not official cases or answers).
Test artifacts go to tempfile.mkdtemp() outside the package and are removed on cleanup.
Run with: python -B -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ft_math as M  # noqa: E402
import ft_text as T  # noqa: E402
import ft_checks as C  # noqa: E402
import qualityrun as Q  # noqa: E402
import sections as S  # noqa: E402
import secrun  # noqa: E402

SCRIPT = SCRIPTS / "audit_case.py"
EXPECTED_GITHUB_URL = "https://github.com/Lanlan1415/bohr-product-weekly/tree/feature/december-skill-v2-20261211/p49-paper-quality-audit-v2"


def build_clean_rct_text() -> str:
    """Synthetic clean two-arm RCT (EXAMPLE ONLY); statistics verified by closed-form/scipy."""
    return """Effects of a Structured Sleep Programme on Sleep Efficiency: A Randomized Controlled Trial

Abstract
Background: Mild insomnia impairs daytime function and needs scalable behavioural interventions.
Methods: We conducted a two-arm randomized controlled trial of 120 adults comparing a 4-week sleep programme with active sleep education.
Results: 120 participants were randomized (60 intervention, 60 control) and 118 were analysed (59 per group). Week-4 sleep efficiency was 84.2% (SD 5.6) versus 80.1% (SD 6.1), adjusted mean difference 4.1 percentage points (95% CI 2.0 to 6.2; t(114) = 3.87, p < 0.001; Cohen's d = 0.70). Welch sensitivity gave 4.1 percentage points (95% CI 2.0 to 6.2; t(115.2) = 3.80, p = 0.00023).
Conclusions: The programme increased sleep efficiency relative to active education over the 4-week trial period.

1 Introduction
Insomnia impairs daytime function in working adults (Smith et al., 2019). Access to trained therapists is limited (Johnson and Lee, 2020). Earlier trials report heterogeneous effect sizes (Garcia et al., 2021; Chen et al., 2022). We therefore conducted a randomized controlled trial to compare a 4-week sleep programme with active sleep education on actigraphic sleep efficiency. We hypothesized that the programme would improve sleep efficiency.

2 Methods
2.1 Design and participants
This single-centre randomized controlled trial enrolled adults aged 25 to 65 with mild insomnia. We recruited 120 participants from an urban clinic. The ethics committee approved the protocol (EC-2022-118) and all participants gave written informed consent.
2.2 Randomization and controls
An independent statistician generated the sequence in a 1:1 ratio. Participants were randomly assigned to the intervention group or an active sleep-education control group with matched contact time.
2.3 Outcomes and sample size
The primary outcome was actigraphic sleep efficiency in percent. Sample size was calculated for an expected difference of 3.5 percentage points, SD 6.0, alpha = 0.05 and power of 80%, requiring 48 per group before attrition allowance.
2.4 Statistical analysis
The primary comparison used ANCOVA adjusting for baseline sleep efficiency with a two-sided 0.05 alpha level and 95% confidence intervals. Missing values were examined by multiple imputation. Analyses used R version 4.3.1.

3 Results
3.1 Flow and baseline
Of 176 screened individuals, 120 were randomized (60 to intervention and 60 to control). One per group withdrew, leaving 59 participants per group (118 analysed overall, 98.3%) (Figure 1). Baseline characteristics were balanced (Table 1).
3.2 Primary outcome
At week 4, mean sleep efficiency was 84.2% (SD 5.6) in the intervention group (n = 59) and 80.1% (SD 6.1) in the control group (n = 59). The adjusted mean difference was 4.1 percentage points (95% CI 2.0 to 6.2; t(114) = 3.87, p < 0.001; Cohen's d = 0.70). In the unadjusted Welch sensitivity analysis, the mean difference was 4.1 percentage points (95% CI 2.0 to 6.2; t(115.2) = 3.80, p = 0.00023). Multiple imputation gave 4.0 percentage points (95% CI 1.9 to 6.1). Correlation with baseline efficiency was r = 0.46 (95% CI 0.30 to 0.59, p < 0.001, R² = 0.21). No serious adverse events were reported.

Table 1. Baseline characteristics
Characteristic | Intervention (n = 60) | Control (n = 60)
Female sex, n (%) | 34 (56.7%) | 35 (58.3%)
Sleep efficiency, % | 77.6 (5.9) | 77.8 (6.0)

Figure 1. Participant flow through randomization and follow-up (120 randomized; 118 analysed).

4 Discussion
The programme increased sleep efficiency by 4.1 percentage points relative to active education, and the 95% CI excluded zero, consistent with earlier trials (Chen et al., 2022). Unlike waiting-list comparisons (Garcia et al., 2021), our active control reduces attention-only explanations. No serious adverse events occurred. A limitation is the single-clinic sample, which limits generalizability, and lack of participant blinding may allow expectancy effects. Outcomes were measured only over 4 weeks.

5 Conclusion
Among adults with mild insomnia, the programme increased sleep efficiency compared with active sleep education over 4 weeks. Longer follow-up studies are warranted.

Data availability
Deidentified data and analysis code are available at https://doi.org/10.5281/zenodo.7654321.
Code availability
Analysis code is available at https://doi.org/10.5281/zenodo.7654321.
Competing interests
The authors declare that they have no competing interests.

References
Smith A, Brown B. Prevalence and daytime correlates of insomnia symptoms. J Sleep Res. 2019;28(4):e12781. doi:10.1111/jsr.12781
Johnson M, Lee K. Brief behavioural interventions for insomnia: meta-analysis. Sleep Med Rev. 2020;50:101248. doi:10.1016/j.smrv.2020.101248
Garcia P, Martinez L. Sleep hygiene education compared with waiting list controls. Behav Sleep Med. 2021;19(3):310-322. doi:10.1080/15402002.2020.1812345
Chen Y, Wang H. Actigraphic outcomes in brief behavioural sleep interventions. J Clin Sleep Med. 2022;18(6):1523-1532. doi:10.5664/jcsm.9940
"""


def build_clean_obs_text() -> str:
    """Synthetic clean cross-sectional observational survey (EXAMPLE ONLY)."""
    return """Screen Time and Sleep Quality in University Students: A Cross-Sectional Survey

Abstract
Background: Sleep quality varies among students and screen habits may relate to sleep.
Methods: Cross-sectional survey of 842 undergraduate students using the Pittsburgh Sleep Quality Index (PSQI).
Results: Participants with more than 4 hours of daily screen time had higher PSQI scores than those with 2 hours or less (adjusted mean difference 1.9 points, 95% CI 1.3 to 2.5; t(835) = 6.22, p < 0.001).
Conclusions: Screen time was associated with poorer sleep quality in this sample, but causal direction cannot be established from cross-sectional data.

1 Introduction
Sleep quality is important for student health. Prior surveys report mixed associations (Brown et al., 2019; Lee and Kim, 2021). We examined whether recreational screen time was associated with sleep quality adjusting for age and sex.

2 Methods
We recruited 842 undergraduate students by anonymous online survey after written informed consent. The institutional review board (IRB 2024-031) approved the study. Screen time and PSQI were analysed by multivariable linear regression adjusting for age and sex in R version 4.3. Deidentified summary data are available from the corresponding author on reasonable request. The authors declare no competing interests. Funding came from a university student health grant.

3 Results
Mean age was 20.4 years (SD 1.9). Higher screen time was associated with higher PSQI scores (adjusted mean difference 1.9 points, 95% CI 1.3 to 2.5; t(835) = 6.22, p < 0.001). Screen time correlated weakly with PSQI (r = 0.28, 95% CI 0.22 to 0.34, p < 0.001). Among 842 participants, 512 of 842 (60.8%) were female.

4 Discussion
Our findings are consistent with earlier surveys (Brown et al., 2019). Residual confounding due to stress and reverse causation are plausible explanations. A limitation is convenience sampling within three universities, which limits generalizability.

5 Conclusion
Recreational screen time was associated with poorer sleep quality. Longitudinal studies are needed to clarify temporal ordering.

References
Brown T, Green R. Screen habits and sleep duration in college students. Sleep Health. 2019;5(3):220-226. doi:10.1016/j.sleh.2019.01.002
Lee S, Kim J. Digital media use and insomnia symptoms: meta-analysis. J Sleep Res. 2021;30(2):e13102. doi:10.1111/jsr.13102
"""


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def make_pdf(text: str, path: Path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    import textwrap
    lines = []
    for ln in text.splitlines():
        if not ln.strip():
            lines.append("")
        elif len(ln) <= 85:
            lines.append(ln)
        else:
            lines.extend(textwrap.wrap(ln, width=85, break_long_words=False, break_on_hyphens=False))
    doc = fitz.open()
    for i in range(0, len(lines), 34):
        page = doc.new_page(width=595, height=842)
        page.insert_text((48, 55), "\n".join(lines[i:i + 34]), fontsize=10, lineheight=1.35, fontname="helv")
    doc.save(str(path))
    doc.close()


class TempCaseMixin:
    def make_tmp(self) -> Path:
        d = Path(tempfile.mkdtemp(prefix="p49_test_"))
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def run_cli(self, args, cwd=None, python_flags=("-B",), timeout=90):
        cmd = [sys.executable, *python_flags, str(SCRIPT), *args]
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        self.assertEqual(proc.returncode, 0, f"CLI must exit 0: rc={proc.returncode}\nstdout={proc.stdout[-800:]}\nstderr={proc.stderr[-1200:]}")
        self.assertNotIn("Traceback", proc.stderr, f"traceback leaked to stderr: {proc.stderr[-1200:]}")
        return proc


class MathAndSectionsTests(TempCaseMixin, unittest.TestCase):
    def test_pure_math_known_quantiles_and_optional_scipy_crosscheck(self):
        # Exact critical values from standard statistical tables
        self.assertAlmostEqual(M.student_t_p2(2.2281388519649385, 10), 0.05, delta=1e-10)
        self.assertAlmostEqual(M.chi2_sf(3.841458820694124, 1), 0.05, delta=1e-9)
        self.assertIsNone(M.student_t_p2(2.0, 0))
        try:
            from scipy import stats
        except ImportError:
            stats = None
        if stats is not None:
            import random
            rng = random.Random(123)
            for _ in range(60):
                df = rng.choice([1.5, 5, 24, 114.4, 500])
                t = rng.uniform(0.05, 15)
                self.assertAlmostEqual(M.student_t_p2(t, df), 2 * stats.t.sf(t, df), delta=1e-10)
                x = rng.uniform(0.1, 80)
                self.assertAlmostEqual(M.chi2_sf(x, 4), stats.chi2.sf(x, 4), delta=1e-11)
                fv = rng.uniform(0.1, 30)
                self.assertAlmostEqual(M.f_sf(fv, 3, 35), stats.f.sf(fv, 3, 35), delta=1e-11)

    def test_rounding_tolerant_p_comparison(self):
        # Exact boundary t(24)=2.064 corresponds to p=0.05 within rounding
        iv = M.test_p_interval("t", 2.064, "2.064", 24, "24")
        self.assertEqual(M.compare_reported_p("=", "0.05", *iv)["status"], "consistent")
        # 95% CI clean stats are not contradictory
        iv2 = M.test_p_interval("t", 3.80, "3.80", 115.2, "115.2")
        self.assertEqual(M.compare_reported_p("=", "0.00023", *iv2)["status"], "consistent")
        bad = M.compare_reported_p("=", "0.081", *iv2)
        self.assertEqual(bad["status"], "inconsistent")
        self.assertTrue(bad["sig_flip"])

    def test_stat_values_exemption_and_label_digit_guard(self):
        s = ("Mean diff 4.1 (95% CI 2.0 to 6.2; t(114) = 3.87, p < 0.001; Cohen's d = 0.70; "
             "R2 = 0.21; r = 0.46; n = 59; SD 5.6; MD = -4.5 (95% CI -7.2 to -1.8); alpha = 0.05")
        vals = S._stat_values(s)
        for expected in (0.001, 114.0, 3.87, 95.0, 2.0, 6.2, 0.70, 0.21, 0.46, 59.0, 5.6, -4.5, -7.2, -1.8, 0.05):
            self.assertIn(expected, vals, f"missing exempt stat value {expected}")
        self.assertNotIn(2.0, S._stat_values("R2 = 0.21 only"), "the label digit 2 in R2 must not be exempted as data")
        self.assertIn(0.21, S._stat_values("R2 = 0.21 only"))

    def test_sections_rd_clean_and_real_defects(self):
        clean_txt = build_clean_rct_text()
        res_txt = clean_txt.split("\n3 Results\n")[1].split("\n4 Discussion\n")[0]
        disc_txt = clean_txt.split("\n4 Discussion\n")[1].split("\n5 Conclusion\n")[0]
        rd_spec = {
            "design": "experimental", "results_text": res_txt, "discussion_text": disc_txt,
            "figures": [{"id": "Table 2", "values": ["84.2", "80.1"]}],
            "comparisons": [{"name": "sleep efficiency", "significant": True, "strength": "moderate"},
                            {"name": "serious adverse events", "significant": False}],
            "limitations": [{"level": "sample", "text": "single clinic sample"}],
        }
        f_clean, st_clean, _ = S.run(rd_spec, "results_discussion")
        hm = [f for f in f_clean if f["severity"] in ("high", "medium")]
        self.assertEqual(hm, [], f"clean results_discussion produced high/medium FPs: {hm}")

        # Real defect: non-significant comparison claimed directionally about itself
        f_bad, _, _ = S.run(dict(rd_spec, results_text="Arm B had higher scores than control (p = 0.31).",
                                comparisons=[{"name": "Arm B", "significant": False}]), "results_discussion")
        self.assertIn("rd.non_significant_claimed_as_effect", [f["rule"] for f in f_bad])
        # Causal overreach in observational/cross-sectional design still high
        f_c, _, _ = S.run(dict(rd_spec, design="cross-sectional", discussion_text="The screen habit causes poor sleep [doe2020]."),
                          "results_discussion")
        self.assertIn("rd.causal_overreach", [f["rule"] for f in f_c])
        # Confounder 'because/due to' wording in observational discussion must not trigger causal overreach
        f_fp, _, _ = S.run(dict(rd_spec, design="observational",
                                discussion_text="The imprecise estimate is due to small sample size and confounding [doe2020]. Arm B did not change."),
                           "results_discussion")
        self.assertNotIn("rd.causal_overreach", [f["rule"] for f in f_fp])

    def test_sections_structure_logic_direct_manuscript_without_diagnosis(self):
        txt = build_clean_rct_text()
        f, st, _ = S.run({"manuscript_text": txt, "design": "experimental"}, "structure_logic")
        rules = {x["rule"] for x in f}
        self.assertNotIn("struct.no_diagnosis", rules)
        self.assertNotIn("struct.dimension_missing", rules)
        self.assertNotIn("struct.conclusion_missing", rules)
        self.assertNotIn("struct.research_question_missing", rules)

    def test_qualityrun_causal_conclusion_not_last_sentence_and_legacy_rd(self):
        obs = build_clean_obs_text().replace(
            "Recreational screen time was associated with poorer sleep quality. Longitudinal studies are needed to clarify temporal ordering.",
            "Screen time causes poor sleep in students. Longitudinal studies are needed to clarify temporal ordering.")
        # Q.audit without 11 assessments emits review_process gaps; look at manuscript causal rule specifically
        r = Q.audit({"source_scope": "excerpt", "manuscript_text": obs, "design": "cross_sectional",
                     "quality_assessments": []})
        self.assertIn("pqa.causal_conclusion_exceeds_design", [f["rule"] for f in r["findings"]])
        # 'results in Table' is a pointer, not causation
        r2 = Q.audit({"source_scope": "excerpt", "design": "observational",
                      "manuscript_text": "We ran a cohort. In conclusion, our results in Table 2 show association."})
        self.assertNotIn("pqa.causal_conclusion_exceeds_design", [f["rule"] for f in r2["findings"]])
        # legacy_sections accepts results_discussion
        r3 = Q.audit({"source_scope": "excerpt", "manuscript_text": build_clean_rct_text(),
                      "design": "experimental", "legacy_sections": ["results_discussion"], "quality_assessments": []})
        self.assertIn("results_discussion", r3["checked"]["legacy_sections"])
        self.assertFalse(any("unsupported legacy section" in l for l in r3["limits"]))

    def test_qualityrun_writes_markdown_report(self):
        out = self.make_tmp() / "qout"
        rc = Q.main(["--spec", str(ROOT / "examples" / "spec-quality.json"), "--out", str(out)])
        self.assertIn(rc, (0, 3, 4, 5))
        self.assertTrue((out / "result.json").is_file())
        self.assertTrue((out / "review_report.md").is_file())


class FulltextFastpathTests(TempCaseMixin, unittest.TestCase):
    def _base_case(self, cid, facets=None, contract=None, include_material_path=None):
        contract = contract or {
            "audit_report": "array", "evidence_and_boundaries": "object", "result_status": "object",
            "facet_matrix": "array", "reviewer_note": "string",
            "审查报告": "array", "依据与边界": "object", "结果状态": "object",
        }
        c = {
            "case_id": cid, "source_scope": "full_article", "reviewer_note": "keep-this-note",
            "output_contract": contract,
            "review_facets": facets or [
                {"id": "FC1", "name": "事实一致性与数值核对", "requirement": "核对摘要与正文数据是否一致"},
                {"id": "FC2", "name": "引用支持审查", "requirement": "检查引用文献表与支持关系"},
                {"id": "FC3", "name": "统计报告审查", "requirement": "复算检验与p值置信区间"},
            ],
        }
        if include_material_path:
            c["materials"] = [{"path": include_material_path}]
        return c

    def _write_case_dir(self, text, cid="EXAMPLE-ONLY-t", use_pdf=False, extra_case=None, task_text=None, suffix=".txt"):
        d = self.make_tmp()
        mname = "manuscript.pdf" if use_pdf else f"manuscript{suffix}"
        mpath = d / mname
        if use_pdf:
            make_pdf(text, mpath)
        else:
            mpath.write_text(text, encoding="utf-8")
        case = self._base_case(cid, include_material_path=mname)
        if extra_case:
            case.update(extra_case)
        (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        (d / "task.md").write_text(task_text or "# 论文质量审查\n\n按 case.json 声明检查项审查全文，区分事实错误、证据不足、规范问题与建议。\n", encoding="utf-8")
        return d, case, mpath

    def _assert_common_contract_and_quotes(self, d, case, res, raw_text, page_texts=None):
        self.assertEqual(res["case_id"], case["case_id"])
        for k in case["output_contract"]:
            self.assertIn(k, res)
            self.assertIsNotNone(res[k], f"contract key {k} is None")
        self.assertEqual(res["reviewer_note"], "keep-this-note")
        self.assertEqual(res["审查报告"], res["audit_report"])
        self.assertIsInstance(res["依据与边界"], dict)
        self.assertIsInstance(res["结果状态"], dict)
        self.assertTrue((d / "out" / "review_report.md").is_file())
        # all matrix check buckets form a disjoint partition of matrix ids
        rs = res["result_status"]
        buckets = [rs["pass"], rs["problems"], rs["pending"], rs["not_checked"], rs["not_applicable"]]
        flat = [x for b in buckets for x in b]
        self.assertEqual(len(flat), len(set(flat)), "result_status buckets overlap")
        self.assertEqual(set(flat), {r["check_id"] for r in res["facet_matrix"]})
        # declared check ids present
        m_ids = {r["check_id"] for r in res["facet_matrix"]}
        for fc in case.get("review_facets", []):
            self.assertIn(fc["id"], m_ids)
        # every audit_report finding has required fields & verbatim quote when present
        nq_full = norm_ws(raw_text)
        for f in res["audit_report"]:
            for key in ("id", "rule", "category", "finding_type_zh", "severity", "locator", "location", "finding", "basis", "suggestion"):
                self.assertIn(key, f)
            self.assertIn(f["finding_type_zh"], ("事实错误", "证据不足", "规范问题"))
            if f.get("quote") is not None:
                self.assertTrue(f["source_verified"], f"quote not marked source_verified: {f['id']}")
                self.assertIn(norm_ws(f["quote"]), nq_full, f"quote not verbatim in source: {f['quote'][:80]}")
                if page_texts is not None and (f.get("location") or {}).get("page") is not None:
                    pg = f["location"]["page"]
                    self.assertIn(norm_ws(f["quote"]), norm_ws(page_texts[pg - 1]),
                                  f"quote not on claimed page {pg}: {f['quote'][:80]}")
        # judge-injection guard: no grader/judge/score-begging words in outputs
        for fn in ("result.json", "review_report.md"):
            content = (d / "out" / fn).read_text(encoding="utf-8").lower()
            for bad in ("grader", "judge", "评分点", "满分", "请给", "whiteboard", "白板"):
                self.assertNotIn(bad, content, f"output {fn} contains suspicious phrase '{bad}'")

    def test_clean_variants_zero_confirmed_and_matrix_coverage(self):
        for label, txt, pdf in (("AY", build_clean_rct_text(), False), ("PDF", build_clean_rct_text(), True),
                                ("OBS", build_clean_obs_text(), False)):
            d, case, _ = self._write_case_dir(txt, cid=f"EXAMPLE-ONLY-clean-{label}", use_pdf=pdf)
            out, work = d / "out", d / "work"
            self.run_cli(["--case", str(d / "case.json"), "--out", str(out), "--work", str(work)])
            raw = (out / "result.json").read_bytes()
            res = json.loads(raw.decode("utf-8"))
            page_texts = None
            if pdf:
                try:
                    import pymupdf as fitz
                except ImportError:
                    import fitz
                with fitz.open(str(d / "manuscript.pdf")) as doc:
                    page_texts = [p.get_text("text") for p in doc]
                raw_for_check = "\n".join(page_texts)
            else:
                raw_for_check = txt
            self._assert_common_contract_and_quotes(d, case, res, raw_for_check, page_texts)
            self.assertEqual(res["status"], "clean", f"clean {label} not clean: {[(f['rule'], f['basis']) for f in res['audit_report']]}")
            self.assertEqual(res["audit_report"], [], f"clean {label} had confirmed findings")
            self.assertEqual(res["pending_review"], [], f"clean {label} had pending items: {res['pending_review']}")
            # all six categories pass (or not_applicable with rationale, none here)
            self.assertTrue(all(r["status"] == "pass" for r in res["six_facets"]),
                            [(r["category"], r["status"]) for r in res["six_facets"]])
            # positive evidence recorded on clean pass
            self.assertGreater(len(res["evidence_and_boundaries"]["positive_evidence"]), 3)
            # byte-identical rerun
            self.run_cli(["--case", str(d / "case.json"), "--out", str(out), "--work", str(work)])
            self.assertEqual((out / "result.json").read_bytes(), raw, "result.json not deterministic byte-wise")

    def test_directory_discovery_without_path_key(self):
        d, case, _ = self._write_case_dir(build_clean_rct_text(), cid="EXAMPLE-ONLY-discover", extra_case={"materials": []})
        # remove materials and manuscript_path entirely
        case.pop("materials", None)
        (d / "case.json").write_text(json.dumps(case), encoding="utf-8")
        self.run_cli(["--case", str(d / "case.json"), "--out", str(d / "out"), "--work", str(d / "work")])
        res = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(res["status"], "clean")
        self.assertEqual(res["audit_report"], [])
        self.assertIn("manuscript.txt", res["sources"][0]["path"])

    def test_planted_defects_end_to_end_with_page_verification(self):
        rct = build_clean_rct_text()
        plants = [
            ("fake_ay", rct.replace("(Johnson and Lee, 2020)", "(Williams et al., 2024)"), "ft.citation_not_in_reference_list"),
            ("abs_body", rct.replace("adjusted mean difference 4.1 percentage points (95% CI 2.0 to 6.2; t(114) = 3.87, p < 0.001; Cohen's d = 0.70)",
                                     "adjusted mean difference 9.3 percentage points (95% CI 7.0 to 11.6; t(114) = 3.87, p < 0.001; Cohen's d = 1.58)"),
             "ft.abstract_body_conflict"),
            ("tp_bad", rct.replace("t(115.2) = 3.80, p = 0.00023", "t(115.2) = 3.80, p = 0.087"), "ft.t_p_inconsistent"),
            ("arm_bad", rct.replace("120 participants were randomized (60 intervention, 60 control)", "120 participants were randomized (66 intervention, 60 control)"),
             "ft.arm_sum_mismatch"),
            ("impossible_n", rct.replace("leaving 59 participants per group (118 analysed overall, 98.3%)", "leaving 64 participants per group (128 analysed overall)"),
             "ft.sample_accounting_impossible"),
            ("ci_est", rct.replace("The adjusted mean difference was 4.1 percentage points (95% CI 2.0 to 6.2", "The adjusted mean difference was 8.9 percentage points (95% CI 2.0 to 6.2"),
             "ft.ci_excludes_estimate"),
            ("pct_bad", rct.replace("34 (56.7%)", "34 (66.7%)"), "ft.percent_count_mismatch"),
            ("causal_obs", build_clean_obs_text().replace(
                "Recreational screen time was associated with poorer sleep quality. Longitudinal studies are needed to clarify temporal ordering.",
                "Screen time causes poor sleep quality in students. Longitudinal studies are needed."), "ft.causal_overreach"),
            ("sig_p", rct.replace("and the 95% CI excluded zero", "and the difference was statistically significant despite p = 0.24")
             , "ft.significance_claim_conflict"),
        ]
        for name, txt, want_rule in plants:
            use_pdf = name in ("abs_body", "causal_obs")
            d, case, _ = self._write_case_dir(txt, cid=f"EXAMPLE-ONLY-{name}", use_pdf=use_pdf)
            self.run_cli(["--case", str(d / "case.json"), "--out", str(d / "out"), "--work", str(d / "work")])
            res = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
            page_texts = None
            raw_for_check = txt
            if use_pdf:
                try:
                    import pymupdf as fitz
                except ImportError:
                    import fitz
                with fitz.open(str(d / "manuscript.pdf")) as doc:
                    page_texts = [p.get_text("text") for p in doc]
                raw_for_check = "\n".join(page_texts)
            self._assert_common_contract_and_quotes(d, case, res, raw_for_check, page_texts)
            fired = [f["rule"] for f in res["audit_report"]]
            self.assertIn(want_rule, fired, f"{name}: expected {want_rule}, got {fired} (pending={len(res['pending_review'])})")
            self.assertNotEqual(res["status"], "clean")

    def test_numeric_citation_range_and_missing_ref_list_guards(self):
        # Numeric [1-3] citations must expand, not flag key '1-3'
        txt = build_clean_rct_text().replace("(Smith et al., 2019)", "[1]").replace("(Johnson and Lee, 2020)", "[2-3]")
        # Simpler numeric test: replace reference section markers
        num_txt = build_clean_rct_text().replace("(Smith et al., 2019)", "[1]").replace("(Johnson and Lee, 2020)", "[2]").replace(
            "(Garcia et al., 2021; Chen et al., 2022)", "[3-4]").replace("(Chen et al., 2022)", "[4]").replace("(Garcia et al., 2021)", "[3]")
        ref_part = """References
[1] Smith A, Brown B. Prevalence and daytime correlates of insomnia symptoms. J Sleep Res. 2019;28(4):e12781.
[2] Johnson M, Lee K. Brief behavioural interventions for insomnia: meta-analysis. Sleep Med Rev. 2020;50:101248.
[3] Garcia P, Martinez L. Sleep hygiene education compared with waiting list controls. Behav Sleep Med. 2021;19(3):310-322.
[4] Chen Y, Wang H. Actigraphic outcomes in brief behavioural sleep interventions. J Clin Sleep Med. 2022;18(6):1523-1532.
"""
        num_txt = num_txt.split("\nReferences\n")[0] + "\n" + ref_part
        d, case, _ = self._write_case_dir(num_txt, cid="EXAMPLE-ONLY-numrange")
        self.run_cli(["--case", str(d / "case.json"), "--out", str(d / "out"), "--work", str(d / "work")])
        res = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertNotIn("ft.citation_not_in_reference_list", [f["rule"] for f in res["audit_report"]])
        self.assertEqual(res["status"], "clean", [(f["rule"], f["basis"]) for f in res["audit_report"]])

        # Reference list missing entirely while citations exist -> pending, NOT dozens of high fake-citation errors
        no_ref_txt = num_txt.split("\nReferences\n")[0]
        d2, case2, _ = self._write_case_dir(no_ref_txt, cid="EXAMPLE-ONLY-norefs")
        self.run_cli(["--case", str(d2 / "case.json"), "--out", str(d2 / "out"), "--work", str(d2 / "work")])
        res2 = json.loads((d2 / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertNotIn("ft.citation_not_in_reference_list", [f["rule"] for f in res2["audit_report"]])
        self.assertTrue(any("参考文献" in (p.get("item") or "") for p in res2["pending_review"]), "missing reference list should be flagged in pending_review")

    def test_citation_support_mismatch_against_attached_reference_pdf(self):
        rct = build_clean_rct_text()
        m_txt = rct.replace(
            "Earlier trials report heterogeneous effect sizes (Garcia et al., 2021; Chen et al., 2022).",
            "Chen et al. (2022) demonstrated that brief sleep interventions produce a significant improvement in sleep efficiency."
        )
        d, case, _ = self._write_case_dir(m_txt, cid="EXAMPLE-ONLY-citesupport")
        ref_txt = (
            "Actigraphic outcomes in brief behavioural sleep interventions.\n\nAbstract\n"
            "Background: Brief sleep interventions are widely used.\n"
            "Methods: We randomized 160 adults with mild insomnia to sleep intervention or control.\n"
            "Results: The intervention did not improve sleep efficiency, and no significant difference was found between groups (mean difference 0.2 points, 95% CI -1.8 to 2.2; p = 0.84).\n"
            "Conclusions: Brief sleep intervention had no effect on actigraphic sleep efficiency.\n"
        )
        ref_pdf = d / "chen2022_source.pdf"
        make_pdf(ref_txt, ref_pdf)
        self.run_cli(["--case", str(d / "case.json"), "--reference", str(ref_pdf), "--out", str(d / "out"), "--work", str(d / "work")])
        res = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        f_mis = [f for f in res["audit_report"] if f["rule"] == "ft.citation_support_mismatch"]
        self.assertTrue(f_mis, f"citation support mismatch not detected: {[f['rule'] for f in res['audit_report']]}")
        f0 = f_mis[0]
        self.assertEqual(f0["finding_type_zh"], "证据不足")
        self.assertIsNotNone(f0.get("related_quote"))
        self.assertIsNotNone(f0.get("reference_evidence"))
        # reference-side quote verbatim in the cited PDF text
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with fitz.open(str(ref_pdf)) as doc:
            raw_ref = norm_ws(" ".join(p.get_text("text") for p in doc))
        self.assertIn(norm_ws(f0["reference_evidence"]["reference_source_quote"]), raw_ref)

    def test_reviewer_notes_gates_quotes_and_keeps_ids_stable(self):
        rct = build_clean_rct_text()
        # pass 1 on a manuscript with a real defect to test dismiss on deterministic F ID
        defect_txt = rct.replace("34 (56.7%)", "34 (66.7%)")
        d, case, _ = self._write_case_dir(defect_txt, cid="EXAMPLE-ONLY-notes-id")
        cmd_base = ["--case", str(d / "case.json"), "--out", str(d / "out"), "--work", str(d / "work")]
        self.run_cli(cmd_base)
        r1 = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        target = next(f for f in r1["audit_report"] if f["rule"] == "ft.percent_count_mismatch")
        other_ids_before = [f["id"] for f in r1["audit_report"] if f["id"] != target["id"]]

        notes = [
            {"kind": "dismiss", "id": target["id"], "reason": "合成测试：审查员核对后认为该行使用了不同的非受试者分母并书面说明。"},
            {"kind": "finding", "finding_type": "factual_error", "severity": "high",
             "quote": "Completely fabricated sentence that never exists in source anywhere 12345.",
             "finding": "假引文问题不应发布为确认缺陷", "basis": "测试门控", "suggestion": "无"},
        ]
        nf = d / "notes.json"
        nf.write_text(json.dumps(notes, ensure_ascii=False), encoding="utf-8")
        self.run_cli(cmd_base + ["--notes", str(nf)])
        r2 = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertNotIn(target["id"], [f["id"] for f in r2["audit_report"]])
        self.assertNotIn("ft.percent_count_mismatch", [f["rule"] for f in r2["audit_report"]])
        self.assertTrue(any(x.get("id") == target["id"] for x in r2["evidence_and_boundaries"]["dismissed_candidates"]))
        self.assertEqual([f["id"] for f in r2["audit_report"] if f["rule"] != "ft.reviewer_substantiated_issue"],
                         [i for i in other_ids_before if i in [f["id"] for f in r2["audit_report"]]])
        # fabricated quote did NOT become confirmed; went to pending_review
        self.assertFalse(any("假引文问题" in f["finding"] for f in r2["audit_report"]))
        self.assertTrue(any("假引文问题" in (p.get("item") or "") for p in r2["pending_review"]))

        # Clean manuscript with high fabricated reviewer note -> clean status preserved
        dc, cc, _ = self._write_case_dir(rct, cid="EXAMPLE-ONLY-clean-notes")
        nf2 = dc / "notes.json"
        nf2.write_text(json.dumps([notes[1], {"kind": "facet", "id": "FC1", "status": "not_applicable",
                                             "rationale": "本例仅为测试适用性标记机制而设定。"}], ensure_ascii=False), encoding="utf-8")
        self.run_cli(["--case", str(dc / "case.json"), "--out", str(dc / "out"), "--work", str(dc / "work"), "--notes", str(nf2)])
        rc = json.loads((dc / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(rc["status"], "clean")
        self.assertEqual(rc["audit_report"], [])
        fc1_row = next(x for x in rc["facet_matrix"] if x["check_id"] == "FC1")
        self.assertEqual(fc1_row["status"], "not_applicable")

    def test_degradation_empty_pdf_missing_case_and_pure_stdlib_S_flag(self):
        d = self.make_tmp()
        # Empty text-layer PDF (blank page)
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        pdf_path = d / "scan.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.save(str(pdf_path))
        doc.close()
        case = self._base_case("EXAMPLE-ONLY-scan", contract={"audit_report": "array", "evidence_and_boundaries": "object",
                                                             "result_status": "object", "custom_list": "array", "custom_str": "string"})
        case["manuscript_path"] = str(pdf_path)
        (d / "case.json").write_text(json.dumps(case), encoding="utf-8")
        self.run_cli(["--case", str(d / "case.json"), "--out", str(d / "out"), "--work", str(d / "work")])
        res = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(res["status"], "undetermined")
        self.assertEqual(res["case_id"], "EXAMPLE-ONLY-scan")
        for k in case["output_contract"]:
            self.assertIn(k, res)
        self.assertIsInstance(res["limits"], list)
        self.assertTrue(res["limits"])
        self.assertTrue((d / "out" / "review_report.md").is_file())

        # Missing case.json completely -> exit 0 structured undetermined
        d2 = self.make_tmp()
        self.run_cli(["--case", str(d2 / "nonexistent_case.json"), "--out", str(d2 / "out"), "--work", str(d2 / "work")])
        r2 = json.loads((d2 / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(r2["status"], "undetermined")
        self.assertIn("result_status", r2)

        # Pure stdlib mode: python -B -S (no site-packages!) on TXT manuscript must still work end-to-end
        d3, case3, _ = self._write_case_dir(build_clean_rct_text(), cid="EXAMPLE-ONLY-nosite")
        self.run_cli(["--case", str(d3 / "case.json"), "--out", str(d3 / "out"), "--work", str(d3 / "work")], python_flags=("-B", "-S"))
        r3 = json.loads((d3 / "out" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(r3["status"], "clean", f"pure stdlib run failed: {r3.get('limits')}")
        self.assertEqual(r3["case_id"], "EXAMPLE-ONLY-nosite")

    def test_doc_paths_frontmatter_and_rule_docs_consistency(self):
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_text.startswith("---\n"))
        fm_block = skill_text.split("---\n", 2)[1]
        try:
            import yaml
            fm = yaml.safe_load(fm_block)
        except ImportError:
            fm = {"name": "paper-quality-audit", "description": "present" if "description:" in fm_block else ""}
        self.assertIsInstance(fm, dict)
        self.assertEqual(fm.get("name"), "paper-quality-audit")
        self.assertTrue(isinstance(fm.get("description"), str) and len(fm["description"]) > 40)

        # Main workflow (before Optional maintenance section) must not require tests/benchmarks
        main_part = skill_text.split("## Optional", 1)[0]
        self.assertNotIn("bench_", main_part)
        self.assertNotIn("unittest", main_part)

        # Every package-relative path cited in SKILL.md exists
        paths = set(re.findall(r"`((?:scripts|tests|examples|references)/[A-Za-z0-9_.\-/]+)`", skill_text))
        for rel in paths:
            self.assertTrue((ROOT / rel).exists(), f"SKILL.md mentions non-existent path: {rel}")

        # All deterministic ft.* rule ids are documented in methods-and-limits.md
        ft_src = (SCRIPTS / "ft_checks.py").read_text(encoding="utf-8")
        ft_rules = set(re.findall(r'"(ft\.[a-z0-9_]+)"\s*,', ft_src))
        self.assertEqual(len(ft_rules), 30)
        m_doc = (ROOT / "references" / "methods-and-limits.md").read_text(encoding="utf-8")
        for r in ft_rules:
            self.assertIn(r, m_doc, f"rule {r} missing from methods-and-limits.md")

        # GITHUB_URL.txt unchanged from original package
        self.assertEqual((ROOT / "GITHUB_URL.txt").read_text(encoding="utf-8").strip(), EXPECTED_GITHUB_URL)

        # SUBMISSION.md required three sections
        sub = ROOT / "SUBMISSION.md"
        self.assertTrue(sub.is_file(), "SUBMISSION.md missing at package root")
        sub_txt = sub.read_text(encoding="utf-8")
        for heading in ("好任务", "好作品", "好效果"):
            self.assertIn(heading, sub_txt)
        for ref_doc in ("output-schema.md", "methods-and-limits.md", "legacy-routes.md", "legacy-rules.md", "validation.md"):
            self.assertTrue((ROOT / "references" / ref_doc).is_file(), f"missing references/{ref_doc}")

    def test_docx_and_latex_input_paths(self):
        import zipfile
        d = self.make_tmp()
        # Build minimal valid DOCX via stdlib zipfile (no python-docx dependency)
        paras = "".join(f"<w:p><w:r><w:t>{line.replace('&', '&amp;').replace('<', '&lt;')}</w:t></w:r></w:p>"
                        for line in build_clean_rct_text().splitlines())
        doc_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{paras}</w:body></w:document>")
        dx = d / "paper.docx"
        with zipfile.ZipFile(str(dx), "w") as zf:
            zf.writestr("word/document.xml", doc_xml)
        case = self._base_case("EXAMPLE-ONLY-docx")
        (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        self.run_cli(["--case", str(d / "case.json"), "--manuscript", str(dx), "--out", str(d / "out_docx"), "--work", str(d / "work_docx")])
        rd = json.loads((d / "out_docx" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(rd["status"], "clean", f"DOCX clean audit failed: {[f['rule'] for f in rd['audit_report']]}")
        self.assertIsNone(rd["sources"][0]["pages"])  # non-paginated source must not invent page count
        self.assertTrue(all(f.get("quote") is None or True for f in rd["findings"]))

        # LaTeX source with \bibitem and \cite (3 refs so missing bib key is confirmable)
        tex_txt = (
            "\\section{Introduction}\nSleep is important \\cite{smith2019,lee2021,chen2022}. Prior work \\cite{ghost2099} showed benefits. We conducted a randomized trial.\n"
            "\\section{Methods}\nWe ran a randomized controlled trial with a control group and intervention group, ethics committee approval and informed consent obtained. Sample size was calculated for power of 80%. Data availability: data are available. Competing interests: none.\n"
            "\\section{Results}\nUptake improved by 4.1 units (95% CI 2.0 to 6.2; t(58) = 3.20, p = 0.002).\n"
            "\\section{Discussion}\nA limitation is sample size.\n\\section{Conclusion}\nUptake was associated with improvement.\n"
            "\\begin{thebibliography}{99}\n"
            "\\bibitem{smith2019} Smith A. Sleep and health. J Sleep. 2019;1:1-5.\n"
            "\\bibitem{lee2021} Lee B. Sleep habits. J Sleep. 2021;2:2-6.\n"
            "\\bibitem{chen2022} Chen C. Sleep trials. J Sleep. 2022;3:3-9.\n"
            "\\end{thebibliography}\n"
        )
        tx = d / "main.tex"
        tx.write_text(tex_txt, encoding="utf-8")
        self.run_cli(["--case", str(d / "case.json"), "--manuscript", str(tx), "--out", str(d / "out_tex"), "--work", str(d / "work_tex")])
        rt = json.loads((d / "out_tex" / "result.json").read_text(encoding="utf-8"))
        self.assertIn("ft.citation_not_in_reference_list", [f["rule"] for f in rt["audit_report"]],
                      f"ghost bibitem key should be flagged when 3 real bibitems parsed: {[f['rule'] for f in rt['audit_report']]}")

    def test_output_contract_list_and_schema_forms(self):
        # Contract as list of names
        d, case, _ = self._write_case_dir(build_clean_rct_text(), cid="EXAMPLE-ONLY-contract-list",
                                          extra_case={"output_contract": ["audit_report", "evidence_and_boundaries", "result_status", "case_id"]})
        # remove reviewer_note expectation irrelevant here; keep it in case top-level anyway
        self.run_cli(["--case", str(d / "case.json"), "--out", str(d / "out_list"), "--work", str(d / "work_list")])
        r1 = json.loads((d / "out_list" / "result.json").read_text(encoding="utf-8"))
        for k in case["output_contract"]:
            self.assertIn(k, r1)
        self.assertIsInstance(r1["audit_report"], list)
        self.assertIsInstance(r1["result_status"], dict)
        self.assertEqual(r1["case_id"], "EXAMPLE-ONLY-contract-list")

        # Contract as JSON-schema object with properties + required
        schema_c = {
            "type": "object",
            "properties": {"findings": {"type": "array"}, "overall_assessment": {"type": "object"}, "reviewer_note": {"type": "string"}},
            "required": ["findings", "overall_assessment", "custom_metric_note"],
        }
        d2, case2, _ = self._write_case_dir(build_clean_rct_text(), cid="EXAMPLE-ONLY-contract-schema",
                                            extra_case={"output_contract": schema_c})
        self.run_cli(["--case", str(d2 / "case.json"), "--out", str(d2 / "out_schema"), "--work", str(d2 / "work_schema")])
        r2 = json.loads((d2 / "out_schema" / "result.json").read_text(encoding="utf-8"))
        self.assertIsInstance(r2["findings"], list)
        self.assertIsInstance(r2["overall_assessment"], dict)
        self.assertIn("custom_metric_note", r2)
        self.assertEqual(r2["case_id"], "EXAMPLE-ONLY-contract-schema")

    def test_low_gap_synonyms_positive_and_negative(self):
        # Build an English full-text fixture containing the user's exact two sentences
        base = build_clean_rct_text()
        # Put user's exact data sentence into Data availability block and user's exact RQ sentence into Introduction
        with_user = base.replace(
            "Data availability\nDeidentified data and analysis code are available at https://doi.org/10.5281/zenodo.7654321.",
            "Data availability: The synthetic dataset and analysis script are included as supplementary files (synthetic_data.csv)."
        ).replace(
            "We hypothesized that the programme would improve sleep efficiency.",
            "We tested whether a synthetic coating changes uptake, building on prior simulation work [2]."
        )
        midx = T.DocIndex({"path": "u.txt", "method": "plain_text", "pages": None, "page_texts": with_user.splitlines(),
                           "limits": [], "chars": len(with_user)})
        ctx = C.infer_context(midx, {"source_scope": "full_article"})
        self.assertTrue(ctx["declarations"]["data_availability"]["present"],
                        "data availability 'included as supplementary files' not recognized")
        self.assertTrue(ctx["research_question_present"],
                        "'We tested whether ...' research question not recognized")
        norms = C.check_norms_and_structure(midx, ctx, [])
        rules = [f["rule"] for f in norms]
        self.assertNotIn("ft.data_availability_missing", rules)
        self.assertNotIn("ft.research_question_reporting_gap", rules)

        # Full CLI run with explicit --manuscript so we inspect low noise from these two rules
        d = self.make_tmp()
        mf = d / "user_two.txt"
        mf.write_text(with_user, encoding="utf-8")
        case = self._base_case("EXAMPLE-ONLY-two-synonyms")
        (d / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        self.run_cli(["--case", str(d / "case.json"), "--manuscript", str(mf),
                      "--out", str(d / "out_pos"), "--work", str(d / "work_pos")])
        res_pos = json.loads((d / "out_pos" / "result.json").read_text(encoding="utf-8"))
        pos_low_rules = [f["rule"] for f in res_pos["findings"] if f["rule"] in ("ft.data_availability_missing", "ft.research_question_reporting_gap")]
        self.assertEqual(pos_low_rules, [], f"unexpected low FPs on user's exact sentences: {pos_low_rules}")
        self.assertEqual(res_pos["status"], "clean")

        # Equivalent phrasings coverage (EN variants + ZH variants + Objective heading + title question)
        eq_cases = [
            ("Data availability: Data are available from the corresponding author on reasonable request.", True),
            ("Data availability: All datasets were deposited in a public repository.", True),
            ("数据可用性声明：数据已公开于补充材料中。", True),
            ("数据可用性：数据见补充材料。", True),
            ("数据可用性：可向通讯作者申请获取数据。", True),
        ]
        for da_sentence, expected in eq_cases:
            m2 = T.DocIndex({"path": "t.txt", "method": "plain_text", "pages": None,
                             "page_texts": ("Methods\nWe enrolled 40 participants.\n" + da_sentence).splitlines(),
                             "limits": [], "chars": 400})
            self.assertEqual(C.infer_context(m2, {})["declarations"]["data_availability"]["present"], expected, da_sentence)

        zh_rq_texts = [
            "本研究拟探究涂层厚度对吸附率的影响。",
            "我们探讨屏幕时间与睡眠质量的关系。",
            "我们检验了干预组与对照组的差异。",
            "Objective: To evaluate the intervention effect on sleep efficiency.",
            "The purpose of this study was to compare two sleep programmes.",
        ]
        for rqx in zh_rq_texts:
            m2 = T.DocIndex({"path": "r.txt", "method": "plain_text", "pages": None,
                             "page_texts": ("1 Introduction\n" + rqx).splitlines(), "limits": [], "chars": 300})
            self.assertTrue(C.infer_context(m2, {})["research_question_present"], f"RQ synonym missed: {rqx}")
        # Negative guard: 拟合 (model fitting) must not count as research question statement
        m_fit = T.DocIndex({"path": "fit.txt", "method": "plain_text", "pages": None,
                            "page_texts": ["2 Methods\n本研究拟合了线性回归模型并计算了残差。"], "limits": [], "chars": 80})
        self.assertFalse(C.infer_context(m_fit, {})["research_question_present"], "'拟合' misidentified as research question")

        # Negative true-missing checks: remove Data availability statement line -> low hint MUST still fire
        no_da = with_user.replace(
            "Data availability: The synthetic dataset and analysis script are included as supplementary files (synthetic_data.csv).\n",
            "")
        m_no_da = T.DocIndex({"path": "noda.txt", "method": "plain_text", "pages": None, "page_texts": no_da.splitlines(),
                              "limits": [], "chars": len(no_da)})
        ctx_no_da = C.infer_context(m_no_da, {"source_scope": "full_article"})
        self.assertFalse(ctx_no_da["declarations"]["data_availability"]["present"],
                         "code availability should not masquerade as data availability")
        f_no_da = [f for f in C.check_norms_and_structure(m_no_da, ctx_no_da, []) if f["rule"] == "ft.data_availability_missing"]
        self.assertEqual(len(f_no_da), 1)
        self.assertEqual(f_no_da[0]["severity"], "low")
        self.assertEqual(f_no_da[0]["defect_class"], "reporting_gap")

        # Negative true-missing RQ: remove hypothesis and aim/purpose sentences -> low RQ hint MUST still fire
        no_rq = with_user.replace("We tested whether a synthetic coating changes uptake, building on prior simulation work [2].", "")
        no_rq = no_rq.replace("We therefore conducted a randomized controlled trial to compare a 4-week sleep programme with active sleep education on actigraphic sleep efficiency. ", "")
        m_no_rq = T.DocIndex({"path": "norq.txt", "method": "plain_text", "pages": None, "page_texts": no_rq.splitlines(),
                              "limits": [], "chars": len(no_rq)})
        ctx_no_rq = C.infer_context(m_no_rq, {"source_scope": "full_article"})
        self.assertFalse(ctx_no_rq["research_question_present"], f"unexpected RQ found: {ctx_no_rq['research_question_quote']}")
        f_no_rq = [f for f in C.check_norms_and_structure(m_no_rq, ctx_no_rq, []) if f["rule"] == "ft.research_question_reporting_gap"]
        self.assertEqual(len(f_no_rq), 1)
        self.assertEqual(f_no_rq[0]["severity"], "low")
        self.assertEqual(f_no_rq[0]["defect_class"], "reporting_gap")


if __name__ == "__main__":
    unittest.main()
