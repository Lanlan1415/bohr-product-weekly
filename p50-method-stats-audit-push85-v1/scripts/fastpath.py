"""Fast-path plumbing for source-bound methods/statistics review.

The review overlay is a small JSON-lines file (or a JSON array of records), so the
calling agent never has to hand-write a large engine spec.  Every record carries a
`kind`:

  facet        a per-facet conclusion (pass / issue / pending / not_applicable)
  finding      a typed finding (事实错误 / 证据不足 / 规范问题 / 建议) with a quote or locator
  candidate    a reviewer verdict on a deterministic scan candidate (C01, C02, ...)
  pending      something the reviewer could not confirm (待复核)
  check        a structured recomputation (welch_t / independent_t / power / grim / debit)
  family       a multiplicity family with raw and adjusted p values
  field        one scalar study field (design, model, outcome_type, sample_size, ...)
  contract     the value of an output_contract field the engine cannot derive
  variable     one variable definition (name, role, type, definition, quote)
  independence / missing_data / outliers / reproducibility / p_statement /
  diagnostic / sensitivity   structured v2 inputs for real recomputation

A malformed line never aborts the run: it is skipped and reported in limits
with its line number, so the reviewer fixes one line instead of one file.
"""
from __future__ import annotations

import copy
import json

import textscan as TS

KINDS = ("facet", "finding", "candidate", "pending", "check", "family", "field", "contract",
         "variable", "independence", "missing_data", "outliers", "reproducibility", "p_statement",
         "diagnostic", "sensitivity")
FIELD_KEYS = {"design", "research_question_type", "question_type", "model", "model_type", "outcome_type",
              "sample_size", "sample_size_basis", "recruited_n", "analysed_n", "attrition_handling",
              "randomisation", "randomization", "blinding", "controls", "inferential", "conclusion",
              "causal_claim", "computational_study", "review_complete", "manuscript_version",
              "reviewer_note", "source_scope", "legacy_sections", "multiple_comparisons",
              "p_values_reported", "confidence_intervals", "causal_adjustment", "estimand"}
STATUS_ZH = {"pass": "通过", "issue": "问题", "pending_review": "待复核", "not_checked": "未检查",
             "not_applicable": "不适用"}
SEVERITY_ZH = {"high": "高", "medium": "中", "low": "低"}
LABEL_EN = {
    "research_design": "Research design", "variable_definition": "Variable definition",
    "statistical_method": "Statistical methods", "sample_size_power": "Sample size and statistical power",
    "result_reporting": "Result reporting", "fact_check": "Fact verification",
    "citation_support": "Citation support", "method_design": "Methodology and design",
    "statistical_reporting": "Statistical reporting", "argument_chain": "Argumentation chain",
    "academic_norms": "Academic norms",
}
EN_LABEL_TO_ID = {
    "research design": "research_design", "study design": "research_design", "design": "research_design",
    "variable definition": "variable_definition", "variables": "variable_definition",
    "variable definitions": "variable_definition",
    "statistical method": "statistical_method", "statistical methods": "statistical_method",
    "statistical analysis": "statistical_method",
    "sample size": "sample_size_power", "sample size and power": "sample_size_power",
    "sample size and statistical power": "sample_size_power", "power": "sample_size_power",
    "statistical power": "sample_size_power",
    "result reporting": "result_reporting", "results reporting": "result_reporting",
    "results": "result_reporting",
    "fact check": "fact_check", "fact checking": "fact_check", "fact verification": "fact_check",
    "citation support": "citation_support", "citations": "citation_support",
    "method design": "method_design", "methodology and design": "method_design",
    "methodology": "method_design",
    "statistical reporting": "statistical_reporting",
    "argument chain": "argument_chain", "argumentation": "argument_chain", "argumentation chain": "argument_chain",
    "academic norms": "academic_norms", "research integrity and norms": "academic_norms",
}
STATUS_INPUT = {"pass": "pass", "通过": "pass", "ok": "pass", "clean": "pass", "no_issue": "pass",
                "no_problems": "pass", "acceptable": "pass",
                "issue": "issue", "problem": "issue", "问题": "issue", "defect": "issue",
                "pending": "pending", "pending_review": "pending", "待复核": "pending", "unverified": "pending",
                "uncertain": "pending",
                "not_applicable": "not_applicable", "n/a": "not_applicable", "na": "not_applicable",
                "不适用": "not_applicable",
                "not_checked": "not_checked", "未检查": "not_checked"}
DIM_TO_FIVE = {
    "design_question_match": "research_design", "independent_units": "research_design",
    "randomization_blinding": "research_design", "sample_size_power": "sample_size_power",
    "missing_data": "statistical_method", "outliers": "statistical_method",
    "distributions_variance": "statistical_method", "model_choice": "statistical_method",
    "multiplicity": "statistical_method", "effect_size_ci": "result_reporting",
    "p_value_interpretation": "result_reporting", "correlation_causation": "result_reporting",
    "sensitivity_robustness": "result_reporting", "reproducibility": "result_reporting",
}

# rule -> (finding type, five-facet ids, six-facet ids)
RULE_TABLE = {
    "msv.design_question_mismatch": ("factual_error", ("research_design",), ("method_design",)),
    "msv.pseudoreplication_independence_conflict": ("factual_error", ("research_design",), ("method_design",)),
    "msv.pseudoreplication_count_confirmed": ("factual_error", ("research_design",), ("method_design",)),
    "msv.independent_unit_count_impossible": ("factual_error", ("research_design", "sample_size_power"), ("fact_check",)),
    "msv.model_outcome_mismatch": ("factual_error", ("variable_definition", "statistical_method"), ("method_design",)),
    "msv.reported_p_recompute_mismatch": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.reported_statistic_recompute_mismatch": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.reported_df_recompute_mismatch": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.reported_ci_recompute_mismatch": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.reported_effect_recompute_mismatch": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.p_ci_decision_conflict": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.power_recompute_mismatch": ("factual_error", ("sample_size_power",), ("fact_check",)),
    "msv.adjusted_p_recompute_mismatch": ("factual_error", ("statistical_method", "result_reporting"), ("fact_check", "statistical_reporting")),
    "msv.regression_coefficient_recompute_mismatch": ("factual_error", ("statistical_method",), ("fact_check",)),
    "msv.diagnostic_p_recompute_mismatch": ("factual_error", ("statistical_method",), ("fact_check",)),
    "msv.missing_count_inconsistent": ("factual_error", ("statistical_method",), ("fact_check",)),
    "msv.integer_consistency_violation": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.test_statistic_p_inconsistent": ("factual_error", ("result_reporting",), ("fact_check", "statistical_reporting")),
    "msv.p_probability_of_null_misread": ("factual_error", ("result_reporting",), ("statistical_reporting", "argument_chain")),
    "msv.significance_difference_without_direct_test": ("factual_error", ("result_reporting",), ("statistical_reporting", "argument_chain")),
    "msv.data_driven_outlier_exclusion": ("insufficient_evidence", ("statistical_method",), ("method_design",)),
    "msv.correlation_causal_overreach": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
    "msv.nonsignificant_as_no_effect": ("insufficient_evidence", ("result_reporting",), ("statistical_reporting", "argument_chain")),
    "msv.significance_equated_with_importance": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
    "msv.effect_size_missing_for_claim": ("insufficient_evidence", ("result_reporting",), ("statistical_reporting",)),
    "msv.sensitivity_analysis_missing": ("insufficient_evidence", ("result_reporting", "statistical_method"), ("method_design",)),
    "msv.p_reported_as_zero": ("norm_issue", ("result_reporting",), ("statistical_reporting", "academic_norms")),
    "msv.missing_handling_missing": ("norm_issue", ("statistical_method",), ("statistical_reporting",)),
    "msv.missing_assumption_unreported": ("norm_issue", ("statistical_method",), ("statistical_reporting",)),
    "msv.outlier_handling_missing": ("norm_issue", ("statistical_method",), ("statistical_reporting",)),
    "msv.multiplicity_unaddressed": ("norm_issue", ("statistical_method",), ("statistical_reporting",)),
    "msv.reanalysis_fields_missing": ("norm_issue", ("result_reporting",), ("academic_norms", "statistical_reporting")),
    "msv.equal_variance_assumption_signal": ("suggestion", ("statistical_method",), ("statistical_reporting",)),
    "msv.residual_normality_signal": ("suggestion", ("statistical_method",), ("statistical_reporting",)),
    "msv.model_specification_signal": ("suggestion", ("statistical_method",), ("method_design",)),
    "msv.heteroskedasticity_signal": ("suggestion", ("statistical_method",), ("statistical_reporting",)),
    "msv.collinearity_signal": ("suggestion", ("statistical_method",), ("method_design",)),
    "msv.reviewer_substantiated_issue": ("insufficient_evidence", (), ()),
    "msv.evidence_not_in_source": ("factual_error", (), ()),
    "msv.reviewer_issue_unverified": ("factual_error", (), ()),
    "msv.legacy_audit_failed": ("factual_error", (), ()),
    "msv.input_not_readable": ("factual_error", (), ()),
    "msa.no_study": ("insufficient_evidence", ("research_design",), ("method_design",)),
    "msa.design_unstated": ("norm_issue", ("research_design",), ("method_design",)),
    "msa.control_missing": ("factual_error", ("research_design",), ("method_design",)),
    "msa.randomisation_unstated": ("norm_issue", ("research_design",), ("method_design",)),
    "msa.blinding_unstated": ("norm_issue", ("research_design",), ("method_design",)),
    "msa.endpoint_not_primary": ("norm_issue", ("research_design",), ("method_design",)),
    "msa.variable_undefined": ("norm_issue", ("variable_definition",), ("method_design",)),
    "msa.variable_role_missing": ("norm_issue", ("variable_definition",), ("method_design",)),
    "msa.variable_type_missing": ("norm_issue", ("variable_definition",), ("method_design",)),
    "msa.variable_type_unknown": ("suggestion", ("variable_definition",), ("method_design",)),
    "msa.cutpoint_unjustified": ("insufficient_evidence", ("variable_definition",), ("method_design",)),
    "msa.missing_handling_undeclared": ("norm_issue", ("variable_definition", "statistical_method"), ("method_design",)),
    "msa.model_unstated": ("norm_issue", ("statistical_method",), ("method_design",)),
    "msa.model_type_mismatch": ("factual_error", ("variable_definition", "statistical_method"), ("method_design",)),
    "msa.multiple_comparisons_unaddressed": ("norm_issue", ("statistical_method",), ("statistical_reporting",)),
    "msa.ci_missing": ("norm_issue", ("statistical_method", "result_reporting"), ("statistical_reporting",)),
    "msa.sample_size_missing": ("norm_issue", ("sample_size_power",), ("method_design",)),
    "msa.sample_size_basis_missing": ("norm_issue", ("sample_size_power",), ("method_design", "statistical_reporting")),
    "msa.attrition_unaccounted": ("norm_issue", ("sample_size_power",), ("method_design",)),
    "rd.results_missing": ("norm_issue", ("result_reporting",), ("statistical_reporting",)),
    "rd.discussion_missing": ("norm_issue", ("result_reporting",), ("argument_chain",)),
    "rd.value_not_in_figures": ("factual_error", ("result_reporting",), ("fact_check",)),
    "rd.errorbar_meaning_undeclared": ("norm_issue", ("result_reporting",), ("statistical_reporting",)),
    "rd.comparison_no_verdict": ("norm_issue", ("result_reporting",), ("statistical_reporting",)),
    "rd.statistic_missing": ("norm_issue", ("result_reporting",), ("statistical_reporting",)),
    "rd.non_significant_claimed_as_effect": ("factual_error", ("result_reporting",), ("statistical_reporting", "argument_chain")),
    "rd.interpretation_in_results": ("norm_issue", ("result_reporting",), ("argument_chain",)),
    "rd.mechanism_as_fact": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
    "rd.discussion_uncited": ("insufficient_evidence", ("result_reporting",), ("argument_chain", "citation_support")),
    "rd.causal_overreach": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
    "rd.negative_result_omitted": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
    "rd.conflicting_literature_ignored": ("insufficient_evidence", ("result_reporting",), ("argument_chain", "citation_support")),
    "rd.limitations_missing": ("norm_issue", ("result_reporting",), ("argument_chain",)),
    "rd.limitation_vague": ("norm_issue", ("result_reporting",), ("argument_chain",)),
    "rd.limitation_level_unknown": ("suggestion", ("result_reporting",), ("argument_chain",)),
    "rd.limitation_level_narrow": ("norm_issue", ("result_reporting",), ("argument_chain",)),
    "rd.unitless_number": ("norm_issue", ("result_reporting",), ("statistical_reporting",)),
    "rd.overclaim": ("insufficient_evidence", ("result_reporting",), ("argument_chain",)),
}
CLASS_TYPE = {"numeric_inconsistency": "factual_error", "method_defect": "factual_error",
              "interpretation_error": "factual_error", "review_evidence_error": "factual_error",
              "execution_failure": "factual_error", "reporting_gap": "norm_issue",
              "diagnostic_signal": "suggestion", "method_observation": "insufficient_evidence",
              "review_observation": "insufficient_evidence", "suggestion": "suggestion",
              "norm_issue": "norm_issue"}


def norm_type(value):
    if value is None or str(value).strip() == "":
        return None
    v = str(value).strip().lower()
    if v in TS.TYPE_ID:
        return TS.TYPE_ID[v]
    low = str(value).strip()
    if low in TS.TYPE_ID:
        return TS.TYPE_ID[low]
    aliases = {"fact": "factual_error", "factual": "factual_error", "error": "factual_error",
               "evidence": "insufficient_evidence", "lack_of_evidence": "insufficient_evidence",
               "norm": "norm_issue", "reporting": "norm_issue", "reporting_issue": "norm_issue",
               "recommendation": "suggestion", "advice": "suggestion"}
    return aliases.get(v, "invalid")


def norm_facet(value):
    """Facet id from an id, a Chinese label or an English label; None when unknown."""
    if value is None or str(value).strip() == "":
        return None
    v = str(value).strip()
    if v in TS.LABEL_TO_ID:
        return TS.LABEL_TO_ID[v]
    low = v.lower().replace(" ", "_").replace("-", "_")
    if low in TS.LABEL_TO_ID:
        return TS.LABEL_TO_ID[low]
    compact = " ".join(v.lower().split())
    if compact in EN_LABEL_TO_ID:
        return EN_LABEL_TO_ID[compact]
    for fid, zh in TS.FACETS.items():
        if zh in v or fid in low:
            return fid
    # shorter Chinese substrings and domain keywords (longest first)
    hints = sorted(list(TS.LABEL_TO_ID.items()) + [
        ("多重比较", "statistical_method"), ("统计模型", "statistical_method"),
        ("模型选择", "model_choice"), ("混杂", "statistical_method"),
        ("样本量", "sample_size_power"), ("把握度", "sample_size_power"), ("功效", "sample_size_power"),
        ("失访", "sample_size_power"), ("脱落", "sample_size_power"),
        ("置信区间", "result_reporting"), ("效应量", "result_reporting"), ("p值", "result_reporting"),
        ("p 值", "result_reporting"), ("主要终点", "research_design"), ("盲法", "research_design"),
        ("随机", "research_design"), ("对照", "research_design"), ("因果", "result_reporting"),
        ("伦理", "academic_norms"), ("利益冲突", "academic_norms"), ("数据可用", "academic_norms"),
        ("引用", "citation_support"), ("文献支持", "citation_support"), ("论证", "argument_chain"),
        ("变量", "variable_definition"), ("结局", "variable_definition"), ("切点", "variable_definition"),
    ], key=lambda kv: len(kv[0]), reverse=True)
    for key, fid in hints:
        if key and key in v:
            return fid
    return None


def resolve_facet(value, declared=None):
    """Resolve a reviewer-supplied facet reference to a canonical or custom id.

    Exact case-declared item id / text matches win first (so specific custom checks
    are not swallowed by a broad keyword), then canonical labels and keyword hints.
    """
    s = str(value or "").strip()
    if not s:
        return None
    for item in (declared or []):
        if not isinstance(item, dict):
            continue
        iid = str(item.get("id") or "")
        itext = str(item.get("text") or "").strip()
        if (iid and s == iid) or (itext and s == itext):
            return item.get("facet") or iid or itext
    fid = norm_facet(value)
    if fid:
        return fid
    for item in (declared or []):
        if not isinstance(item, dict):
            continue
        itext = str(item.get("text") or "").strip()
        if len(s) > 3 and itext and (s in itext or itext in s):
            return item.get("facet") or itext
    return s


# ---------------------------------------------------------------------------
# Contract keys and values
# ---------------------------------------------------------------------------
def extract_contract_keys(c):
    if isinstance(c, (list, tuple)):
        out = []
        for item in c:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                k = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if isinstance(k, str) and k.strip():
                    out.append(k.strip())
        return list(dict.fromkeys(out))
    if isinstance(c, dict):
        keys = []
        props = c.get("properties")
        if isinstance(props, dict):
            keys.extend(k for k in props if isinstance(k, str))
        for lk in ("fields", "required_fields", "required"):
            lv = c.get(lk)
            if isinstance(lv, list):
                for item in lv:
                    if isinstance(item, str) and item.strip():
                        keys.append(item.strip())
                    elif isinstance(item, dict):
                        k = item.get("name") or item.get("field") or item.get("key")
                        if isinstance(k, str) and k.strip():
                            keys.append(k.strip())
        wrapper = any(m in c for m in ("properties", "required", "required_fields")) or (
            "fields" in c and isinstance(c.get("fields"), (list, dict)))
        for k, v in c.items():
            if not isinstance(k, str):
                continue
            if k == "properties":
                continue
            if k in ("required", "required_fields", "additionalProperties", "$schema", "items") and (
                    wrapper or isinstance(v, (list, dict)) and k in ("required", "required_fields")):
                continue
            if k == "fields" and isinstance(v, (list, dict)):
                if isinstance(v, dict):
                    keys.extend(x for x in v if isinstance(x, str))
                continue
            if wrapper and k in ("type", "description", "title", "format", "schema_version"):
                continue
            keys.append(k)
        return list(dict.fromkeys(keys))
    return []


def contract_keys(spec):
    return extract_contract_keys(spec.get("output_contract")) if isinstance(spec, dict) else []


CONTRACT_ALIASES = {
    "review_report": "audit_report", "审查报告": "audit_report", "review_sheet": "audit_report",
    "审查单": "audit_report", "audit_findings": "audit_report", "audit_results": "audit_report",
    "issues": "audit_report", "review_findings": "audit_report", "comments": "audit_report",
    "审查意见": "audit_report", "逐条审查意见": "audit_report",
    "method_assessment": "method_dimensions", "维度审查": "method_dimensions", "dimensions": "method_dimensions",
    "method_review_dimensions": "method_dimensions",
    "calculations": "statistical_recalculations", "recalculations": "statistical_recalculations",
    "复算": "statistical_recalculations", "统计复算": "statistical_recalculations",
    "evidence": "evidence_and_boundaries", "依据与边界": "evidence_and_boundaries",
    "证据与边界": "evidence_and_boundaries", "basis_and_boundaries": "evidence_and_boundaries",
    "evidence_and_boundary": "evidence_and_boundaries",
    "status_detail": "result_status", "review_status": "result_status",
    "结果状态": "result_status",
    "覆盖矩阵": "facet_coverage", "检查面覆盖矩阵": "facet_coverage",
    "coverage_matrix": "facet_coverage", "facet_matrix": "facet_coverage",
    "review_matrix": "facet_coverage", "facet_results": "facet_coverage",
    "facets": "facet_coverage", "review_facets": "facet_coverage",
    "checklist": "checklist_coverage", "检查清单": "checklist_coverage",
    "typed_findings": "audit_report", "类型化发现": "audit_report",
    "摘要": "summary", "overview": "summary",
}


def contract_value_for(key, result, spec=None):
    """Derive a contract field value from computed result structures, or None."""
    spec = spec or {}
    if key in result and result[key] is not None:
        return result[key]
    if key == "case_id" or key.lower() == "case_id":
        return result.get("case_id")
    if key in CONTRACT_ALIASES and CONTRACT_ALIASES[key] in result:
        return copy.deepcopy(result[CONTRACT_ALIASES[key]])
    if key in spec and key not in BULKY_SPEC_KEYS and spec[key] is not None:
        return copy.deepcopy(spec[key])
    # Fuzzy match on normalized key names for common rubric words
    norm_key = "".join(ch for ch in key.lower() if ch.isalnum())
    fuzzy = {
        "auditreport": "audit_report", "reviewreport": "audit_report", "findings": "findings",
        "evidenceandboundaries": "evidence_and_boundaries", "resultstatus": "result_status",
        "facetcoverage": "facet_coverage", "methoddimensions": "method_dimensions",
        "summary": "summary", "statisticsrecalculations": "statistical_recalculations",
        "statisticalrecalculations": "statistical_recalculations",
    }
    if norm_key in fuzzy and fuzzy[norm_key] in result:
        return copy.deepcopy(result[fuzzy[norm_key]])
    return None


BULKY_SPEC_KEYS = {"output_contract", "raw_data", "statistical_checks", "checks", "power_analyses",
                   "comparison_families", "p_value_statements", "variables", "endpoints",
                   "comparisons", "figures", "materials", "references", "documents", "data",
                   "inputs", "manuscript_text", "full_text", "paper_text", "draft"}


# ---------------------------------------------------------------------------
# Review file loading and merging
# ---------------------------------------------------------------------------
KIND_ALIASES = {
    "findings": "finding", "facets": "facet", "checks": "check", "candidates": "candidate",
    "pendings": "pending", "pending_items": "pending", "contracts": "contract",
    "fields": "field", "variables": "variable", "families": "family",
    "comparison_families": "family", "p_statements": "p_statement",
    "multiplicity": "family",
}


def _infer_kind(obj):
    k = str(obj.get("kind") or "").strip().lower()
    if k:
        return KIND_ALIASES.get(k, k)
    if "verdict" in obj and ("id" in obj or "candidate_id" in obj):
        return "candidate"
    if "mean1" in obj and "mean2" in obj:
        return "check"
    t = str(obj.get("type") or "").lower()
    if t in {"welch_t", "independent_t", "student_t", "t_test_independent", "power", "grim", "debit", "integer_consistency"}:
        return "check"
    if "comparisons" in obj and ("method" in obj or "correction" in obj or "confirmatory" in obj):
        return "family"
    if ("facet" in obj or "dimension" in obj) and "status" in obj:
        return "facet"
    if "key" in obj and "value" in obj:
        return "contract"
    if "finding" in obj or "issue" in obj or ("message" in obj and ("severity" in obj or "type" in obj)):
        return "finding"
    if "item" in obj and "reason" in obj:
        return "pending"
    return k


def _normalize_rec(obj, lineno):
    rec = copy.deepcopy(obj)
    kind = _infer_kind(rec)
    rec["kind"] = kind
    if kind == "facet" and "facet" not in rec:
        rec["facet"] = rec.get("dimension") or rec.get("check") or rec.get("review_facet") or rec.get("label")
    if "quote" not in rec and isinstance(rec.get("source_quote"), str):
        rec["quote"] = rec["source_quote"]
    if "locator" not in rec:
        loc = rec.get("source_locator", rec.get("location"))
        if isinstance(loc, str):
            rec["locator"] = loc
        elif isinstance(loc, dict):
            parts = [str(x) for x in (loc.get("file"), loc.get("section"), loc.get("reported")) if x]
            if loc.get("line"):
                parts.append(f"line {loc['line']}")
            rec["locator"] = ", ".join(parts) if parts else None
            if not rec.get("quote") and isinstance(loc.get("quote"), str):
                rec["quote"] = loc["quote"]
    rec["_line"] = lineno
    return rec


def load_review(path):
    """Return ({kind: [records]}, [error strings]).  Accepts JSONL or JSON array/object."""
    records, errors = {}, []
    try:
        with open(path, encoding="utf-8-sig") as fh:
            raw = fh.read()
    except OSError as exc:
        return {}, [f"review file could not be read: {exc}"]
    text = raw.strip()
    if not text:
        return {}, ["review file is empty"]
    lines = []
    if text.startswith("["):
        try:
            items = json.loads(text)
        except json.JSONDecodeError as exc:
            return {}, [f"review file is not valid JSON: {exc}"]
        if not isinstance(items, list):
            return {}, ["review file must be a JSON array of objects or JSON lines"]
        return _collect_lines([(i + 1, item) for i, item in enumerate(items)], records, errors)
    elif text.startswith("{"):
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict) and not obj.get("kind"):
            # Either a single kind-less record, {"records": [...]} or {"findings": [...]}
            inferred = _infer_kind(obj)
            if inferred in KINDS:
                lines = [(1, obj)]
            elif isinstance(obj.get("records"), list):
                lines = [(i + 1, item) for i, item in enumerate(obj["records"])]
            else:
                for k, v in obj.items():
                    if isinstance(v, list) and (k in KIND_ALIASES or k in KINDS):
                        singular = KIND_ALIASES.get(k, k)
                        for item in v:
                            if isinstance(item, dict) and "kind" not in item:
                                item = dict(item, kind=singular)
                            lines.append((len(lines) + 1, item))
                if not lines:
                    return {}, ["review JSON object has no recognizable record lists"]
        elif obj is not None:
            lines = [(1, obj)]
        else:
            # Fall through to line-by-line JSONL parsing for a single malformed line tolerance.
            lines = None
        if lines is None:
            pass
        else:
            return _collect_lines(lines, records, errors)
    lines = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"review file line {i} skipped: not valid JSON ({exc.msg})")
            continue
        lines.append((i, obj))
    return _collect_lines(lines, records, errors)


def _collect_lines(lines, records, errors):
    for i, obj in lines:
        if not isinstance(obj, dict):
            errors.append(f"review line {i} skipped: not a JSON object")
            continue
        rec = _normalize_rec(obj, i)
        kind = rec["kind"]
        if kind not in KINDS:
            errors.append(f"review line {i} skipped: unknown kind '{kind or 'missing'}' (expected one of {', '.join(KINDS)})")
            continue
        records.setdefault(kind, []).append(rec)
    return records, errors


def apply_review(spec, records, declared=None):
    """Merge review records into a copy of the spec.  Returns (spec, notes)."""
    spec = copy.deepcopy(spec)
    notes = []
    spec.setdefault("typed_findings", [])
    spec.setdefault("facet_notes", {})
    spec.setdefault("item_notes", {})
    spec.setdefault("pending_items", [])
    spec.setdefault("candidate_verdicts", {})
    declared = declared or spec.get("declared_items") or []
    for rec in records.get("field", []):
        bad = [k for k in rec if k not in FIELD_KEYS and not k.startswith("_") and k != "kind"]
        for k in bad:
            notes.append(f"review line {rec['_line']}: field '{k}' is not a recognised study field and was ignored")
        for k, v in rec.items():
            if k in FIELD_KEYS:
                spec[k] = v
    ckeys = contract_keys(spec)
    for rec in records.get("contract", []):
        key = rec.get("key") or rec.get("field") or rec.get("name")
        if key and (key in ckeys or not ckeys):
            spec[key] = rec.get("value")
        else:
            notes.append(f"review line {rec['_line']}: contract key '{key}' is not in output_contract and was ignored")
    for rec in records.get("variable", []):
        body = {k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"}
        spec.setdefault("variables", []).append(body)
        spec.setdefault("_review_variables", []).append(body)
    for kind in ("independence", "missing_data", "outliers", "reproducibility"):
        for rec in records.get(kind, []):
            body = {k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"}
            if isinstance(spec.get(kind), dict):
                spec[kind].update(body)
            else:
                spec[kind] = body
    for rec in records.get("check", []):
        typ = str(rec.get("type") or ("welch_t" if "mean1" in rec else "")).lower()
        body = {k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"}
        body["type"] = typ or "welch_t"
        if typ == "power":
            spec.setdefault("power_analyses", []).append(body)
        elif typ in ("grim", "debit", "integer_consistency"):
            spec.setdefault("integer_checks", []).append(body)
        elif typ in ("levene", "normality", "jarque_bera", "regression", "regression_diagnostics", "correlation"):
            spec.setdefault("diagnostics", []).append(body)
        else:
            spec.setdefault("statistical_checks", []).append(body)
    for rec in records.get("family", []):
        spec.setdefault("comparison_families", []).append({k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"})
    for rec in records.get("p_statement", []):
        spec.setdefault("p_value_statements", []).append({k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"})
    for rec in records.get("diagnostic", []):
        spec.setdefault("diagnostics", []).append({k: v for k, v in rec.items() if not k.startswith("_") and k != "kind"})
    for rec in records.get("sensitivity", []):
        val = rec.get("result") or rec.get("text") or rec.get("name")
        if val is not None:
            spec.setdefault("sensitivity_analyses", []).append(val)
    for rec in records.get("finding", []):
        rec2 = dict(rec)
        iid = rec.get("item_id") or rec.get("check_id")
        if iid:
            rec2["item_id"] = str(iid)
        spec["typed_findings"].append(rec2)
    for rec in records.get("facet", []):
        raw_f = rec.get("facet")
        matched_item = None
        for it in declared:
            if str(rec.get("item_id") or "") and str(it.get("id")) == str(rec.get("item_id")):
                matched_item = it
                break
            if raw_f is not None and str(it.get("id") or "") == str(raw_f) or (
                    it.get("text") and str(it.get("text")).strip() == str(raw_f or "").strip()):
                matched_item = it
                break
        if matched_item is not None:
            spec["item_notes"][str(matched_item.get("id"))] = rec
        fid = resolve_facet(raw_f or rec.get("item_id"), declared)
        if fid is not None:
            spec["facet_notes"][fid] = rec
    for rec in records.get("pending", []):
        spec["pending_items"].append(rec)
    for rec in records.get("candidate", []):
        cid = str(rec.get("id") or rec.get("candidate_id") or "").strip().upper()
        if cid:
            spec["candidate_verdicts"][cid] = rec
    return spec, notes


# ---------------------------------------------------------------------------
# Typed findings and facet notes
# ---------------------------------------------------------------------------
def norm_severity(value, default="medium"):
    sev = str(value or default).strip().lower()
    sev = {"高": "high", "中": "medium", "低": "low", "critical": "high", "major": "high",
           "minor": "low", "严重": "high", "中等": "medium", "轻微": "low"}.get(sev, sev)
    return sev if sev in SEVERITY_ZH else default


def infer_facet_from_text(message):
    low = str(message or "")
    return norm_facet(low) or "result_reporting"


def prepare_typed(items, tx, limits, severity_default="medium", declared=None):
    """Validate typed findings against the manuscript text.

    Returns (accepted, pending).  Evidence gate: factual_error requires a
    verbatim-verifiable source quote; an unverified quote or a quote-less factual
    claim becomes a 待复核 pending item instead of an asserted defect.
    Severity calibration: suggestion -> low, norm_issue -> at most medium.
    """
    accepted, pending = [], []
    for n, rec in enumerate(items, 1):
        line = rec.get("_line", "?")
        message = str(rec.get("finding") or rec.get("message") or rec.get("issue") or rec.get("title") or "").strip()
        facet_in = rec.get("facets") or rec.get("facet") or rec.get("review_facet")
        facets_in = facet_in if isinstance(facet_in, list) else [facet_in] if facet_in else []
        facets = []
        for f in facets_in:
            fid = resolve_facet(f, declared)
            if fid and fid not in facets:
                facets.append(fid)
        if not facets and rec.get("dimension") in DIM_TO_FIVE:
            facets = [DIM_TO_FIVE[rec["dimension"]]]
        if not message:
            limits.append(f"review line {line}: finding has no text and was skipped")
            continue
        if not facets:
            inferred = infer_facet_from_text(message)
            facets = [inferred]
            limits.append(f"review line {line}: finding had no facet; inferred '{inferred}' from wording")
        typ = norm_type(rec.get("finding_type") or rec.get("type"))
        if typ == "invalid":
            limits.append(f"review line {line}: unknown finding type '{rec.get('type') or rec.get('finding_type')}'; use 事实错误/证据不足/规范问题/建议 (or factual_error/insufficient_evidence/norm_issue/suggestion)")
            typ = None
        if typ is None and str(rec.get("defect_class") or "") in CLASS_TYPE:
            typ = CLASS_TYPE[rec["defect_class"]]
        sev = norm_severity(rec.get("severity"), severity_default)
        if typ == "suggestion":
            sev = "low"
        elif typ == "norm_issue" and sev == "high":
            sev = "medium"
        quote = rec.get("quote") or rec.get("source_quote")
        locator = rec.get("locator") or rec.get("source_locator") or rec.get("location")
        if isinstance(locator, dict):
            locator = ", ".join(str(x) for x in locator.values() if x)
        verified, ln, section = (False, None, "")
        if quote and tx is not None:
            verified, ln, section = tx.verify(quote)
        evidence_kind = "quote" if verified else "absence" if not quote else "unverified_quote"
        if typ is None:
            typ = "suggestion" if sev == "low" else "factual_error" if verified else "insufficient_evidence"
            if typ == "suggestion":
                sev = "low"
        base = {"facets": facets, "review_facets": [], "finding_type": typ,
                "finding_type_zh": TS.TYPE_ZH.get(typ, typ), "type": typ,
                "severity": sev, "severity_zh": SEVERITY_ZH[sev], "finding": message,
                "basis": str(rec.get("basis") or rec.get("evidence") or rec.get("rationale") or "").strip(),
                "suggestion": str(rec.get("suggestion") or rec.get("revision") or rec.get("fix") or "").strip(),
                "client_id": rec.get("id"), "item_id": rec.get("item_id"), "line_no": line,
                "quote": quote, "locator": locator, "verified": verified, "manuscript_line": ln,
                "section": section, "evidence_kind": evidence_kind,
                "source_file": getattr(tx, "last_file", None) if verified else None,
                "rule": rec.get("rule") if isinstance(rec.get("rule"), str) and rec.get("rule") else "msv.reviewer_typed_finding"}
        extra = rec.get("review_facets") or rec.get("review_facet") or []
        for f in (extra if isinstance(extra, list) else [extra]):
            rid = norm_facet(f)
            if rid and rid in dict(TS.SIX_FACETS) and rid not in base["review_facets"]:
                base["review_facets"].append(rid)
        if not base["review_facets"]:
            for fid in facets:
                for rid in TS.FACET_REVIEW_DEFAULT.get(fid, ()):
                    if rid not in base["review_facets"]:
                        base["review_facets"].append(rid)
            if typ == "factual_error" and "fact_check" not in base["review_facets"]:
                base["review_facets"].append("fact_check")
        if not base["basis"]:
            base["basis"] = "原文引文已核验（见 location.quote 与行号）" if verified else "审查者定位：在所查范围内未发现该声明（未报告不等于未执行）"
        if not base["suggestion"]:
            base["suggestion"] = {"factual_error": "核对原始数据、统计输出与方案后更正该处报告，并在回应中说明差异来源。",
                                  "insufficient_evidence": "补充支持该论断的证据（效应量、区间、引文或敏感性分析），或收窄论断强度。",
                                  "norm_issue": "按相应报告规范补齐或修正该处声明，使读者能够复核。",
                                  "suggestion": "可考虑的改进建议，不视为方法缺陷。"}[typ]
        if evidence_kind == "unverified_quote":
            pending.append({**base, "reason": "所附 quote 未在稿件原文中找到（请逐字核对或从 scan_candidates / 覆盖矩阵摘录中复制）",
                            "facet": base["facets"][0], "status": "pending"})
            limits.append(f"review line {line}: quote not found in manuscript; finding moved to pending_review")
            continue
        if typ == "factual_error" and evidence_kind != "quote":
            pending.append({**base, "reason": "类型为事实错误的意见需要可核验的原文引文支撑；该条缺少原文引文，暂列待复核",
                            "facet": base["facets"][0], "status": "pending"})
            limits.append(f"review line {line}: factual_error without a verified quote moved to pending_review")
            continue
        accepted.append(base)
    return accepted, pending


def prepare_notes(notes_in, tx, limits):
    """Normalise facet notes: {facet: {status, note, evidence...}} plus pending entries."""
    notes, pending = {}, []
    for fid, rec in notes_in.items():
        label = TS.FACETS.get(fid, fid)
        raw_status = str(rec.get("status") or "").strip()
        status = STATUS_INPUT.get(raw_status.lower(), STATUS_INPUT.get(raw_status))
        if status is None:
            limits.append(f"facet note for '{fid}': unknown status '{rec.get('status')}' (use pass / issue / pending / not_applicable)")
            status = "pending"
        note = str(rec.get("note") or rec.get("rationale") or rec.get("reason") or rec.get("summary") or rec.get("basis") or "").strip()
        quote = rec.get("quote") or rec.get("source_quote")
        verified, ln, section = (None, None, "")
        if quote and tx is not None:
            verified, ln, section = tx.verify(quote)
        entry = {"facet": fid, "label": label, "status": status, "note": note, "quote": quote,
                 "quote_verified": verified, "line": ln, "section": section,
                 "source_file": getattr(tx, "last_file", None) if verified else None,
                 "checked": rec.get("checked") if isinstance(rec.get("checked"), list) else [],
                 "client_id": rec.get("id"), "line_no": rec.get("_line")}
        if status in ("pass", "not_applicable") and not note and not entry["checked"] and not (quote and verified):
            entry["status"] = "not_checked"
            limits.append(f"facet note for '{fid}': pass/not_applicable without a note or checked item was recorded as not_checked")
        if quote and verified is False:
            pending.append({"facet": fid, "kind": "facet_quote_not_found", "reason": "检查面结论所附 quote 未在原文中找到，已忽略该引文",
                            "quote": quote, "status": "pending"})
            limits.append(f"facet note for '{fid}': quote not found in manuscript")
        if status == "pass" and quote and verified is False:
            entry["status"] = "pending"
        notes[fid] = entry
    return notes, pending


def prepare_pending(items, limits):
    out = []
    for rec in items:
        fid = norm_facet(rec.get("facet")) or str(rec.get("facet") or "fact_check")
        text = str(rec.get("item") or rec.get("text") or rec.get("finding") or rec.get("reason") or "").strip()
        reason = str(rec.get("reason") or rec.get("note") or rec.get("basis") or "").strip()
        if not text and not reason:
            limits.append(f"review line {rec.get('_line', '?')}: pending item without text was skipped")
            continue
        out.append({"id": None, "facet": fid, "facet_label": TS.FACETS.get(fid, fid),
                    "kind": "reviewer_pending", "item": text or reason, "reason": reason or text,
                    "quote": rec.get("quote"), "locator": rec.get("locator"), "status": "pending"})
    return out


# ---------------------------------------------------------------------------
# Scan candidates -> normalised items
# ---------------------------------------------------------------------------
HUMAN_ANIMAL = ("participant", "patient", "subject", "student", "child", "children", "adult", "volunteer", "animal",
                "mice", "mouse", "rat ", "rats", "dog", "monkey", "rabbit", "zebrafish", "human", "clinical",
                "受试者", "患者", "病人", "动物", "小鼠", "大鼠", "儿童", "临床", "志愿者")
NORM_LABEL = {"ethics_approval": "伦理审查声明", "informed_consent": "知情同意声明", "trial_or_study_registration": "研究注册信息",
              "data_availability": "数据可用性声明", "funding": "基金资助声明", "conflict_of_interest": "利益冲突声明",
              "author_contributions": "作者贡献声明", "limitations": "局限性说明"}
NORM_CHECKED = ("ethics_approval", "informed_consent", "data_availability", "funding", "conflict_of_interest")


def scan_items(cands):
    """Assertions (provable internal contradictions) and pending candidates (待复核).

    Deterministic scan assertions are restricted to test-statistic/p incompatibilities
    whose rounding intervals and one-sided readings are all disjoint.  Norm
    declaration absences, df omissions, one-sided matches, CI/p questions and
    cross-reference gaps are all candidates for review, never forced verdicts.
    """
    assertions, pending = [], []
    seen = set()
    for a in cands.get("assertions", []):
        if a.get("rule") not in ("msv.test_statistic_p_inconsistent", "msv.p_ci_decision_conflict"):
            continue
        key = (a["rule"], str(a.get("line")), str(a.get("statistic")), str(a.get("low")), str(a.get("reported_p")))
        if key in seen:
            continue
        seen.add(key)
        assertions.append(a)
    low = cands["raw"].lower() if isinstance(cands.get("raw"), str) else ""
    is_human_animal = any(k in low for k in HUMAN_ANIMAL)
    for p in cands.get("pending", []):
        pending.append({**p, "kind": p.get("kind", "candidate")})
    for c in cands.get("citations", {}).get("numeric_dangling", []):
        pending.append({"facet": "citation_support", "kind": "dangling_numeric_citation", "line": None, "section": "",
                        "reason": f"正文引用了参考文献 [{c}]，但按 [n] 格式解析的参考文献列表中没有该编号；请核对是漏列文献、作者-年份混用还是编号错误。"})
    for c in cands.get("citations", {}).get("numeric_uncited", []):
        pending.append({"facet": "citation_support", "kind": "uncited_reference", "line": None, "section": "References",
                        "reason": f"参考文献 [{c}] 列于文末但未检索到对应 [n] 编号引用（若全文采用作者-年份引用或区间引用未展开，属检索局限）；请核对。"})
    for x in cands.get("cross_references", {}).get("dangling", []):
        pending.append({"facet": "fact_check", "kind": "dangling_cross_reference", "line": None, "section": "",
                        "reason": f"正文引用了 '{x}'，但未匹配到同名标题/表图题注（可能在补充材料或跨页提取丢失中）；请核对实际文件。"})
    missing = cands.get("norm_statements_not_found", [])
    if not is_human_animal:
        missing = [m for m in missing if m not in ("ethics_approval", "informed_consent")]
    for m in missing:
        if m in NORM_CHECKED:
            pending.append({"facet": "academic_norms", "kind": "declaration_not_found", "line": None, "section": "",
                            "reason": f"全文未检索到{NORM_LABEL[m]}；若在投稿系统、封面信或补充材料中另附，核对后可排除本项。"})
    # Order deterministically and cap pathological reference/cross-ref candidate floods
    # while never dropping statistical candidates.
    priority_kinds = {"test_without_df": 0, "possible_one_sided_test": 1, "p_ci_decision_conflict": 1,
                      "percentage_count_mismatch": 1, "ci_parse_unresolved": 1, "ambiguous_pairing_stat_p": 1,
                      "p_reported_as_zero": 3}
    stat_pend = [p for p in pending if p.get("kind") in priority_kinds]
    other_pend = [p for p in pending if p.get("kind") not in priority_kinds]
    other_pend.sort(key=lambda p: (0 if p["kind"] == "dangling_numeric_citation" else
                                   1 if p["kind"] == "dangling_cross_reference" else 2, str(p.get("kind")), str(p.get("reason"))))
    pending = sorted(stat_pend, key=lambda p: (priority_kinds.get(p["kind"], 2), p.get("line") or 0)) + other_pend[:40]
    for i, p in enumerate(pending, 1):
        p["id"] = f"C{i:02d}" if i < 100 else f"C{i}"
        p.setdefault("facet_label", TS.FACETS.get(p.get("facet"), p.get("facet")))
        p["status"] = "pending"
    return assertions, pending


def scan_stats(cands):
    ts = cands.get("test_statistics", [])
    pairs = [t for t in ts if t.get("verdict") in ("consistent", "inconsistent", "one_sided_consistent")]
    cis = [c for c in cands.get("confidence_intervals", []) if isinstance(c.get("p_ci_check"), dict)]
    pct = [p for p in cands.get("percentages", []) if p.get("consistent") is not None]
    return {"test_statistic_p_pairs": len(pairs),
            "test_statistic_p_consistent": sum(1 for t in pairs if t["verdict"] == "consistent"),
            "ci_p_pairs": len(cis), "ci_p_consistent": sum(1 for c in cis if c["p_ci_check"]["consistent"]),
            "count_percent_pairs": len(pct), "count_percent_consistent": sum(1 for p in pct if p["consistent"]),
            "numeric_citations_listed": len(cands.get("citations", {}).get("numeric_listed", [])),
            "numeric_citations_cited": len(set(cands.get("citations", {}).get("numeric_cited", []))),
            "cross_references_mentioned": len(set(cands.get("cross_references", {}).get("mentioned", []))),
            "p_values_found": len(cands.get("p_values", []))}


# ---------------------------------------------------------------------------
# Coverage, summary, report
# ---------------------------------------------------------------------------
FACET_HELP = {
    "research_design": "设计类型与问题匹配、对照设置、随机化/分配、盲法、主要终点是否事先明确",
    "variable_definition": "暴露/结局/协变量的定义、测量方式、编码、切点依据、变量类型与模型是否匹配",
    "statistical_method": "检验/模型与数据结构、分布假设、独立性/伪重复、多重比较是否匹配",
    "sample_size_power": "样本量依据、效应量来源、α 与把握度、入组/分析/失访账目",
    "result_reporting": "效应量与 CI、精确 p 值、统计量与自由度、图表与正文数值一致、因果措辞",
    "fact_check": "数值与统计量能否重算吻合、引用编号与交叉引用是否真实对应",
    "citation_support": "引文是否真实列于参考文献、被引内容是否支持论断",
    "method_design": "研究设计—变量—样本量链路是否支撑所回答的问题",
    "statistical_reporting": "统计报告是否完整、一致、可重算",
    "argument_chain": "结论是否由结果支撑、因果措辞与设计是否相称、局限是否交代",
    "academic_norms": "伦理/知情同意/注册/数据可用/资助/利益冲突等声明与报告规范",
}


def facet_coverage(custom_facets=None, findings=None, notes=None, pending=None, dimensions=None,
                   sstats=None, declared_items=None, excerpts=None):
    """One coverage row per five-facet, six-aspect and case-declared facet."""
    custom_facets = custom_facets or []
    findings = findings or []
    notes = notes or {}
    pending = pending or []
    dimensions = dimensions or []
    sstats = sstats or {}
    declared_items = declared_items or []
    excerpts = excerpts or {}
    by_facet, sev_rank = {}, {"high": 3, "medium": 2, "low": 1}
    item_facet_map = {str(it.get("id")): it.get("facet") for it in declared_items if it.get("id") is not None and it.get("facet")}
    custom_label_map = {it.get("facet"): str(it.get("label") or it.get("text") or it.get("facet")) for it in declared_items if it.get("facet")}
    parent_map = {it.get("facet"): it.get("parent_facet") for it in declared_items if it.get("facet")}
    for f in findings:
        if f.get("scope") == "review_process":
            continue
        _, five, six = classify(f)
        facets = set(f.get("facets") or five) | set(f.get("review_facets") or six)
        iid = f.get("item_id")
        if iid is not None and str(iid) in item_facet_map and item_facet_map[str(iid)] not in dict(TS.FACETS):
            facets.add(item_facet_map[str(iid)])
        for fid in facets:
            by_facet.setdefault(fid, []).append(f)
    pend_by_facet = {}
    for p in pending:
        if p.get("status", "pending") != "pending":
            continue
        pf = p.get("facet") if isinstance(p.get("facet"), str) else None
        targets = [pf] if pf else []
        iid = p.get("item_id")
        if iid is not None and str(iid) in item_facet_map:
            targets.append(item_facet_map[str(iid)])
        for fid in dict.fromkeys(t for t in targets if t):
            pend_by_facet.setdefault(fid, []).append(p)
    dim_status = {d["dimension"]: d for d in dimensions}
    order = [fid for fid, _ in TS.FIVE_FACETS] + [fid for fid, _ in TS.SIX_FACETS]
    for fid in list(notes) + list(by_facet) + list(pend_by_facet) + list(custom_facets):
        if fid and fid not in order:
            order.append(fid)
    for it in declared_items:
        fid = it.get("facet")
        if fid and fid not in order:
            order.append(fid)
    case_items_by_facet = {}
    for it in declared_items:
        txt = str(it.get("text") or it.get("id") or "")
        fid = it.get("facet")
        if fid:
            case_items_by_facet.setdefault(fid, []).append(txt)
        pf = it.get("parent_facet")
        if pf and pf in dict(TS.FACETS) and txt not in case_items_by_facet.get(pf, []):
            case_items_by_facet.setdefault(pf, []).append(txt)
    rows = []
    for fid in order:
        pf_hint = parent_map.get(fid)
        label = TS.FACETS.get(fid) or custom_label_map.get(fid, fid)
        if fid in dict(TS.FIVE_FACETS):
            group = "five_facets"
        elif fid in dict(TS.SIX_FACETS):
            group = "six_aspects"
        else:
            group = "case_declared"
        fl = by_facet.get(fid, [])
        note = notes.get(fid)
        pl = pend_by_facet.get(fid, [])
        row = {"facet": fid, "label": label, "label_zh": TS.FACETS.get(fid) or label,
               "label_en": LABEL_EN.get(fid) or LABEL_EN.get(pf_hint, label), "group": group,
               "finding_ids": [f.get("id") for f in fl if f.get("id")],
               "highest_severity": next((s for s in ("high", "medium", "low") if any(f.get("severity") == s for f in fl)), None),
               "what_to_check": FACET_HELP.get(fid) or FACET_HELP.get(pf_hint) or label,
               "case_items": case_items_by_facet.get(fid, [])}
        dims = TS.FACET_DIMENSIONS.get(fid, ())
        dim_rows = [dim_status[d] for d in dims if d in dim_status]
        engine_ok = bool(dim_rows) and all(
            d["input_status"] == "assessed" and d["status"] in ("no_defect_detected_in_supplied_scope", "not_applicable")
            for d in dim_rows)
        evidence = []
        if fl:
            row["status"] = "issue"
        elif note and note["status"] in ("pass", "issue", "not_applicable", "pending", "not_checked"):
            row["status"] = "pending_review" if note["status"] == "pending" else note["status"]
            if note.get("quote") and note.get("quote_verified"):
                ev = {"kind": "quote", "quote": note["quote"][:200], "line": note.get("line"), "section": note.get("section")}
                if note.get("source_file"):
                    ev["file"] = note["source_file"]
                evidence.append(ev)
            if note.get("checked"):
                evidence.append({"kind": "checked_items", "items": [str(x)[:160] for x in note["checked"][:12]]})
            if note.get("note"):
                evidence.append({"kind": "reviewer_note", "note": note["note"][:400]})
        elif fid == "fact_check" and sstats.get("test_statistic_p_pairs", 0) > 0 and \
                sstats.get("test_statistic_p_consistent") == sstats.get("test_statistic_p_pairs") and not pl:
            row["status"] = "pass"
            evidence.append({"kind": "engine_recomputation", "detail": sstats})
        elif pl:
            row["status"] = "pending_review"
        elif engine_ok:
            row["status"] = "pass"
            dims_assessed = [d["dimension"] for d in dim_rows if d["input_status"] == "assessed"]
            evidence.append({"kind": "structured_inputs", "dimensions": dims_assessed})
        else:
            row["status"] = "not_checked"
        if pl and row["status"] not in ("issue", "pending_review"):
            evidence.append({"kind": "pending_candidates_note", "ids": [p["id"] for p in pl if p.get("id")],
                             "note": "该面另有未排除的扫描候选，状态以审查者结论为准；候选明细见 pending_review_items"})
        elif pl:
            evidence.append({"kind": "pending_candidates", "ids": [p["id"] for p in pl if p.get("id")]})
        row["evidence"] = evidence
        row["note"] = (note or {}).get("note") if note else None
        row["status_zh"] = STATUS_ZH.get(row["status"], row["status"])
        row["candidate_excerpts"] = excerpts.get(fid, [])[:4]
        rows.append(row)
    return rows


def checklist_coverage(declared_items, facet_rows, findings, item_notes=None):
    """One-to-one coverage row for each item declared in case.json."""
    item_notes = item_notes or {}
    row_by_facet = {r["facet"]: r for r in (facet_rows or [])}
    out = []
    for i, it in enumerate(declared_items or [], 1):
        iid = str(it.get("id") or f"item-{i}")
        fid = it.get("facet")
        frow = row_by_facet.get(fid) or {}
        note = item_notes.get(iid)
        fids = [f.get("id") for f in (findings or []) if f.get("scope") != "review_process" and
                (str(f.get("item_id") or "") == iid or
                 (not f.get("item_id") and (fid in (f.get("facets") or ()) or fid in (f.get("review_facets") or ()))))]
        if note:
            st = STATUS_INPUT.get(str(note.get("status") or "").strip().lower(), "pending")
            status = "pending_review" if st == "pending" else st
            if st in ("pass", "not_applicable") and not (note.get("note") or note.get("rationale") or note.get("checked")):
                status = "not_checked"
            if fids and status == "pass":
                status = "issue"
        else:
            status = frow.get("status", "not_checked")
        out.append({"item_id": iid, "item_text": it.get("text") or iid, "source_key": it.get("source_key"),
                    "mapped_facet": fid, "mapped_facet_label": TS.FACETS.get(fid) or (frow.get("label_zh") or fid),
                    "status": status, "status_zh": STATUS_ZH.get(status, status),
                    "finding_ids": fids, "note": (note or {}).get("note") or frow.get("note")})
    return out


def classify(f):
    """(finding_type, five facets, six facets) for one finding dict."""
    rule = str(f.get("rule") or "")
    typed = f.get("finding_type")
    if typed in TS.TYPE_ZH:
        return typed, tuple(f.get("facets") or ()), tuple(f.get("review_facets") or ())
    if rule in RULE_TABLE:
        return RULE_TABLE[rule]
    return CLASS_TYPE.get(f.get("defect_class"), "insufficient_evidence"), (), ()


def build_summary(result, contract_key_list=None):
    facets = result.get("facet_coverage", [])
    counts = {"pass": 0, "issue": 0, "pending_review": 0, "not_checked": 0, "not_applicable": 0}
    for r in facets:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    man = [f for f in result.get("findings", []) if f.get("scope") != "review_process"]
    proc = [f for f in result.get("findings", []) if f.get("scope") == "review_process"]
    types = {zh: 0 for _, zh in TS.TYPES}
    for f in man:
        ft = f.get("finding_type") or classify(f)[0]
        zh = TS.TYPE_ZH.get(ft, "证据不足")
        types[zh] = types.get(zh, 0) + 1
    rank = {"high": 3, "medium": 2, "low": 1}
    worst = sorted(man, key=lambda f: (-rank.get(f.get("severity"), 0), str(f.get("id", ""))))
    contract = contract_key_list if contract_key_list is not None else []
    null_keys = [k for k in contract if k in result and result[k] is None]
    filled = [k for k in contract if k in result and result[k] is not None]
    status_zh = {"clean": "通过（已检查范围内未发现高/中严重度问题）", "review": "需处理（存在中等严重度问题、报告缺口或待复核事项）",
                 "blocked": "存在高严重度问题（证据支持）", "undetermined": "无法判定（输入不可读或材料不足，详见 limits）"}.get(
                     result.get("status"), str(result.get("status")))
    ms = worst[0] if worst else None
    loc = ""
    if ms:
        L = ms.get("location") or {}
        loc = " / ".join(str(x) for x in [L.get("file"), L.get("section"), f"第{L.get('line')}行" if L.get("line") else None,
                                         L.get("reported") or ms.get("source_locator")] if x)
    headline = (f"审查状态 {result.get('status')}；检查面 {len(facets)} 个：通过 {counts['pass']}、问题 {counts['issue']}、"
                f"待复核 {counts['pending_review']}、未检查 {counts['not_checked']}、不适用 {counts['not_applicable']}；"
                f"稿件发现 {len(man)} 条（高 {sum(1 for f in man if f.get('severity') == 'high')} / "
                f"中 {sum(1 for f in man if f.get('severity') == 'medium')} / 低 {sum(1 for f in man if f.get('severity') == 'low')}），"
                f"待复核事项 {len((result.get('evidence_and_boundaries') or {}).get('pending_review_items') or [])} 项")
    if ms:
        headline += f"；最严重：{ms.get('id')} [{SEVERITY_ZH.get(ms.get('severity'), '')}] {str(ms.get('finding'))[:120]}"
    return {"status": result.get("status"), "status_zh": status_zh, "grade": (result.get("overall_assessment") or {}).get("grade"),
            "facets_total": len(facets), "facet_counts": counts, "five_facets_checked": sum(
                1 for r in facets if r.get("group") == "five_facets" and r["status"] in ("pass", "issue", "not_applicable")),
            "six_aspects_covered": sum(1 for r in facets if r.get("group") == "six_aspects" and r["status"] in ("pass", "issue", "not_applicable", "pending_review")),
            "facet_status": {r["facet"]: r["status"] for r in facets},
            "findings_total": len(man), "severity_counts": {s: sum(1 for f in man if f.get("severity") == s) for s in ("high", "medium", "low")},
            "type_counts": types, "review_process_findings": len(proc),
            "most_severe": ({"id": ms.get("id"), "rule": ms.get("rule"), "finding_type": ms.get("finding_type"),
                             "finding_type_zh": ms.get("finding_type_zh"), "severity": ms.get("severity"),
                             "location": loc, "finding": ms.get("finding")} if ms else None),
            "pending_review": len((result.get("evidence_and_boundaries") or {}).get("pending_review_items") or []),
            "not_checked_facets": [r["facet"] for r in facets if r["status"] == "not_checked"],
            "recomputed": (result.get("checked") or {}).get("scan", {}),
            "statistical_recalculations": len(result.get("statistical_recalculations", [])),
            "contract_fields": {"filled": filled, "null": null_keys},
            "headline_zh": headline}


def render_report(result):
    s = result.get("summary") or {}
    e = result.get("evidence_and_boundaries") or {}
    out = ["# 研究方法与统计审查单", ""]
    out.append(f"- 案例标识：{result.get('case_id')}")
    srcs = result.get("sources") or []
    out.append(f"- 稿件/材料来源：{'; '.join(str(x) for x in srcs) if srcs else '未获得可读原稿文件（见材料缺失与限制说明）'}")
    out.append(f"- 审查状态：{s.get('status_zh', '')}（status={result.get('status')}，grade={s.get('grade')}）")
    out.append(f"- {s.get('headline_zh', '')}")
    types = s.get("type_counts") or {}
    out.append("- 发现类型分布：" + "、".join(f"{k} {v}" for k, v in types.items()))
    out.append("")

    def cell(x, n=140):
        return str(x or "").replace("|", "/").replace("\n", " ")[:n]

    out.append("## 一、检查面覆盖矩阵（五个方法检查面 + 六类审查面 + 案例声明项）")
    out.append("")
    out.append("| 检查面 | 英文 | 状态 | 关联发现 | 依据 / 待复核 |")
    out.append("|-|-|-|-|-|")
    for r in result.get("facet_coverage", []):
        ids = "、".join(r["finding_ids"]) if r["finding_ids"] else "-"
        ev = []
        for x in r.get("evidence", []):
            if x["kind"] == "quote":
                ev.append(f"原文第 {x.get('line')} 行：{cell(x['quote'], 80)}")
            elif x["kind"] == "reviewer_note":
                ev.append("审查依据：" + cell(x["note"], 120))
            elif x["kind"] == "structured_inputs":
                ev.append("结构化输入已核：" + "、".join(x["dimensions"]))
            elif x["kind"] == "engine_recomputation":
                d = x["detail"]
                ev.append(f"重算核对 {d.get('test_statistic_p_pairs', 0)} 组统计量/p（一致 {d.get('test_statistic_p_consistent', 0)} 组）")
            elif x["kind"] == "checked_items":
                ev.append("已查：" + cell("；".join(x["items"]), 140))
            elif x["kind"] == "pending_candidates":
                ev.append("待复核候选 " + "、".join(x["ids"]))
            elif x["kind"] == "pending_candidates_note":
                ev.append("未排除候选（审查者已另作结论）：" + "、".join(x["ids"]))
        out.append(f"| {r['label_zh']}（{r['facet']}） | {cell(r.get('label_en'), 40)} | {r['status_zh']} | {ids} | {cell('<br>'.join(ev), 220)} |")
    out.append("")
    cl = result.get("checklist_coverage") or []
    if cl:
        out.append("## 一之二、案例声明检查项逐项对应")
        out.append("")
        out.append("| 案例条目 | 原声明内容 | 对应面 | 状态 | 发现编号 |")
        out.append("|-|-|-|-|-|")
        for c in cl:
            out.append(f"| {cell(c['item_id'], 30)} | {cell(c['item_text'], 90)} | {cell(c['mapped_facet_label'], 30)} | {c['status_zh']} | {'、'.join(c['finding_ids']) or '-'} |")
        out.append("")

    man = [f for f in result.get("audit_report", []) if f.get("scope") != "review_process"]
    proc = [f for f in result.get("audit_report", []) if f.get("scope") == "review_process"]
    out.append(f"## 二、审查报告（逐条发现，共 {len(man)} 条）")
    out.append("")
    if not man:
        out.append("在已核验范围内未形成稿件缺陷发现。未检查项与待复核事项见第三、四节（未报告不等于做错）。")
        out.append("")
    for f in man:
        L = f.get("location") or {}
        ft = f.get("finding_type") or classify(f)[0]
        ft_zh = f.get("finding_type_zh") or TS.TYPE_ZH.get(ft, ft)
        facets = f.get("facets") or list(classify(f)[1])
        rfacets = f.get("review_facets") or list(classify(f)[2])
        labels = " / ".join(dict.fromkeys(TS.FACETS.get(x, x) for x in facets + rfacets)) or "-"
        out.append(f"### {f.get('id')} · 严重度 {f.get('severity_zh') or SEVERITY_ZH.get(f.get('severity'), f.get('severity'))}（{f.get('severity')}） · {ft_zh} · {labels}")
        where = []
        if L.get("file"):
            where.append(f"文件 {L['file']}")
        if L.get("section"):
            where.append(f"节 {L['section']}")
        if L.get("line"):
            where.append(f"第 {L['line']} 行")
        if L.get("reported"):
            where.append(str(L["reported"]))
        for k in ("variable", "field", "comparison", "figure", "metric", "stage"):
            if f.get(k) not in (None, ""):
                where.append(f"{k}={f.get(k)}")
        out.append(f"- 位置：{'；'.join(where) if where else '见定位字段'}")
        q = L.get("quote") or f.get("source_quote")
        if q:
            mark = "已核验" if L.get("quote_verified") else "待核对"
            out.append(f"- 原文引文（{mark}）：\"{q}\"")
        else:
            out.append("- 原文引文：无（缺失型/声明型发现，查过范围见位置与依据）")
        out.append(f"- 问题：{f.get('finding')}")
        out.append(f"- 判断依据：{f.get('basis') or '-'}")
        out.append(f"- 规则与分类：{f.get('rule')}（defect_class={f.get('defect_class')}{'；reporting_gap=true' if f.get('reporting_gap') else ''}）")
        out.append(f"- 修改建议：{f.get('suggestion') or '-'}")
        if f.get("expected") is not None or f.get("computed") is not None:
            out.append(f"- 数值对照：报告/预期 {f.get('expected')}；重算 {f.get('computed')}")
        out.append("")
    if proc:
        out.append("## 二之二、审查过程记录（非稿件缺陷，不计入稿件问题统计）")
        for f in proc:
            out.append(f"- {f.get('id')} [{SEVERITY_ZH.get(f.get('severity'), f.get('severity'))}] {f.get('rule')}：{f.get('finding')}")
        out.append("")

    out.append("## 三、依据与边界")
    quotes = e.get("manuscript_quotes") or []
    verified = sum(1 for x in quotes if (x.get("location") or {}).get("quote_verified"))
    out.append(f"- 已引用并核验的原稿引文：{len(quotes)} 条（已核验 {verified} 条；核验方式：NFKC、统一连字符/引号/空白、去标点后逐字匹配）")
    var_rows = e.get("variables") or []
    if var_rows:
        out.append("- 变量定义核对：")
        out.append("")
        out.append("| 变量 | 角色 | 类型 | 定义/原文 | 核验 |")
        out.append("|-|-|-|-|-|")
        for v in var_rows:
            out.append(f"| {cell(v.get('name'), 30)} | {cell(v.get('role'), 20)} | {cell(v.get('type'), 20)} | {cell(v.get('quote') or v.get('definition'), 80)} | {'已核验' if v.get('quote_verified') else ('未核验' if v.get('quote') else '无引文')} |")
        out.append("")
    bnd = e.get("boundaries") or {}
    out.append(f"- 材料缺失（{len(bnd.get('materials_missing') or [])}）：")
    for x in bnd.get("materials_missing") or []:
        out.append(f"  - {x}")
    out.append(f"- 无法判断 / 材料不足以确认（{len(bnd.get('cannot_determine') or [])}）：")
    for x in (bnd.get("cannot_determine") or [])[:30]:
        out.append(f"  - {x}")
    out.append(f"- 运行失败或部分阶段异常（{len(bnd.get('execution_failures') or [])}）：")
    for x in (bnd.get("execution_failures") or []) or ["无"]:
        out.append(f"  - {x}")
    pend = e.get("pending_review_items") or []
    out.append(f"- 待复核项明细（{len(pend)}）：")
    for p in pend:
        where = f"第 {p.get('line')} 行" if p.get("line") else (p.get("section") or "")
        if p.get("source_file"):
            where = f"{p['source_file']} " + where
        q = f" \"{cell(p.get('quote'), 100)}\"" if p.get("quote") else ""
        pid = p.get("id") or p.get("client_id") or "-"
        out.append(f"  - {pid} [{p.get('facet_label') or TS.FACETS.get(p.get('facet'), p.get('facet'))}] {where}{q}：{p.get('reason') or p.get('item')}")
    dismissed = e.get("dismissed_candidates") or []
    if dismissed:
        out.append(f"- 经复核排除的扫描候选（{len(dismissed)}）：")
        for d in dismissed:
            out.append(f"  - {d.get('id')}：{d.get('reason') or d.get('note') or '审查者核对后排除'}")
    out.append(f"- 未检查项：{'、'.join(e.get('not_checked_labels') or []) or '、'.join(str(x) for x in (e.get('not_checked') or [])) or '无'}")
    nc = e.get("not_computable") or []
    out.append(f"- 不可计算（{len(nc)}）：" + ("；".join(f"{x.get('name') or x.get('type')}：{x.get('reason')}" for x in nc) or "无"))
    calc = result.get("statistical_recalculations") or []
    if calc:
        out.append(f"- 重算记录（{len(calc)} 条）：")
        for c in calc:
            name = c.get("name") or c.get("type")
            if not c.get("computable"):
                out.append(f"  - {cell(name, 60)}：不可计算（{c.get('reason')}）")
            elif c.get("type") in ("independent_t",):
                ci = c.get("mean_difference_ci") or [None, None]
                ci_s = f"[{ci[0]:.4g}, {ci[1]:.4g}]" if ci[0] is not None and ci[1] is not None else "n/a"
                d = c.get("cohens_d")
                ds = f"{d:.4g}" if d is not None else "n/a"
                out.append(f"  - {cell(name, 60)}：{c.get('test')} t={c.get('statistic'):.4g}，df={c.get('df'):.4g}，p={c.get('p_value'):.4g}，差值 CI {ci_s}，d={ds}" + ("；稿件报告值在舍入区间内一致" if c.get("reported_within_rounding") else ""))
            elif c.get("type") == "power":
                ex = c.get("exact") or {}
                pw = c.get("power")
                pw_s = f"{pw:.4g}" if pw is not None else "n/a"
                ex_s = (f"；精确 noncentral-t {ex['power']:.4g}" if ex.get("computable") and ex.get("power") is not None
                        else f"；精确功效未用于判定（{ex.get('reason', '未计算或 solve 非 power')}）")
                out.append(f"  - {cell(name, 60)}：功效 {pw_s}（正态近似）{ex_s}")
            elif c.get("type") == "multiplicity":
                adj = [round(x, 5) if isinstance(x, (int, float)) else x for x in (c.get("adjusted") or [])]
                out.append(f"  - {cell(name, 60)}：{c.get('method')} 调整 p = {adj}")
            elif c.get("type") == "integer_consistency":
                out.append(f"  - {cell(name, 60)}：{'一致' if c.get('consistent') else '不一致'}（{c.get('scaled_value'):.6g}，距最近整数 {c.get('distance_to_integer'):.3g}）")
            else:
                pval = c.get("p_value")
                out.append(f"  - {cell(name, 60)}：{c.get('test') or c.get('type')}" + (f" p={pval:.4g}" if pval is not None else ""))
    out.append("")

    rs = result.get("result_status") or {}
    out.append("## 四、结果状态")
    out.append(f"- 通过项：{'、'.join(rs.get('pass_labels') or [str(x) for x in (rs.get('pass') or [])]) or '无'}")
    out.append(f"- 问题项：{'；'.join(rs.get('problem_labels') or [str(x) for x in (rs.get('problems') or [])]) or '无'}")
    out.append(f"- 待复核项：{'；'.join(rs.get('pending_labels') or [str(x) for x in (rs.get('pending') or [])]) or '无'}")
    out.append(f"- 未检查项：{'、'.join(rs.get('not_checked_labels') or [str(x) for x in (rs.get('not_checked') or [])]) or '无'}")
    out.append(f"- 状态说明：{rs.get('status_reason', '')}")
    out.append("")
    out.append("## 五、限制说明")
    for x in result.get("limits") or []:
        out.append(f"- {x}")
    out.append("")
    return "\n".join(out)
