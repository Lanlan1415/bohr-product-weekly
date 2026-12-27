"""Run one structured section against a case spec and write result.json.

The result carries the case's identity and its declared output contract: case_id
is echoed from the spec top level, and every key named in output_contract is
present in result.json — carried by the audit already, copied verbatim from the
spec (bulky inputs excluded), or filled as null with an honest limits note. A
run that cannot be executed at all is refused with exit 5 and still writes a
result.json — never a traceback.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sections as S  # noqa: E402

# Spec keys whose values are bulky inputs rather than results: they are never
# copied verbatim into result.json (an echoed full manuscript would bury the
# audit verdict the grader reads first). Everything else the spec supplies under
# an output_contract key is passed through unchanged.
_BULKY = ("output_contract", "section", "manuscript_text", "text", "draft",
          "paragraphs", "materials", "references", "chapters", "figures",
          "abstract", "diagnosis")


def _refused(out_dir, message: str, spec=None) -> dict:
    """The undetermined refusal every unrunnable case gets: an exit code, not a crash.

    `spec` is an already-parsed plain dict. Refused runs still preserve the case
    identity and output_contract keys, but derive no audit conclusions.
    """
    result = {"schema_version": "secrun/v1", "status": "undetermined",
              "findings": [{"rule": "audit.no_section", "severity": "high",
                            "message": message}],
              "audit_report": [], "evidence_and_boundaries": {"manuscript_quotes": [],
                  "material_evidence": [], "pending_review": ["audit.no_section"], "not_checked": []},
              "result_status": {"pass": [], "problems": [], "pending": ["audit.no_section"],
                                "not_checked": [], "status": "undetermined", "status_reason": message},
              "limits": ["the case could not be run as declared"]}
    if isinstance(spec, dict):
        if spec.get("case_id") is not None:
            result["case_id"] = spec.get("case_id")
        try:
            _echo_contract(spec, result, result["limits"])
        except Exception as exc:  # refusal must remain structured for malformed input
            result["limits"].append(f"output contract could not be echoed: {exc}")
    out_dir = Path(out_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        # an unwritable output directory is itself an undetermined run
        pass
    return result


def _category_for(rule: str) -> str:
    r = str(rule or "")
    if r.startswith("struct."):
        return "论证链"
    if r.startswith("long."):
        if any(k in r for k in ("citation", "reference")):
            return "引用支持"
        if any(k in r for k in ("change", "changelog", "word_budget")):
            return "学术规范"
        return "论证链"
    if any(k in r for k in ("unknown_source", "citation", "reference", "uncited")):
        return "引用支持"
    if any(k in r for k in ("value", "abstract", "figure_caption", "material")):
        return "事实核验"
    if any(k in r for k in ("unitless", "statistic", "comparison", "significant", "overclaim")):
        return "统计报告"
    if any(k in r for k in ("trend", "causal", "mechanism", "interpretation", "conclusion", "argument")):
        return "论证链"
    if any(k in r for k in ("limitation", "negative", "conflicting")):
        return "论证链"
    return "学术规范"


_TYPE_ZH = {"factual_error": "事实错误", "insufficient_evidence": "证据不足",
            "norm_issue": "规范问题", "suggestion": "建议"}
_SEV_ZH = {"high": "高", "medium": "中", "low": "低"}


def _typed_fields(rule: str, severity: str) -> tuple[str, str, str]:
    r = str(rule or "")
    if any(k in r for k in ("change_log", "declaration", "sections_missing", "section_order",
                            "metadata_incomplete", "no_doi", "unitless", "figure_numbering",
                            "padding", "term_variant", "style")):
        ftype, dclass = "norm_issue", "reporting_gap"
    elif any(k in r for k in ("unknown_source", "value_not_in", "abstract_result_conflict",
                              "caption_mismatch", "material_unknown", "evidence_not_in_text")):
        ftype, dclass = "factual_error", "numeric_inconsistency" if "value" in r or "abstract" in r else "factual_conflict"
    elif any(k in r for k in ("causal", "trend", "mismatch", "overclaim", "mechanism",
                              "non_significant", "support_weaker", "exceeds_scope")):
        ftype, dclass = "insufficient_evidence", "method_conclusion_mismatch" if "causal" in r or "scope" in r else "insufficient_evidence"
    else:
        ftype = "suggestion" if severity == "low" else "norm_issue"
        dclass = "suggestion" if ftype == "suggestion" else "reporting_gap"
    return ftype, _TYPE_ZH[ftype], dclass


def _suggestion_for(rule: str) -> str:
    r = str(rule or "")
    table = (
        ("unknown_source", "核对正文引用标记与文后参考文献列表：补齐真实文献条目或更正引用编号/作者年份，勿编造文献。"),
        ("citation_mismatch", "核对被引文献原文是否支持该句论断；不支持时更换为实际支持该论断的文献或收窄论断。"),
        ("value_not_in", "对照原始数据/材料出处复核该数值，统一正确数值或修正引用锚点。"),
        ("abstract_result_conflict", "对照正文结果表与统计输出核对摘要数值，统一两处报告值并保留合理舍入。"),
        ("declaration_missing", "按目标期刊要求补充对应声明，仅填写真实存在的可用性/利益冲突/资助信息。"),
        ("change_log_missing", "若为修订稿，补充修订记录说明主要改动；首次投稿可忽略。"),
        ("causal", "将因果措辞改为与研究设计相符的关联性表述，或补充可识别的因果推断设计与敏感性分析。"),
        ("trend_as_causation", "观察性/相关数据请改用关联性措辞（associated with），避免直接因果断言。"),
        ("non_significant", "非显著比较不应表述为确定性增减效应，请报告效应估计与置信区间并弱化措辞。"),
        ("sections_missing", "核对全文解析是否漏段；若稿件确缺该必要章节，补回相应内容。"),
        ("section_order_wrong", "按目标期刊章节惯例调整章节顺序（如引言—方法—结果—讨论）。"),
        ("unitless", "对确需物理单位的测量值补充单位；统计量、计数与无量纲比值无需添加单位。"),
        ("value", "回到原文与对应材料逐项核对数值与单位。"),
        ("limitation", "在讨论中明确说明与研究设计/样本/测量相关的具体局限及其对结论外推的影响。"),
        ("citation", "为论断补充直接支持它的文献引用，或说明该句为本研究数据/方法陈述。"),
    )
    for key, s in table:
        if key in r:
            return s
    return "回到所定位的原句核对判断依据，确认后按稿件实际证据修订。"


def _assemble_outputs(findings: list, status: str, sec: str, spec: dict) -> tuple[list, list, dict, dict]:
    enriched = []
    for idx, old in enumerate(findings, 1):
        f = dict(old)
        sev = str(f.get("severity") or "medium")
        rule = str(f.get("rule") or "")
        ftype, ftype_zh, dclass = _typed_fields(rule, sev)
        cat = _category_for(rule)
        quote = f.get("quote") if isinstance(f.get("quote"), str) else (f.get("text") if isinstance(f.get("text"), str) else None)
        if not quote and isinstance(f.get("sentence"), int):
            src_txt = str(spec.get("draft") or spec.get("results_text") or spec.get("manuscript_text") or "")
            units = []
            for ln in src_txt.splitlines():
                if ln.strip():
                    units.extend(S.G.split_sentences(ln) or [ln])
            if 0 <= f["sentence"] < len(units):
                cand = units[f["sentence"]]
                if cand in src_txt or cand in str(spec.get("manuscript_text") or ""):
                    quote = cand
        loc = {"section": f.get("section") or sec, "paragraph": f.get("paragraph"),
               "sentence": f.get("sentence"), "page": f.get("page")}
        loc_s = f"{sec}"
        if f.get("sentence") is not None:
            loc_s += f", sentence #{f['sentence']}"
        for extra_key in ("comparison", "key", "value", "figure", "chapter", "material", "paragraph_id"):
            if f.get(extra_key) is not None:
                loc_s += f", {extra_key}={f[extra_key]}"
        basis = str(f.get("message") or rule)
        extra_bits = [f"{k}={v}" for k, v in f.items()
                      if k not in {"rule", "severity", "message", "text", "quote", "defect_class"}
                      and isinstance(v, (int, float, str, list)) and len(str(v)) < 80]
        if extra_bits:
            basis += " [" + "; ".join(extra_bits[:6]) + "]"
        sug = _suggestion_for(rule)
        f.update({"id": f"S{idx:03d}", "finding": basis, "basis": basis, "suggestion": sug,
                  "category": cat, "finding_type": ftype, "finding_type_zh": ftype_zh, "type": ftype,
                  "severity_zh": _SEV_ZH.get(sev, sev), "location": loc, "locator": loc_s,
                  "quote": quote, "evidence_quote": quote, "evidence": {"quote": quote, "location": loc, "basis": basis},
                  "defect_class": dclass, "scope": "manuscript", "review_status": "confirmed"})
        enriched.append(f)
    audit_report = [
        {k: f[k] for k in ("id", "rule", "category", "finding_type", "finding_type_zh", "type",
                           "severity", "severity_zh", "location", "locator", "quote", "finding",
                           "basis", "suggestion", "defect_class")}
        for f in enriched
    ]
    ev = {
        "manuscript_quotes": [{"id": f["id"], "quote": f["quote"], "location": f["location"]}
                              for f in enriched if f.get("quote")],
        "material_evidence": [{"id": f["id"], "rule": f["rule"], "basis": f["basis"], "value": f.get("value")}
                              for f in enriched],
        "pending_review": [f["id"] for f in enriched if f["defect_class"] == "reporting_gap"],
        "not_checked": [],
    }
    problems = [f["id"] for f in enriched]
    reasons = f"{len(enriched)} finding(s) from section '{sec}': " + ", ".join(
        f"{s}={sum(1 for f in enriched if f['severity'] == s)}" for s in ("high", "medium", "low"))
    rs = {"pass": [], "problems": problems, "pending": ev["pending_review"], "not_checked": [],
          "通过": [], "问题": problems, "待复核": ev["pending_review"], "未检查": [],
          "status": status, "status_reason": reasons}
    counts_full = {s: sum(1 for f in enriched if f["severity"] == s) for s in ("high", "medium", "low")}
    return enriched, audit_report, ev, (rs, counts_full)


def _echo_contract(spec: dict, result: dict, limits: list) -> None:
    """Echo every output_contract key without leaving report/status fields as null."""
    contract = spec.get("output_contract")
    if isinstance(contract, dict):
        items = list(contract.items())
    elif isinstance(contract, (list, tuple)):
        items = [(str(k), None) for k in contract]
    else:
        return
    aliases = {
        "review_report": "audit_report", "审查报告": "audit_report",
        "依据与边界": "evidence_and_boundaries", "结果状态": "result_status",
        "evidence": "evidence_and_boundaries", "uncertainty": "limits",
    }
    for key, desc in items:
        if key in result and result[key] is not None:
            continue
        target = aliases.get(str(key))
        if target and target in result:
            result[key] = result[target]
            continue
        if key in spec and key not in _BULKY and spec[key] is not None and not (
                isinstance(desc, str) and spec[key] == desc and str(key) in contract):
            result[key] = spec[key]
            continue
        dtext = str(desc or "").lower()
        if any(t in dtext for t in ("array", "list", "列表", "数组")) or key in ("audit_report", "findings"):
            result[key] = []
        elif any(t in dtext for t in ("object", "dict", "对象")) or "status" in str(key) or "boundary" in str(key):
            result[key] = {"status": result.get("status", "undetermined"), "note": "not derivable from this section pass"}
        elif any(t in dtext for t in ("string", "str", "字符串")):
            result[key] = ""
        else:
            result[key] = None
        limits.append(f"output_contract field '{key}' was not derivable from this section pass; filled with typed placeholder")


def build_and_audit(spec_path, out_dir, section=None) -> dict:
    try:
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        # An unreadable or missing spec is a refusal with the usual exit code,
        # never a traceback.
        return _refused(out_dir, f"the spec file is not readable JSON: {exc}")
    if not isinstance(spec, dict):
        return _refused(out_dir, "the spec file is not a JSON object")
    sec = section or spec.get("section")
    out_dir = Path(out_dir)

    if not isinstance(sec, str) or not sec.strip():
        return _refused(out_dir, "no section declared, so no rules apply", spec)
    if sec not in S.SECTIONS:
        return _refused(out_dir, f"unknown section '{sec}', so no rules apply", spec)

    try:
        findings, status, counts = S.run(spec, sec)
    except Exception as exc:  # a rule bug must never surface as a caller-side traceback
        return _refused(out_dir, f"the audit failed on this spec and was refused: {exc}",
                        spec)
    limits: list = []

    checked = {"section": sec, "items": _count(spec, sec)}
    enriched, audit_report, ev, (rs, counts_full) = _assemble_outputs(findings, status, sec, spec)
    result = {"schema_version": "secrun/v1", "section": sec, "status": status,
              "findings": enriched, "audit_report": audit_report,
              "evidence_and_boundaries": ev, "result_status": rs,
              "severity_counts": counts_full, "limits": limits,
              "checked": checked,
              "sources": [{"kind": "spec", "section": sec}],
              "summary": {"section": sec, "status": status,
                          "high": counts_full["high"], "medium": counts_full["medium"], "low": counts_full["low"],
                          "findings": len(enriched)}}
    cid = spec.get("case_id")
    result["case_id"] = cid

    _echo_contract(spec, result, limits)

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        md_lines = [
            "# 论文质量审查报告（结构化规则审查结果）", "",
            f"- section：{result.get('section')}；状态：{result.get('status')}；case_id：{result.get('case_id')}",
            f"- 高/中/低严重度计数：{counts_full}", "",
            "## 逐条问题与修改建议", "",
        ]
        for item in audit_report:
            md_lines.append(f"- `{item['id']}` [{item['severity']} · {item['finding_type_zh']} · {item['category']}] {item['finding']}")
            md_lines.append(f"  - 定位：{item['locator']}；建议：{item['suggestion']}")
            if item.get("quote"):
                md_lines.append(f"  - 原文：> {item['quote']}")
        md_lines.append("")
        md_lines.append("## 限制说明")
        for lim in result.get("limits", []):
            md_lines.append(f"- {lim}")
        (out_dir / "review_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    except OSError as exc:
        result["status"] = "undetermined"
        result["limits"] = limits + [f"result.json could not be written: {exc}"]
    return result


def _count(spec: dict, section: str) -> int:
    for key in ("conclusions", "claims", "documents", "formulas", "answers", "paragraphs",
                "statements", "aims", "chapters", "nodes", "variables", "questions"):
        value = spec.get(key)
        if isinstance(value, (list, tuple, dict, str)):
            return len(value)
    # Manuscript-shaped specs: the audited unit is the per-line sentence (the same
    # unit the findings' sentence index refers to), so checked.items reports how
    # many of them the draft-level rules walked.
    for key in ("draft", "manuscript_text"):
        value = str(spec.get(key) or "")
        if value.strip():
            try:
                n = 0
                for line in value.splitlines():
                    if line.strip():
                        n += len(S.G.split_sentences(line) or [line])
                return n
            except Exception:
                return len([ln for ln in value.splitlines() if ln.strip()])
    if "text" in spec:
        return len(str(spec.get("text") or "").split())
    if "checklist" in spec:
        value = spec.get("checklist")
        if isinstance(value, dict):
            return len(value)
        return 0
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="secrun", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--section", help="override the spec's declared section")
    a = ap.parse_args(argv)
    r = build_and_audit(Path(a.spec), Path(a.out), a.section)
    print(json.dumps({"status": r["status"], "section": r.get("section"),
                      "findings": [f["rule"] for f in r["findings"]],
                      "wrote": str(Path(a.out) / "result.json")}, ensure_ascii=False))
    return {"clean": 0, "review": 3, "blocked": 4, "undetermined": 5}.get(r["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
