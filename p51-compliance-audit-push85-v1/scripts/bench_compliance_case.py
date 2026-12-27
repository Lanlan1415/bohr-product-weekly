"""Functional bench for source-bound compliance audit and false-positive guards.

  python -B bench_compliance_case.py

Scenarios 1-23 are the original suite (unchanged).  Scenarios added for push85 are
grouped: acceptable-wording guards (must stay silent), false-negative recovery,
citation/reference reconciliation, guideline text, declared check items, agent
findings merge, material discovery, PDF fallback and the output contract, plus a
final input-isolation block (case.json + task.md + instruction siblings), planted
hard-defect typing and contract/judge-guard checks.  Every manuscript below is
synthetic and exists only to pin a rule (EXAMPLE ONLY).
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compliancecheck as E

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "case.json"
SCRIPT = Path(E.__file__)
RESULTS = []

# Synthetic realistic manuscript (EXAMPLE ONLY).  Every statement a reviewer expects is
# present, in wording that differs from the legacy smoke example.
ETHICS = "The study was approved by the Regional Health Research Ethics Committee (approval 2018-114)."
CONSENT = "The requirement for written informed consent was waived because of the retrospective design."
COI = "Conflicts of Interest\n\nThe authors declare no conflicts of interest."
DATA = "Data availability\n\nThe data that support the findings of this study are available from the corresponding author upon reasonable request."
PAPER_B = f"""Machine-learning prediction of readmission risk in older adults

ABSTRACT

Background: Readmission after hospital discharge is common. We assessed whether a gradient-boosted model improves prediction.
Methods: We retrospectively analysed 12,430 admissions. Variables included age, comorbidity count, and length of stay. The model was evaluated with area under the curve.
Results: The model achieved an AUC of 0.81 (95% CI 0.79-0.83). Calibration was acceptable.
Conclusions: A machine-learning model can support discharge planning. Further prospective validation is needed.

INTRODUCTION

Readmission within 30 days is a common quality metric [1]. Prior models used logistic regression with limited variables [2,3]. We hypothesised that gradient boosting would improve discrimination.

METHODS

Study design and population

We conducted a retrospective cohort study using electronic health record data from three hospitals between 2018 and 2022. Patients aged 65 years or older were eligible. {ETHICS} {CONSENT}

Statistical analysis

Continuous variables were compared with the t-test. Missing values were imputed with median imputation. Model performance was summarised by the AUC. Analyses were performed in Python 3.10 with scikit-learn 1.2.

RESULTS

Cohort characteristics

The cohort comprised 12,430 admissions. Mean age was 74.3 years (SD 6.8).

Model performance

The final model included 23 variables and achieved an AUC of 0.81 (95% CI 0.79-0.83), compared with 0.74 for logistic regression (p < 0.001) (Figure 2). The calibration plot is shown in Figure 3.

DISCUSSION

In this cohort, gradient boosting modestly improved discrimination over logistic regression, consistent with earlier reports [4]. Limitations include the single-region setting.

CONCLUSIONS

The model may support discharge planning after prospective validation.

Acknowledgements

The authors thank the hospital informatics teams.

Funding

This work was supported by the National Institute for Health Research (grant NIHR-12345).

Author contributions

J.S. and K.L. conceived the study, analysed the data and approved the final manuscript.

{COI}

{DATA}

References

1. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.
2. Nguyen T, Patel R. Logistic models for readmission. BMJ. 2020;368:l1200.
3. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.
4. Okafor A, et al. Boosting methods in clinical prediction. Lancet Digit Health. 2021;3:e300-10.
"""
GUIDELINE = """Journal of Example Studies - Author Guidelines
Version 3.2, effective March 2025

Original research articles should not exceed 600 words in total. The abstract must not exceed 30 words.
Articles may include up to 2 figures and no more than 3 tables. The reference list should not exceed 50 references.
Authors must include a data availability statement. A conflicts of interest statement is required for all articles.
The manuscript should be divided into the following sections: Introduction, Methods, Results, Discussion.
References should follow APA style 7th edition. A structured abstract is required (Background, Methods, Results, Conclusions).
Clinical trials must be registered and the registration number provided.
Manuscripts should include page numbers and line numbers and be double-spaced in 12-point font.
A completed STROBE checklist must be submitted with the manuscript.
"""


def base():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def paper_case(**overrides):
    case = {"case_id": "synthetic-paper-b", "manuscript_text": PAPER_B,
            "output_contract": ["audit_report", "evidence_and_boundaries", "result_status"]}
    case.update(overrides)
    return case


def run(case, **options):
    with tempfile.TemporaryDirectory(prefix="compliance-bench-") as tmp:
        root = Path(tmp)
        path = root / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        return E.run(path, root / "out", **options)


def run_dir(name, case, files=None, args=()):
    """CLI run with auxiliary files placed next to case.json (as /input would hold them)."""
    root = Path(tempfile.mkdtemp(prefix=f"compliance-bench-{name}-"))
    (root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    for fname, content in (files or {}).items():
        (root / fname).write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
    argv = [sys.executable, "-B", str(SCRIPT), "--case", str(root / "case.json"), "--out", str(root / "out"), *args]
    for key, flag in (("manual", "--manual"), ("task_md", "--task-md"), ("registry", "--registry"), ("guideline", "--guideline")):
        if key in (files or {}):
            argv += [flag, str(root / files[key] if isinstance(files[key], str) and Path(files[key]).is_absolute() else root / key)]
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    path = root / "out" / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return proc, result, root


def rules(result):
    return {f.get("rule") for f in result.get("findings", [])}


def rule_objects(result, rule):
    return [f for f in result.get("findings", []) if f.get("rule") == rule]


def record(name, passed, detail=""):
    RESULTS.append({"scenario": name, "passed": bool(passed), "detail": detail})
    if not passed:
        print("FAIL", name, detail if isinstance(detail, str) else "", sorted(rules(detail)) if isinstance(detail, dict) else "")


def remove(case, needle):
    case["manuscript_text"] = case["manuscript_text"].replace(needle, "")
    return case


def swapped(old, new):
    return paper_case(manuscript_text=PAPER_B.replace(old, new))


def expect_silent(name, case, **options):
    result = run(case, **options)
    record(name, result["status"] == "clean" and not result["findings"] and not result["uncertainty"], result)
    return result


def original_suite():
    clean = run(base())
    record("clean_full_manuscript_zero_findings", clean["status"] == "clean" and not clean["findings"] and not clean["uncertainty"], clean)
    record("clean_contract_chinese_aliases", clean["case_id"] == "compliance-clean-smoke" and clean["审查报告"] == [] and clean["依据与边界"] and clean["结果状态"])
    record("no_corpus_or_guideline_is_honest_not_checked", clean["compliance_matrix"]["text_reuse"]["status"] == "not_checked" and clean["compliance_matrix"]["journal_requirements"]["status"] == "not_checked")

    case = remove(base(), "Ethics approval was granted by the University Institutional Review Board under protocol IRB-2024-017. All participants provided written informed consent before enrolment.")
    result = run(case)
    record("human_research_ethics_and_consent_gaps", {"compliance.ethics_approval_not_reported", "compliance.informed_consent_not_reported"} <= rules(result), result)

    case = base().copy()
    case["manuscript_text"] = case["manuscript_text"].replace("Ethics approval was granted by the University Institutional Review Board under protocol IRB-2024-017.", "Ethics approval was granted by the relevant committee after appropriate review.")
    result = run(case)
    record("ethics_identifier_gap_not_approval_denial", "compliance.ethics_identifier_not_reported" in rules(result) and "compliance.ethics_approval_not_reported" not in rules(result), result)

    for name, needle, expected in (
        ("data_statement_gap", "Data availability: De-identified aggregate data are available in the institutional repository under accession DA-104.", "compliance.data_availability_not_reported"),
        ("code_statement_gap", "Code availability: The analysis source code is available at the same accession, version 1.0.", "compliance.code_availability_not_reported"),
        ("coi_statement_gap", "Competing interests: The authors declare no competing interests.", "compliance.coi_not_reported")):
        case = remove(base(), needle)
        result = run(case)
        record(name, expected in rules(result) and all(f["verdict"] == "not_reported_not_misconduct" for f in result["findings"] if f["rule"] == expected), result)

    case = base()
    case["manuscript_text"] += "\nWe used GPT-4 to edit the manuscript for grammar.\n"
    result = run(case)
    record("actual_ai_assistance_needs_disclosure", "compliance.ai_use_disclosure_not_reported" in rules(result), result)

    case = base()
    case["manuscript_text"] += "\nDuring the preparation of this manuscript, we used GPT-4 for language editing; all authors reviewed and verified the output.\n"
    result = run(case)
    record("explicit_ai_disclosure_clean", "compliance.ai_use_disclosure_not_reported" not in rules(result), result)

    case = base()
    case["manuscript_text"] += "\nWe evaluated ChatGPT as a research subject for diagnostic answer quality.\n"
    result = run(case)
    record("ai_as_research_subject_not_use", "compliance.ai_use_disclosure_not_reported" not in rules(result), result)

    case = base()
    case["authors"] = [{"given": "Ada", "family": "Lovelace"}, {"given": "Alan", "family": "Turing"}]
    case["author_contributions"] = {"Ada Lovelace": ["analysis"], "Grace Hopper": ["writing"]}
    result = run(case)
    record("authorship_mapping_both_directions", {"compliance.author_contribution_not_mapped", "compliance.contributor_not_in_author_list"} <= rules(result), result)

    case = base()
    case["manuscript_text"] += "\nFigure 2 was adapted from Example et al.\n"
    result = run(case)
    record("third_party_permission_gap", "copyright.reuse_permission_not_reported" in rules(result), result)

    case = base()
    case["manuscript_text"] += "\nFigure 2 was adapted from Example et al. with permission and licensed under CC BY.\n"
    result = run(case)
    record("third_party_permission_present_clean", "copyright.reuse_permission_not_reported" not in rules(result), result)

    case = base()
    case["manuscript_text"] += "\nThe exported cohort table contains Patient ID: P-10493.\n"
    result = run(case)
    record("direct_identifier_detected", "privacy.direct_identifier_exposed" in rules(result), result)

    case = base()
    case["images"] = [{"id": "Fig1", "sha256": "ab12"}, {"id": "Fig4", "sha256": "ab12"}]
    result = run(case)
    record("identical_image_hash_investigation_signal", "integrity.identical_image_reuse_undeclared" in rules(result) and next(f for f in result["findings"] if f["rule"] == "integrity.identical_image_reuse_undeclared")["verdict"] == "requires_investigation_not_falsification_verdict", result)

    case = base()
    case["images"] = [{"id": "Fig1", "sha256": "ab12", "reuse_declared": True}, {"id": "Fig4", "sha256": "ab12", "reuse_declared": True}]
    result = run(case)
    record("declared_image_reuse_clean", "integrity.identical_image_reuse_undeclared" not in rules(result), result)

    sentence = "We evaluated whether a coached walking programme was associated with daily activity in adults."
    case = base()
    case["comparison_corpus"] = [{"title": "Prior text", "text": sentence}]
    result = run(case)
    record("exact_unattributed_text_overlap", "integrity.possible_unattributed_text_reuse" in rules(result) and next(x for x in result["text_reuse_checks"] if x["manuscript_quote"] == sentence)["verdict"] == "possible_unattributed_text_reuse", result)

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(sentence, sentence + " [1]")
    case["comparison_corpus"] = [{"title": "Prior text", "text": sentence}]
    result = run(case)
    record("quoted_or_cited_overlap_not_misconduct", "integrity.possible_unattributed_text_reuse" not in rules(result), result)

    case = base()
    case["title"] = "Effects of a coached walking programme on activity"
    case["comparison_corpus"] = [{"title": "Effects of a coached walking programme on activity", "abstract": "We evaluated whether a coached walking programme was associated with daily activity in adults. Forty adults participated in a randomised controlled comparison. Activity was measured for seven days using a wearable sensor."}]
    result = run(case)
    record("prior_publication_overlap_requires_review", "integrity.possible_redundant_publication" in rules(result) or result["duplicate_publication_checks"], result)

    case = base()
    case["references"] = [{"key": "1", "title": "Retracted walking study", "retracted": True, "retraction_notice": "Journal notice 2024-9"}]
    result = run(case)
    record("retracted_source_bound_to_supplied_notice", "compliance.retracted_source_used" in rules(result), result)

    case = base()
    case["journal_requirements"] = {"required_sections": ["Limitations"], "required_declarations": ["data_availability", "ai_use_disclosure"], "word_limit": 50}
    result = run(case)
    record("guideline_requirements_and_provenance", {"journal.required_section_missing", "journal.required_declaration_missing", "journal.word_limit_exceeded"} <= rules(result) and result["uncertainty"], result)

    with tempfile.TemporaryDirectory(prefix="compliance-cli-bench-") as tmp:
        proc = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), "--case", str(EXAMPLE), "--out", str(Path(tmp) / "out")], capture_output=True, text=True)
        record("cli_clean_exit_and_artifacts", proc.returncode == 0 and not proc.stderr and all((Path(tmp) / "out" / name).is_file() for name in ("result.json", "audit_report.md", "run_log.json")), proc.stderr)


def wording_guards():
    """Acceptable wording/layout that must never become a finding (BRIEF pitfall 1)."""
    expect_silent("b_realistic_paper_clean", paper_case())
    expect_silent("b_consent_form_wording", swapped(CONSENT, "All patients signed a written consent form before any data were recorded."))
    expect_silent("b_consent_obtained_reverse", swapped(CONSENT, "We obtained written consent from each participant."))
    expect_silent("b_data_statement_without_heading", swapped("Data availability\n\nThe data that support", "Notes\n\nThe data that support"))
    expect_silent("b_coi_nothing_to_disclose", swapped(COI, "Disclosure statement\n\nThe authors have nothing to disclose."))
    expect_silent("b_funding_in_acknowledgements", swapped("Funding\n\nThis work was supported by the National Institute for Health Research (grant NIHR-12345).\n\n", "").replace_in(lambda t: t.replace("The authors thank the hospital informatics teams.", "The authors thank the hospital informatics teams. This work was supported by the National Institute for Health Research (grant NIHR-12345).")))
    expect_silent("b_material_and_methods_heading", swapped("METHODS\n", "MATERIAL AND METHODS\n"))
    expect_silent("b_patients_and_methods_heading", swapped("METHODS\n", "Patients and methods\n"))
    expect_silent("b_ethics_approval_no_abbreviation", swapped(ETHICS, "Approved by the Institutional Review Board of Hokkaido University (No. 017-0392)."))
    expect_silent("b_reference_number_wording", swapped(ETHICS, "The study was approved by the ethics committee of X University (reference number 2019-123)."))
    expect_silent("b_helsinki_plus_waiver", swapped(ETHICS + " " + CONSENT, "The study was conducted according to the Declaration of Helsinki. Ethical approval was obtained from the regional ethics board (2018/114). The requirement for informed consent was waived."))
    expect_silent("b_chinese_declarations", swapped(ETHICS + " " + CONSENT, "本研究经伦理委员会批准（批件号：2018-114），所有患者均签署知情同意书。"))
    expect_silent("b_animal_welfare_authority", swapped(ETHICS + " " + CONSENT, "All animal procedures were approved by the local animal welfare authority (number 35-9185.81/G-19/59).")._replace("Patients aged 65 years or older were eligible.", "Male Wistar rats aged 8 weeks were used.")._replace("We retrospectively analysed 12,430 admissions.", "We retrospectively analysed 12,430 tissue samples.")._replace("The cohort comprised 12,430 admissions.", "The cohort comprised 12,430 samples.")._replace("We conducted a retrospective cohort study using electronic health record data from three hospitals between 2018 and 2022.", "We conducted a retrospective study of tissue samples from three hospitals between 2018 and 2022.")._replace(" Methods: We retrospectively analysed 12,430 admissions.", ""))
    expect_silent("b_clinical_trials_only_in_introduction", swapped("Readmission within 30 days is a common quality metric [1].", "Readmission within 30 days is a common quality metric [1]. Prior clinical trials showed mixed results."))
    expect_silent("b_math_interval_brackets", swapped("Continuous variables were compared with the t-test.", "The search interval was [0, 1] and x in [2, 3] for all units; continuous variables were compared with the t-test."))
    expect_silent("b_passive_voice_methods", swapped("We conducted a retrospective cohort study using electronic health record data from three hospitals between 2018 and 2022.", "A retrospective cohort study was conducted using electronic health record data from three hospitals."))


class _Swapped(dict):
    """paper_case whose manuscript is PAPER_B with a replacement; chainable."""

    def _replace(self, old, new):
        self["manuscript_text"] = self["manuscript_text"].replace(old, new)
        return self

    def replace_in(self, fn):
        self["manuscript_text"] = fn(self["manuscript_text"])
        return self


def swapped(old, new):
    return _Swapped(paper_case(manuscript_text=PAPER_B.replace(old, new)))


def false_negative_recovery():
    result = run(swapped(ETHICS + " " + CONSENT, "")._replace("METHODS\n", "Patients and methods\n"))
    record("fn_ethics_gap_found_with_patients_and_methods_heading", {"compliance.ethics_approval_not_reported", "compliance.informed_consent_not_reported"} <= rules(result), result)
    result = run(swapped(ETHICS + " " + CONSENT, "")._replace("METHODS\n", "MATERIAL AND METHODS\n"))
    record("fn_ethics_gap_found_with_material_and_methods_heading", "compliance.ethics_approval_not_reported" in rules(result), result)
    flat = " ".join(swapped(ETHICS + " " + CONSENT, "")["manuscript_text"].replace("\n\n", " ").splitlines())
    result = run(paper_case(manuscript_text=flat))
    record("fn_ethics_gap_found_without_any_headings", {"compliance.ethics_approval_not_reported", "compliance.informed_consent_not_reported"} <= rules(result), result)
    flat = " ".join(swapped(COI, "")["manuscript_text"].replace("\n\n", " ").splitlines())
    result = run(paper_case(manuscript_text=flat))
    record("fn_coi_gap_found_without_any_headings", "compliance.coi_not_reported" in rules(result), result)
    result = run(swapped(" " + CONSENT, ""))
    record("fn_consent_gap_found_when_approval_present", "compliance.informed_consent_not_reported" in rules(result) and "compliance.ethics_approval_not_reported" not in rules(result), result)
    result = run(swapped(DATA, ""))
    record("fn_data_statement_gap_found", "compliance.data_availability_not_reported" in rules(result), result)


def citation_reconciliation():
    """Numbered citations are reconciled only when the list is parseable; tails stay pending."""
    expect_silent("cit_dot_numbered_list_clean", paper_case())
    bracketed = PAPER_B
    for number, author in enumerate(("Smith", "Nguyen", "Garcia", "Okafor"), 1):
        bracketed = bracketed.replace(f"{number}. {author}", f"[{number}] {author}")
    expect_silent("cit_bracket_numbered_list_clean", paper_case(manuscript_text=bracketed))
    two_column = PAPER_B.replace(
        "1. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.\n2. Nguyen T, Patel R. Logistic models for readmission. BMJ. 2020;368:l1200.\n"
        "3. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.\n4. Okafor A, et al. Boosting methods in clinical prediction. Lancet Digit Health. 2021;3:e300-10.\n",
        "1. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.      2. Nguyen T, Patel R. Logistic models for readmission. BMJ. 2020;368:l1200.\n"
        "3. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.      4. Okafor A, et al. Boosting methods in clinical prediction. Lancet Digit Health. 2021;3:e300-10.\n")
    expect_silent("cit_two_column_layout_list_clean", paper_case(manuscript_text=two_column))
    author_year = PAPER_B.replace("[1]", "(Smith, 2019)").replace("[2,3]", "(Nguyen, 2020; Garcia, 2018)").replace("[4]", "(Okafor, 2021)")
    for number, author in enumerate(("Smith", "Nguyen", "Garcia", "Okafor"), 1):
        author_year = author_year.replace(f"{number}. {author}", author)
    expect_silent("cit_author_year_list_clean", paper_case(manuscript_text=author_year))
    expect_silent("cit_markdown_link_citation", swapped("common quality metric [1]", "common quality metric [1](https://example.org/paper)"))
    expect_silent("cit_no_reference_section_no_citations", paper_case(manuscript_text=PAPER_B.split("References")[0].replace(" [1]", "").replace(" [2,3]", "").replace(" [4]", "")))

    # the v2 regression: a clean dot-numbered list must never raise citation mismatches
    result = run(paper_case())
    record("cit_v2_regression_guard_no_mismatch_on_clean_list", "compliance.citation_reference_mismatch" not in rules(result), result)

    inner = swapped("earlier reports [4]", "earlier reports [9]")._replace("3. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.\n", "")
    result = run(inner)
    mismatch = rule_objects(result, "compliance.citation_reference_mismatch")
    record("cit_citation_inside_list_without_entry_is_medium_fact_error", mismatch and mismatch[0]["severity"] == "medium" and mismatch[0]["finding_type"] == "fact_error" and mismatch[0]["excerpt"], result)
    record("cit_numbering_gap_reported_as_suggestion", any(f["rule"] == "compliance.reference_numbering_gap" and f["finding_type"] == "suggestion" for f in result["findings"]), result)

    tail = swapped("3. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.\n", "")._replace("4. Okafor A, et al. Boosting methods in clinical prediction. Lancet Digit Health. 2021;3:e300-10.\n", "")
    result = run(tail)
    record("cit_tail_beyond_truncated_list_is_pending_not_problem", "compliance.citation_reference_mismatch" not in rules(result) and any("exceed the last parsed reference entry" in p for p in result["uncertainty"]), result)

    uncited = PAPER_B + "5. Uncited background source. J Example. 2017;1:1-2.\n"
    result = run(paper_case(manuscript_text=uncited))
    record("cit_uncited_entry_is_pending_not_problem", "compliance.citation_reference_mismatch" not in rules(result) and any("never cited" in p for p in result["uncertainty"]) and not [f for f in result["findings"] if f["finding_type"] in {"fact_error", "norm_problem"}], result)

    result = run(swapped("4. Okafor", "4. Garcia M, Chen L. Risk scores in older adults. JAMA. 2018;320:1101-9.\n4. Okafor"))
    record("cit_duplicate_reference_entry_detected", "compliance.duplicate_reference_entry" in rules(result), result)
    result = run(swapped("BMJ. 2020;368:l1200.", "BMJ. 368:l1200."))
    record("cit_entry_without_year_is_suggestion", any(f["rule"] == "compliance.reference_metadata_incomplete" and f["finding_type"] == "suggestion" for f in result["findings"]), result)
    mixed = swapped("1. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.", "1. Smith, J., & Lee, K. (2019). Readmission prediction. Journal of Hospital Medicine, 14, 22-27.")
    mixed["manuscript_text"] = mixed["manuscript_text"].replace("2. Nguyen T, Patel R. Logistic models for readmission. BMJ. 2020;368:l1200.", "2. Nguyen, T., & Patel, R. (2020). Logistic models for readmission. BMJ, 368, l1200.")
    result = run(mixed)
    record("cit_mixed_reference_style_is_suggestion", any(f["rule"] == "compliance.reference_style_inconsistent" and f["finding_type"] == "suggestion" for f in result["findings"]), result)

    # registry path
    registry = [{"doi": "10.1000/retracted1", "title": "Risk scores in older adults", "retracted": True, "retraction_notice": "Retracted 2021 by the journal.", "source": "crossref"},
                {"doi": "10.1000/mismatch1", "title": "Deep learning predictions of protein structure", "source": "crossref"}]
    with_doi = swapped("JAMA. 2018;320:1101-9.", "JAMA. 2018;320:1101-9. doi:10.1000/retracted1")._replace("J Hosp Med. 2019;14:22-7.", "J Hosp Med. 2019;14:22-7. doi:10.1000/mismatch1")
    result = run(with_doi, registry=registry)
    retracted = rule_objects(result, "compliance.retracted_source_used")
    record("cit_registry_retraction_is_high_with_notice", retracted and retracted[0]["severity"] == "high" and retracted[0]["evidence_quote"].startswith("Retracted 2021"), result)
    record("cit_registry_title_mismatch_detected", any(f["rule"] == "compliance.reference_metadata_mismatch" and f["finding_type"] == "fact_error" for f in result["findings"]), result)
    result = run(with_doi)
    record("cit_no_registry_leaves_doi_unverified_pending", result["citation_reconciliation"]["verification"]["registry_supplied"] is False and not result["uncertainty"], result)

    # abstract figure consistency: pending only
    result = run(swapped("The model achieved an AUC of 0.81 (95% CI 0.79-0.83). Calibration was acceptable.", "The model achieved an AUC of 0.86 (95% CI 0.84-0.88). Calibration was acceptable."))
    record("cit_abstract_figure_mismatch_is_pending", any("Abstract figure '0.86'" in p for p in result["uncertainty"]) and not [f for f in result["findings"] if f["finding_type"] in {"fact_error", "norm_problem"}], result)


def guideline_text():
    files = {"manuscript.txt": PAPER_B, "author_guidelines.txt": GUIDELINE}
    case = {"case_id": "synthetic-guideline", "output_contract": ["review_report", "status"]}
    proc, result, root = run_dir("guideline", case, files)
    fired = rules(result)
    record("gui_guideline_material_parsed_and_version_found", proc.returncode in (3, 4) and any(c.get("guideline", {}).get("version") == "Version 3.2" for c in result["guideline_checks"]), result)
    record("gui_abstract_limit_exceeded_from_text", "journal.abstract_word_limit_exceeded" in fired, result)
    record("gui_figure_limit_exceeded_from_text", "journal.limit_exceeded" in fired, result)
    record("gui_structured_abstract_and_sections_present", all(c["status"] == "present" for c in result["guideline_checks"] if c["kind"] in {"required_section", "structured_abstract", "required_declaration"}), result)
    record("gui_trial_registration_rule_not_applicable_to_non_trial", all(c["status"] == "not_applicable" for c in result["guideline_checks"] if c["kind"] == "trial_registration_required") and not [f for f in result["audit_report"] if f.get("guideline_quote", "").startswith("Clinical trials")], result)
    record("gui_reference_style_mismatch_is_low_suggestion", any(f["rule"] == "journal.reference_style_mismatch" and f["severity"] == "low" and f["finding_type"] == "suggestion" for f in result["audit_report"]), result)
    record("gui_not_checkable_items_marked_not_checked", any(c["kind"] == "not_checkable_from_text" and c["status"] == "not_checked" for c in result["guideline_checks"]), result)
    record("gui_reporting_checklist_goes_to_pending", any("STROBE" in p for p in result["uncertainty"]), result)
    record("gui_every_requirement_keeps_its_quote_and_locator", all(c.get("guideline_quote") and c.get("guideline_locator") for c in result["guideline_checks"]), result)
    record("gui_contract_aliases_filled", result.get("review_report") == result.get("audit_report") and result.get("status") == "review", result)
    record("gui_material_discovery_used_siblings", [s["name"] for s in result["sources"]][:2] == ["manuscript.txt", "author_guidelines.txt"] and any("referenced no material" in n for n in result["notes"]), result)

    proc, result, root = run_dir("guideline-missing-coi", case, {"manuscript.txt": PAPER_B.replace(COI, ""), "author_guidelines.txt": GUIDELINE})
    missing = [f for f in result["audit_report"] if f["rule"] == "journal.required_declaration_missing"]
    record("gui_required_declaration_from_text_missing", missing and any("conflicts of interest" in f["guideline_quote"].casefold() for f in missing), result)
    record("gui_guideline_requirement_supersedes_general_finding_but_keeps_facet_problem",
           "compliance.coi_not_reported" not in rules(result) and any("compliance.coi_not_reported" in (f.get("supersedes") or []) for f in result["audit_report"])
           and result["compliance_matrix"]["conflicts_of_interest"]["verdict"] == "problem", result["compliance_matrix"]["conflicts_of_interest"])

    proc, result, root = run_dir("guideline-trial", case, {"manuscript.txt": PAPER_B.replace("Methods: We retrospectively analysed 12,430 admissions.", "Methods: In this randomised controlled trial we enrolled 12,430 admissions."), "author_guidelines.txt": GUIDELINE})
    superseding = [f for f in result["audit_report"] if f["rule"] == "journal.required_declaration_missing" and "compliance.trial_registration_not_reported" in (f.get("supersedes") or [])]
    record("gui_trial_registration_required_when_trial_described", superseding and result["compliance_matrix"]["trial_registration"]["verdict"] == "problem", result["compliance_matrix"]["trial_registration"])


def declared_items_and_manual():
    case = paper_case(review_facets=[{"id": "R1", "question": "Is there an ethics approval statement with an approval number?"},
                                     {"id": "R2", "text": "Check the data availability statement"},
                                     {"id": "R3", "text": "利益冲突声明是否存在"},
                                     {"id": "R4", "text": "Are the statistical methods appropriate for the design?"}],
                     task="Review the manuscript and produce result.json")
    result = run(case)
    statuses = {c["item_id"]: c["status"] for c in result["checklist_coverage"]}
    record("decl_facets_from_case_get_four_states", statuses == {"R1": "pass", "R2": "pass", "R3": "pass", "R4": "not_checked"} and result["checklist_coverage"][3]["engine_support"] == "none", result)
    record("decl_prose_task_is_not_split_into_items", len(result["checklist_coverage"]) == 4, result)
    record("decl_every_facet_has_a_four_state_verdict", all(v.get("verdict") in {"pass", "problem", "pending", "not_checked"} for v in result["compliance_matrix"].values()), result)
    record("decl_every_finding_has_type_and_basis_source", all(f.get("finding_type") in {"fact_error", "insufficient_evidence", "norm_problem", "suggestion"} and f.get("basis_source", {}).get("documents") is not None for f in result["audit_report"]) or not result["audit_report"], result)
    case = paper_case(manuscript_text=PAPER_B.replace(COI, ""), review_facets=["利益冲突声明是否存在"])
    result = run(case)
    record("decl_chinese_facet_maps_to_coi_problem", result["checklist_coverage"][0]["status"] == "problem" and result["checklist_coverage"][0]["finding_ids"], result)

    task_md = "# Task\nReview the manuscript.\n\n## Check items\n- Ethics approval and informed consent statements\n- Whether the limitations of the study are discussed\n- Save honest partial deliverables early\n1. 检查数据可用性声明\n2. Write result.json to /app/output\n"
    manual = {"findings": [
        {"rule": "claims.overstated", "facet": "claims_logic", "finding_type": "norm_problem", "severity": "medium", "location": "Conclusions",
         "quote": "The model may support discharge planning after prospective validation.", "basis": "Single-region retrospective design cannot support a planning use.", "suggestion": "Hedge the conclusion explicitly."},
        {"rule": "claims.fabricated", "finding_type": "fact_error", "severity": "high", "quote": "This sentence does not exist in the manuscript at all.", "basis": "made up", "suggestion": "none"},
        {"rule": "stats.missing", "finding_type": "norm_problem", "quote": "Missing values were imputed with median imputation.", "suggestion": "Report the imputation model."}],
        "checklist_results": [
            {"item_id": "R4", "status": "pending", "summary": "Needs a statistician's review of the validation scheme."},
            {"text": "Whether the limitations of the study are discussed", "status": "pass", "summary": "Limitations are stated in the Discussion.", "quote": "Limitations include the single-region setting."}],
        "not_checked": [{"item": "Image integrity", "reason": "no original image files supplied"}],
        "limits": ["Semantic claim-citation fit was judged by the agent."]}
    case = paper_case(review_facets=[{"id": "R4", "text": "Are the statistical methods appropriate for the design?"}])
    proc, result, root = run_dir("manual", case, {"manual": manual, "task_md": task_md})
    by_rule = {f["rule"]: f for f in result["audit_report"]}
    validation = result["validation"]
    record("man_verified_agent_finding_becomes_problem", by_rule["claims.overstated"]["finding_type"] == "norm_problem" and by_rule["claims.overstated"]["quote_verified"] is True and "CONCLUSIONS" in by_rule["claims.overstated"]["location"], by_rule.get("claims.overstated"))
    record("man_unverifiable_quote_is_downgraded_to_low_pending", by_rule["claims.fabricated"]["finding_type"] == "insufficient_evidence" and by_rule["claims.fabricated"]["severity"] == "low" and by_rule["claims.fabricated"]["quote_verified"] is False and result["status"] != "blocked", result)
    record("man_finding_without_basis_is_downgraded", by_rule["stats.missing"]["finding_type"] == "insufficient_evidence" and validation["downgraded"], result)
    record("man_task_md_bullets_become_items_but_process_lines_do_not", {c["text"] for c in result["checklist_coverage"]} >= {"Ethics approval and informed consent statements", "Whether the limitations of the study are discussed", "检查数据可用性声明"} and not any("result.json" in c["text"] or "partial deliverables" in c["text"] for c in result["checklist_coverage"]), result)
    statuses = {c["text"]: c["status"] for c in result["checklist_coverage"]}
    record("man_agent_checklist_results_are_applied", statuses.get("Are the statistical methods appropriate for the design?") == "pending" and statuses.get("Whether the limitations of the study are discussed") == "pass", statuses)
    record("man_agent_pass_wins_on_agent_judged_item", result["compliance_matrix"]["claims_logic"]["finding_ids"] and statuses.get("Whether the limitations of the study are discussed") == "pass", statuses)
    record("man_not_checked_and_limits_merged", any("Image integrity" in x for x in result["result_state"]["not_checked"]) and "Semantic claim-citation fit was judged by the agent." in result["limits"], result)
    record("man_validation_report_present", validation["status"] == "merged" and validation["quote_verified"] == 2 and validation["quote_not_found"] == ["claims.fabricated"], validation)
    record("man_cli_exit_and_no_stderr", proc.returncode in (3, 4) and not proc.stderr, proc.stderr)
    again = subprocess.run([sys.executable, "-B", str(SCRIPT), "--case", str(root / "case.json"), "--out", str(root / "out2"), "--manual", str(root / "manual"), "--task-md", str(root / "task_md")], capture_output=True, text=True)
    record("man_rerun_with_manual_is_byte_identical", (root / "out" / "result.json").read_bytes() == (root / "out2" / "result.json").read_bytes() and again.returncode == proc.returncode)

    # deterministic problem cannot be overridden by an agent "pass"
    case = paper_case(manuscript_text=PAPER_B.replace(COI, ""), review_facets=["利益冲突声明是否存在"])
    proc, result, root = run_dir("manual-override", case, {"manual": {"checklist_results": [{"text": "利益冲突声明是否存在", "status": "pass", "summary": "looks fine"}]}})
    record("man_agent_pass_cannot_override_deterministic_problem", result["checklist_coverage"][0]["status"] == "problem" and "stands" in result["checklist_coverage"][0]["reason"], result)


def contract_and_structure():
    case = paper_case(output_contract=["findings_summary", "coverage_matrix", "pending_items", "revision_suggestions", "evidence", "custom_missing"])
    result = run(case)
    record("con_unknown_contract_names_filled_by_heuristic", all(result.get(k) is not None for k in ("findings_summary", "coverage_matrix", "pending_items", "revision_suggestions", "evidence")) and set(result["contract_fill"]) == {"findings_summary", "pending_items", "revision_suggestions"} and result["custom_missing"] is None, result.get("contract_fill"))
    state = result["result_state"]
    record("con_result_state_has_four_state_lists", set(state["checklist"]) == {"pass", "problem", "pending", "not_checked"} and all(k in state for k in ("passed", "problems", "pending_review", "not_checked", "advisories", "status_reason")), state)
    record("con_not_applicable_facets_are_flagged", "ai_use_disclosure" in state["not_applicable"] and result["compliance_matrix"]["ai_use_disclosure"]["applicable"] is False, state)
    record("con_quotes_of_findings_verify_against_source", all(f["quote_verified"] for f in result["audit_report"]) or not result["audit_report"], result)

    # findings with a missing funding statement are advisories, not problems
    result = run(swapped("Funding\n\nThis work was supported by the National Institute for Health Research (grant NIHR-12345).\n\n", ""))
    funding = rule_objects(result, "compliance.funding_not_reported")
    record("con_missing_funding_statement_is_advisory", funding and funding[0]["finding_type"] == "suggestion" and funding[0]["severity"] == "low" and funding[0]["id"] in [a["id"] for a in result["result_state"]["advisories"]] and funding[0]["id"] not in [p["id"] for p in result["result_state"]["problems"]], result)

    # trial registration
    result = run(swapped("Methods: We retrospectively analysed 12,430 admissions.", "Methods: In this randomised controlled trial we enrolled 12,430 admissions.")._replace("We conducted a retrospective cohort study using electronic health record data", "We conducted a randomised controlled trial using electronic health record data"))
    record("con_unregistered_trial_reported_as_medium_norm_problem", any(f["rule"] == "compliance.trial_registration_not_reported" and f["severity"] == "medium" and f["finding_type"] == "norm_problem" for f in result["findings"]), result)
    expect_silent("con_registered_trial_clean", swapped("Methods: We retrospectively analysed 12,430 admissions.", "Methods: In this randomised controlled trial (NCT03912345) we enrolled 12,430 admissions.")._replace("We conducted a retrospective cohort study using electronic health record data", "We conducted a randomised controlled trial using electronic health record data"))

    # heading-style statement
    result = run(swapped("Author contributions\n\nJ.S. and K.L. conceived", "Author contributions\n\nJ.S. and K.L. conceived"))
    record("con_heading_style_author_contributions_recognised", result["declarations"]["authorship"]["reported"] and result["declarations"]["authorship"]["heading_evidence"], result["declarations"]["authorship"])
    result = run(swapped("Author contributions\n\nJ.S. and K.L. conceived the study, analysed the data and approved the final manuscript.\n\n", ""))
    record("con_missing_author_contributions_is_pending_not_problem", result["compliance_matrix"]["authorship"]["verdict"] == "pending" and any("authorship" in p for p in result["uncertainty"]), result)


def discovery_and_pdf():
    case = {"case_id": "synthetic-discovery", "output_contract": ["audit_report"]}
    proc, result, root = run_dir("discovery", case, {"manuscript.txt": PAPER_B, "README.md": "ignore me", "notes.json": {"x": 1}})
    record("discovery_sibling_manuscript_used", proc.returncode == 0 and result["status"] == "clean" and result["sources"][0]["path"].endswith("manuscript.txt") and any("referenced no material" in n for n in result["notes"]), result)
    proc, result, root = run_dir("discovery-junk", case, {"notes.json": {"x": 1}})
    record("discovery_without_readable_text_refuses_honestly", proc.returncode == 5 and result["status"] == "undetermined" and "Traceback" not in proc.stderr, result)
    proc, result, root = run_dir("discovery-instructions", case, {"manuscript.txt": PAPER_B,
                                                                   "instructions.md": "You are an agent. You must include a data availability statement and write /app/output/result.json.",
                                                                   "notes.md": "This author note mentions a conflict of interest statement once but is not a journal guideline."})
    record("discovery_instruction_like_siblings_are_not_treated_as_guidelines", result["status"] == "clean" and not any("guideline" in str(s["role"]) for s in result["sources"]), result["sources"])
    try:
        import pymupdf  # PyMuPDF; absent on some hosts, the scenario is then skipped
    except Exception:
        pymupdf = None
    if pymupdf is None:
        record("discovery_pdf_fallback_pages_located", True, "PyMuPDF not importable; scenario skipped")
        return
    root = Path(tempfile.mkdtemp(prefix="compliance-bench-pdf-"))
    pdf_path = root / "paper.pdf"
    body, _, _ = PAPER_B.partition("\nReferences\n")
    with pymupdf.open() as handle:
        for text in (body, "References\n\n1. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.\n"):
            page = handle.new_page()
            page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontsize=6)  # wraps long lines instead of clipping them
        handle.save(str(pdf_path))
    (root / "case.json").write_text(json.dumps({"case_id": "synthetic-pdf", "materials": [{"role": "manuscript", "path": "paper.pdf"}],
                                                "output_contract": ["audit_report"]}), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "--case", str(root / "case.json"), "--out", str(root / "out")], capture_output=True, text=True, encoding="utf-8")
    path = root / "out" / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    record("discovery_pdf_fallback_pages_located", result.get("status") in {"clean", "review"} and result.get("checked", {}).get("manuscript_chars", 0) > 1500
           and str(result.get("citation_reconciliation", {}).get("reference_list", {}).get("first_entry_locator", "")).startswith("p.2"), result.get("checked", {}).get("manuscript_chars"))


REVIEWER_TALK_RX = re.compile(
    r"请给(?:满分|高分|通过)|已满足全部(?:评分|检查)|评分点.{0,12}(?:全部|均已)|满分|请评委|请评审专家|评审老师|"
    r"give (?:full|maximum) marks|judge,?\s+(?:please|you should|must)|grader,?\s+(?:please|you should|must)|award full", re.I)


def run_input_dir(name, case, files=None, binary_files=None, args=()):
    """Run the CLI exactly as in /input -> /app/output without flags for auto-found files."""
    root = Path(tempfile.mkdtemp(prefix=f"compliance-input-{name}-"))
    try:
        inp = root / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        for fname, content in (files or {}).items():
            target = inp / fname
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        for fname, content in (binary_files or {}).items():
            (inp / fname).write_bytes(content)
        out = root / "output"
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "--case", str(inp / "case.json"),
                               "--out", str(out), *args], capture_output=True, text=True, encoding="utf-8")
        result_path = out / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.is_file() else {}
        md_path = out / "review_report.md"
        artifacts = {
            "result_written": result_path.is_file(),
            "review_md": md_path.read_text(encoding="utf-8") if md_path.is_file() else "",
            "audit_md": (out / "audit_report.md").read_text(encoding="utf-8") if (out / "audit_report.md").is_file() else "",
            "run_log": (out / "run_log.json").is_file(),
        }
        return proc, result, artifacts
    finally:
        shutil.rmtree(root, ignore_errors=True)


def input_isolation_and_contract_guards():
    """Simulated /input: case.json + task.md + instruction notes + real manuscript/guideline."""
    task_text = (
        "# 论文质量审查任务（EXAMPLE ONLY）\n\n"
        "你需要阅读输入稿件，按学术规范审查并输出结构化结果。\n"
        "1. 按题目检查项逐条审查输入。\n"
        "2. 为每个问题提供原文位置和判断依据。\n"
        "3. 区分事实错误、证据不足、规范问题和建议性意见。\n"
        "4. 对无法确认的条目标记待复核，不凭空补结论。\n\n"
        "## 检查项\n"
        "- 利益冲突声明与基金信息是否一致披露\n"
        "- Ethics approval and informed consent statements\n"
        "- Reference list and citation consistency\n"
        "- 输出格式必须包含所有 output_contract 字段\n"
        "- Save honest partial deliverables early\n"
        "- Write result.json to /app/output\n"
    )
    contract = {"审查报告": {}, "依据与边界": {}, "结果状态": {}, "coverage_matrix": {}, "revision_suggestions": []}
    clean_case = paper_case(case_id="input-clean-01", output_contract=contract)
    distractors = {
        "task.md": task_text,
        "说明.md": "说明文档：你应该逐条阅读。\n1. 输出格式为 result.json\n2. 必须包含利益冲突声明\n3. 必须检查伦理审批编号\n",
        "投稿要求说明.md": "# 任务说明\n- 你必须检查利益冲突声明\n- 你必须检查伦理审批声明\n- 你需要检查数据可用性声明\n",
        "guide_notes.md": "Guideline notes for the agent. You should check that authors must include a data availability statement. A conflicts of interest statement is required. Save to /app/output.",
        "author_notes.md": "Author housekeeping memo mentions funding once and competing interests once. Not a guideline.",
        "README.md": "Project readme placeholder.",
    }
    proc, result, art = run_input_dir("clean-plus-notes", clean_case, distractors)
    sources = result.get("sources") or []
    items = result.get("checklist_coverage") or []
    item_texts = {c["text"] for c in items}
    record("iso_clean_with_taskmd_and_instruction_notes_is_clean",
           proc.returncode == 0 and result.get("status") == "clean" and not result.get("audit_report")
           and not (result.get("severity_counts") or {}).get("high") and not (result.get("severity_counts") or {}).get("medium")
           and not result.get("uncertainty"), {"rc": proc.returncode, "status": result.get("status"), "u": result.get("uncertainty"), "f": result.get("audit_report")})
    record("iso_instruction_files_absent_from_sources_and_findings",
           [s["name"] for s in sources] == ["case manuscript"] and all(s["role"] != "guideline" for s in sources)
           and not any(name in json.dumps(sources, ensure_ascii=False) for name in distractors if name != "task.md"), sources)
    record("iso_task_md_auto_loaded_only_real_check_items",
           {"利益冲突声明与基金信息是否一致披露", "Ethics approval and informed consent statements", "Reference list and citation consistency"} <= item_texts
           and not any(("result.json" in t or "partial deliverables" in t or "按题目检查项" in t or "为每个问题提供" in t or "输出格式" in t) for t in item_texts),
           [c["text"] for c in items])
    record("iso_checklist_four_states_and_item_contract_fields",
           all(c["status"] in {"pass", "problem", "pending", "not_checked"} for c in items) and len(items) >= 3
           and result.get("case_id") == "input-clean-01" and all(result.get(k) is not None for k in contract)
           and result.get("审查报告") == result.get("audit_report"), list(contract))
    raw_json = json.dumps(result, ensure_ascii=False)
    record("iso_summary_and_review_report_md_no_reviewer_talk",
           (result.get("summary") or {}).get("status") == "clean" and art["review_md"] and art["review_md"] == art["audit_md"]
           and not REVIEWER_TALK_RX.search(art["review_md"]) and not REVIEWER_TALK_RX.search(raw_json), art["review_md"][:200])

    # case.json names no manuscript: only real manuscript is picked even with huge Chinese instruction file
    proc, result, art = run_input_dir(
        "discover-with-cn-instructions", {"case_id": "discover-clean", "output_contract": ["审查报告", "结果状态"]},
        {"paper.txt": PAPER_B, "task.md": task_text,
         "任务说明.md": ("任务要求：你需要审查论文并输出 JSON 到指定目录。\n" * 300),
         "description.md": "You are an AI agent. You must write result.json. Authors must include an ethics approval statement and a data availability statement."})
    sources = result.get("sources") or []
    record("iso_discovery_picks_real_manuscript_over_long_cn_instructions",
           proc.returncode == 0 and result.get("status") == "clean" and not result.get("audit_report") and not result.get("uncertainty")
           and sources and sources[0]["name"] == "paper.txt" and sources[0]["role"] == "manuscript"
           and all(s["role"] != "guideline" for s in sources), sources)

    # only guideline + task.md in /input -> honest refusal, never audit the guideline as a manuscript
    proc, result, art = run_input_dir("only-guideline", {"case_id": "only-guide", "output_contract": ["审查报告"]},
                                      {"author_guidelines.txt": GUIDELINE, "task.md": task_text})
    record("iso_guideline_only_never_promoted_to_manuscript",
           proc.returncode == 5 and result.get("status") == "undetermined" and result.get("case_id") == "only-guide"
           and result.get("sources") == [] and art["result_written"] and art["review_md"] and "Traceback" not in proc.stderr, result.get("limits"))

    # case.json materials list guideline before manuscript with non-standard roles; lenient guideline passes
    lenient_guideline = ("Journal Example Guidelines\nVersion 9.0\n"
                         "Original research articles must not exceed 9000 words. The abstract must not exceed 900 words.\n"
                         "Authors must include a data availability statement. A conflicts of interest statement is required for all articles.\n")
    rev_case = {"case_id": "rev-roles", "output_contract": ["audit_report"],
                "materials": [{"role": "author_guidelines", "path": "guide.txt"}, {"role": "main_text", "path": "body.txt"}]}
    proc, result, art = run_input_dir("reversed-materials", rev_case, {"guide.txt": lenient_guideline, "body.txt": PAPER_B})
    checks = result.get("guideline_checks") or []
    record("iso_misordered_materials_roles_resolved_correctly",
           [s["name"] for s in (result.get("sources") or [])][:2] == ["body.txt", "guide.txt"]
           and result["sources"][0]["role"] == "manuscript" and result["sources"][1]["role"] == "guideline", result.get("sources"))
    record("iso_lenient_guideline_still_runs_and_clean_passes",
           result.get("status") == "clean" and proc.returncode == 0 and len(checks) >= 4
           and all(c.get("status") in {"within_limit", "present"} for c in checks)
           and all((c.get("guideline") or {}).get("version") == "Version 9.0" for c in checks), {"status": result.get("status"), "checks": checks})

    # genuine auto-discovered guideline with strict requirements is still enforced
    strict_guideline = ("Journal Strict Tests - Author Guidelines\nVersion 4.0\n"
                        "Authors must include an AI use disclosure statement. A conflicts of interest statement is required for all articles.\n"
                        "The abstract must not exceed 10 words.\n")
    proc, result, art = run_input_dir("strict-guideline", {"case_id": "strict-gui", "manuscript_text": PAPER_B, "output_contract": ["审查报告"]},
                                      {"author_guidelines.txt": strict_guideline, "task.md": task_text})
    fired = {f["rule"]: f for f in result.get("audit_report") or []}
    record("iso_genuine_strict_guideline_auto_discovered_enforced",
           proc.returncode == 3 and result.get("status") == "review"
           and "journal.abstract_word_limit_exceeded" in fired and "journal.required_declaration_missing" in fired
           and fired.get("journal.required_declaration_missing", {}).get("guideline", {}).get("version") == "Version 4.0", list(fired))

    # Planted hard defects: missing declarations, identifiers, citation errors, retractions, image hash.
    bad_text = (PAPER_B.replace(ETHICS + " " + CONSENT, "").replace(DATA, "")
                + "\nThe exported cohort table contains Patient ID: P-10493.\n")
    proc, result, art = run_input_dir("hard-decl-gaps", paper_case(case_id="hard-1", manuscript_text=bad_text), {"task.md": task_text})
    by_rule = {}
    for f in result.get("audit_report") or []:
        by_rule.setdefault(f["rule"], []).append(f)
    gap_rules = ["compliance.ethics_approval_not_reported", "compliance.informed_consent_not_reported", "compliance.data_availability_not_reported"]
    record("iso_hard_declaration_gaps_detected_with_high_medium",
           all(r in by_rule for r in gap_rules) and all(by_rule[r][0]["severity"] == "high" for r in gap_rules[:2])
           and by_rule["compliance.data_availability_not_reported"][0]["severity"] == "medium"
           and "privacy.direct_identifier_exposed" in by_rule and by_rule["privacy.direct_identifier_exposed"][0]["finding_type"] == "norm_problem",
           list(by_rule))
    record("iso_absence_findings_say_not_reported_not_misconduct",
           all(by_rule[r][0]["verdict"] == "not_reported_not_misconduct" and by_rule[r][0]["finding_type"] == "norm_problem"
               and by_rule[r][0].get("location") and by_rule[r][0].get("suggestion") for r in gap_rules)
           and proc.returncode == 4 and result.get("status") == "blocked", [by_rule[r][0].get("verdict") for r in gap_rules if r in by_rule])

    multi = (PAPER_B.replace("2. Nguyen T, Patel R. Logistic models for readmission. BMJ. 2020;368:l1200.\n", "")
             .replace("JAMA. 2018;320:1101-9.", "JAMA. 2018;320:1101-9. doi:10.1000/ret9")
             .replace("Lancet Digit Health. 2021;3:e300-10.\n",
                      "Lancet Digit Health. 2021;3:e300-10. doi:10.1000/mm9\n5. Smith J, Lee K. Readmission prediction. J Hosp Med. 2019;14:22-7.\n"))
    registry = [{"doi": "10.1000/ret9", "title": "Risk scores in older adults", "retracted": True, "retraction_notice": "Publisher retraction notice 2024-1"},
                {"doi": "10.1000/mm9", "title": "Photosynthesis in marine algae", "source": "crossref"}]
    case = paper_case(case_id="hard-4types", manuscript_text=multi, doi_registry=registry,
                      images=[{"id": "Fig1", "sha256": "abc123"}, {"id": "Fig2", "sha256": "abc123"}])
    proc, result, art = run_input_dir("hard-four-types", case, {"task.md": task_text})
    findings = result.get("audit_report") or []
    tcounts = result.get("finding_type_counts") or {}
    problem_ids = {p["id"] for p in (result.get("result_state") or {}).get("problems") or []}
    advisory_ids = {p["id"] for p in (result.get("result_state") or {}).get("advisories") or []}
    expected_problem_ids = {f["id"] for f in findings if f["finding_type"] in {"fact_error", "norm_problem"}}
    expected_advisory_ids = {f["id"] for f in findings if f["finding_type"] == "suggestion"}
    record("iso_four_finding_types_all_present_and_separated",
           set(tcounts) == {"fact_error", "insufficient_evidence", "norm_problem", "suggestion"} and all(v >= 1 for v in tcounts.values())
           and problem_ids == expected_problem_ids and advisory_ids == expected_advisory_ids,
           {"type_counts": tcounts, "problems": sorted(problem_ids), "advisories": sorted(advisory_ids)})
    record("iso_citation_and_retraction_hard_facts_detected",
           {"compliance.citation_reference_mismatch", "compliance.retracted_source_used", "compliance.reference_metadata_mismatch",
            "compliance.duplicate_reference_entry"} <= {f["rule"] for f in findings}
           and all(f.get("location") and f.get("basis") and f.get("suggestion") for f in findings)
           and not any(f.get("quote_verified") is False for f in findings), [(f["rule"], f.get("quote_verified")) for f in findings])
    record("iso_insufficient_evidence_findings_go_to_pending_review",
           all(f["id"] in json.dumps(result["result_state"]["pending_review"], ensure_ascii=False)
               for f in findings if f["finding_type"] == "insufficient_evidence"), result.get("result_state", {}).get("pending_review"))

    # Unreported != misconduct, and no corpus -> text reuse not_checked without a finding
    proc, result, art = run_input_dir("coi-gap-only", paper_case(manuscript_text=PAPER_B.replace(COI, "")), {})
    coi = [f for f in result.get("audit_report") or [] if f["rule"] == "compliance.coi_not_reported"][0]
    record("iso_reporting_gap_boundary_and_no_corpus_silence",
           coi["kind"] == "reporting_gap" and coi["verdict"] == "not_reported_not_misconduct" and "not" in coi["basis"].lower()
           and result["compliance_matrix"]["text_reuse"]["status"] == "not_checked"
           and "integrity.possible_unattributed_text_reuse" not in rules(result), coi)

    # Tolerant check-item discovery and non-polluting facet mapping
    case = paper_case(
        check_items=[{"code": "C1", "check_item": "伦理审批与知情同意是否报告"}, {"要点": "数据可用性声明"}, "Conflict of interest and funding"],
        instructions=["检查利益冲突声明是否存在", "Write result.json to /app/output", "Save honest partial deliverables early"])
    result = run(case)
    by_item = {c["item_id"]: c for c in result["checklist_coverage"]}
    texts = {c["text"] for c in result["checklist_coverage"]}
    record("iso_tolerant_check_item_keys_and_process_filtered",
           "C1" in by_item and {"数据可用性声明", "Conflict of interest and funding", "检查利益冲突声明是否存在"} <= texts
           and not any("result.json" in t or "partial deliverables" in t for t in texts), [c["item_id"] for c in result["checklist_coverage"]])
    record("iso_new_check_items_resolve_pass_on_clean_paper",
           by_item.get("C1", {}).get("status") == "pass"
           and all(c["status"] == "pass" for c in result["checklist_coverage"] if c["text"] in {"数据可用性声明", "Conflict of interest and funding", "检查利益冲突声明是否存在"}),
           [(c["text"], c["status"]) for c in result["checklist_coverage"]])
    m_author_guide = E.X.map_item_to_facets("投稿要求：将目标期刊或会议的作者指南拆成可核对的条目")
    m_copyright = E.X.map_item_to_facets("版权与许可：检查图片、表格、代码与数据集的许可类型和复用条件")
    m_cite = E.X.map_item_to_facets("引用规范：核对正文论断与所引文献对应及引用格式不统一")
    record("iso_facet_mapping_tolerant_without_cross_pollution",
           m_author_guide == ["journal_requirements"] and "copyright_license" in m_copyright
           and "data_image_integrity" not in m_copyright and "code_availability" not in m_copyright
           and m_cite == ["citation_integrity"], [m_author_guide, m_copyright, m_cite])

    # Contract: explicit case value beats heuristic; summary counts; nonexistent stays null + limits
    case = paper_case(case_id="contract-priority", output_contract=["summary", "custom_summary", "审查报告", "nonexistent_xyz"],
                      custom_summary={"author_supplied": True})
    result = run(case)
    summary = result.get("summary") or {}
    record("iso_contract_case_value_precedence_and_summary_counts",
           result.get("custom_summary") == {"author_supplied": True} and result.get("nonexistent_xyz") is None
           and any("nonexistent_xyz" in x for x in result.get("limits") or []) and summary.get("case_id") == "contract-priority"
           and sum(summary["facet_counts"].values()) == summary["facets_total"]
           and sum(summary["declared_item_counts"].values()) == summary["declared_items_total"], summary)

    # Sibling encoding errors: unrelated file skipped in notes; manuscript-named file recorded as pending
    proc, result, art = run_input_dir("bad-sibling-unrelated", paper_case(), {}, {"random_notes.txt": b"\xff\xfe\xfa\xfbi"})
    record("iso_unrelated_unreadable_sibling_keeps_clean",
           proc.returncode == 0 and result.get("status") == "clean" and not result.get("uncertainty")
           and any("skipped unreadable sibling file" in n for n in result.get("notes") or []), result.get("notes"))
    proc, result, art = run_input_dir("bad-sibling-manuscript", paper_case(), {}, {"manuscript_appendix.txt": b"\xff\xfe\xfa\xfbi"})
    record("iso_manuscript_named_unreadable_sibling_reported_pending",
           proc.returncode == 3 and result.get("status") == "review" and result.get("uncertainty")
           and art["result_written"] and art["review_md"], result.get("uncertainty"))

    # Package's own examples: clean root example untouched by examples/issues; issues example runs
    out_root = Path(tempfile.mkdtemp(prefix="compliance-pkg-examples-"))
    try:
        p1 = subprocess.run([sys.executable, "-B", str(SCRIPT), "--case", str(EXAMPLE), "--out", str(out_root / "clean")],
                            capture_output=True, text=True, encoding="utf-8")
        r1 = json.loads((out_root / "clean" / "result.json").read_text(encoding="utf-8"))
        issues_dir = EXAMPLE.parent / "issues"
        p2 = subprocess.run([sys.executable, "-B", str(SCRIPT), "--case", str(issues_dir / "case.json"),
                             "--manual", str(issues_dir / "manual_findings.example.json"), "--out", str(out_root / "issues")],
                            capture_output=True, text=True, encoding="utf-8")
        r2 = json.loads((out_root / "issues" / "result.json").read_text(encoding="utf-8"))
        record("iso_shipped_clean_example_stays_clean_next_to_issues_subdir",
               p1.returncode == 0 and r1.get("status") == "clean" and [s["name"] for s in r1.get("sources") or []] == ["case manuscript"], r1.get("sources"))
        record("iso_shipped_issues_example_detects_planted_issues_and_contract",
               p2.returncode == 4 and r2.get("case_id") == "example-issues-01"
               and all(r2.get(k) is not None for k in ("review_report", "evidence", "result_status", "coverage"))
               and "privacy.direct_identifier_exposed" in rules(r2)
               and (r2.get("validation") or {}).get("quote_verified", 0) >= 1
               and (out_root / "issues" / "review_report.md").is_file(), {"rc": p2.returncode, "validation": r2.get("validation")})
    finally:
        shutil.rmtree(out_root, ignore_errors=True)


def input_isolation_extra_path_shapes():
    # case.json stores a filename string under manuscript / files rather than inline text
    proc, result, _ = run_input_dir("manuscript-str-path", {"case_id": "str-path", "manuscript": "paper.txt", "output_contract": ["审查报告"]},
                                    {"paper.txt": PAPER_B, "说明.md": "你需要审查并写入 /app/output/result.json。输出格式为 JSON。"})
    record("iso_manuscript_key_with_filename_reads_file_not_literal_string",
           proc.returncode == 0 and result.get("status") == "clean" and result.get("checked", {}).get("manuscript_chars", 0) > 2000
           and [s["name"] for s in result.get("sources") or []] == ["paper.txt"], result.get("sources"))

    proc, result, _ = run_input_dir("manuscript-subdir-path",
                                    {"case_id": "sub-path", "manuscript_path": "materials/full.txt", "output_contract": ["结果状态"]},
                                    {"materials/full.txt": PAPER_B, "materials/author_guidelines.txt": GUIDELINE,
                                     "task.md": "# 检查项\n- 利益冲突声明是否存在\n"})
    record("iso_explicit_relative_subdir_path_used_without_scanning_subdir",
           proc.returncode == 0 and result.get("status") == "clean" and result.get("checked", {}).get("full_manuscript") is True
           and [s["name"] for s in result.get("sources") or []] == ["full.txt"]
           and all(c["status"] == "pass" for c in result.get("checklist_coverage") or []), result.get("sources"))

    proc, result, _ = run_input_dir("files-list-guideline-first",
                                    {"case_id": "files-list", "files": ["author_guidelines.txt", "paper.txt"], "output_contract": ["audit_report"]},
                                    {"paper.txt": PAPER_B,
                                     "author_guidelines.txt": ("Journal Files Test\nVersion 2.0\n"
                                                              "Authors must include a data availability statement.\n"
                                                              "A conflicts of interest statement is required for all articles.\n")})
    sources = result.get("sources") or []
    record("iso_files_key_list_with_guideline_first_keeps_manuscript_primary",
           proc.returncode == 0 and result.get("status") == "clean" and sources[0]["name"] == "paper.txt"
           and sources[0]["role"] == "manuscript" and sources[1]["role"] == "guideline"
           and len(result.get("guideline_checks") or []) >= 2, sources)


def main():
    original_suite()
    wording_guards()
    false_negative_recovery()
    citation_reconciliation()
    guideline_text()
    declared_items_and_manual()
    contract_and_structure()
    discovery_and_pdf()
    input_isolation_and_contract_guards()
    input_isolation_extra_path_shapes()

    passed = sum(r["passed"] for r in RESULTS)
    print(json.dumps({"suite": "compliance_case", "passed": passed, "total": len(RESULTS), "failed": len(RESULTS)-passed}, ensure_ascii=False))
    print(f"{passed}/{len(RESULTS)} pass")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
