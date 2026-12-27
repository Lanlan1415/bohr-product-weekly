"""Deterministic, source-bound checks for full manuscripts (used by ft_engine / audit_case).

Design rules for precision:
  * "Not reported" is a reporting/norm gap (norm_issue or suggestion), never a method error.
  * Statistics (p, t/F with df, n, CI bounds, SD/SE, effect sizes, alpha) are exempt from
    unit/figure-value expectations; unitless counts and percentages are never flagged.
  * Numeric comparisons use rounding tolerance (ulp); t/F/chi2 p-values are recomputed over
    rounding intervals so printed precision differences never count as contradictions.
  * A contradiction requires two conflicting values/statements for the same quantity or claim;
    missing a value in a table/figure data list is never treated as proof of contradiction.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import ft_math as M
import ft_text as T

SEV_ZH = {"high": "高", "medium": "中", "low": "低"}
TYPE_ZH = {"factual_error": "事实错误", "insufficient_evidence": "证据不足",
           "norm_issue": "规范问题", "suggestion": "建议"}
CAT_EN = {"事实核验": "fact_check", "引用支持": "citation_support", "方法设计": "method_design",
          "统计报告": "statistical_reporting", "论证链": "argument_chain", "学术规范": "academic_norms"}

DECL_PATTERNS = {
    "data_availability": re.compile(
        r"\bdata\s+availability\b"
        r"|data\s+(?:are|is)\s+(?:freely\s+)?availab|availability\s+of\s+(?:the\s+)?(?:data|materials)"
        r"|(?:deidentified|anonymi[sz]ed)\s+[^.]{0,80}\bavailable\b|data\s+(?:can|will)\s+be\s+(?:made\s+)?available"
        # Equivalent data-access phrasings (EN): data/dataset ... available/included/deposited/supplementary/request
        r"|\b(?:data|datasets?)\b[^.;]{0,100}\bavailab\w*\b"
        r"|\b(?:data|datasets?)\b[^.;]{0,120}\b(?:included|deposited|archived|shared|provided|supplied)\b"
        r"|\b(?:data|datasets?)\b[^.;]{0,120}\bsupplementary\b"
        r"|\bincluded\s+as\s+supplementary\s+(?:files?|materials?)\b"
        r"|\bavailable\s+(?:from|on|upon)\s+(?:the\s+)?(?:corresponding\s+)?authors?\b[^.;]{0,40}"
        # Equivalent data-access phrasings (ZH)
        r"|数据可用性|数据可用|数据已公开|数据公开|数据已上传|数据已存储|数据共享|数据可获取"
        r"|(?:数据|数据集)[^。；]{0,15}(?:补充材料|补充文件)|数据见补充"
        r"|可向[^。；]{0,12}作者[^。；]{0,8}(?:申请|获取|索取)|向通讯作者[^。；]{0,8}(?:申请|获取|索取)|向作者申请", re.I),
    "code_availability": re.compile(
        r"code\s+(?:is|are)\s+availab|source\s+code\s+(?:is\s+)?availab|code\s+(?:and\s+data\s+)?(?:are\s+)?(?:available|archived|hosted)"
        r"|code\s+repository|代码可用|代码公开", re.I),
    "ethics": re.compile(
        r"ethics\s+(?:committee|approval|review|board)|institutional\s+review\s+board|\bIRB\b|ethical\s+approval"
        r"|informed\s+consent|伦理委员会|伦理审批|伦理批准|知情同意", re.I),
    "coi": re.compile(
        r"competing\s+interests?|conflicts?\s+of\s+interest|declare\s+(?:that\s+)?(?:they|we|the\s+authors)?\s*(?:have\s+)?no\s+competing"
        r"|利益冲突|无利益冲突", re.I),
    "funding": re.compile(r"\bfunding\b|\bgrant\s*(?:no\.?|number|[A-Z]{2,})|supported\s+by\s+the\s+|基金资助|基金项目", re.I),
    "contributions": re.compile(r"authors?'?[’']?\s+contributions?|credit\s+authorship|作者贡献", re.I),
    "limitations": re.compile(
        r"\blimitations?\b|\blimited\s+by\b|\bgeneralizability\b|\bgeneralisability\b|\bcannot\s+be\s+excluded\b"
        r"|\bresidual\s+confounding\b|\bselection\s+bias\b|\brecall\s+bias\b|局限|限制", re.I),
}

CAUSAL_STRONG = re.compile(
    r"\b(causes?|caused|leads?\s+to|led\s+to|drives?|drove|proves?|proved|determines?)\b"
    r"|\bresults?\s+in\b(?!\s+(?:Table|Tab|Fig|Figure|Supplement))|(导致|引起|造成|证明)", re.I)
HEDGE = re.compile(
    r"\b(may|might|could|suggest\w*|appears?|seems?|likely|possibly|potential\w*|tentative\w*|plausib\w*)\b"
    r"|可能|或许|提示|假设|推测", re.I)
NEG_CAUSAL = re.compile(
    r"\b(?:not|no|cannot|can't|never|unlikely|without\s+evidence)\b[^.;]{0,50}\b(?:caus\w+|leads?\s+to|leadto|proves?|determin\w+)\b"
    r"|\bno\s+causal\b|\bcausality\s+cannot\b|\bcannot\s+(?:establish|infer|determine)\s+caus"
    r"|不能.{0,8}(?:证明|确定|推断)因果|尚无.{0,6}因果|不证明", re.I)
OWN_CUE = re.compile(r"\b(?:our|we|this\s+study|the\s+present\s+study|these\s+findings)\b|本研究|本文|我们", re.I)
CITATION_MARKER = re.compile(r"\[[0-9][0-9\s,–—-]*\]|\([A-Z][^()]{0,60}\d{4}[^()]{0,30}\)|\b[A-Z][A-Za-z'-]+\s+et\s+al\.\s*\(\d{4}\)")


def quote_around_match(idx, m, left_chars=80, right_chars=120):
    s = max(0, m.start() - left_chars)
    e = min(len(idx.doc_text), m.end() + right_chars)
    # extend to word boundaries
    while s > 0 and idx.doc_text[s - 1].isalnum() and idx.doc_text[s].isalnum():
        s -= 1
    while e < len(idx.doc_text) and e > 0 and idx.doc_text[e - 1].isalnum() and idx.doc_text[e].isalnum():
        e += 1
    seg = idx.doc_text[s:e]
    lead = len(seg) - len(seg.lstrip())
    trail = len(seg.rstrip())
    sa, ea = s + lead, s + trail
    return T.norm_ws(idx.doc_text[sa:ea]), idx.location_for_span(sa, ea)


def first_sentence_match(idx, pattern, secs=None, include_refs=False):
    rx = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
    for s in idx.sentences_in(exclude_refs=not include_refs):
        if secs is not None and s["sec"] not in secs:
            continue
        if rx.search(s["quote"]):
            return s
    return None


def make_finding(rule, category, finding_type, severity, message, basis, suggestion,
                 quote=None, loc=None, defect_class="norm_issue", related_categories=None,
                 severity_basis="", legacy_dimension="writing", extra=None):
    f = {
        "rule": rule,
        "category": category,
        "category_en": CAT_EN.get(category, "fact_check"),
        "related_categories": list(related_categories or []),
        "finding_type": finding_type,
        "finding_type_zh": TYPE_ZH[finding_type],
        "type": finding_type,
        "type_zh": TYPE_ZH[finding_type],
        "defect_class": defect_class,
        "severity": severity,
        "severity_zh": SEV_ZH.get(severity, severity),
        "severity_basis": severity_basis or default_severity_basis(severity, finding_type, defect_class),
        "finding": message,
        "message": message,
        "basis": basis,
        "evidence_basis": basis,
        "suggestion": suggestion,
        "revision_suggestion": suggestion,
        "quote": quote,
        "evidence_quote": quote,
        "location": loc or {"section": None, "heading": None, "page": None, "locator": "报告缺口（全文检索范围见依据）"},
        "locator": (loc or {}).get("locator") if loc else "报告缺口（全文检索范围见依据）",
        "scope": "manuscript",
        "review_status": "suggestion" if finding_type == "suggestion" else "confirmed",
        "source_verified": True if quote is None else None,  # finalized by engine verbatim check
        "legacy_dimension": legacy_dimension,
        "origin": "deterministic_fulltext",
    }
    if quote is not None and loc:
        f["evidence"] = {"quote": quote, "location": loc, "basis": basis}
    else:
        f["evidence"] = {"quote": None, "location": f["location"], "basis": basis}
    if extra:
        f.update(extra)
    return f


def default_severity_basis(severity, finding_type, defect_class):
    if finding_type == "suggestion":
        return "建议性意见：不直接改变主结论可信度，供作者改进规范与可读性参考。"
    if defect_class == "reporting_gap":
        return ("中等严重度报告缺口：影响可复核性或期刊规范完整性，但不等同于方法做错或数据造假。" if severity == "medium"
                else "低严重度规范缺口：影响报告规范完整性，对主要结果数值可信度影响有限。")
    if severity == "high":
        return "高严重度：直接涉及主要结论或核心数据/引用真实性，若不核实会误导对研究结论的判断。"
    if severity == "medium":
        return "中等严重度：影响结果解释或局部可核验性，但不直接推翻全部主要结论。"
    return "低严重度：局部规范或表述问题，不改变主要结论。"


def make_pending(item, question, reason, category, needed, idx=None, quote=None, loc=None,
                 severity_if_confirmed="medium", checked_scope="", linked_keys=None):
    p = {
        "item": item,
        "question": question,
        "category": category,
        "category_en": CAT_EN.get(category, "fact_check"),
        "reason": reason,
        "needed_to_confirm": needed,
        "checked_scope": checked_scope,
        "quote": quote,
        "location": loc,
        "locator": loc.get("locator") if loc else None,
        "severity_if_confirmed": severity_if_confirmed,
        "review_status": "pending_review",
        "status_zh": "待复核",
        "linked_keys": list(linked_keys or [category]),
    }
    return p


def infer_context(idx, case=None, overrides=None):
    case = case if isinstance(case, dict) else {}
    overrides = overrides or {}
    full = idx.doc_text
    title = idx.title or ""
    abs_txt = idx.abstract_text or ""
    meth_txt = idx.section_text("methods") or ""
    early = T.norm_ws(title + " " + abs_txt + " " + meth_txt[:3000])

    def set_decl(key, pattern, fallback_label):
        m = pattern.search(full)
        if m:
            q, loc = quote_around_match(idx, m)
            return {"present": True, "quote": q, "loc": loc, "label": fallback_label}
        return {"present": False, "quote": None, "loc": None, "label": fallback_label}

    decls = {k: set_decl(k, rx, k) for k, rx in DECL_PATTERNS.items()}

    is_review_like = bool(
        re.search(r"\b(systematic\s+review|meta-analysis|scoping\s+review|narrative\s+review|literature\s+review)\b", title, re.I)
        or re.search(r"\b(we\s+conducted\s+a\s+systematic\s+review|this\s+(?:systematic\s+)?review\s+(?:summarises|summarizes|examined))\b", abs_txt, re.I))
    is_protocol = bool(re.search(r"\b(study\s+protocol|trial\s+protocol|protocol\s+for\s+a)\b", title, re.I))
    is_case_report = bool(re.search(r"\b(case\s+report|we\s+report\s+a\s+case|case\s+presentation)\b", title + " " + abs_txt[:400], re.I))

    design_code = "unspecified"
    design_label = "未明确归类的设计（按原文判断）"
    d_override = overrides.get("design") or (case.get("design") if isinstance(case.get("design"), str) else "")
    design_source = "manuscript_text"
    if d_override:
        dlow = str(d_override).strip().lower()
        design_label = str(d_override).strip()
        design_source = "override"
        if any(k in dlow for k in ("rct", "randomized", "randomised")):
            design_code = "rct"
        elif "cross" in dlow and "section" in dlow:
            design_code = "cross_sectional"
        elif "case" in dlow and "control" in dlow:
            design_code = "case_control"
        elif "cohort" in dlow:
            design_code = "cohort"
        elif "observ" in dlow or "correl" in dlow:
            design_code = "observational"
        elif "review" in dlow or "meta" in dlow:
            design_code = "review"
            is_review_like = True
        elif "experiment" in dlow:
            design_code = "experimental_nonrandom"
    elif is_protocol:
        design_code, design_label = "protocol", "研究方案（protocol）"
    elif is_case_report:
        design_code, design_label = "case_report", "病例报告"
    elif is_review_like:
        design_code, design_label = "meta_analysis" if "meta-analysis" in title.lower() else "review", "综述/系统综述或Meta分析"
    else:
        meth_early = T.norm_ws(abs_txt + " " + meth_txt[:5000]).lower()
        if re.search(r"randomi[sz]ed\s+(?:controlled\s+)?trial|randomly\s+(?:assigned|allocated)\s+\d|participants\s+were\s+randomi[sz]ed|we\s+randomi[sz]ed|randomi[sz]ed,\s+double", meth_early):
            design_code, design_label = "rct", "随机对照试验（随机分配分组）"
        elif "cross-sectional" in title.lower() or re.search(r"\bcross-sectional\s+(?:survey|study|design|analysis)\b", meth_early):
            design_code, design_label = "cross_sectional", "横断面观察性研究"
        elif re.search(r"\bcase-control\s+(?:study|design)\b", meth_early):
            design_code, design_label = "case_control", "病例对照观察性研究"
        elif re.search(r"\b(?:prospective|retrospective)?\s*cohort\s+(?:study|design|analysis)\b", meth_early):
            design_code, design_label = "cohort", "队列观察性研究"
        elif re.search(r"\bqualitative\s+(?:study|research|interview)", meth_early) and "interview" in meth_early:
            design_code, design_label = "qualitative", "定性研究"
        elif re.search(r"\bobservational\s+(?:study|design|data)\b", meth_early):
            design_code, design_label = "observational", "观察性研究"
        elif re.search(r"\b(?:we\s+propose|we\s+present)\s+(?:a\s+)?(?:novel\s+)?(?:algorithm|method|model|framework)\b", abs_txt, re.I):
            design_code, design_label = "computational_method", "计算方法/算法研究"
        elif re.search(r"\bin\s+vitro\b|\bcell\s+line", meth_early) and not decls["ethics"]["present"]:
            design_code, design_label = "wet_lab", "实验（细胞/体外）研究"
        else:
            design_code, design_label = "empirical_unspecified", "经验研究（具体设计以原文为准）"

    is_observational = design_code in ("observational", "cross_sectional", "cohort", "case_control")
    is_rct = design_code == "rct"

    meth_and_abs = T.norm_ws(meth_txt + " " + abs_txt)
    human_noun = re.search(r"\b(?:participants|patients|human\s+subjects|volunteers|adolescents|children|students|adults)\b|受试者|患者|参与者|志愿者", meth_and_abs, re.I)
    human_action = re.search(r"recruit|enrol|randomi[sz]|consent|survey|questionnaire|interview|intervention|screening|纳入|招募", meth_and_abs, re.I)
    public_dataset_only = bool(re.search(r"\b(publicly\s+available\s+(?:dataset|database)|secondary\s+analysis\s+of\s+(?:existing|public)|de-identified\s+database)\b", meth_and_abs, re.I))
    is_human_study = bool(human_noun and human_action and not is_review_like and not is_protocol)
    is_animal_study = bool(re.search(r"\b(mice|mouse|rats|rabbit|zebrafish|dogs|beagles)\b|实验动物", meth_txt, re.I) and not is_review_like)
    is_computational = bool(re.search(r"\b(?:Python|PyTorch|TensorFlow|scikit-learn|MATLAB|R\s+version\s+\d|simulation|software|algorithm)\b|代码|仿真", meth_and_abs))
    has_causal_id = bool(re.search(
        r"instrumental\s+variable|difference-in-differences|natural\s+experiment|regression\s+discontinuity|"
        r"propensity\s+score|mendelian\s+randomization|target\s+trial\s+emulation|双重差分|工具变量|倾向性评分|断点回归|自然实验",
        meth_and_abs, re.I))

    design_quote, design_loc = None, None
    d_pat = (r"randomi[sz]ed\s+(?:controlled\s+)?trial|cross-sectional|cohort\s+study|case-control|observational\s+(?:study|design)|"
             r"qualitative\s+study|systematic\s+review|meta-analysis")
    if d_override:
        s0 = first_sentence_match(idx, d_override if len(d_override) < 40 else re.escape(d_override[:20]))
    else:
        s0 = first_sentence_match(idx, d_pat, secs={"methods", "abstract", "introduction"})
    if s0 is None:
        s0 = first_sentence_match(idx, d_pat)
    if s0:
        design_quote, design_loc = s0["quote"], s0["loc"]

    alpha = 0.05
    am = re.search(r"(?:alpha|α)\s*=\s*(0\.\d+)|significance\s+(?:level|threshold)\s+(?:of|was)\s+(0\.\d+)", full, re.I)
    if am:
        alpha = float(am.group(1) or am.group(2))

    lim_m = DECL_PATTERNS["limitations"].search(full)
    lim_quote, lim_loc = (quote_around_match(idx, lim_m) if lim_m else (None, None))
    rq_s = first_sentence_match(
        idx,
        r"\b(?:we\s+(?:aim|aimed|ask|asked|test|tested|investigate|investigated|examine|examined|explore|explored|"
        r"evaluate|evaluated|assess|assessed|sought\s+to|hypothesi[sz]e[sd]?|therefore\s+conducted|thus\s+conducted)"
        r"|this\s+(?:study|paper|work)\s+(?:aims|aimed|tests|tested|investigates|investigated|examines|examined|explores|explored|seeks|sought\s+to)"
        r"|purpose\s+of\s+(?:this|the|our)\s+(?:study|research|work|investigation)"
        r"|objective\s+of\s+(?:this|the|our)\s+(?:study|research|work)"
        r"|(?:objectives?|purpose|aim)\s*[:：])(?![A-Za-z])"
        r"|研究问题|研究目的|研究目标|本文旨在|本研究旨在|我们旨在|本研究假设"
        r"|(?:本研究|本文|我们)(?:拟(?!合)|探究|探讨|检验|测试|考察)|旨在(?:探讨|探究|检验|评估)")
    # Title-level explicit question/purpose or standalone Objective/Aim heading block fallback
    title_rq = False
    rq_title_loc = None
    if rq_s is None and idx.title:
        if (re.search(r"[?？]\s*$", idx.title)
                or re.search(r"\bto\s+(?:investigate|examine|evaluate|assess|test)\b", idx.title, re.I)
                or re.search(r"(?:旨在|探究|探讨|检验)", idx.title)):
            tline = next((l for l in idx.nonempty_lines if l["text"] and l["text"] in idx.title), None)
            if tline is not None:
                rq_title_loc = idx.location_for_span(tline["start"], tline["end"])
                title_rq = True
    rq_obj_quote, rq_obj_loc = None, None
    if rq_s is None and not title_rq:
        for li, l in enumerate(idx.lines):
            if l["sec"] in ("references", "appendix"):
                continue
            if re.match(r"^(?:objectives?|purpose|aim|研究目的|研究目标)\s*[:：]?\s*$", l["text"], re.I):
                for nxt in idx.lines[li + 1:]:
                    if nxt["text"] and not nxt.get("heading"):
                        q0 = T.norm_ws(nxt["text"])
                        if len(q0) >= 12:
                            rq_obj_quote = q0
                            rq_obj_loc = idx.location_for_span(nxt["start"], nxt["end"])
                        break
                break
    present_tags = set()
    for l in idx.nonempty_lines:
        if l.get("heading"):
            present_tags |= set(l.get("tags") or [])

    scope_override = overrides.get("source_scope") or case.get("source_scope")
    if scope_override in ("full_article", "excerpt"):
        source_scope = scope_override
    else:
        source_scope = "full_article" if (len(full) >= 2200 and ("methods" in present_tags and ("results" in present_tags or "discussion" in present_tags))) else "excerpt"

    abs_sents = idx.sentences_in(secs={"abstract"})
    conc_sents = idx.sentences_in(secs={"conclusion"})

    return {
        "design_code": design_code, "design_label": design_label, "design_source": design_source,
        "is_observational": is_observational, "is_rct": is_rct, "is_review_like": is_review_like,
        "is_protocol": is_protocol, "is_case_report": is_case_report, "is_human_study": is_human_study,
        "is_animal_study": is_animal_study, "is_computational": is_computational,
        "public_dataset_only": public_dataset_only, "has_causal_identification": has_causal_id,
        "alpha": alpha, "declarations": decls, "limitations_present": lim_m is not None,
        "limitations_quote": lim_quote, "limitations_loc": lim_loc,
        "research_question_present": bool(rq_s is not None or title_rq or rq_obj_quote is not None),
        "research_question_quote": (rq_s["quote"] if rq_s else (idx.title if title_rq else rq_obj_quote)),
        "research_question_loc": (rq_s["loc"] if rq_s else (rq_title_loc if title_rq else rq_obj_loc)),
        "present_tags": present_tags, "source_scope": source_scope,
        "design_quote": design_quote, "design_loc": design_loc,
        "abs_sents": abs_sents, "conc_sents": conc_sents,
        "abstract_text": abs_txt, "methods_text": meth_txt,
        "results_text": idx.section_text("results"),
        "discussion_text": idx.section_text("discussion"),
        "overrides": overrides,
    }


def _stats_exempt_values(sentence: str) -> set[float]:
    try:
        import sections as S
        return S._stat_values(sentence)
    except Exception:
        return set()


def check_statistics(idx, ctx, recomputations, positive):
    findings = []
    stats_sents = [s for s in idx.sentences_in(exclude_refs=True) if s["sec"] in ("results", "abstract", "discussion", "conclusion", "front")]
    p_logged = 0
    t_re_checked = 0
    ci_checked = 0
    p_zero_rows = []
    t_mismatches = {}

    t_rx = re.compile(r"(?<![A-Za-z])t\s*\(\s*(\d+(?:\.\d+)?)\s*(?:,\s*[^)]*)?\)\s*=\s*([-+]?\d+(?:\.\d+)?)")
    f_rx = re.compile(r"(?<![A-Za-z])F\s*\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)\s*=\s*([-+]?\d+(?:\.\d+)?)")
    chi_rx = re.compile(r"(?:χ²|χ2|χ\b|chi[- ]square)\s*\(\s*(\d+(?:\.\d+)?)\s*\)?\s*=\s*([-+]?\d+(?:\.\d+)?)", re.I)
    p_rx = re.compile(r"\bp\s*(<=|>=|<|>|=|≤|≥)\s*(\d*\.?\d+(?:[eE][-+]?\d+)?)", re.I)
    next_stat_rx = re.compile(r"(?:\b(?:t|F)\s*\(|\bχ²\s*\()", re.I)

    for sent in stats_sents:
        q = sent["quote"]
        # 1) t with df
        for m in t_rx.finditer(q):
            if t_re_checked >= 90:
                break
            t_re_checked += 1
            df_raw, t_raw = m.group(1), m.group(2)
            df_val, t_val = float(df_raw), float(t_raw)
            after = q[m.end():m.end() + 110]
            nxt = next_stat_rx.search(after)
            if nxt:
                after = after[:nxt.start()]
            pm = p_rx.search(after)
            p_op, p_raw = (pm.group(1), pm.group(2)) if pm else (None, None)
            if pm is None:
                before = q[max(0, m.start() - 70):m.start()]
                prevs = list(p_rx.finditer(before))
                if prevs and not next_stat_rx.search(before[prevs[-1].end():]):
                    pm0 = prevs[-1]
                    p_op, p_raw = pm0.group(1), pm0.group(2)
            if p_raw is None or not re.search(r"\d", p_raw):
                recomputations.append({"type": "student_t_p", "status": "not_computable",
                                       "source_locator": sent["loc"]["locator"],
                                       "inputs": {"t": t_val, "df": df_val},
                                       "reason": "同句未定位到与该检验配对的 p 值报告"})
                continue
            p_norm = p_raw if not p_raw.startswith(".") else "0" + p_raw
            p_val = float(p_norm)
            iv = M.test_p_interval("t", t_val, t_raw, df_val, df_raw)
            if iv is None:
                continue
            lo, hi = iv
            is_zero_rep = p_val == 0.0
            cmp_status = "consistent"
            sig_flip = False
            if is_zero_rep:
                # Exact zero belongs to reporting norm rule; only numeric mismatch if p is clearly far above 0
                cmp_status = "consistent" if lo < 0.01 else "inconsistent"
                sig_flip = cmp_status == "inconsistent" and hi > ctx["alpha"]
            else:
                res = M.compare_reported_p(p_op, p_norm, lo, hi, ctx["alpha"])
                cmp_status = res["status"]
                sig_flip = res["sig_flip"]
            rec = {"type": "student_t_p", "status": cmp_status, "source_locator": sent["loc"]["locator"],
                   "inputs": {"t": t_val, "df": df_val, "reported_p": f"{p_op} {p_raw}", "alpha": ctx["alpha"]},
                   "computed": {"two_sided_p_min": round(lo, 12), "two_sided_p_max": round(hi, 12)},
                   "tolerance_rule": "test statistic and df rounding intervals plus +/-1 ulp on printed p"}
            p_logged += 1
            if len(recomputations) < 220:
                recomputations.append(rec)
            if cmp_status == "inconsistent":
                k = (df_raw, t_raw, p_op, p_raw)
                sev = "high" if (sig_flip or sent["sec"] in ("abstract", "conclusion")) else "medium"
                basis = (f"复算 t({df_raw}) = {t_raw} 的双侧 p 值，在统计量与自由度末位舍入/截断区间内 p ∈ "
                         f"[{M.fmt_p(lo)}, {M.fmt_p(hi)}]，而同句报告 p {p_op} {p_raw}"
                         + ("，两者跨越 α=" + f"{ctx['alpha']:g}" + " 显著性界值，显著性判断相互矛盾。" if sig_flip else "，超出舍入容差范围。"))
                if k not in t_mismatches:
                    t_mismatches[k] = make_finding(
                        "ft.t_p_inconsistent", "统计报告", "factual_error", sev,
                        f"报告的 t 统计量与 p 值不相容：t({df_raw}) = {t_raw} 对应 p ∈ [{M.fmt_p(lo)}, {M.fmt_p(hi)}]，原文却写 p {p_op} {p_raw}",
                        basis, "对照原始统计软件输出核对 t 值、自由度与 p 值是否来自同一次检验；更正抄写错误的 p 或统计量，并同步核对摘要与结论中的显著性表述。",
                        quote=q, loc=sent["loc"], defect_class="numeric_inconsistency",
                        legacy_dimension="analysis", extra={"recomputation": rec, "occurrences": [{"quote": q, "locator": sent["loc"]["locator"], "location": sent["loc"]}]})
                else:
                    occ = t_mismatches[k].setdefault("occurrences", [])
                    if len(occ) < 8 and all(o["quote"] != q for o in occ):
                        occ.append({"quote": q, "locator": sent["loc"]["locator"], "location": sent["loc"]})
                        if not t_mismatches[k].get("related_quote"):
                            t_mismatches[k]["related_quote"] = q
                            t_mismatches[k]["related_location"] = sent["loc"]

        # 2) F(df1, df2)
        for m in list(f_rx.finditer(q))[:12]:
            f_val, df1, df2 = float(m.group(3)), float(m.group(1)), float(m.group(2))
            after = q[m.end():m.end() + 100]
            pm = p_rx.search(after)
            if not pm:
                continue
            p_op, p_raw = pm.group(1), pm.group(2)
            p_norm = p_raw if not p_raw.startswith(".") else "0" + p_raw
            iv = M.test_p_interval("f", f_val, m.group(3), df1, m.group(1), df2, m.group(2))
            if iv is None:
                continue
            res = M.compare_reported_p(p_op, p_norm, iv[0], iv[1], ctx["alpha"])
            rec = {"type": "f_test_p", "status": res["status"], "source_locator": sent["loc"]["locator"],
                   "inputs": {"F": f_val, "df1": df1, "df2": df2, "reported_p": f"{p_op} {p_raw}"},
                   "computed": {"p_min": round(iv[0], 12), "p_max": round(iv[1], 12)}}
            if len(recomputations) < 220:
                recomputations.append(rec)
            if res["status"] == "inconsistent" and not (p_op in ("<", "<=") and float(p_norm) < 0.05 and iv[1] < float(p_norm)):
                sev = "high" if res["sig_flip"] else "medium"
                findings.append(make_finding(
                    "ft.f_p_inconsistent", "统计报告", "factual_error", sev,
                    f"报告的 F 统计量与 p 值不相容：F({m.group(1)}, {m.group(2)}) = {m.group(3)} 对应 p ∈ [{M.fmt_p(iv[0])}, {M.fmt_p(iv[1])}]，原文报告 p {p_op} {p_raw}",
                    f"按 F 分布上尾概率复算（计入自由度与 F 值舍入区间）得到 p ∈ [{M.fmt_p(iv[0])}, {M.fmt_p(iv[1])}]，与原文 p {p_op} {p_raw} 不相容。",
                    "核对 ANOVA/方差分析输出的 F、自由度与 p 值，更正不一致的报告值并同步检查相关结论。",
                    quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", legacy_dimension="analysis",
                    extra={"recomputation": rec}))

        # 3) chi-square(df)
        for m in list(chi_rx.finditer(q))[:8]:
            df_val, x_val = float(m.group(1)), float(m.group(2))
            pm = p_rx.search(q[m.end():m.end() + 100])
            if not pm:
                continue
            p_op, p_raw = pm.group(1), pm.group(2)
            p_norm = p_raw if not p_raw.startswith(".") else "0" + p_raw
            iv = M.test_p_interval("chi2", x_val, m.group(2), df_val, m.group(1))
            if iv is None:
                continue
            res = M.compare_reported_p(p_op, p_norm, iv[0], iv[1], ctx["alpha"])
            if res["status"] == "inconsistent":
                sev = "high" if res["sig_flip"] else "medium"
                findings.append(make_finding(
                    "ft.chi2_p_inconsistent", "统计报告", "factual_error", sev,
                    f"报告的 χ² 统计量与 p 值不相容：χ²({m.group(1)}) = {m.group(2)} 对应 p ∈ [{M.fmt_p(iv[0])}, {M.fmt_p(iv[1])}]，原文报告 p {p_op} {p_raw}",
                    f"按卡方分布上尾概率复算（计入舍入区间）得到 p ∈ [{M.fmt_p(iv[0])}, {M.fmt_p(iv[1])}]，与原文报告 p {p_op} {p_raw} 不相容。",
                    "核对卡方检验原始输出并统一 χ²、自由度与 p 值。",
                    quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", legacy_dimension="analysis"))

        # p = 0 / p = 0.000 exact zero reporting norm (grouped once at end)
        for zm in re.finditer(r"\bp\s*=\s*(?:0+(?:\.0*)?|\.0+)(?![\d.])", q, re.I):
            p_zero_rows.append((sent, q))

        # 4) CI contains point estimate
        ci_pat = re.compile(
            r"([-+]?\d*\.?\d+)\s*([A-Za-z%µμ/]{0,20}(?:\s+(?:percentage\s+points?|points?|mmHg|mmol/L|mg/dL))?)\s*"
            r"[\(\[]\s*((?:\d{2}\s*%\s*)?(?:CI|confidence\s+interval))\s*[:,]?\s*\[?\s*([-+]?\d*\.?\d+)\s*(?:to|,|–|—)\s*([-+]?\d*\.?\d+)\s*\]?", re.I)
        for cm in ci_pat.finditer(q):
            if ci_checked >= 120:
                break
            e_raw, u_txt, lvl, l_raw, u_raw = cm.group(1), cm.group(2), cm.group(3), cm.group(4), cm.group(5)
            # skip pure CI label numbers accidentally treated as estimate (e.g. '95' before 'CI' handled by paren anchor)
            e_val, l_val, u_val = float(e_raw), float(l_raw), float(u_raw)
            ci_checked += 1
            tol = M.ulp(e_raw)
            if l_val > u_val + tol:
                findings.append(make_finding(
                    "ft.ci_bounds_reversed", "统计报告", "factual_error", "medium",
                    f"置信区间上下限顺序颠倒：报告 ({l_raw} 到 {u_raw})，下限大于上限",
                    f"同句点估计/区间为 {e_raw} {u_txt}（置信水平标记 {lvl.strip()}），但下限 {l_raw} 大于上限 {u_raw}，超出舍入容差 {tol:g}。",
                    "核对置信区间上下限是否抄反，更正为下限≤上限的顺序。",
                    quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", legacy_dimension="results"))
            elif e_val < l_val - tol or e_val > u_val + tol:
                ci_checked_note = {"type": "ci_contains_estimate", "status": "inconsistent",
                                   "source_locator": sent["loc"]["locator"],
                                   "inputs": {"estimate": e_val, "ci_low": l_val, "ci_high": u_val, "tolerance": tol}}
                if len(recomputations) < 220:
                    recomputations.append(ci_checked_note)
                findings.append(make_finding(
                    "ft.ci_excludes_estimate", "统计报告", "factual_error", "high",
                    f"点估计 {e_raw}{(' ' + u_txt) if u_txt else ''} 不在其报告的置信区间 [{l_raw}, {u_raw}] 内",
                    f"置信区间必然包含对应点估计（对单调变换的 OR/HR/RR 同样成立）；原文区间 [{l_raw}, {u_raw}] 不包含估计值 {e_raw}（舍入容差 {tol:g}）。",
                    "对照统计输出核对点估计与置信区间上下限是否属于同一估计/同一时间窗，更正抄错的一项。",
                    quote=q, loc=sent["loc"], defect_class="numeric_inconsistency",
                    severity_basis="高严重度：点估计落在自身置信区间之外属于直接数值矛盾，动摇结果报告可信度。",
                    legacy_dimension="results",
                    extra={"recomputation": ci_checked_note}))
            else:
                if ci_checked <= 25 and len(recomputations) < 220:
                    recomputations.append({"type": "ci_contains_estimate", "status": "consistent",
                                           "source_locator": sent["loc"]["locator"],
                                           "inputs": {"estimate": e_val, "ci_low": l_val, "ci_high": u_val, "tolerance": tol}})

    if t_mismatches:
        findings.extend(t_mismatches.values())

    if p_zero_rows:
        first_sent, first_q = p_zero_rows[0]
        examples = [{"quote": q0, "locator": s0["loc"]["locator"]} for s0, q0 in p_zero_rows[:3]]
        findings.append(make_finding(
            "ft.p_reported_as_zero", "统计报告", "norm_issue", "low",
            f"将 p 值写成精确的 0（如 {p_zero_rows[0][1][:60]}…），共 {len(p_zero_rows)} 处",
            "p 值是在原假设与模型下得到当前或更极端数据的概率，连续检验下理论值为正；写 p = 0 或 p = 0.000 实为舍入结果。"
            f"示例位置：{'; '.join(e['locator'] for e in examples)}。",
            "改为 p < 0.001（或对应精度下限，如 p < 0.0001），不要报告精确的 p = 0。",
            quote=first_q, loc=first_sent["loc"], defect_class="norm_gap", legacy_dimension="analysis",
            extra={"occurrences": examples}))

    # 5) Significance claim vs reported p or 95% CI crossing null
    sig_claim_rx = re.compile(
        r"\b(?:statistically\s+significant|significantly\s+(?:increased|decreased|improved|reduced|higher|lower|different|better|worse|associated)|"
        r"significant\s+(?:improvement|reduction|increase|decrease|difference|effect))\b|显著(?:提高|改善|降低|增加|差异|优于|相关)")
    sig_neg_rx = re.compile(r"(?:not|no|non[- ]|without)\s+(?:statistically\s+)?significant|不显著|无显著|未达(?:到)?显著")
    emitted_sig = set()
    for sent in idx.sentences_in(exclude_refs=True):
        if sent["sec"] not in ("abstract", "results", "conclusion", "discussion"):
            continue
        q = sent["quote"]
        if sent["sid"] in emitted_sig or sig_neg_rx.search(q):
            continue
        sm = sig_claim_rx.search(q)
        if not sm:
            continue
        # exclude sentence where significance claim itself is negated right before match
        prefix = q[max(0, sm.start() - 25):sm.start()]
        if re.search(r"(?:\bnot\b|\bno\b|\bnon-)\s*$|未$", prefix, re.I):
            continue
        alpha = ctx["alpha"]
        pm = p_rx.search(q)
        conflict_reason = None
        if pm:
            p_op, p_raw = pm.group(1), pm.group(2)
            p_norm = p_raw if not p_raw.startswith(".") else "0" + p_raw
            pv = float(p_norm)
            u = M.ulp(p_norm)
            if p_op == "=" and pv - u > alpha:
                conflict_reason = f"同句声称统计显著，但报告 p = {p_raw} > 常用显著性阈值 α={alpha:g}"
            elif p_op == ">" and float(p_norm) >= alpha - u:
                conflict_reason = f"同句声称统计显著，但报告 p {p_op} {p_raw}（超过 α={alpha:g}）"
        if conflict_reason is None:
            # Only evaluate 95% CI null crossing when level explicitly 95% and CI clearly single in sentence
            ci_matches = list(re.finditer(r"95\s*%\s*(?:CI|confidence\s+interval)?\s*[\(\[]?\s*([-+]?\d*\.?\d+)\s*(?:to|,|–)\s*([-+]?\d*\.?\d+)", q, re.I))
            if abs(alpha - 0.05) < 1e-9 and len(ci_matches) == 1:
                l_val, u_val = float(ci_matches[0].group(1)), float(ci_matches[0].group(2))
                if l_val <= 0.0 <= u_val and "比值" not in q and not re.search(r"\b(?:OR|HR|RR)\b", q):
                    # OR/HR null is 1, additive effects null is 0; for ratio metrics crossing 0 is trivially non-crossing anyway.
                    # Guard: ensure null value for additive metric is 0 (0 lies inside [L, U]) and no p<alpha in same sentence
                    p_small = bool(pm and pm.group(1) in ("<", "<=") and float(pm.group(2)) < alpha)
                    if not p_small:
                        conflict_reason = f"同句声称统计显著，但报告的 95% CI [{ci_matches[0].group(1)}, {ci_matches[0].group(2)}] 包含无效值 0"
        if conflict_reason:
            emitted_sig.add(sent["sid"])
            sev = "high" if sent["sec"] in ("abstract", "conclusion") else "medium"
            findings.append(make_finding(
                "ft.significance_claim_conflict", "统计报告", "factual_error", sev,
                f"显著性表述与统计证据不一致：{conflict_reason}",
                conflict_reason + "。同一句话内的显著性结论与其给出的 p 值/置信区间直接冲突。",
                "对照原始检验输出确认该结局的 p 值与置信区间；若结果非显著，删除“统计显著/显著增加”等表述，改为报告效应估计与置信区间；若数值抄错则更正数值。",
                quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", related_categories=["论证链"],
                legacy_dimension="analysis"))

    # Reporting completeness for CI (only when inferential p claims exist in results)
    res_text = ctx["results_text"]
    if res_text and re.search(r"\bp\s*(?:<|=)\s*0\.\d", res_text, re.I):
        has_ci_anywhere = bool(re.search(r"\bCI\b|confidence\s+interval|置信区间", res_text, re.I))
        has_se_anywhere = bool(re.search(r"\bSE\b|\bSEM\b|standard\s+error|±|\bSD\b", res_text, re.I))
        if not has_ci_anywhere:
            findings.append(make_finding(
                "ft.ci_reporting_gap", "统计报告", "norm_issue", "medium" if not has_se_anywhere else "low",
                "结果节报告了显著性检验 p 值，但未检索到置信区间（CI）报告",
                "已检索 Results 正文与结果表格行（见 manuscript_text）：存在 p 值比较，但未出现 CI / confidence interval 字样。"
                "这属于报告完整性缺口（precision 报告不足），不等同于统计方法本身错误。",
                "为主要结局补充效应估计及对应置信区间（并说明置信水平，如 95% CI），以便读者判断效应精度而不只看 p 值。",
                quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="analysis",
                extra={"searched_scope": "Results 节全部正文与表格行"}))

    positive.append({"aspect": "统计检验复算", "basis": f"共对 {t_re_checked} 处含自由度的 t 检验表达式完成提取，记录有效 p 复算 {p_logged} 次；置信区间包含性检查 {ci_checked} 处（详见 recomputations）。"})
    cross_f = _cross_section_significance(idx, ctx, recomputations)
    findings.extend(cross_f)
    ctx["stat_summary"] = {"t_stats_examined": t_re_checked, "p_recomputations_recorded": p_logged,
                           "ci_checks": ci_checked, "cross_section_significance_conflicts": len(cross_f)}
    return findings


_CROSS_SIG_CLAIM = re.compile(
    r"\b(?:significantly\s+(?:increased|decreased|improved|reduced|higher|lower|better|worse|greater)|"
    r"statistically\s+significant|significant\s+(?:improvement|increase|decrease|reduction))\b"
    r"|显著(?:提高|增加|改善|降低|差异)")
_CROSS_SIG_NEG = re.compile(
    r"\b(?:not|no|non[- ]|did\s+not|does\s+not|do\s+not)\b[^.;]{0,30}\bsignifican\w*|不显著|无显著|未见显著", re.I)


def _cross_section_significance(idx, ctx, recomputations):
    """Catch conclusion/abstract conclusions claiming significance for a primary outcome that is non-significant in Results.

    Only runs when primary outcome noun label is explicit in Methods/Abstract, a Results sentence
    clearly reports non-significance for it (p > alpha or 95% CI clearly straddling 0 without p<alpha),
    and a Conclusion/Abstract-Conclusion sentence makes an unhedged, non-negated significance claim
    naming that same primary outcome. Clean NS papers write 'associated with' (no significance claim)
    and are never touched.
    """
    alpha = ctx.get("alpha", 0.05)
    src_label_txt = (ctx.get("methods_text") or "") + " " + (ctx.get("abstract_text") or "")
    m_po = re.search(r"primary\s+(?:outcome|endpoint)\s+(?:was|is)\s+([^.;()]{3,90})", src_label_txt, re.I)
    outcome_toks = set()
    if m_po:
        phrase = re.split(r"\b(?:measured|using|assessed|defined|evaluated|determined)\b", m_po.group(1), maxsplit=1, flags=re.I)[0]
        stop = {"the", "and", "for", "mean", "score", "total", "change", "from", "with", "over", "in", "of", "at", "to"}
        outcome_toks = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", phrase.lower()) if w.lower() not in stop}
    if len(outcome_toks) < 1:
        return []

    ns_results = []
    for s in idx.sentences_in(secs={"results"}):
        q = s["quote"]
        q_words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", q.lower())}
        if not (outcome_toks & q_words):
            continue
        pm = re.search(r"\bp\s*(<=|>=|<|>|=|≤|≥)\s*(\d*\.?\d+(?:[eE][-+]?\d+)?)", q, re.I)
        non_sig = False
        reason_bits = []
        if pm:
            op, praw = pm.group(1), pm.group(2)
            pnorm = praw if not praw.startswith(".") else "0" + praw
            pv, u = float(pnorm), M.ulp(pnorm)
            if (op == "=" and pv - u > alpha) or (op in (">", ">=") and pv >= alpha):
                non_sig = True
                reason_bits.append(f"Results 报告 p {op} {praw}（α={alpha:g}）")
        if abs(alpha - 0.05) < 1e-9 and not re.search(r"\b(?:OR|HR|RR)\b", q):
            cm = re.search(r"95\s*%\s*(?:CI|confidence\s+interval)\s*[:,]?\s*\[?\s*([-+]?\d*\.?\d+)\s*(?:to|,|–)\s*([-+]?\d*\.?\d+)", q, re.I)
            if cm:
                l, uu = float(cm.group(1)), float(cm.group(2))
                width = uu - l
                min_ulp = max(M.ulp(cm.group(1)), M.ulp(cm.group(2)))
                p_sig = bool(pm and pm.group(1) in ("<", "<=") and float(pm.group(2)) < alpha)
                if l < 0 < uu and width > 4 * min_ulp and not p_sig:
                    non_sig = True
                    reason_bits.append(f"95% CI [{cm.group(1)}, {cm.group(2)}] 跨无效值 0")
        if non_sig:
            ns_results.append((s, "，".join(reason_bits)))
    if not ns_results:
        return []

    claim_sents = list(ctx.get("conc_sents") or [])
    abs_s = ctx.get("abs_sents") or []
    for s in abs_s:
        if re.match(r"^(?:conclusions?|结论)\s*[:：]", s["quote"], re.I) or (abs_s and s is abs_s[-1]):
            claim_sents.append(s)

    bad_claims = []
    seen_sid = set()
    for cs in claim_sents:
        if cs["sid"] in seen_sid:
            continue
        seen_sid.add(cs["sid"])
        q = cs["quote"]
        ql = q.lower()
        if "secondary" in ql or "exploratory" in ql:
            continue
        if not _CROSS_SIG_CLAIM.search(q) or _CROSS_SIG_NEG.search(q):
            continue
        c_words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", q.lower())}
        need = min(2, len(outcome_toks))
        if len(outcome_toks & c_words) < need:
            continue
        if re.search(r"\bp\s*(?:<|<=)\s*0\.0*5\b", q, re.I):
            continue
        bad_claims.append(cs)
    if not bad_claims:
        return []

    r_sent, r_reason = ns_results[0]
    occ = [{"quote": c["quote"], "locator": c["loc"]["locator"], "location": c["loc"]} for c in bad_claims[:4]]
    primary_c = next((c for c in bad_claims if c["sec"] == "conclusion"), bad_claims[0])
    rec = {"type": "cross_section_significance_consistency", "status": "inconsistent",
           "source_locator": primary_c["loc"]["locator"], "comparison_locator": r_sent["loc"]["locator"],
           "inputs": {"primary_outcome_tokens": sorted(outcome_toks), "alpha": alpha,
                      "results_evidence": r_reason, "claim_locations_count": len(bad_claims)}}
    if len(recomputations) < 220:
        recomputations.append(rec)
    return [make_finding(
        "ft.significance_cross_section_conflict", "统计报告", "factual_error", "high",
        f"结论/摘要结论把主要结局（{', '.join(sorted(outcome_toks))}）表述为统计显著改善/效应，但结果节报告该主要结局未达统计显著",
        f"{r_reason}（结果位置：{r_sent['loc']['locator']}）；而结论/摘要结论（共 {len(bad_claims)} 处，首处 {primary_c['loc']['locator']}）使用了明确统计显著措辞且指向同一主要结局。"
        "两处原文引文均逐字核验；这与句内自洽的 p/t 不同，属于跨章节结论强度超出结果证据。",
        "若主要结局确为非显著（以原始统计输出为准），将摘要与结论改为“未观察到统计学显著差异（报告点估计与置信区间）”或关联性描述；若结果节数值抄错则更正结果节并全文统一。",
        quote=primary_c["quote"], loc=primary_c["loc"], defect_class="numeric_inconsistency",
        related_categories=["事实核验", "论证链"],
        severity_basis="高严重度：主要结局统计显著性在结论中被夸大，直接改变读者对主要研究结论成立与否的理解。",
        legacy_dimension="argumentation",
        extra={"related_quote": r_sent["quote"], "related_location": r_sent["loc"], "recomputation": rec,
               "occurrences": occ})]


def check_abstract_and_samples(idx, ctx, recomputations, positive):
    findings = []
    # 1) Sample / participant stage accounting
    stage_records = {"randomized": [], "analysed": [], "recruited": [], "screened": []}
    arm_checks = 0
    rx_rnd = re.compile(r"(\d[\d,]*)\s+(?:planned\s+)?(?:participants|patients|subjects|individuals|adults|children|women|men|mice|rats|samples)?\s*(?:were|was)\s+(?:randomly\s+(?:allocated|assigned)|randomi[sz]ed)\b", re.I)
    rx_rnd2 = re.compile(r"\brandomi[sz]ed\s+(?:N\s*=\s*)?(\d[\d,]{1,6})\s+(?:participants|patients|subjects)?\b", re.I)
    rx_ana = [
        re.compile(r"(\d[\d,]*)\s+(?:were|was)\s+(?:included\s+in\s+(?:the\s+)?(?:primary\s+|main\s+)?analysis|analysed|analyzed)\b", re.I),
        re.compile(r"(\d[\d,]*)\s+(?:analysed|analyzed)\s+(?:overall|in\s+total|in\s+the\s+(?:primary|main)\s+analysis)\b", re.I),
    ]
    rx_rec = re.compile(r"(?:we\s+(?:recruited|enrolled)|(?:recruited|enrolled))\s+(\d[\d,]*)\s+(?:participants|patients|subjects|adults|individuals)\b", re.I)
    rx_scr = re.compile(r"(\d[\d,]*)\s+(?:individuals|participants|patients|people)?\s*(?:were\s+)?screened\b", re.I)
    arm_pair_rx = re.compile(r"(\d+)\s+(?:participants\s+)?(?:to|into)\s+(?:the\s+)?[A-Za-z]", re.I)
    arm_paren_rx = re.compile(r"\((\d+)\s+[A-Za-z][A-Za-z -]{0,20},\s*(\d+)\s+[A-Za-z][A-Za-z -]{0,20}\)")

    n_groups_global = None
    for sent in idx.sentences_in(exclude_refs=True):
        q = sent["quote"]
        if re.search(r"two-arm|two\s+(?:groups|arms)|both\s+groups|1:1", q, re.I):
            n_groups_global = n_groups_global or 2

    for sent in idx.sentences_in(exclude_refs=True):
        q = sent["quote"]
        if any(w in q.lower() for w in ("subgroup", "sub-group", "per-protocol", "secondary analysis of")):
            continue
        found_here = set()
        for m in rx_rnd.finditer(q):
            v = int(m.group(1).replace(",", ""))
            if v not in found_here:
                stage_records["randomized"].append((v, q, sent["loc"], "direct"))
                found_here.add(v)
        if not rx_rnd.search(q):
            for m in rx_rnd2.finditer(q):
                v = int(m.group(1).replace(",", ""))
                if 3 <= v <= 10000000:
                    stage_records["randomized"].append((v, q, sent["loc"], "direct"))
        for rxx in rx_ana:
            for m in rxx.finditer(q):
                v = int(m.group(1).replace(",", ""))
                if v not in found_here:
                    stage_records["analysed"].append((v, q, sent["loc"], "direct"))
                    found_here.add(v)
        mpg = re.search(r"leaving\s+(\d[\d,]*)\s+(?:participants|patients)\s+per\s+group", q, re.I)
        if mpg and n_groups_global:
            pv = int(mpg.group(1).replace(",", ""))
            tot = pv * n_groups_global
            if tot not in found_here:
                stage_records["analysed"].append((tot, q, sent["loc"], f"{pv} per group × {n_groups_global} groups"))
                found_here.add(tot)
        if "randomi" in q.lower() or "random" in q.lower():
            for m in rx_rec.finditer(q):
                v = int(m.group(1).replace(",", ""))
                stage_records["recruited"].append((v, q, sent["loc"], "direct"))
            for m in rx_scr.finditer(q):
                v = int(m.group(1).replace(",", ""))
                stage_records["screened"].append((v, q, sent["loc"], "direct"))

        # Arm-sum vs total inside same sentence
        tot_in_q = None
        mr = rx_rnd.search(q)
        if mr:
            tot_in_q = int(mr.group(1).replace(",", ""))
        if tot_in_q and tot_in_q >= 4:
            pairs = arm_pair_rx.findall(q)
            if len(pairs) >= 2:
                arm_sum = sum(int(x) for x in pairs)
                arm_checks += 1
                ok = arm_sum == tot_in_q
                rec = {"type": "arm_sum_accounting", "status": "consistent" if ok else "inconsistent",
                       "source_locator": sent["loc"]["locator"], "inputs": {"arm_counts": [int(x) for x in pairs], "stated_total": tot_in_q},
                       "computed": {"arm_sum": arm_sum, "difference": arm_sum - tot_in_q}}
                if len(recomputations) < 220:
                    recomputations.append(rec)
                if not ok:
                    findings.append(make_finding(
                        "ft.arm_sum_mismatch", "事实核验", "factual_error", "high",
                        f"各组例数之和（{arm_sum}）与同句报告的总随机分组人数（{tot_in_q}）不符",
                        f"同句各组人数为 {', '.join(pairs)}，相加为 {arm_sum}，但报告总数为 {tot_in_q}（差值 {arm_sum - tot_in_q:+d}）。整数计数不存在舍入误差。",
                        "对照受试者流程图（CONSORT flow）与各组分配记录核对每组人数和总人数，统一为真实账目。",
                        quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", legacy_dimension="data",
                        extra={"recomputation": rec}))
            elif arm_paren_rx.search(q):
                m_ap = arm_paren_rx.search(q)
                a1, a2 = int(m_ap.group(1)), int(m_ap.group(2))
                arm_checks += 1
                ok = (a1 + a2 == tot_in_q)
                if len(recomputations) < 220:
                    recomputations.append({"type": "arm_sum_accounting", "status": "consistent" if ok else "inconsistent",
                                           "source_locator": sent["loc"]["locator"], "inputs": {"arm_counts": [a1, a2], "stated_total": tot_in_q},
                                           "computed": {"arm_sum": a1 + a2, "difference": a1 + a2 - tot_in_q}})
                if not ok:
                    findings.append(make_finding(
                        "ft.arm_sum_mismatch", "事实核验", "factual_error", "high",
                        f"括号内两组例数之和（{a1 + a2}）与同句报告总人数（{tot_in_q}）不符",
                        f"原文括号报告两组分别为 {a1} 和 {a2}，合计 {a1 + a2}，与同句总人数 {tot_in_q} 不一致。",
                        "核对流程图与分组账目，统一两组人数之和与总人数。",
                        quote=q, loc=sent["loc"], defect_class="numeric_inconsistency", legacy_dimension="data"))

    # analysed > randomized impossible
    rnd_vals = sorted({v for v, *_ in stage_records["randomized"]})
    rec_vals = sorted({v for v, *_ in stage_records["recruited"]})
    cap_pool = rnd_vals or rec_vals
    max_cap = max(cap_pool) if cap_pool else None
    emitted_impossible = False
    if max_cap is not None:
        for v, q, loc, basis in stage_records["analysed"]:
            if v > max_cap and not re.search(r"\b(?:pooled\s+with|external\s+cohort|combined\s+with\s+another|additional\s+dataset)\b", q, re.I):
                if emitted_impossible:
                    continue
                emitted_impossible = True
                findings.append(make_finding(
                    "ft.sample_accounting_impossible", "事实核验", "factual_error", "high",
                    f"分析样本量（{v}）大于随机分组/入组人数（{max_cap}），超出 {v - max_cap} 人",
                    f"复算样本账目：文中随机分组（或入组）总人数为 {max_cap}（随机化记录 {rnd_vals or '未单列'}），而分析人数报告为 {v}，差值 analysed - enrolled = {v - max_cap} > 0。",
                    "核对受试者流程、排除标准与是否存在重复计数/合并外部队列；若确为外部合并样本须明确写出额外来源，否则更正分析人数。",
                    quote=q, loc=loc, defect_class="numeric_inconsistency", legacy_dimension="data",
                    severity_basis="高严重度：独立受试者分析数超过入组/随机化总数属于样本账目不可能矛盾，除非文中明确交代外部队列合并。"))

    # Cross-location stage totals: abstract vs body for randomized total and explicit analysed total
    abs_sents = set(s["sid"] for s in ctx["abs_sents"])
    for st in ("randomized", "analysed"):
        abs_vals = {v for v, q, loc, b in stage_records[st] if loc.get("char_start") is not None and _loc_in_sents(loc, ctx["abs_sents"])}
        body_vals = {v for v, q, loc, b in stage_records[st] if not _loc_in_sents(loc, ctx["abs_sents"])}
        # only flag when both sides are crisp single totals (no competing per-group unmultiplied numbers)
        if len(abs_vals) == 1 and len(body_vals) == 1 and abs_vals != body_vals and abs_vals and body_vals:
            va = next(iter(abs_vals))
            vb = next(iter(body_vals))
            if va > 0 and vb > 0:
                rec = {"type": "cross_location_stage_total", "stage": st, "status": "inconsistent",
                       "inputs": {"abstract_total": va, "body_total": vb}}
                if len(recomputations) < 220:
                    recomputations.append(rec)
                abs_item = next(x for x in stage_records[st] if x[0] == va and _loc_in_sents(x[2], ctx["abs_sents"]))
                body_item = next(x for x in stage_records[st] if x[0] == vb and not _loc_in_sents(x[2], ctx["abs_sents"]))
                label = "随机分组人数" if st == "randomized" else "纳入分析人数"
                findings.append(make_finding(
                    "ft.sample_total_cross_location", "事实核验", "factual_error", "high",
                    f"摘要与正文的{label}不一致（摘要 {va} vs 正文 {vb}）",
                    f"摘要（{abs_item[2]['locator']}）报告{label}为 {va}，正文结果（{body_item[2]['locator']}）报告同一阶段总数为 {vb}，两处相差 {abs(va - vb)}。",
                    "对照受试者流程图核实各阶段真实人数，统一摘要与正文/方法中的相应总数。",
                    quote=abs_item[1], loc=abs_item[2], defect_class="numeric_inconsistency",
                    related_categories=["统计报告"], legacy_dimension="data",
                    extra={"related_quote": body_item[1], "related_location": body_item[2], "recomputation": rec}))

    if max_cap is not None and rnd_vals:
        # record positive sample accounting baseline
        positive.append({"aspect": "样本账目核对", "quote": (stage_records["randomized"][0][1] if stage_records["randomized"] else None),
                         "location": stage_records["randomized"][0][2] if stage_records["randomized"] else None,
                         "basis": f"定位到随机分组人数记录 {rnd_vals}、分析人数记录 {sorted({v for v, *_ in stage_records['analysed']})}；已完成分组加总与分析≤入组核对。"})

    # 2) Percentage vs count consistency (pipe tables + explicit count of N (pct%))
    pct_checked = 0
    pct_mismatch_keys = set()
    pct_pat = re.compile(r"(\d+)\s*\((\d+(?:\.\d+)?)\s*%\)")
    explicit_frac_pct = re.compile(r"(\d+)\s+of\s+(\d+)\s+[A-Za-z ]{0,25}?\((\d+(?:\.\d+)?)\s*%\)", re.I)

    for l in idx.nonempty_lines:
        if l["sec"] in ("references", "post_references", "appendix") or l["heading"]:
            continue
        t = l["text"]
        for m in explicit_frac_pct.finditer(t):
            cnt, den, pv_raw = int(m.group(1)), int(m.group(2)), m.group(3)
            pv = float(pv_raw)
            if den <= 0:
                continue
            pct_checked += 1
            comp = cnt * 100.0 / den
            tol = M.ulp(pv_raw) + 0.02
            ok = abs(comp - pv) <= tol
            if len(recomputations) < 220 and (not ok or pct_checked <= 15):
                recomputations.append({"type": "percent_from_count", "status": "consistent" if ok else "inconsistent",
                                       "source_locator": l.get("sec_title") or f"line {l['line_no']}",
                                       "inputs": {"count": cnt, "denominator": den, "reported_pct": pv, "tolerance_pct_points": round(tol, 4)},
                                       "computed": {"computed_pct": round(comp, 4)}})
            if not ok and (cnt, den, pv_raw) not in pct_mismatch_keys:
                pct_mismatch_keys.add((cnt, den, pv_raw))
                loc = idx.location_for_span(l["start"], l["end"])
                findings.append(make_finding(
                    "ft.percent_count_mismatch", "事实核验", "factual_error", "medium",
                    f"百分比 {pv_raw}% 与计数不符：{cnt}/{den} = {comp:.2f}%",
                    f"原文报告 {cnt} of {den}（{pv_raw}%）；实算 {cnt}/{den}×100% = {comp:.4f}%，超出末位舍入容差 {tol:.3f} 个百分点。",
                    "核对分子计数与分母是否来自同一分析人群；按统一分母重新计算百分比并四舍五入到相同小数位。",
                    quote=T.norm_ws(l["text"]), loc=loc, defect_class="numeric_inconsistency", legacy_dimension="data"))

        # Pipe table cells: count (pct) with column-header n = ...
        if "|" in t:
            cells = [c.strip() for c in t.split("|")]
            # find matching header row above (up to 10 non-empty lines above)
            header_map = {}
            idx_in_ne = next((i for i, nl in enumerate(idx.nonempty_lines) if nl is l), None)
            if idx_in_ne is not None:
                for back in range(idx_in_ne - 1, max(-1, idx_in_ne - 10), -1):
                    hl = idx.nonempty_lines[back]
                    if "|" not in hl["text"]:
                        continue
                    hcells = [c.strip() for c in hl["text"].split("|")]
                    ns = [(ci, int(mn.group(1))) for ci, c in enumerate(hcells)
                          for mn in [re.search(r"\bn\s*=\s*(\d+)\b", c, re.I)] if mn]
                    if ns:
                        header_map = dict(ns)
                        break
            for ci, cell in enumerate(cells):
                for m in pct_pat.finditer(cell):
                    cnt, pv_raw = int(m.group(1)), m.group(2)
                    pv = float(pv_raw)
                    den = header_map.get(ci)
                    if den is None:
                        # fallback: single n= denominator explicitly on same line
                        ns = {int(x) for x in re.findall(r"\bn\s*=\s*(\d+)\b", t, re.I)}
                        den = next(iter(ns)) if len(ns) == 1 else None
                    if not den or den <= 0:
                        continue
                    pct_checked += 1
                    comp = cnt * 100.0 / den
                    tol = M.ulp(pv_raw) + 0.02
                    ok = abs(comp - pv) <= tol
                    if len(recomputations) < 220 and (not ok or pct_checked <= 15):
                        recomputations.append({"type": "percent_from_count_table_cell", "status": "consistent" if ok else "inconsistent",
                                               "source_locator": (idx.location_for_span(l["start"], l["end"])["locator"]),
                                               "inputs": {"cell": cell, "column_index": ci, "count": cnt, "denominator_from_header": den,
                                                          "reported_pct": pv, "tolerance_pct_points": round(tol, 4)},
                                               "computed": {"computed_pct": round(comp, 4)}})
                    if not ok and (cnt, den, pv_raw) not in pct_mismatch_keys:
                        pct_mismatch_keys.add((cnt, den, pv_raw))
                        findings.append(make_finding(
                            "ft.percent_count_mismatch", "事实核验", "factual_error", "medium",
                            f"表格单元格“{cell}”百分比与计数不符：{cnt}/{den} = {comp:.2f}%（列分母 n = {den}）",
                            f"表头对应列分母 n = {den}（取自该列最近上方含 n= 的表头行），单元格报告 {cnt}（{pv_raw}%）；实算 {cnt}/{den}×100% = {comp:.4f}%，超出舍入容差 {tol:.3f} 个百分点。",
                            "核对表头列分母与单元格计数是否对应同一组；修正百分比或计数笔误。",
                            quote=T.norm_ws(l["text"]), loc=idx.location_for_span(l["start"], l["end"]),
                            defect_class="numeric_inconsistency", legacy_dimension="data"))

    ctx["sample_summary"] = {"randomized_values": rnd_vals, "analysed_values": sorted({v for v, *_ in stage_records["analysed"]}),
                             "recruited_values": rec_vals, "arm_sum_checks": arm_checks, "percent_checks": pct_checked}
    return findings


def _loc_in_sents(loc, sents) -> bool:
    cs = loc.get("char_start")
    if cs is None:
        return False
    for s in sents:
        if s["start"] <= cs < s["end"]:
            return True
    return False


def check_abstract_body_consistency(idx, ctx, recomputations, positive):
    """Metric-anchored numeric comparison between Abstract and body (Results/Tables/Conclusion).

    Flags a finding ONLY when:
      - abstract and body mention the same metric context (shared content tokens + compatible unit + modifiers),
      - body candidates for that metric are mutually consistent, and
      - the abstract value matches NONE of them beyond rounding tolerance.
    """
    findings = []
    stop_ctx = {
        "the", "a", "an", "of", "in", "with", "and", "or", "to", "was", "were", "is", "are", "by", "for", "at",
        "from", "on", "after", "over", "during", "per", "we", "our", "their", "its", "group", "groups", "arm",
        "group)", "mean", "value", "value", "estimated", "reported", "about", "approximately",
    }
    num_rx = re.compile(r"(?<![A-Za-z0-9.\[])([-+]?\d*\.\d+|[-+]?\d+)(?![\d])\s*"
                        r"(percentage\s+points?|points?|%|ms\b|milliseconds?|min(?:utes?)?\b|mg\b|mmol/L|mmHg|kg\b|mL\b|fold|倍|events?)?", re.I)

    def extract_candidates(sents, allow_units=True):
        out = []
        for sent in sents:
            q = sent["quote"]
            if re.match(r"^(?:Table|Figure)\b", q):
                # still extract table data below via lines; skip caption text only
                pass
            stats_vals = _stats_exempt_values(q)
            for m in num_rx.finditer(q):
                raw_v = m.group(1)
                v = float(raw_v)
                unit_raw = (m.group(2) or "").strip().lower()
                # skip pure integers without unit that are counts, years or section numbers (handle separately)
                is_int = raw_v.lstrip("-").isdigit()
                unit_canon = _unit_family(unit_raw)
                if unit_canon is None and is_int:
                    continue  # bare integers handled by sample accounting / notes, not metric decimals
                if v in stats_vals:
                    continue
                # skip CI bounds inside CI expressions (value followed by 'to X' or preceded by CI)
                around = q[max(0, m.start() - 18):m.end() + 18]
                if re.search(r"\bCI\s*[:,]?\s*$", q[max(0, m.start() - 12):m.start()], re.I):
                    continue
                if re.search(rf"{re.escape(raw_v)}\s*(?:to|–)\s*[-+]?\d", q[m.start():m.end() + 20]):
                    # could still be estimate before CI? 'L to U' skip only when preceded by CI within 8 chars
                    if re.search(r"\bCI\b", q[max(0, m.start() - 10):m.start()], re.I):
                        continue
                # skip df values inside t(114) etc.
                if re.search(r"[tFχ]\s*\(\s*$", q[max(0, m.start() - 6):m.start()]):
                    continue
                # skip p-value numbers
                if re.search(r"\bp\s*[<=>≤≥]\s*$", q[max(0, m.start() - 5):m.start()], re.I):
                    continue
                # skip years
                if unit_canon is None and 1900 <= v <= 2100:
                    continue
                # context tokens: window of words before number (up to 9 tokens)
                before_words = re.findall(r"[A-Za-z][A-Za-z\-]{2,}|[\u4e00-\u9fff]{2,}", q[max(0, m.start() - 85):m.start()])
                before_words = [w.lower() for w in before_words if w.lower() not in stop_ctx]
                ctx_words = before_words[-6:]
                if not ctx_words:
                    continue
                mods = _modifiers(q)
                out.append({"v": v, "raw": raw_v, "unit": unit_canon, "unit_raw": unit_raw,
                            "ctx": set(ctx_words), "mods": mods, "sent": sent, "quote": q})
        return out

    abs_cands = extract_candidates(ctx["abs_sents"])
    body_sents = [s for s in idx.sentences_in(exclude_refs=True) if s["sec"] in ("results", "conclusion") and "abstract" not in (s["tags"] or set())]
    # exclude abstract sentences accidentally tagged both
    abs_ids = {s["sid"] for s in ctx["abs_sents"]}
    body_sents = [s for s in body_sents if s["sid"] not in abs_ids]
    # include pipe-table rows for results numbers (they are sentences with sec == results usually; also gather any result table lines)
    body_cands = extract_candidates(body_sents)
    # also extract from table lines in results section if not already sentences
    matched_count = 0
    reported_issues = set()
    for ac in abs_cands:
        if len(ac["ctx"]) == 0 or len(ac["ctx"]) > 12:
            continue
        partners = []
        for bc in body_cands:
            if ac["unit"] != bc["unit"]:
                # percentage points vs % equivalence not assumed; only exact unit family matches
                continue
            # modifier compatibility: adjusted vs unadjusted, baseline vs follow-up
            if not _mods_compatible(ac["mods"], bc["mods"]):
                continue
            inter = len(ac["ctx"] & bc["ctx"])
            # require strong context match (at least 2 shared context tokens or 1 very specific >=2-token metric phrase)
            if inter < 2 and not (inter == 1 and (ac["ctx"] & {"mortality", "accuracy", "latency", "prevalence", "efficiency", "incidence"})):
                continue
            partners.append(bc)
        if not partners:
            continue
        tol = M.ulp(ac["raw"])
        tol = max(tol, abs(ac["v"]) * 1e-9)
        # consistent if ANY compatible body candidate matches abstract value within tolerance
        if any(abs(ac["v"] - bc["v"]) <= tol for bc in partners):
            matched_count += 1
            continue
        # body candidates themselves must be internally consistent (not two distinct time points) -> use mode/cluster closest cluster
        vals = sorted(bc["v"] for bc in partners)
        # group into clusters within tolerance
        clusters = []
        for bc in partners:
            placed = False
            for cl in clusters:
                if any(abs(bc["v"] - m["v"]) <= max(tol, M.ulp(bc["raw"])) for m in cl):
                    cl.append(bc)
                    placed = True
                    break
            if not placed:
                clusters.append([bc])
        if len(clusters) != 1:
            # body reports multiple genuinely different values for similar context (ambiguous mapping) -> don't accuse
            continue
        cl = clusters[0]
        rep_v = cl[0]["v"]
        # avoid tiny rounding-only differences: require difference exceeds 2 ulp or 1% relative
        diff = abs(ac["v"] - rep_v)
        if diff <= max(2.0 * tol, 0.005 * max(abs(rep_v), 1e-6)):
            matched_count += 1
            continue
        key = (round(ac["v"], 6), round(rep_v, 6), round(ac["v"], 1))
        if key in reported_issues:
            continue
        reported_issues.add(key)
        body_example = cl[0]
        sev = "high" if (diff > max(5 * tol, 0.1 * max(abs(rep_v), 1e-6)) or "primary" in ac["quote"].lower()) else "medium"
        unit_disp = ac["unit_raw"] or ""
        body_loc = body_example["sent"]["loc"]
        basis = (f"摘要报告数值 {ac['raw']}{(' ' + unit_disp) if unit_disp else ''}，而正文中语境匹配的同一指标"
                 f"（{body_loc['locator']}）报告为 {body_example['v']}{(' ' + body_example['unit_raw']) if body_example['unit_raw'] else ''}"
                 f"；两处差值 {diff:g}，超出末位舍入容差 {tol:g}。两处原文引文均已逐字核对。")
        rec = {"type": "abstract_body_metric_comparison", "status": "inconsistent",
               "source_locator": ac["sent"]["loc"]["locator"], "comparison_locator": body_loc["locator"],
               "inputs": {"abstract_value": ac["v"], "body_value": rep_v, "unit": unit_disp, "tolerance": tol},
               "computed": {"difference": ac["v"] - rep_v}}
        if len(recomputations) < 220:
            recomputations.append(rec)
        findings.append(make_finding(
            "ft.abstract_body_conflict", "事实核验", "factual_error", sev,
            f"摘要与正文的同一指标数值不一致：摘要 {ac['raw']}{(' ' + unit_disp) if unit_disp else ''}，正文 {body_example['v']}{(' ' + body_example['unit_raw']) if body_example['unit_raw'] else ''}",
            basis, f"对照原始统计结果核实正确估计值；若正文结果段/表格中的 {body_example['v']} 为正确值，则将摘要中的 {ac['raw']} 更正一致，反之更正正文，并核对对应置信区间。",
            quote=ac["quote"], loc=ac["sent"]["loc"], defect_class="numeric_inconsistency",
            severity_basis="高严重度：摘要向读者与检索者传达的核心结果数值与正文结果冲突，直接影响主要结论的可信传达。" if sev == "high" else default_severity_basis("medium", "factual_error", "numeric_inconsistency"),
            legacy_dimension="results",
            extra={"related_quote": body_example["quote"], "related_location": body_loc,
                   "recomputation": rec}))

    positive.append({"aspect": "摘要—正文数值核对", "basis": f"摘要中提取到 {len(abs_cands)} 个非统计豁免的带语境数值声明，其中与正文同语境且舍入一致的声明 {matched_count} 处；其余未匹配项仅在满足唯一语境与内部一致条件时才报告。"})
    ctx["abstract_check_summary"] = {"abstract_metric_claims": len(abs_cands), "consistent_matches": matched_count}
    return findings


def _unit_family(u: str):
    u = (u or "").strip().lower()
    if u in ("", None):
        return None
    if u in ("%",):
        return "%"
    if u.startswith("percentage point"):
        return "percentage_points"
    if u.startswith("point"):
        return "points"
    if u in ("ms", "millisecond", "milliseconds"):
        return "ms"
    if u in ("min", "minute", "minutes"):
        return "min"
    if u == "mg":
        return "mg"
    if u in ("mmol/l",):
        return "mmol/L"
    if u == "mmhg":
        return "mmHg"
    if u == "kg":
        return "kg"
    if u == "ml":
        return "mL"
    if u in ("fold", "倍"):
        return "fold"
    if u in ("events", "event"):
        return "events"
    return u


def _modifiers(sentence: str) -> dict:
    s = sentence.lower()
    out = set()
    if "unadjusted" in s or "univariate" in s:
        out.add("unadjusted")
    elif "adjusted" in s or "adjusting" in s:
        out.add("adjusted")
    for label, pat in (("baseline", r"\bbaseline\b|\bat\s+baseline\b"), ("wk4", r"\bweek\s*4\b|\b4[- ]week\b|\bat\s+4\s+weeks\b"),
                       ("m12", r"\b12\s+months?\b|\b12-month\b"), ("m6", r"\b6\s+months?\b|\b6-month\b"),
                       ("primary", r"\bprimary\s+outcome\b|\bprimary\s+endpoint\b")):
        if re.search(pat, s):
            out.add(label)
    return out


def _mods_compatible(a: set, b: set) -> bool:
    for adj in ("adjusted", "unadjusted"):
        if (adj in a) != (adj in b) and ("unadjusted" in a or "unadjusted" in b or "adjusted" in a or "adjusted" in b):
            # only reject direct adjusted vs unadjusted contradiction
            if ("adjusted" in a and "unadjusted" in b) or ("unadjusted" in a and "adjusted" in b):
                return False
    times = ("baseline", "wk4", "m6", "m12")
    ta = {t for t in a if t in times}
    tb = {t for t in b if t in times}
    if ta and tb and ta.isdisjoint(tb):
        return False
    return True


GENERIC_EFFECT_WORDS = {
    "increase", "increased", "increasing", "improve", "improved", "improvement", "improvements",
    "reduce", "reduced", "reduction", "reductions", "decrease", "decreased", "effect", "effects",
    "effectiveness", "difference", "differences", "higher", "lower", "significant", "significantly",
    "associated", "association", "benefit", "beneficial", "effective", "worse", "better", "compared",
    "comparison", "between", "within", "group", "groups", "participants", "patients", "treatment",
}
NULL_IN_ABSTRACT = re.compile(
    r"\bno\s+(?:statistically\s+)?significant\s+(?:difference|effect|improvement|association|benefit)\b"
    r"|\bno\s+(?:difference|effect|association)\s+(?:was|were)\s+(?:found|observed|detected)\b"
    r"|\bdid\s+not\s+(?:significantly\s+)?(?:reduce|improve|increase|differ|show)\b"
    r"|\bwas\s+not\s+(?:significantly\s+)?associated\b|\bwere\s+not\s+(?:significantly\s+)?associated\b"
    r"|\bno\s+association\s+(?:was\s+)?(?:found|observed)\b|\bnot\s+superior\b|\bfailed\s+to\s+show\b", re.I)
POS_IN_ABSTRACT = re.compile(
    r"\bsignificantly\s+(?:improved|reduced|increased|decreased|higher|lower|better)\b"
    r"|\b(?:superior\s+to|more\s+effective|beneficial\s+effect|improved\s+significantly)\b", re.I)
CLAIM_EFFECT_ASSERT = re.compile(
    r"\b(?:showed|demonstrated|proved|confirmed|reported|found)\s+(?:that\s+)?[^.;]{0,55}\b(?:significant(?:ly)?|effective|efficacy|improv\w+|reduc\w+|benefit\w*)\b"
    r"|表明|证明.{0,20}有效", re.I)
STRONG_ATTR = re.compile(
    r"[A-Z][A-Za-z'’\-]+(?:\s+et\s+al\.?)?\s*\(\d{4}[a-z]?\)[^.]{0,40}(?:show|demonstrat|report|found|observ|conclud|prov)"
    r"|according\s+to\s+[^.;]{0,45}|\b\w+\s+et\s+al\.\s+(?:showed|demonstrated|reported|found)\b", re.I)


def _content_tokens_plain(text: str) -> set[str]:
    return T._content_tokens(text)


def _title_tokens(title: str) -> set[str]:
    stop = {"the", "a", "an", "of", "in", "on", "for", "and", "or", "to", "with", "from", "by", "at", "as"}
    return {t.lower() for t in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", title or "") if t.lower() not in stop}


def build_ref_source_pool(other_doc_indices=None, case=None):
    pool = []
    for oidx in other_doc_indices or []:
        txt = oidx.doc_text or ""
        if len(txt) < 250:
            continue
        pool.append({
            "kind": "file", "label": Path(oidx.info["path"]).name, "path": oidx.info["path"],
            "doc_index": oidx, "text": txt, "head": txt[:2000],
            "dois": {d.lower().rstrip(".,;") for d in T.DOI_RE.findall(txt)},
        })
    # Inline reference abstracts/claims from case.json
    keys_of_interest = {"references", "reference_materials", "reference_texts", "literature", "cited_sources", "sources"}
    seen_ids = set()

    def walk(v):
        if isinstance(v, dict):
            for k, child in v.items():
                if k in keys_of_interest and isinstance(child, list):
                    for item in child:
                        if isinstance(item, dict) and id(item) not in seen_ids:
                            body = item.get("abstract") or item.get("claim") or item.get("summary") or item.get("text")
                            if isinstance(body, str) and len(body) >= 30:
                                seen_ids.add(id(item))
                                pool.append({
                                    "kind": "case_inline", "label": "case.json 文献主张/摘要记录",
                                    "text": body, "title": str(item.get("title") or ""), "doi": str(item.get("doi") or "").rstrip("."),
                                    "key": str(item.get("key") or item.get("id") or ""),
                                    "authors": str(item.get("authors") or item.get("author") or ""),
                                    "year": str(item.get("year") or ""), "explicit_claim": item.get("claim") if isinstance(item.get("claim"), str) else "",
                                })
                walk(child)
        elif isinstance(v, list):
            for item in v:
                walk(item)
    walk(case or {})
    return pool


def _match_source_for_ref(r: dict, pool: list):
    best = None
    best_rank = 99
    rtoks = _title_tokens(r.get("title") or "")
    rdoi = (r.get("doi") or "").lower().strip().rstrip(".")
    for p in pool:
        rank = None
        if p["kind"] == "file":
            if rdoi and rdoi in p["dois"]:
                rank = 1
            else:
                head_norm = T.norm_ws(p["head"][:1500])
                htoks = _title_tokens(head_norm)
                if len(rtoks) >= 4 and len(rtoks & htoks) / max(1, len(rtoks)) >= 0.75:
                    rank = 2
                elif (r.get("surname") and re.search(rf"\b{re.escape(r['surname'])}\b", p["head"][:300], re.I)
                      and r.get("year_base") and r["year_base"] in p["head"][:1200]
                      and len(rtoks) >= 4 and len(rtoks & htoks) / max(1, len(rtoks)) >= 0.5):
                    rank = 3
        else:
            pdoi = (p.get("doi") or "").lower().strip().rstrip(".")
            if rdoi and pdoi and rdoi == pdoi:
                rank = 1
            elif p.get("key") and r.get("bib_key") and p["key"] == r["bib_key"]:
                rank = 2
            elif (r.get("surname") and r["surname"].lower() in p.get("authors", "").lower()
                  and (not p.get("year") or r.get("year_base") == p["year"][:4])):
                rank = 3
            elif len(rtoks) >= 4 and len(rtoks & _title_tokens(p.get("title", ""))) / max(1, len(rtoks)) >= 0.7:
                rank = 4
        if rank is not None and rank < best_rank:
            best = p
            best_rank = rank
    if best is None:
        return None, ""
    # determine verbatim reference-side quote
    claim_entities_holder = {}
    if best["kind"] == "file":
        ridx = best["doc_index"]
        sents = ridx.sentences_in(secs={"abstract"}) or ridx.sentences_in(exclude_refs=True)[:12]
        sents = [s for s in sents if len(s["quote"]) >= 40]
        best["best_sent"] = sents[0] if sents else None
        return best, (best["best_sent"]["quote"] if best["best_sent"] else T.norm_ws(best["head"][:300]))
    else:
        sents = re.split(r"(?<=[.!?])\s+", T.norm_ws(best["text"]))
        best["best_sent_str"] = sents[0][:500] if sents else T.norm_ws(best["text"][:400])
        return best, best["best_sent_str"]


def _best_source_quote(pool_item: dict, claim_q: str) -> tuple[str, str]:
    ce = (_content_tokens_plain(claim_q) - GENERIC_EFFECT_WORDS)
    if pool_item["kind"] == "file":
        ridx = pool_item["doc_index"]
        sents = [s for s in ridx.sentences_in(secs={"abstract"}) if len(s["quote"]) >= 30] or [
            s for s in ridx.sentences_in(exclude_refs=True) if len(s["quote"]) >= 30][:15]
        best_s, best_ov = None, -1
        for s in sents:
            ov = len(ce & _content_tokens_plain(s["quote"]))
            if ov > best_ov:
                best_ov, best_s = ov, s
        if best_s is not None and best_ov > 0:
            return best_s["quote"], f"{Path(pool_item['path']).name} · {best_s['loc']['locator']}"
        if sents:
            return sents[0]["quote"], f"{Path(pool_item['path']).name} · {sents[0]['loc']['locator']}"
        q = T.norm_ws(pool_item["text"][:300])
        return q, Path(pool_item["path"]).name
    else:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", T.norm_ws(pool_item["text"])) if len(s.strip()) >= 20]
        best_s, best_ov = (sents[0] if sents else T.norm_ws(pool_item["text"][:350])), -1
        for s in sents:
            ov = len(ce & _content_tokens_plain(s))
            if ov > best_ov:
                best_ov, best_s = ov, s
        # choose a verbatim window from pool text (guaranteed substring)
        norm_full = T.norm_ws(pool_item["text"])
        cand = best_s if best_s in norm_full else norm_full[:400]
        return cand, pool_item["label"]


def check_citations(idx, ctx, case, other_doc_indices, recomputations, positive, pending, citation_checks):
    findings = []
    mentions, invalid_ranges = idx.extract_citations()
    refs = idx.refs

    # Reference-block parse coverage self-check: fraction of reference-block characters covered by parsed raw entries.
    if idx.ref_start_idx is not None and idx.ref_end_idx is not None and idx.ref_end_idx > idx.ref_start_idx:
        block_chars = len(T.norm_ws(idx.doc_text[idx.ref_start_idx:idx.ref_end_idx]))
        covered = sum(len(r["raw"]) for r in refs)
        ref_coverage = (covered / block_chars) if block_chars > 0 else 0.0
    else:
        ref_coverage = 0.0

    refs_parsed_ok = (len(refs) >= 3 and ref_coverage >= 0.5) or (len(refs) >= 1 and ref_heading_confident(idx) and ref_coverage >= 0.5)
    citations_present = len(mentions) > 0

    citation_records_total = len(mentions)
    resolved_count = 0
    missing_keys = []
    seen_missing = {}
    for m in mentions:
        ref, why = T.match_ref_for_mention(m, refs) if refs else (None, "no_refs")
        if ref is not None:
            resolved_count += 1
        else:
            if why in ("number_absent", "author_year_absent", "bib_key_absent") and len(refs) >= 1:
                if m["kind"] == "numeric":
                    k = ("num", m["num"])
                elif m["kind"] == "bib_key":
                    k = ("bib", m["bib_key"])
                else:
                    k = ("ay", m["surname_norm"], m["year"])
                if k not in seen_missing:
                    seen_missing[k] = m
                    missing_keys.append(k)

    # Handle invalid huge ranges only when clearly exceeding reference count (keep as low norm note)
    # Emit dangling citations when reference list reliably parsed
    dangling_findings = []
    pending_dangling = []
    can_confirm_dangling = len(refs) >= 3 and ref_coverage >= 0.5
    if missing_keys and refs_parsed_ok:
        shown = 0
        for k in missing_keys:
            m = seen_missing[k]
            ref, _ = T.match_ref_for_mention(m, refs)
            if ref is not None:
                continue
            if can_confirm_dangling and shown < 10:
                shown += 1
                label = m["label"]
                basis = (f"正文此处引用 {label}（见引文原句），但文后参考文献表共解析出 {len(refs)} 条条目"
                         f"（{idx.refs[0]['locator']} 起，解析覆盖参考文献块约 {ref_coverage*100:.0f}%），"
                         f"未找到与之对应的{'编号' if m['kind'] == 'numeric' else '作者姓氏与年份'}条目。"
                         "引用—文献表对应关系无法闭合。")
                ref_ev = {"resolution_status": "missing_in_reference_list", "cited_label": label,
                          "searched_reference_count": len(refs), "reference_list_locator": idx.refs[0]["locator"],
                          "reference_entry_quote": None, "note": "参考文献表中未找到对应条目，故不编造文献条目引文"}
                dangling_findings.append(make_finding(
                    "ft.citation_not_in_reference_list", "引用支持", "factual_error", "high",
                    f"正文引用 {label} 在文后参考文献表中不存在对应条目",
                    basis, "核对原始文献来源：若确有此文但漏列，按期刊格式将真实文献补入参考文献表并核对编号/年份；若为编号或作者年份笔误，更正为正确条目；切勿编造文献。",
                    quote=m["quote"], loc=m["loc"], defect_class="citation_mismatch",
                    severity_basis="高严重度：正文论断所依赖的引用在参考文献表中无对应条目，读者无法溯源核验文献真实性。",
                    legacy_dimension="citations",
                    extra={"reference_evidence": ref_ev}))
            elif not can_confirm_dangling:
                m_copy = m
                if len(pending_dangling) < 8:
                    pending_dangling.append(make_pending(
                        f"核对引用 {m_copy['label']} 对应的参考文献条目",
                        f"正文引用 {m_copy['label']} 未在已解析的 {len(refs)} 条文献条目中直接匹配，但参考文献块解析覆盖率仅 {ref_coverage*100:.0f}%，可能存在条目未完整抽取。",
                        "参考文献条目数量较少或换行格式未完全分段（解析覆盖率或条数未达到确认阈值），不能把解析遗漏直接当成稿件假引用。",
                        "引用支持", "核对 PDF 原页参考文献列表确认该引用是否确实漏列。",
                        idx, m_copy["quote"], m_copy["loc"], "medium",
                        f"References 区已解析 {len(refs)} 条（覆盖率 {ref_coverage*100:.0f}%）", ["引用支持"]))
    elif citations_present and not refs_parsed_ok:
        sample_m = next(iter(seen_missing.values()), None) or mentions[0]
        pending.append(make_pending(
            "核对正文引用与文后参考文献表的对应关系",
            f"正文共定位到 {len(mentions)} 处引用标记，但参考文献列表未能可靠解析（解析到 {len(refs)} 条，标题识别={idx.ref_heading_found}）。",
            "缺少可完整解析的参考文献列表时，不能据此判定大量引用为假引用（避免抽取缺口污染稿件判定）。",
            "引用支持", "提供完整可读的参考文献页文本或 OCR 结果，再逐条核对引用闭合性。",
            idx, sample_m["quote"], sample_m["loc"], "medium",
            "全文节标题与文末参考文献块模式检索", ["引用支持"]))

    findings.extend(dangling_findings)
    pending.extend(pending_dangling)

    # Uncited bibliography entries (aggregated single low norm_issue)
    uncited = []
    if len(refs) >= 3 and len(mentions) >= 3:
        cited_nums = {m["num"] for m in mentions if m["kind"] == "numeric"}
        cited_ay = {(m["surname_norm"], m["year"]) for m in mentions if m["kind"] == "author_year"}
        has_numeric_style = any(r.get("explicit_number") is not None for r in refs)
        for r in refs:
            if has_numeric_style and r.get("explicit_number") is not None and cited_nums:
                if r["explicit_number"] not in cited_nums:
                    uncited.append(r)
            elif not has_numeric_style or not cited_nums:
                if r.get("surname_norm") and r.get("year_base"):
                    if (r["surname_norm"], r["year_base"]) not in cited_ay:
                        uncited.append(r)
        if uncited:
            examples = uncited[:12]
            f_unc = make_finding(
                "ft.reference_not_cited_in_text", "引用支持", "norm_issue", "low",
                f"参考文献表中有 {len(uncited)} 条条目未在正文引用中检索到（如第 {', '.join(str(r.get('explicit_number') or r['ref_id']) for r in examples[:6])} 条）",
                f"已核对正文方括号数字引用与作者—年份引用（共 {len(mentions)} 处引用提及）与 {len(refs)} 条文后条目；以下条目未匹配到正文引用。属于文献表规范问题，不影响研究数据本身。",
                "删除未引用的冗余文献条目，或在正文相应论述处补上真实引用；核对是否因作者拼写差异导致漏匹配（低严重度提示，可人工快速确认）。",
                quote=examples[0]["raw"], loc=examples[0]["loc"], defect_class="norm_gap", legacy_dimension="citations",
                extra={"uncited_references": [{"number": r.get("explicit_number") or r["number"],
                                               "quote": r["raw"], "locator": r["locator"]} for r in examples],
                       "uncited_total": len(uncited)})
            findings.append(f_unc)

    # Citation-source correspondence (claim vs cited source)
    pool = build_ref_source_pool(other_doc_indices, case)
    matched_ref_sources = {}
    for r in refs:
        p, q0 = _match_source_for_ref(r, pool)
        if p is not None:
            matched_ref_sources[r["ref_id"]] = p

    mismatch_emitted = set()
    pending_topic_count = 0
    pending_source_count = 0
    for m in mentions:
        ref, _ = T.match_ref_for_mention(m, refs) if refs else (None, "no_refs")
        if ref is None:
            if len(citation_checks) < 400 and (len(refs) < 3 or ref_coverage < 0.5):
                citation_checks.append({
                    "citation": m["label"], "kind": m["kind"], "manuscript_quote": m["quote"],
                    "manuscript_location": m["loc"], "resolution": "unresolved_reference_list_unavailable",
                    "support_status": "not_assessable_reference_list_missing", "reference_entry_quote": None,
                })
            elif len(citation_checks) < 400 and ref is None:
                citation_checks.append({
                    "citation": m["label"], "kind": m["kind"], "manuscript_quote": m["quote"],
                    "manuscript_location": m["loc"], "resolution": "missing_in_reference_list",
                    "support_status": "unverifiable_reference_not_in_list", "reference_entry_quote": None,
                })
            continue
        entry = {
            "citation": m["label"], "kind": m["kind"],
            "manuscript_quote": m["quote"], "manuscript_location": m["loc"], "locator": m["loc"]["locator"],
            "reference_number": ref.get("number"), "reference_key": ref.get("bib_key") or f"{ref.get('surname', '')} {ref.get('year', '')}".strip(),
            "reference_entry_quote": ref["raw"], "reference_entry_location": ref["loc"], "reference_locator": ref["locator"],
            "resolution": "resolved",
        }
        p_src = matched_ref_sources.get(ref["ref_id"])
        if p_src is None:
            entry["support_status"] = "bibliographic_match_confirmed_external_source_not_supplied"
            entry["support_basis"] = "引用与文后文献条目匹配成功；该文献原文/摘要未随输入提供，不对论断支持关系下错误结论（外部文献支持关系列为审查边界）。"
            # targeted title-only pending for strong attribution with zero title token overlap
            if STRONG_ATTR.search(m["quote"]) and len(_title_tokens(ref.get("title") or "")) >= 4 and pending_topic_count < 5:
                ctoks = _content_tokens_plain(m["quote"]) - GENERIC_EFFECT_WORDS
                ttoks = _title_tokens(ref.get("title") or "")
                if not (ctoks & ttoks):
                    pending_topic_count += 1
                    pk = make_pending(
                        f"核对 {ref.get('surname', '')} {ref.get('year', '')} 是否支持此处论断",
                        f"正文论断声称：{m['quote'][:90]}；所引文献题名为“{ref.get('title') or ref['raw'][:80]}”。",
                        "该句为明确引述文献结论的句式，但论断内容词与文献题名重合为 0；因未提供被引文献原文/摘要，无法确认是否不支持，故仅列待复核。",
                        "引用支持", "阅读该被引文献原文（尤其摘要/结果）核对其研究对象与结论方向是否支持本句。",
                        idx, m["quote"], m["loc"], "medium",
                        "正文原句 + 文后参考文献条目（仅有题名，无文献全文）", ["引用支持"])
                    pk["related_quote"] = ref["raw"]
                    pk["related_locator"] = ref["locator"]
                    pk["reference_entry_quote"] = ref["raw"]
                    pending.append(pk)
                    entry["support_status"] = "title_topic_mismatch_pending_review"
        else:
            # Source text available: build explicit side-by-side comparison
            rq, rl = _best_source_quote(p_src, m["quote"])
            entry["reference_source_file"] = p_src["label"]
            entry["reference_source_quote"] = rq
            entry["reference_source_locator"] = rl
            ref_abs_txt = p_src["text"]
            if p_src["kind"] == "file":
                ridx = p_src["doc_index"]
                abst = ridx.section_text("abstract")
                ref_scope_txt = (abst if len(abst) >= 200 else ridx.doc_text[:3500])
                scope_desc = f"被引文献摘要（文件 {p_src['label']}）" if len(abst) >= 200 else f"被引文献前 3500 字符（文件 {p_src['label']}）"
            else:
                ref_scope_txt = p_src["text"][:3500]
                scope_desc = "case.json 所附该文献摘要/主张文本"
            claim_toks = _content_tokens_plain(m["quote"]) - GENERIC_EFFECT_WORDS
            scope_toks = _content_tokens_plain(ref.get("title") or "") | _content_tokens_plain(ref_scope_txt)
            shared = claim_toks & scope_toks
            assert_effect = bool(CLAIM_EFFECT_ASSERT.search(m["quote"])) and (STRONG_ATTR.search(m["quote"]) or "according to" in m["quote"].lower())
            null_in_src = bool(NULL_IN_ABSTRACT.search(ref_scope_txt))
            pos_in_src = bool(POS_IN_ABSTRACT.search(ref_scope_txt))
            key_pair = (m["sid"], ref["ref_id"])
            if assert_effect and null_in_src and not pos_in_src and key_pair not in mismatch_emitted:
                mismatch_emitted.add(key_pair)
                f_mis = make_finding(
                    "ft.citation_support_mismatch", "引用支持", "insufficient_evidence", "medium",
                    f"正文将明确效应结论归于 {ref.get('surname', '')} {ref.get('year', '')}，但所引文献可核查文本报告无显著效应/关联",
                    f"正文论断（{m['loc']['locator']}）以确定性效应句式援引该文献；在{scope_desc}中检索到无效应/无关联结论表述（例如：{rq[:180]}），"
                    "且该范围未检索到支持正向显著效应的结论句式。由于部分支持证据也可能位于正文细节中，标为证据不足并附双侧原文供复核。",
                    "核对该文献完整结果段：若文献确实未得出该结论，删除或改换引用文献、或改写正文论断使其符合被引文献实际结果；切勿仅凭记忆转引结论。",
                    quote=m["quote"], loc=m["loc"], defect_class="citation_mismatch",
                    legacy_dimension="citations",
                    extra={"related_quote": rq, "related_location": {"locator": rl, "source_file": p_src["label"]},
                           "reference_evidence": {
                               "cited_reference_entry_quote": ref["raw"], "cited_reference_locator": ref["locator"],
                               "reference_source_quote": rq, "reference_source_file": p_src["label"], "reference_source_locator": rl,
                               "comparison_scope": scope_desc, "uncertainty": "已核对摘要/可获取文本；原文其他段落若有相反亚组结果需人工复核",
                           }})
                findings.append(f_mis)
                entry["support_status"] = "mismatch_signal_in_available_reference_text"
                entry["support_basis"] = "文献可获取文本报告无显著效应/关联，正文却以效应结论句式援引。"
            elif len(shared) >= 1:
                entry["support_status"] = "topical_alignment_with_reference_text"
                entry["support_basis"] = f"正文论断与文献可获取文本共享 {len(shared)} 个主题内容词（{', '.join(sorted(shared)[:6])}）；未见明确无效应冲突信号。"
            else:
                entry["support_status"] = "low_topical_overlap_needs_manual_check"
                if STRONG_ATTR.search(m["quote"]) and pending_source_count < 5:
                    pending_source_count += 1
                    pk = make_pending(
                        f"核对文献 {ref.get('surname', '')} {ref.get('year', '')} 对论断的支持关系",
                        f"正文论断：“{m['quote'][:90]}”；文献可核查文本对应句：“{rq[:90]}”。",
                        "已获得文献可核查文本，但其主题内容词与正文论断几乎无重合，可能是跨领域错引也可能是词汇表达差异，需阅读原文判断。",
                        "引用支持", "对照所附参考文献原文上下文确认其研究对象是否与本句论断一致。",
                        idx, m["quote"], m["loc"], "medium",
                        scope_desc, ["引用支持"])
                    pk["related_quote"] = rq
                    pk["related_locator"] = rl
                    pk["reference_source_file"] = p_src["label"]
                    pk["reference_entry_quote"] = ref["raw"]
                    pending.append(pk)
                entry["support_basis"] = f"{scope_desc}与论断内容词重合低；已保留双侧引文供复核，未直接判为错误。"
        if len(citation_checks) < 400:
            citation_checks.append(entry)

    positive.append({"aspect": "引用可解析性与文献表闭合核对",
                     "basis": f"解析文后参考文献 {len(refs)} 条，正文引用提及 {len(mentions)} 处；其中 {resolved_count} 处可映射到文后条目，"
                              f"确认缺失条目引用的独立标签 {len(dangling_findings)} 个；{len(matched_ref_sources)} 条文献匹配到输入中提供的原文/摘要或案例文献记录并完成内容对照。"})

    # Grouped null citation note: explicit citation ranges that exceed total refs by a wide margin (e.g. [1-999]) -> covered by numeric missing numbers [2..51]
    ctx["citation_summary"] = {
        "references_parsed": len(refs), "reference_block_parse_coverage": round(ref_coverage, 3),
        "reference_heading_found": bool(idx.ref_heading_found), "citations_found": len(mentions),
        "citation_mentions_resolved": resolved_count, "unique_dangling_labels": len(dangling_findings),
        "uncited_reference_entries": len(uncited), "reference_sources_matched": len(matched_ref_sources),
    }
    return findings


def ref_heading_confident(idx) -> bool:
    return bool(idx.ref_heading_found)


def check_methods_and_argument(idx, ctx, recomputations, positive):
    findings = []
    d = ctx["design_code"]

    # 1) Comparative trial without comparator in text (text-based, never relies on spec field omission)
    meth_txt = ctx["methods_text"] or ""
    comp_mentioned = bool(re.search(r"\b(?:control\s+group|comparator|comparison\s+(?:group|arm)|placebo|sham|usual\s+care|standard\s+(?:care|treatment)|control\s+arm|active\s+control|comparison\s+condition)\b|对照组|安慰剂", meth_txt + " " + ctx["abstract_text"], re.I))
    if d == "rct" and meth_txt.strip() and not comp_mentioned:
        s0 = first_sentence_match(idx, r"randomi[sz]ed|random", secs={"methods", "abstract"})
        findings.append(make_finding(
            "ft.comparative_design_no_comparator", "方法设计", "insufficient_evidence", "medium",
            "文中声明随机分组/对照试验，但方法与摘要中未定位到对照组或比较组说明",
            "已检索 Methods 与 Abstract 全文（control/comparator/placebo/sham/usual care 等词）：未找到对照或比较条件描述。"
            "这是基于全文的检索结果；若对照组以具体干预名称命名而未用上述词，请人工确认——因此定为中等严重度证据/报告问题而非断言研究未设对照。",
            "在方法部分明确写出对照组的实际干预内容与分配方式；若对照组以专有名称描述，补充其作为对照角色的说明。",
            quote=s0["quote"] if s0 else None, loc=s0["loc"] if s0 else None, defect_class="method_defect",
            legacy_dimension="design"))
    elif d == "rct" and comp_mentioned:
        s0 = first_sentence_match(idx, r"control|comparator|placebo|sham|usual\s+care", secs={"methods", "abstract"})
        if s0:
            positive.append({"aspect": "对照设置说明", "quote": s0["quote"], "location": s0["loc"],
                             "basis": "方法与摘要中明确定位到对照/比较条件说明。"})

    # 2) Causal overreach in Conclusion and Abstract Conclusions (and strong own-study Discussion claims)
    causal_checked = False
    if (ctx["is_observational"] or d in ("qualitative",)) and not ctx["has_causal_identification"]:
        causal_checked = True
        targets = []
        for s in ctx["conc_sents"]:
            targets.append((s, "结论", "high"))
        for s in ctx["abs_sents"]:
            q0 = s["quote"]
            is_abs_conc = bool(re.match(r"^(?:conclusions?|结论)\s*[:：]", q0, re.I)) or (
                ctx["abs_sents"] and s is ctx["abs_sents"][-1] and not re.match(r"^(?:background|methods)\s*[:：]", q0, re.I))
            if is_abs_conc:
                targets.append((s, "摘要结论", "high"))
        # also strong own-study claims in discussion (medium)
        for s in idx.sentences_in(secs={"discussion"}):
            if OWN_CUE.search(s["quote"]) and re.search(r"\b(?:demonstrate[sd]?|prove[sd]?)\b", s["quote"], re.I):
                targets.append((s, "讨论", "medium"))

        seen_spans = set()
        causal_emitted = 0
        used_places = set()
        for s, where, sev_base in targets:
            if causal_emitted >= 2 or where in used_places:
                continue
            if s["sid"] in seen_spans:
                continue
            q = s["quote"]
            if not CAUSAL_STRONG.search(q):
                continue
            if HEDGE.search(q) or NEG_CAUSAL.search(q):
                continue
            if CITATION_MARKER.search(q) and not OWN_CUE.search(q):
                continue
            if re.search(r"\b(?:future\s+(?:studies|trials|research)|further\s+(?:studies|research)|warranted\s+to)\b[^.]{0,50}\b(?:needed|warranted|determine|clarify)\b", q, re.I):
                continue
            seen_spans.add(s["sid"])
            sev = sev_base
            basis = (f"研究设计为{ctx['design_label']}（原文依据：{ctx.get('design_quote') or '见方法段'}），"
                     f"该设计本身只能支持关联/差异描述，不能单独确立因果方向（存在反向因果与未测混杂）。"
                     f"但该句位于{where}，使用无 hedging 的明确因果断言（如 causes/leads to/导致）。")
            d_ev = {"quote": ctx["design_quote"], "location": ctx["design_loc"]} if ctx.get("design_quote") else None
            findings.append(make_finding(
                "ft.causal_overreach", "论证链", "insufficient_evidence", sev,
                f"{where}作出超出{ctx['design_label']}证据能力的因果断言",
                basis, "将结论改为与设计相符的关联性表述（如 was associated with / 与……相关），或明确限定为有待验证的假说；若坚持因果结论，须补充合理的因果识别策略（如随机分配、工具变量、双重差分等）及敏感性分析。",
                quote=q, loc=s["loc"], defect_class="method_conclusion_mismatch", related_categories=["方法设计"],
                severity_basis="高严重度：非实验/横断面证据不足以支撑因果结论，直接夸大核心结论的外推与解释强度。" if sev == "high" else default_severity_basis("medium", "insufficient_evidence", "method_conclusion_mismatch"),
                legacy_dimension="argumentation",
                extra={"design_evidence": d_ev}))
            used_places.add(where)
            causal_emitted += 1

    # 3) Universal / absolute recommendation overreach in conclusion (narrow, non-noisy)
    universal_rx = re.compile(r"\b(?:should\s+be\s+recommended\s+for\s+all|all\s+patients\s+should\s+(?:receive|use|take)|should\s+replace\s+standard\s+(?:care|treatment)|proven\s+to\s+cure\s+all)\b")
    for s in ctx["conc_sents"]:
        if universal_rx.search(s["quote"]):
            findings.append(make_finding(
                "ft.universal_overgeneralization", "论证链", "insufficient_evidence", "medium",
                "结论对适用人群或临床实践给出普遍性强推荐，超出单一样本研究的证据范围",
                "结论使用了面向所有患者/替代标准治疗的普遍推荐措辞，但研究样本与场景有限（单中心/特定纳排标准/有限随访）。",
                "限定推荐适用范围至本研究人群与干预时长，并将广泛临床推广表述改为需进一步多中心验证的假说。",
                quote=s["quote"], loc=s["loc"], defect_class="method_conclusion_mismatch", legacy_dimension="argumentation"))
            break

    # Limitations positive/negative summary handled in norms function
    ctx["argument_summary"] = {"causal_overreach_checked": causal_checked,
                               "limitations_located": ctx["limitations_present"],
                               "research_question_located": ctx["research_question_present"]}
    return findings


def check_norms_and_structure(idx, ctx, positive):
    findings = []
    decl = ctx["declarations"]
    source_scope = ctx["source_scope"]
    full_article = source_scope == "full_article"

    # Positive evidence for declarations and design features that ARE present
    decl_aspects = {
        "ethics": ("伦理审批/知情同意声明", "ethics_compliance"),
        "data_availability": ("数据可用性声明", "reproducibility"),
        "code_availability": ("代码可用性声明", "reproducibility"),
        "coi": ("利益冲突声明", "ethics_compliance"),
        "funding": ("资助声明", "ethics_compliance"),
        "contributions": ("作者贡献声明", "writing"),
    }
    for key, (label_zh, dim) in decl_aspects.items():
        if decl[key]["present"]:
            positive.append({"aspect": label_zh, "quote": decl[key]["quote"], "location": decl[key]["loc"],
                             "basis": f"已在稿件原文中逐字定位到{label_zh}。"})

    # Human research ethics statement missing -> medium norm_issue reporting_gap (not method misconduct)
    if ctx["is_human_study"] and not decl["ethics"]["present"]:
        findings.append(make_finding(
            "ft.ethics_statement_reporting_gap", "学术规范", "norm_issue", "medium",
            "涉及人类受试者的研究在全文（含声明部分）未检索到伦理审批或知情同意声明",
            "方法/摘要显示研究涉及人类参与者（受试者/患者/学生等招募、调查或干预），已检索全文（Methods、正文末段与 Declarations）的伦理委员会/IRB/知情同意关键词均未命中。"
            "结论性质：这是伦理声明的报告缺口，不是证明作者未获伦理批准；可能是声明写在投稿信或未被文本层抽取。",
            "按真实情况补充伦理审批机构名称与批准号、知情同意方式（或伦理豁免说明）；不要编造批准编号。若声明在封面信而非正文，请在正文中按期刊要求同步声明。",
            quote=None, loc=None, defect_class="reporting_gap",
            severity_basis="中等严重度规范报告缺口：涉及人类受试者保护的必要声明缺失影响投稿合规，但明确不推断作者未做伦理审查。",
            legacy_dimension="ethics_compliance",
            extra={"searched_scope": "全文 Methods、正文末尾与 Declarations 区（伦理委员会/IRB/伦理审批/知情同意 关键词）"}))

    if ctx["is_animal_study"] and not ctx["is_human_study"] and not decl["ethics"]["present"]:
        findings.append(make_finding(
            "ft.animal_ethics_reporting_gap", "学术规范", "norm_issue", "low",
            "涉及动物实验的研究未在全文检索到动物伦理/福利审批声明",
            "全文检索动物伦理审批相关表述未命中；属报告规范缺口而非证明未审批。",
            "按实际机构动物伦理审批情况补充批准机构与编号或豁免依据。",
            quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="ethics_compliance",
            extra={"searched_scope": "全文 Methods 与 Declarations"}))

    # Data availability: low norm_issue so journal/preprint differences never inflate to high/medium defect
    if full_article and not ctx["is_protocol"] and not decl["data_availability"]["present"]:
        findings.append(make_finding(
            "ft.data_availability_missing", "学术规范", "norm_issue", "low",
            "全文稿未检索到数据可用性声明（Data availability statement）",
            "已检索全文 Data availability / availability of data、data/dataset 与 available/included/deposited/supplementary 组合表述、available from/author on request 及中文 数据可用性/数据已公开/数据见补充材料/可向作者申请 等常见等价表述，均未命中。属于期刊规范与可复现性报告提示，不推断数据不可获得或研究不规范造假。",
            "按实际情况补充数据获取方式（公开仓库 DOI/链接、申请获取条件、或隐私限制说明）；若无共享限制请如实写明限制原因。",
            quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="reproducibility",
            extra={"searched_scope": "全文（含 Methods 末段与 Declarations）"}))

    if full_article and not decl["coi"]["present"]:
        findings.append(make_finding(
            "ft.competing_interests_missing", "学术规范", "norm_issue", "low",
            "全文稿未检索到利益冲突声明（Competing interests / Conflicts of interest）",
            "已检索全文 competing interests / conflict of interest / 利益冲突 等表述未命中。属于期刊规范报告缺口，与科学结论对错分开呈现。",
            "按全体作者真实情况补充利益冲突声明（如无则声明无利益冲突），位置遵循目标期刊格式。",
            quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="ethics_compliance",
            extra={"searched_scope": "全文 Declarations 与正文末段"}))

    # Suggestions (never counted as confirmed defects): funding, author contributions, code availability
    if full_article and not decl["funding"]["present"]:
        findings.append(make_finding(
            "ft.funding_statement_suggestion", "学术规范", "suggestion", "low",
            "建议补充或确认资助来源说明（Funding statement）",
            "全文未检索到 Funding/grant 字样；部分期刊允许资助信息仅出现在投稿系统，因此仅作建议性提示。",
            "按期刊要求补充真实资助项目与编号，或声明“未接受专项资助”。",
            quote=None, loc=None, defect_class="suggestion", legacy_dimension="ethics_compliance"))
    if full_article and not decl["contributions"]["present"]:
        findings.append(make_finding(
            "ft.contributions_suggestion", "学术规范", "suggestion", "low",
            "建议确认作者贡献声明（Author contributions / CRediT）是否在投稿材料中完整呈现",
            "全文未检索到作者贡献声明字样；部分期刊将其置于投稿系统或封面信。",
            "若目标期刊要求正文列出作者贡献，按实际分工补充 CRediT 或贡献说明。",
            quote=None, loc=None, defect_class="suggestion", legacy_dimension="writing"))

    # Sample-size planning reporting note (low norm_issue) for empirical human comparative designs
    if ctx["is_rct"] and not is_review_like_text(ctx):
        meth = ctx["methods_text"]
        if meth.strip() and not re.search(r"power\s*(?:calculation|analysis|of\s*\d)|sample\s*size\s*(?:was\s*)?(?:calculated|calculation|estimated|estimation|determined|based|computed|justified)|把握度|检验效能|样本量估算|样本量计算", meth, re.I):
            s0 = first_sentence_match(idx, r"sample\s*size|样本量", secs={"methods"})
            findings.append(make_finding(
                "ft.sample_size_justification_gap", "方法设计", "norm_issue", "low",
                "方法中未检索到样本量估算或统计功效说明（样本量报告规范提示）",
                "已检索 Methods 中 sample size calculation / power 相关表述未命中。未报告样本量估算不等于样本量必然不足或设计错误，故仅记低严重度报告规范提示。",
                "若研究进行了样本量事前估算，补充效应量假设、α、功效与失访率；若为小样本/探索性研究，如实说明探索性定位。",
                quote=s0["quote"] if s0 else None, loc=s0["loc"] if s0 else None,
                defect_class="reporting_gap", legacy_dimension="analysis"))

    # Limitations missing (low norm_issue for general robustness across journals)
    if full_article and not ctx["limitations_present"] and not ctx["is_protocol"]:
        findings.append(make_finding(
            "ft.limitations_missing", "学术规范", "norm_issue", "low",
            "全文未检索到明确的研究局限性说明",
            "已在全文检索 limitation / limited by / generalizability / residual confounding / bias / 局限 等局限性表述，均未命中（含 Discussion 与 Conclusion）。这是报告完整性提示，不推断研究本身没有局限。",
            "在讨论中明确列出与研究设计、样本选择、测量方式、混杂控制和随访时长相关的具体局限，以及它们如何限制结论外推。",
            quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="argumentation",
            extra={"searched_scope": "全文（重点 Discussion 与 Conclusion）"}))
    elif ctx["limitations_present"]:
        positive.append({"aspect": "局限性说明", "quote": ctx["limitations_quote"], "location": ctx["limitations_loc"],
                         "basis": "在原文中定位到明确的局限性或外推边界表述。"})

    # Research question / objective presence (low norm suggestion-level norm_issue only if full article empirical)
    if full_article and not ctx["research_question_present"] and not ctx["is_protocol"]:
        findings.append(make_finding(
            "ft.research_question_reporting_gap", "论证链", "norm_issue", "low",
            "未在引言/摘要/标题/Objective 段中以常见句式定位到研究问题或研究目的陈述",
            "已检索 we aim/ask/test(ed) whether/investigate/examine/hypothesize、purpose/objective of this study、Objective/Aim 标签或独立段落、标题中的疑问/目的表述，以及中文 研究问题/目的、旨在、本研究拟(非拟合)、探究/探讨/检验 等常见等价句式，均未命中；作者可能用其他句式表达研究问题，故仅作低严重度提示。",
            "在引言末段用一句话明确本研究要回答的问题或假设，便于与结论回应关系对照。",
            quote=None, loc=None, defect_class="reporting_gap", legacy_dimension="problem_importance",
            extra={"searched_scope": "全文句式的目的/问题关键词检索"}))
    elif ctx["research_question_present"]:
        positive.append({"aspect": "研究问题/目的明确性", "quote": ctx["research_question_quote"], "location": ctx["research_question_loc"],
                         "basis": "在原文中定位到明确的研究目的/问题陈述。"})

    # Structural completeness on full_article: calibrated norm_issue (medium for missing Methods/Results in long full text, low for others)
    if full_article:
        tags = set(ctx["present_tags"])
        # non-heading inline sections (e.g. unstructured body) can still carry keywords — require long full text
        sec_checks = [
            ("abstract", ("abstract",), "摘要（Abstract）"),
            ("introduction", ("introduction",), "引言（Introduction/Background）"),
            ("methods", ("methods",), "方法（Methods/Materials and methods）"),
            ("results", ("results",), "结果（Results）"),
            ("discussion", ("discussion",), "讨论（Discussion；含合并的 Results and Discussion）"),
        ]
        for key, tagset, label in sec_checks:
            if tags & set(tagset):
                continue
            # also accept inline abstract block detected
            sev = "medium" if (key in ("methods", "results") and len(idx.doc_text) >= 8000) else "low"
            findings.append(make_finding(
                "ft.section_heading_missing", "学术规范", "norm_issue", sev,
                f"声明全文审查但未识别到规范的{label}节标题",
                f"已按 Markdown、LaTeX \\section、数字编号标题、常见期刊别名与合并标题（如 Results and Discussion）规则匹配全文标题行，未匹配到 {label}。"
                "若原文采用非标准节名（如 Nature 正文内嵌 Methods 段落）或 PDF 标题与正文连排，可能是抽取标题形式差异，故归学术规范结构项而非内容缺失断言。",
                "先核对原 PDF 确认该节是否真实存在：若真实存在只是标题连排无需修改科学内容；若稿件确缺该核心部分，按期刊结构要求补齐对应证据。",
                quote=None, loc=None, defect_class="reporting_or_extraction_gap", legacy_dimension="writing",
                extra={"searched_scope": "全文标题行（支持编号/Markdown/LaTeX/别名/合并节标题）"}))

    return findings


def is_review_like_text(ctx) -> bool:
    return bool(ctx.get("is_review_like"))

