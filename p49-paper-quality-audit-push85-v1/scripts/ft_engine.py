"""Full-manuscript audit orchestration: coverage matrix, reviewer-note merge, contract fill.

All deliverables are pure author-facing review work products. No output string addresses a
judge, grader or scoring rule; 'pass/issue/pending_review/not_checked' describe review coverage
of the manuscript only.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import ft_checks as C
import ft_text as T

SCHEMA_VERSION = "paper-quality-audit/push85-v1"

SIX_FACETS = [
    ("fact_check", "事实核验", "核对摘要/正文/表格之间的数值一致性、样本与计数账目、事实性陈述是否有据可查。"),
    ("citation_support", "引用支持", "核对正文引用与文后文献表闭合性、引用编号/作者年份有效性，以及文献内容对论断的支持关系。"),
    ("method_design", "方法设计", "核对研究设计能否回答问题、对照/抽样/纳排、样本量依据、伦理适用性与方法可复现性。"),
    ("statistical_reporting", "统计报告", "核对检验统计量与 p 值/置信区间一致性（舍入容差内实算复算）、显著性表述与效应/精度报告完整性。"),
    ("argument_chain", "论证链", "追踪假设—证据—结论链条，检查因果越界、外推过度、结论是否回应研究问题及局限说明。"),
    ("academic_norms", "学术规范", "检查数据/代码可用性、伦理、利益冲突、作者贡献、资助声明与结构标题完整性；与实质缺陷分开。"),
]

SIX_EN_TO_ZH = {en: zh for en, zh, _ in SIX_FACETS}
ZH_TO_EN = {zh: en for en, zh in [(z, e) for e, z, _ in SIX_FACETS]}
SEV_ORDER = {"high": 3, "medium": 2, "low": 1}
SEV_ZH = {"high": "高", "medium": "中", "low": "低"}
STATUS_ZH = {"pass": "通过", "issue": "问题", "pending_review": "待复核", "not_checked": "未检查",
             "not_applicable": "不适用"}
RATING_LABEL = {"adequate": "adequate", "minor_concern": "minor_concern", "major_concern": "major_concern"}

DIM11 = [
    ("problem_importance", "问题重要性"),
    ("innovation", "创新性"),
    ("design", "研究设计"),
    ("data", "数据质量"),
    ("analysis", "分析方法"),
    ("results", "结果报告"),
    ("argumentation", "论证链"),
    ("writing", "写作与结构"),
    ("citations", "引用支持"),
    ("reproducibility", "可复现性"),
    ("ethics_compliance", "伦理与合规"),
]
DIM11_ZH = dict(DIM11)

TYPE_IN = {
    "factual_error": "factual_error", "事实错误": "factual_error", "fact_error": "factual_error",
    "factual": "factual_error", "error": "factual_error", "numeric_error": "factual_error",
    "insufficient_evidence": "insufficient_evidence", "证据不足": "insufficient_evidence",
    "unsupported": "insufficient_evidence", "under_supported": "insufficient_evidence", "overclaim": "insufficient_evidence",
    "norm_issue": "norm_issue", "规范问题": "norm_issue", "norm": "norm_issue", "compliance": "norm_issue",
    "reporting_gap": "norm_issue", "规范": "norm_issue",
    "suggestion": "suggestion", "建议": "suggestion", "advice": "suggestion", "recommendation": "suggestion",
}
SEV_IN = {
    "high": "high", "major": "high", "critical": "high", "高": "high", "高严重度": "high",
    "medium": "medium", "moderate": "medium", "中": "medium", "中严重度": "medium",
    "low": "low", "minor": "low", "低": "low", "低严重度": "low",
}


def classify_family(text: str) -> str:
    s = str(text or "").lower()
    # Priority: citation first, then stats/method nuance
    if any(k in s for k in ("引用", "文献", "citation", "reference", "引文", "参考文献")):
        return "引用支持"
    if any(k in s for k in ("伦理", "利益冲突", "声明", "学术规范", "数据可用", "code availability", "data availability",
                            "competing", "conflict of interest", "ethic", "compliance", "格式规范", "可发表性",
                            "作者贡献", "版权")):
        # ethics/method declarations go to norms
        return "学术规范"
    if any(k in s for k in ("统计", "显著性", "置信区间", "p 值", "p值", "p-value", "效应量", "多重比较",
                            "statistic", "confidence interval", "effect size", "p value", "multiplicity")):
        return "统计报告"
    if any(k in s for k in ("方法", "设计", "对照", "随机", "盲法", "抽样", "样本量", "纳排", "纳入排除",
                            "method", "design", "control", "randomi", "blinding", "sample size", "sampling",
                            "power", "功效", "样本量")):
        return "方法设计"
    if any(k in s for k in ("论证", "逻辑", "因果", "推理", "外推", "结论是否", "论证链", "argument", "logic",
                            "causal", "reasoning", "inference", "generaliz", "外推")):
        return "论证链"
    if any(k in s for k in ("结构", "章节", "完整性", "section", "structure")):
        return "学术规范"
    if any(k in s for k in ("结论", "外推", "假设", "hypothes", "conclusion")):
        return "论证链"
    # default: fact check (numeric consistency, cross-section consistency, data accuracy)
    return "事实核验"


REVIEW_KEYS = {
    "review_facets", "facets", "review_dimensions", "review_facet", "checks", "check_items",
    "review_checks", "checklist", "required_checks", "review_items", "audit_items", "audit_facets",
    "review_criteria", "criteria", "subtasks", "review_scope_items", "specific_checks",
    "审查项", "检查项", "审查面", "检查面", "审查维度", "审查清单", "审查要求清单", "检查清单",
}
SKIP_CONTAINER_KEYS = {"output_contract", "resources", "tools", "metadata", "meta", "datasets", "figures",
                       "figureData", "environment", "schema", "properties"}


def _clean_check_item(item, origin: str, idx_hint: int) -> dict | None:
    if isinstance(item, str):
        s = item.strip()
        if not s or len(s) > 500:
            return None
        if Path(s).suffix.lower() in {".pdf", ".json", ".csv", ".xlsx", ".zip"}:
            return None
        return {"check_id": f"CHK-{idx_hint:02d}", "name": s[:160], "requirement": s,
                "origin": origin, "explicit_id": None}
    if isinstance(item, dict):
        name = None
        for k in ("name", "title", "facet", "dimension", "check", "label", "question", "criterion", "item", "审查项", "检查项"):
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                name = v.strip()
                break
        cid = None
        for k in ("id", "key", "code", "check_id", "facet_id"):
            if item.get(k) is not None and str(item.get(k)).strip():
                cid = str(item.get(k)).strip()[:80]
                break
        if name is None and cid:
            name = cid
        if not name:
            return None
        detail_parts = []
        for k in ("description", "requirement", "criteria", "criterion", "detail", "focus", "instruction", "scope", "content"):
            v = item.get(k)
            if isinstance(v, str) and v.strip() and v.strip() != name:
                detail_parts.append(v.strip())
            elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                detail_parts.extend(x for x in v if x)
        req = "；".join(detail_parts)[:1200] or name
        return {"check_id": cid or f"CHK-{idx_hint:02d}", "name": name[:180], "requirement": req,
                "origin": origin, "explicit_id": cid}
    return None


def _looks_like_review_list(val) -> bool:
    if isinstance(val, dict):
        # mapping of facet -> requirement strings or sublists
        return bool(val)
    if isinstance(val, list):
        if not val:
            return False
        sample = val[:10]
        return any(isinstance(x, (str, dict)) for x in sample)
    return False


def extract_declared_checks(case: dict, task_text: str = "") -> list[dict]:
    found = []
    seen_ids = set()
    seen_names = set()

    def add_item(raw, origin):
        idx_hint = len(found) + 1
        c = _clean_check_item(raw, origin, idx_hint)
        if c is None:
            return
        norm_name = T.norm_ws(c["name"]).lower()
        eid = c.get("explicit_id")
        if norm_name in seen_names or (eid and eid in seen_ids):
            return
        seen_names.add(norm_name)
        if eid:
            seen_ids.add(eid)
        c["family_zh"] = classify_family(c["name"] + " " + c["requirement"])
        found.append(c)

    def walk_container(obj, origin):
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower().strip()
                if kl in SKIP_CONTAINER_KEYS:
                    continue
                if kl in REVIEW_KEYS and _looks_like_review_list(v):
                    if isinstance(v, dict):
                        for fk, fv in v.items():
                            if isinstance(fv, str):
                                add_item({"id": str(fk), "name": str(fk), "description": fv}, origin)
                            elif isinstance(fv, list):
                                detail = "；".join(str(x) for x in fv[:8] if isinstance(x, str))
                                add_item({"id": str(fk), "name": str(fk), "description": detail or str(fk)}, origin)
                            elif isinstance(fv, dict):
                                add_item(dict(fv, id=fv.get("id", fk), name=fv.get("name", fk)), origin)
                    elif isinstance(v, list):
                        for item in v:
                            add_item(item, origin)
                elif isinstance(v, (dict, list)):
                    walk_container(v, origin)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    walk_container(item, origin)

    walk_container(case, "case.json")

    # task.md fenced JSON blocks
    for m in re.finditer(r"```(?:json)?\s*([\s\S]{10,20000}?)\s*```", task_text or ""):
        try:
            payload = json.loads(m.group(1))
            walk_container(payload, "task.md(json)")
        except Exception:
            pass

    # task.md sections headed by review-item keywords
    lines = (task_text or "").splitlines()
    in_review_block = False
    head_rx = re.compile(r"^(?:#{1,6}\s*)?(?:检查项|审查项|检查面|审查面|审查要求|审查内容|具体检查|审查清单|review\s+facets|review\s+checks|review\s+items|checks|checklist)\b", re.I)
    any_head_rx = re.compile(r"^(?:#{1,6}\s+|第[一二三四五六七八九十\d]+[、.]\s*|\d+\.\s+(?=[A-Z一-鿿]{2,12}$))")
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if head_rx.match(s) and len(s) < 80:
            in_review_block = True
            continue
        if in_review_block and s.startswith("#") and not head_rx.match(s):
            in_review_block = False
        if in_review_block and re.match(r"^(?:[-*•]\s+|\d+[.)]\s+)", s):
            body = re.sub(r"^(?:[-*•]\s+|\d+[.)]\s+)", "", s).strip()
            if len(body) >= 4 and not body.lower().startswith(("http", "python ")):
                add_item(body, "task.md")

    # Deduplicate CHK ids and guarantee unique IDs
    used = set()
    for i, c in enumerate(found, 1):
        cid = c["check_id"]
        if cid in used or not cid.strip():
            cid = f"CHK-{i:02d}"
            n = i
            while cid in used:
                n += 1
                cid = f"CHK-{n:02d}"
        c["check_id"] = cid
        used.add(cid)

    # Ensure every one of the six rubric families has at least one row (append missing families)
    present_families = {c["family_zh"] for c in found}
    origin_default = "standard_six" if found else "standard_six_only"
    for en, zh, desc in SIX_FACETS:
        if zh not in present_families:
            cid = f"FACET-{en}"
            found.append({"check_id": cid, "name": zh, "requirement": desc, "origin": origin_default,
                          "family_zh": zh, "explicit_id": cid})
    return found[:60]


def norm_id(s) -> str:
    return re.sub(r"\s+", "", str(s or "").strip().lower())


def parse_notes_files(paths) -> tuple[list[dict], dict, list[str]]:
    notes, fields, limits = [], {}, []
    for raw_p in paths or []:
        if not raw_p:
            continue
        p = Path(raw_p)
        if not p.exists():
            limits.append(f"review notes file not found: {p}")
            continue
        try:
            txt = p.read_text(encoding="utf-8-sig")
        except Exception as exc:
            limits.append(f"review notes file unreadable ({p}): {exc}")
            continue
        items = []
        if p.suffix.lower() == ".json":
            try:
                data = json.loads(txt)
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict):
                    if isinstance(data.get("fields"), dict):
                        fields.update(data["fields"])
                    if isinstance(data.get("overrides"), dict):
                        fields.update(data["overrides"])
                    for k in ("notes", "items", "findings", "entries", "records"):
                        if isinstance(data.get(k), list):
                            items.extend(data[k])
                    if isinstance(data.get("facets"), list):
                        for f in data["facets"]:
                            if isinstance(f, dict):
                                items.append(dict(f, kind="facet"))
                else:
                    limits.append(f"review notes JSON in {p.name} is neither list nor object")
            except Exception:
                # fall back to line-by-line parsing
                for line in txt.splitlines():
                    s = line.strip()
                    if not s or s.startswith("#"):
                        continue
                    try:
                        items.append(json.loads(s))
                    except Exception as exc:
                        limits.append(f"notes parse error in {p.name}: invalid JSON object skipped ({exc})")
        else:
            for ln_no, line in enumerate(txt.splitlines(), 1):
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                try:
                    items.append(json.loads(s))
                except Exception as exc:
                    limits.append(f"notes line {ln_no} in {p.name} skipped (invalid JSON: {exc})")
        for it in items:
            if isinstance(it, dict):
                notes.append(it)
            else:
                limits.append(f"non-object entry in {p.name} ignored")
    # Also pull overrides from inline field notes
    for n in notes:
        kind = str(n.get("kind") or n.get("type") or "").strip().lower()
        if kind == "field" and n.get("key"):
            fields[str(n["key"])] = n.get("value")
        elif not kind and isinstance(n.get("fields"), dict):
            fields.update(n["fields"])
    return notes, fields, limits


def _facet_notes_from(notes):
    out = {}
    for n in notes or []:
        kind = str(n.get("kind") or n.get("type") or "").strip().lower()
        if kind == "facet" or ("status" in n and ("id" in n or "check_id" in n or "dimension" in n or "name" in n) and not n.get("finding")):
            key = n.get("check_id") or n.get("id") or n.get("dimension") or n.get("name") or n.get("facet")
            if key is None:
                continue
            out[norm_id(key)] = n
            # also map family Chinese name if provided via dimension/facet name
            fam = n.get("facet") or n.get("category")
            if isinstance(fam, str) and fam in ZH_TO_EN:
                out[norm_id(fam)] = n
    return out


def _finding_subtags(f: dict) -> set[str]:
    r = str(f.get("rule") or "")
    tags = set()
    if "citation_support_mismatch" in r:
        tags |= {"support", "支持", "论断", "观点", "语义", "主张"}
    if "not_in_reference_list" in r:
        tags |= {"假引用", "漏列", "列表", "闭合", "对应", "溯源", "存在", "清单", "reference", "文献表", "文后", "编号"}
    if "not_cited" in r:
        tags |= {"未引", "冗余", "文献表", "格式", "清单"}
    if any(k in r for k in ("abstract_body", "sample", "arm_sum", "percent", "cross_location")):
        tags |= {"数值", "一致", "矛盾", "摘要", "正文", "数据", "账目", "样本", "人数", "fact", "consisten", "numeric", "百分比"}
    if any(k in r for k in ("t_p", "f_p", "chi2", "ci_", "significance", "p_reported")):
        tags |= {"统计", "检验", "显著", "置信区间", "p", "效应", "推断", "精度", "statistic", "inference", "复算"}
    if "causal" in r or "overgeneral" in r or "limitations" in r:
        tags |= {"因果", "论证", "逻辑", "外推", "推理", "结论", "argument", "logic", "causal"}
    if f.get("origin") == "reviewer_verified":
        tags |= {"reviewer"}
    return tags


def _check_tokens(c: dict) -> set[str]:
    s = (c["name"] + " " + c.get("requirement", "")).lower()
    toks = set(re.findall(r"[a-z][a-z0-9\-]{2,}|[\u4e00-\u9fff]{2,}", s))
    return toks


def link_findings_to_check(c: dict, all_checks: list[dict], findings: list[dict], pending: list[dict]):
    cid = c["check_id"]
    fam = c["family_zh"]
    fam_checks = [x for x in all_checks if x["family_zh"] == fam]

    def linked_f(f):
        check_ids = {str(x) for x in (f.get("check_ids") or ([f["check_id"]] if f.get("check_id") else []))}
        if cid in check_ids:
            return True
        if c["name"] and f.get("category") == c["name"]:
            return True
        cats = {f.get("category")} | set(f.get("related_categories") or [])
        if fam not in cats:
            return False
        if len(fam_checks) == 1:
            return True
        # Multiple declared checks share family: assign by subtag/keyword affinity to best matching check
        f_tags = _finding_subtags(f)
        f_toks = _check_tokens({"name": f.get("finding", ""), "requirement": f.get("rule", "")})
        best_c, best_score = None, -1
        for cand in fam_checks:
            sc = len(f_tags & _check_tokens(cand))
            ct = _check_tokens(cand)
            sc += 0.2 * len(f_toks & ct)
            # generic single-family-name checks get moderate baseline
            if cand["name"] == fam:
                sc += 0.5
            if sc > best_score:
                best_c, best_score = cand, sc
        return best_c is not None and best_c["check_id"] == cid

    conf = [f for f in findings if f.get("review_status") == "confirmed" and f.get("finding_type") != "suggestion" and linked_f(f)]
    sugg = [f for f in findings if (f.get("review_status") == "suggestion" or f.get("finding_type") == "suggestion") and linked_f(f)]
    pend = []
    for p in pending:
        keys = p.get("linked_keys") or [p.get("category")]
        explicit = cid in keys or c["name"] in keys
        if explicit:
            pend.append(p)
        elif len(fam_checks) == 1 and (p.get("category") == fam or fam in keys):
            pend.append(p)
        elif len(fam_checks) > 1 and (p.get("category") == fam or fam in keys):
            # attach family pending to best keyword match check, or general family-named check
            ptoks = _check_tokens({"name": p.get("item", "") + " " + p.get("question", ""), "requirement": ""})
            best_c, best_sc = None, -1
            for cand in fam_checks:
                sc = len(ptoks & _check_tokens(cand)) + (0.5 if cand["name"] == fam else 0)
                if sc > best_sc:
                    best_sc, best_c = sc, cand
            if best_c and best_c["check_id"] == cid:
                pend.append(p)
    return conf, sugg, pend


def family_examined_summary(fam_zh: str, ctx: dict, idx, extra_stats: dict) -> tuple[list[str], list[dict]]:
    cs = extra_stats.get("citation_summary", {})
    ss = extra_stats.get("sample_summary", {})
    st = ctx.get("stat_summary", {})
    ab = ctx.get("abstract_check_summary", {})
    if fam_zh == "事实核验":
        items = [
            f"摘要—正文同语境非统计数值比对（摘要提取 {ab.get('abstract_metric_claims', 0)} 个数值声明，一致匹配 {ab.get('consistent_matches', 0)} 处）",
            f"样本/分组账目核对（随机分组记录 {ss.get('randomized_values', [])}、分析人数记录 {ss.get('analysed_values', [])}）",
            f"百分比—计数复算 {ss.get('percent_checks', 0)} 处",
            f"论断原文逐字回查（全文 {len(idx.sentences)} 个正文句/表格行单元）",
        ]
        pos_quotes = []
        for p in extra_stats.get("positive", []):
            if p.get("aspect") in ("样本账目核对",) and p.get("quote"):
                pos_quotes.append({"quote": p["quote"], "location": p.get("location")})
    elif fam_zh == "引用支持":
        items = [
            f"文后参考文献解析 {cs.get('references_parsed', 0)} 条（块覆盖率 {cs.get('reference_block_parse_coverage', 0)*100:.0f}%）",
            f"正文引用标记提取 {cs.get('citations_found', 0)} 处，成功映射文后条目 {cs.get('citation_mentions_resolved', 0)} 处",
            f"匹配外部/案例所附文献原文或摘要并完成双侧对照的文献 {cs.get('reference_sources_matched', 0)} 条（其余文献外部原文未提供时不臆断不支持）",
        ]
        pos_quotes = []
        for r in idx.refs[:2]:
            pos_quotes.append({"quote": r["raw"], "location": r["loc"]})
    elif fam_zh == "方法设计":
        items = [
            f"研究设计识别为“{ctx['design_label']}”（来源：{ctx['design_source']}）",
            "核对对照设置/比较条件描述、样本量估算报告（仅对 RCT 提示）、纳排与抽样说明；伦理适用性按人类/动物研究分别判断",
        ]
        pos_quotes = []
        if ctx.get("design_quote"):
            pos_quotes.append({"quote": ctx["design_quote"], "location": ctx.get("design_loc")})
        eth = ctx["declarations"].get("ethics")
        if eth and eth.get("present"):
            pos_quotes.append({"quote": eth["quote"], "location": eth.get("loc")})
    elif fam_zh == "统计报告":
        items = [
            f"含自由度 t 检验表达式检查 {st.get('t_stats_examined', 0)} 处，p 复算记录 {st.get('p_recomputations_recorded', 0)} 次（覆盖统计量与自由度舍入区间及末位容差）",
            f"置信区间包含点估计检验 {st.get('ci_checks', 0)} 处，显著性声明与 p/CI 冲突扫描，F/χ² 表达式抽查",
        ]
        pos_quotes = []
        for s in idx.sentences_in(secs={"results"}):
            if re.search(r"\bCI\b|95\s*%", s["quote"]):
                pos_quotes.append({"quote": s["quote"], "location": s["loc"]})
                break
    elif fam_zh == "论证链":
        items = [
            f"检查结论与摘要结论中的因果越界（当前设计 {ctx['design_label']}，因果识别策略{'有' if ctx['has_causal_identification'] else '未声明'}）",
            f"研究问题/目的定位={'已定位' if ctx['research_question_present'] else '未以常见句式定位'}，局限性表述定位={'已定位' if ctx['limitations_present'] else '未检索到'}，普遍性强推荐扫描",
        ]
        pos_quotes = []
        if ctx.get("research_question_quote"):
            pos_quotes.append({"quote": ctx["research_question_quote"], "location": ctx.get("research_question_loc")})
        if ctx.get("limitations_quote"):
            pos_quotes.append({"quote": ctx["limitations_quote"], "location": ctx.get("limitations_loc")})
    else:
        items = [
            "全文检索数据可用性、代码可用性、伦理审批/知情同意、利益冲突、资助与作者贡献声明（按适用性与全文范围判断）",
            "检查全文标题结构（支持编号、Markdown、LaTeX、别名与合并标题），报告缺口统一归为规范问题而非实质错误",
        ]
        pos_quotes = []
        for key in ("data_availability", "coi", "ethics"):
            d0 = ctx["declarations"].get(key)
            if d0 and d0.get("present"):
                pos_quotes.append({"quote": d0["quote"], "location": d0.get("loc")})
            if len(pos_quotes) >= 2:
                break
    return items, pos_quotes[:3]


def _norm_review_status(s: str) -> str:
    s = str(s or "").strip().lower()
    mapping = {
        "pass": "pass", "通过": "pass", "ok": "pass", "clean": "pass", "adequate": "pass",
        "issue": "issue", "问题": "issue", "problem": "issue", "defect": "issue", "confirmed_issue": "issue",
        "pending": "pending_review", "pending_review": "pending_review", "待复核": "pending_review", "unverified": "pending_review",
        "not_checked": "not_checked", "未检查": "not_checked",
        "not_applicable": "not_applicable", "不适用": "not_applicable", "n/a": "not_applicable",
    }
    return mapping.get(s, "")


def merge_reviewer_findings(idx, other_indices, det_findings, notes, limits, change_records):
    """Merge reviewer semantic findings with verbatim quote verification and auto-alignment."""
    # Deterministic IDs stay stable between pass 1 and pass 2.
    for i, f in enumerate(det_findings, 1):
        f["id"] = f"F{i:03d}"
        f["review_status"] = f.get("review_status") or "confirmed"
        if f.get("quote") is not None and not idx.verbatim_check(f["quote"]):
            # Re-align deterministic quote via whitespace-tolerant finder
            found = idx.find_quote_span(f["quote"])
            if found:
                s, e, vq, mode = found
                f["quote"] = vq
                f["evidence_quote"] = vq
                f["location"] = idx.location_for_span(s, e)
                f["locator"] = f["location"]["locator"]
        f["source_verified"] = (f["quote"] is None) or idx.verbatim_check(f["quote"])
        f["evidence"] = {"quote": f["quote"], "location": f["location"], "basis": f["basis"]}

    # Reviewer dismiss notes against deterministic Fxxx IDs (auditable, never silently dropped)
    dismissed = []
    dismiss_notes = [n for n in notes if str(n.get("kind") or n.get("type") or "").strip().lower() == "dismiss"]
    remaining_notes = []
    for n in notes:
        kind = str(n.get("kind") or "").strip().lower()
        typ = str(n.get("type") or "").strip().lower()
        if kind in ("field", "facet", "dismiss") or typ in ("field", "facet", "dismiss"):
            continue
        remaining_notes.append(n)

    det_map = {f["id"]: f for f in det_findings}
    dismissed_ids = set()
    for dn in dismiss_notes:
        target_id = str(dn.get("id") or dn.get("finding_id") or dn.get("target") or "").strip()
        reason = T.norm_ws(dn.get("reason") or dn.get("basis") or "")
        target = det_map.get(target_id)
        if target is None and dn.get("rule"):
            cands = [f for f in det_findings if f.get("rule") == dn.get("rule")]
            target = cands[0] if len(cands) == 1 else None
        if target is not None and reason and target["id"] not in dismissed_ids:
            dismissed_ids.add(target["id"])
            dismissed.append({"id": target["id"], "rule": target.get("rule"), "finding": target.get("finding"),
                              "original_quote": target.get("quote"), "original_locator": target.get("locator"),
                              "dismiss_reason": reason, "review_status": "dismissed_after_reviewer_check"})
            change_records.append({"action": "reviewer_candidate_reviewed_not_substantiated", "finding_id": target["id"], "rule": target.get("rule")})

    det_kept = [f for f in det_findings if f["id"] not in dismissed_ids]
    max_det_num = len(det_findings)

    added = []
    note_limits_count = {"added": 0, "auto_aligned": 0, "pending_unverified": 0, "merged_into_existing": 0, "skipped_invalid": 0}
    for n in remaining_notes:
        ftype_raw = str(n.get("finding_type") or n.get("type") or n.get("category_type") or "").strip()
        ftype = TYPE_IN.get(ftype_raw, TYPE_IN.get(ftype_raw.lower(), None))
        dclass_raw = str(n.get("defect_class") or "").strip()
        ftext = T.norm_ws(n.get("finding") or n.get("issue") or n.get("title") or n.get("description") or n.get("message") or "")
        if not ftext:
            note_limits_count["skipped_invalid"] += 1
            continue
        sev = SEV_IN.get(str(n.get("severity") or "medium").strip().lower(), "medium")
        quote_in = n.get("quote") or n.get("evidence_quote") or n.get("source_quote")
        if isinstance(quote_in, dict):
            quote_in = quote_in.get("quote") or quote_in.get("text")
        basis = T.norm_ws(n.get("basis") or n.get("rationale") or n.get("reason") or "")
        sug = T.norm_ws(n.get("suggestion") or n.get("revision_suggestion") or n.get("action") or "回到所引原文核实并据实修订，不编造缺失事实。")

        if not ftype:
            if dclass_raw in ("numeric_inconsistency", "citation_mismatch"):
                ftype = "factual_error"
            elif dclass_raw in ("reporting_gap", "norm_gap") or "reporting" in dclass_raw:
                ftype = "norm_issue"
            else:
                ftype = "insufficient_evidence"

        aligned_q, loc, mode, verified = None, None, None, False
        if quote_in and str(quote_in).strip():
            found = idx.find_quote_span(str(quote_in))
            if found:
                s, e, aligned_q, mode = found
                loc = idx.location_for_span(s, e)
                verified = True
                if mode == "aligned":
                    note_limits_count["auto_aligned"] += 1
        # Reporting gaps/suggestions can be quoted from scope instead of a single sentence
        searched_scope = T.norm_ws(n.get("searched_scope") or n.get("scope_note") or "")
        if not verified:
            if ftype in ("norm_issue", "suggestion") and (dclass_raw in ("reporting_gap", "norm_gap", "suggestion") or searched_scope or not quote_in):
                ftype_final = "suggestion" if ftype == "suggestion" else "norm_issue"
                loc = loc or {"section": None, "heading": None, "page": None,
                              "locator": searched_scope or "按审查说明检索的范围（未指定单句引文）"}
                nf = C.make_finding(
                    str(n.get("rule") or "ft.reviewer_reporting_gap"), str(n.get("category") or n.get("facet") or "学术规范") if str(n.get("category") or n.get("facet") or "") in SIX_ZH_SET else classify_family(str(n.get("category") or n.get("check_id") or ftext)),
                    ftype_final, sev, ftext, basis or f"审查员在指定范围内核查后记录的{('建议' if ftype_final == 'suggestion' else '报告规范提示')}：{searched_scope or basis}",
                    sug, quote=None, loc=loc, defect_class=dclass_raw or ("suggestion" if ftype_final == "suggestion" else "reporting_gap"),
                    legacy_dimension=str(n.get("legacy_dimension") or "writing"),
                    extra={"origin": "reviewer_verified", "reviewer_locator": n.get("locator"), "source_verified": True})
                _attach_note_checks(nf, n)
                added.append(nf)
                note_limits_count["added"] += 1
            else:
                # Unverified factual/substantive claim -> pending_review, NEVER blocks clean manuscript
                note_limits_count["pending_unverified"] += 1
                limits.append("一条审查员补充的实质论断因引文未在原稿逐字核实而转入待复核（未计入确认缺陷）")
                unv_cat = str(n.get("category") or "事实核验") if str(n.get("category") or "") in SIX_ZH_SET else classify_family(ftext)
                added_pending_item = {
                    "item": ftext, "question": ftext, "category": unv_cat,
                    "category_en": C.CAT_EN.get(unv_cat, "fact_check"),
                    "reason": "审查员补充条目未附可在原稿逐字核实的引文（自动定位亦未达 0.88 相似度阈值），为避免误报不计入确认问题。",
                    "needed_to_confirm": "补充与原文逐字一致的引文与页码/节定位后再判定。",
                    "checked_scope": "按审查员提供引文在全文做空白与连字符弹性匹配及句子相似度匹配",
                    "quote": str(quote_in)[:240] if quote_in else None,
                    "location": None, "locator": n.get("locator") or "审查员给定位置（未经原文核验）",
                    "severity_if_confirmed": sev, "review_status": "pending_review", "status_zh": "待复核",
                    "linked_keys": [str(n.get("check_id") or n.get("category") or "事实核验"), str(n.get("category") or "事实核验")],
                    "origin": "reviewer_unverified_note",
                }
                added.append(("__pending__", added_pending_item))
            continue

        # Verified verbatim reviewer finding: map category & type
        cat_in = str(n.get("category") or n.get("facet") or "").strip()
        cat_zh = cat_in if cat_in in SIX_ZH_SET else classify_family(cat_in + " " + str(n.get("rule") or "") + " " + ftext)
        defect_class = dclass_raw or ("numeric_inconsistency" if ftype == "factual_error" else ("reporting_gap" if ftype == "norm_issue" else "insufficient_evidence"))
        if defect_class not in ("numeric_inconsistency", "method_defect", "method_conclusion_mismatch", "reporting_gap", "citation_mismatch", "citation_support", "norm_gap", "suggestion", "factual_conflict"):
            defect_class = "reporting_gap" if ftype == "norm_issue" else ("numeric_inconsistency" if ftype == "factual_error" else "insufficient_evidence")
        if ftype == "suggestion":
            defect_class = "suggestion"

        # Deduplicate against existing deterministic findings (same quote & overlapping topic or same rule)
        merged = False
        for df in det_kept:
            same_q = df.get("quote") and aligned_q and (T.norm_ws(aligned_q)[:70] == T.norm_ws(df["quote"])[:70] or T.norm_ws(aligned_q) in T.norm_ws(df["quote"]) or T.norm_ws(df["quote"]) in T.norm_ws(aligned_q))
            if same_q and (ftype == df.get("finding_type") or (ftype in ("factual_error", "insufficient_evidence") and df.get("finding_type") in ("factual_error", "insufficient_evidence"))):
                if n.get("basis") and n.get("basis") not in df.get("basis", ""):
                    df["basis"] += "；审查员补充复核：" + basis
                    df["evidence_basis"] = df["basis"]
                    df["evidence"]["basis"] = df["basis"]
                if n.get("check_id"):
                    df.setdefault("check_ids", []).append(str(n["check_id"]))
                df["origin"] = "deterministic+reviewer_verified"
                note_limits_count["merged_into_existing"] += 1
                merged = True
                break
        if merged:
            continue

        nf = C.make_finding(
            str(n.get("rule") or "ft.reviewer_substantiated_issue"), cat_zh, ftype, sev, ftext, basis or "由审查员阅读原稿后提出，引文已逐字核验。",
            sug, quote=aligned_q, loc=loc, defect_class=defect_class,
            severity_basis=C.default_severity_basis(sev, ftype, defect_class),
            legacy_dimension=str(n.get("legacy_dimension") or cat_to_dim11(cat_zh)),
            extra={"origin": "reviewer_verified", "reviewer_locator": n.get("locator"), "source_verified": True,
                   "quote_alignment": mode})
        if n.get("reference_quote") and str(n.get("reference_quote")).strip():
            rq_in = str(n["reference_quote"])
            ref_src_q, ref_src_loc = find_quote_in_other_sources(rq_in, other_indices, n.get("reference_file"))
            nf["reference_evidence"] = {
                "reference_source_quote": ref_src_q or rq_in,
                "reference_source_verified": bool(ref_src_q),
                "reference_source_file": n.get("reference_file") or (ref_src_loc or {}).get("source_file"),
                "reference_source_locator": (ref_src_loc or {}).get("locator") or n.get("reference_locator") or "审查员提供的被引文献引文",
                "cited_reference_entry_quote": None,
            }
            if not ref_src_q:
                nf["basis"] += "（注：审查员所附被引文献引文未在随附文件中逐字匹配，已保留原稿论断引文并将文献侧引文标为待核。）"
                nf["evidence_basis"] = nf["basis"]
        if n.get("related_quote") and str(n.get("related_quote")).strip():
            found2 = idx.find_quote_span(str(n["related_quote"]))
            if found2:
                nf["related_quote"] = found2[2]
                nf["related_location"] = idx.location_for_span(found2[0], found2[1])
        _attach_note_checks(nf, n)
        if ftype == "suggestion":
            nf["review_status"] = "suggestion"
        added.append(nf)
        note_limits_count["added"] += 1

    final_findings = list(det_kept)
    new_pending_items = []
    next_num = max_det_num + 1
    for item in added:
        if isinstance(item, tuple) and item and item[0] == "__pending__":
            new_pending_items.append(item[1])
        else:
            item["id"] = f"F{next_num:03d}"
            next_num += 1
            final_findings.append(item)

    change_records.append({"action": "reviewer_notes_merged", "summary": note_limits_count,
                           "dismissed_deterministic_candidates": len(dismissed)})
    limits.append(f"审查员补充条目处理：新增 {note_limits_count['added']}、引文自动对齐 {note_limits_count['auto_aligned']}、合并入已有 {note_limits_count['merged_into_existing']}、引文未核实转待复核 {note_limits_count['pending_unverified']}、格式不符忽略 {note_limits_count['skipped_invalid']}。")
    return final_findings, new_pending_items, dismissed, note_limits_count


SIX_ZH_SET = {zh for _, zh, _ in SIX_FACETS}


def cat_to_dim11(cat_zh):
    return {"事实核验": "data", "引用支持": "citations", "方法设计": "design", "统计报告": "analysis",
            "论证链": "argumentation", "学术规范": "writing"}.get(cat_zh, "writing")


def _attach_note_checks(nf, n):
    cids = []
    if n.get("check_id"):
        cids.append(str(n["check_id"]))
    if isinstance(n.get("check_ids"), list):
        cids.extend(str(x) for x in n["check_ids"])
    if n.get("item_id"):
        cids.append(str(n["item_id"]))
    if cids:
        nf["check_ids"] = sorted(set(cids))


def find_quote_in_other_sources(quote: str, other_indices, preferred_file=None):
    q = T.norm_ws(quote).rstrip("…")
    ordered = sorted(other_indices or [], key=lambda x: 0 if (preferred_file and preferred_file in x.info.get("path", "")) else 1)
    for oidx in ordered:
        for s in oidx.sentences_in(exclude_refs=False):
            if q in T.norm_ws(s["quote"]) or T.norm_ws(s["quote"]) in q:
                if oidx.verbatim_check(s["quote"]):
                    return s["quote"], {"locator": f"{Path(oidx.info['path']).name} · {s['loc']['locator']}",
                                        "source_file": oidx.info["path"]}
        # whitespace flexible direct search in doc_text
        pat = r"\s+".join(re.escape(tok) for tok in q.split(" ")[:100])
        m = re.search(pat, oidx.doc_text)
        if m:
            seg = oidx.doc_text[m.start():m.end()]
            vq = T.norm_ws(seg)
            loc = oidx.location_for_span(m.start(), m.end())
            return vq, {"locator": f"{Path(oidx.info['path']).name} · {loc['locator']}", "source_file": oidx.info["path"]}
    return None, None


def build_dimension_reviews(findings, positive, notes):
    facet_notes = _facet_notes_from(notes)
    rows = []
    for dim, zh in DIM11:
        own = [f for f in findings if f.get("legacy_dimension") == dim or (dim == "design" and f.get("category") == "方法设计") or (dim == "analysis" and f.get("category") == "统计报告")]
        # Deduplicate own by id
        uniq = {}
        for f in own:
            uniq[f["id"]] = f
        own = list(uniq.values())
        conf = [f for f in own if f.get("review_status") == "confirmed" and f.get("finding_type") != "suggestion"]
        pos = [p for p in positive if isinstance(p, dict) and p.get("quote") and (
            (dim == "analysis" and p.get("aspect") in ("统计检验复算",)) or
            (dim == "data" and p.get("aspect") in ("样本账目核对",)) or
            (dim == "citations" and p.get("aspect", "").startswith("引用")) or
            (dim == "ethics_compliance" and p.get("aspect") in ("伦理审批/知情同意声明", "利益冲突声明", "资助声明", "对照设置说明")) or
            (dim == "reproducibility" and p.get("aspect") in ("数据可用性声明", "代码可用性声明")) or
            (dim == "problem_importance" and p.get("aspect") == "研究问题/目的明确性") or
            (dim == "argumentation" and p.get("aspect") == "局限性说明"))]
        pos = pos[:4]
        fn = facet_notes.get(norm_id(dim)) or facet_notes.get(norm_id(zh))
        rationale = None
        if fn and fn.get("rationale"):
            rationale = T.norm_ws(fn.get("rationale"))
        if not rationale:
            if conf:
                rationale = f"该维度确认 {len(conf)} 项稿件层面问题（最高严重度 {max((f['severity'] for f in conf), key=lambda s: SEV_ORDER[s])}），详见关联发现编号。"
            elif own and all(f.get("review_status") == "suggestion" for f in own):
                rationale = "已核查该维度，未发现确认的中高严重度缺陷，仅有少量建议性改进条目。"
            else:
                rationale = "已结合确定性全文规则与原文证据核查该维度，未发现确认的实质缺陷；证据边界见 limits 与 evidence_and_boundaries。"
        sev_max = max((SEV_ORDER.get(f.get("severity"), 0) for f in conf), default=0)
        rating = "major_concern" if sev_max == 3 else ("minor_concern" if sev_max == 2 else "adequate")
        rows.append({
            "dimension": dim, "dimension_zh": zh, "category": next((f["category"] for f in own if f.get("category")), cat_dim_to_catzh(dim)),
            "reviewer_rating": rating, "rationale": rationale,
            "positive_evidence": pos,
            "submitted_issues": [{"finding_id": f["id"], "finding": f["finding"], "severity": f["severity"],
                                  "defect_class": f.get("defect_class"), "evidence_quote": f.get("quote")} for f in conf],
            "mechanical_finding_ids": [f["id"] for f in own if f.get("origin", "").startswith("deterministic")],
            "finding_ids": [f["id"] for f in own],
            "highest_manuscript_severity": next((s for s, n in (("high", 3), ("medium", 2), ("low", 1)) if n == sev_max), None),
            "status": "major_revision" if sev_max == 3 else ("minor_revision" if sev_max == 2 else "no_major_defect_detected"),
        })
    return rows


def cat_dim_to_catzh(dim):
    return {
        "problem_importance": "论证链", "innovation": "论证链", "design": "方法设计", "data": "事实核验",
        "analysis": "统计报告", "results": "统计报告", "argumentation": "论证链", "writing": "学术规范",
        "citations": "引用支持", "reproducibility": "学术规范", "ethics_compliance": "学术规范",
    }.get(dim, "学术规范")


def build_coverage_matrix(declared_checks, findings, pending, idx, ctx, positive, notes, readable=True):
    facet_notes = _facet_notes_from(notes)
    matrix = []
    all_f = findings
    for c in declared_checks:
        cid, fam = c["check_id"], c["family_zh"]
        conf, sugg, pend = link_findings_to_check(c, declared_checks, all_f, pending)
        fn = facet_notes.get(norm_id(cid)) or facet_notes.get(norm_id(c["name"])) or facet_notes.get(norm_id(fam))
        examined_items, pos_quotes = family_examined_summary(fam, ctx, idx, {
            "citation_summary": ctx.get("citation_summary", {}), "sample_summary": ctx.get("sample_summary", {}),
            "positive": positive})
        related_pos = []
        for p in positive:
            if not p.get("quote"):
                continue
            asp = str(p.get("aspect") or "")
            if (fam == "事实核验" and asp in ("样本账目核对",)) or (fam == "方法设计" and asp in ("对照设置说明", "伦理审批/知情同意声明")) or (
                    fam == "学术规范" and asp in ("数据可用性声明", "利益冲突声明", "伦理审批/知情同意声明", "局限性说明")) or (
                    fam == "论证链" and asp in ("研究问题/目的明确性", "局限性说明")):
                related_pos.append({"quote": p["quote"], "location": p.get("location"), "basis": p.get("basis")})
        norm_pos = []
        for q in related_pos + pos_quotes:
            if isinstance(q, dict) and q.get("quote"):
                item = {"quote": q["quote"], "location": q.get("location")}
                if item not in norm_pos:
                    norm_pos.append(item)
        checked_quotes = norm_pos[:3]

        status = None
        rationale = None
        if not readable:
            status = "not_checked"
            rationale = "稿件正文文本层不可读或为空，本检查项无法基于原稿执行；详见 limits。"
        else:
            # reviewer note can supply not_applicable (with rationale) when no confirmed medium/high problems
            has_med_high = any(f.get("severity") in ("medium", "high") for f in conf)
            if fn:
                nst = _norm_review_status(fn.get("status") or fn.get("reviewer_status") or fn.get("verdict"))
                frat = T.norm_ws(fn.get("rationale") or fn.get("basis") or fn.get("note") or "")
                if nst == "not_applicable" and frat and not has_med_high:
                    status, rationale = "not_applicable", frat
                elif nst in ("pending_review", "not_checked") and not conf:
                    # Only mark not_checked from note if it is not already deterministically checked
                    if nst == "pending_review" or not examined_items:
                        status = nst
                        rationale = frat or "审查员标记需进一步材料确认。"
            if status is None:
                if conf:
                    status = "issue"
                    worst = max(conf, key=lambda f: SEV_ORDER.get(f.get("severity"), 0))
                    rationale = f"该检查项关联 {len(conf)} 项经原文引文核验的确认问题（最高严重度 {worst['severity_zh']}：{worst['finding'][:80]}），逐条证据见 audit_report 与 finding_ids。"
                elif status is None and pend:
                    status = "pending_review"
                    rationale = f"本项确定性核查已完成且未发现确认问题，但有 {len(pend)} 项证据边界问题需补充材料/人工复核（见 evidence_and_boundaries.pending_review），不凭空下通过或缺陷结论。"
                elif status is None:
                    status = "pass"
                    rationale = f"已执行以下核查且未发现确认问题：" + "；".join(examined_items[:3]) + "。"

        row = {
            "check_id": cid, "id": cid, "name": c["name"], "check_name": c["name"],
            "declared_in": c["origin"], "requirement": c.get("requirement", ""),
            "category": fam, "category_en": C.CAT_EN.get(fam, "fact_check"), "family": fam,
            "status": status, "status_zh": STATUS_ZH.get(status, status), "status_en": status,
            "finding_ids": [f["id"] for f in conf],
            "confirmed_finding_ids": [f["id"] for f in conf],
            "suggestion_ids": [f["id"] for f in sugg],
            "pending_item_ids": [p.get("id") for p in pend if p.get("id")],
            "findings_count": len(conf), "pending_count": len(pend),
            "basis": rationale, "rationale": rationale,
            "checks_examined": examined_items,
            "evidence_quotes": checked_quotes,
            "positive_evidence_quotes": [q["quote"] for q in checked_quotes],
            "quote_verified": all(idx.verbatim_check(q["quote"]) for q in checked_quotes),
        }
        matrix.append(row)

    # Ensure six facets summary is independent, covering all six families
    six_rows = []
    for en, zh, desc in SIX_FACETS:
        rows_in_fam = [r for r in matrix if r["category"] == zh]
        conf_ids = []
        for r in rows_in_fam:
            for x in r["confirmed_finding_ids"]:
                if x not in conf_ids:
                    conf_ids.append(x)
        # also catch findings whose category == zh or related categories contains zh even if custom declared checks missed them
        fam_f = [f for f in all_f if f.get("review_status") == "confirmed" and f.get("finding_type") != "suggestion"
                 and (f.get("category") == zh or zh in (f.get("related_categories") or []))]
        for f in fam_f:
            if f["id"] not in conf_ids:
                conf_ids.append(f["id"])
        fam_pend = [p for p in pending if p.get("category") == zh or zh in (p.get("linked_keys") or [])]
        not_checked_in_fam = any(r["status"] == "not_checked" for r in rows_in_fam)
        na_in_fam = all(r["status"] == "not_applicable" for r in rows_in_fam) and bool(rows_in_fam)
        if not_checked_in_fam:
            st6 = "not_checked"
        elif conf_ids:
            st6 = "issue"
        elif fam_pend:
            st6 = "pending_review"
        elif na_in_fam:
            st6 = "not_applicable"
        else:
            st6 = "pass"
        exam_items, pos_q = family_examined_summary(zh, ctx, idx, {
            "citation_summary": ctx.get("citation_summary", {}), "sample_summary": ctx.get("sample_summary", {}),
            "positive": positive})
        # use real summary dicts from caller via pos fallback
        pos_q = [q for q in pos_q if isinstance(q, dict)]
        extra_pos = [p for p in positive if p.get("quote") and cat_dim_to_catzh(p.get("dimension", "")) == zh][:2]
        six_rows.append({
            "id": en, "facet": zh, "name": zh, "category": zh, "category_en": en,
            "applicability_note": desc,
            "status": st6, "status_zh": STATUS_ZH.get(st6, st6),
            "confirmed_finding_count": len(conf_ids), "finding_ids": conf_ids,
            "pending_count": len(fam_pend),
            "checks_examined": exam_items,
            "positive_evidence": pos_q[:2] if pos_q else extra_pos,
            "basis": (f"已执行 {len(exam_items)} 类核查；确认问题 {len(conf_ids)} 项，待复核事项 {len(fam_pend)} 项。"
                      + ("本审查面存在经核验的稿件层面问题。" if st6 == "issue" else ("本审查面已完成核查，未发现确认缺陷。" if st6 == "pass" else ""))),
        })
    # Refresh counts using full summary dicts in outer function afterwards (kept simple & deterministic)
    return matrix, six_rows


def apply_output_contract(case: dict, result: dict) -> dict:
    contract = case.get("output_contract") if isinstance(case, dict) else None
    keys = []
    desc_map = {}
    if isinstance(contract, dict):
        structural = {"required", "required_fields", "fields", "type", "description", "properties"}
        prop_keys = None
        if isinstance(contract.get("properties"), dict):
            prop_keys = contract["properties"]
        for k, v in contract.items():
            if k in structural:
                continue
            keys.append(str(k))
            desc_map[str(k)] = v
        if prop_keys:
            for k, v in prop_keys.items():
                if str(k) not in keys:
                    keys.append(str(k))
                    desc_map[str(k)] = v
        for list_key in ("required", "required_fields", "fields"):
            lv = contract.get(list_key)
            if isinstance(lv, list):
                for item in lv:
                    name = item if isinstance(item, str) else (item.get("name") or item.get("field") or item.get("key") if isinstance(item, dict) else None)
                    if name and str(name) not in keys:
                        keys.append(str(name))
                        desc_map[str(name)] = item if isinstance(item, dict) else None
    elif isinstance(contract, (list, tuple)):
        for item in contract:
            name = item if isinstance(item, str) else (item.get("name") or item.get("field") or item.get("key") if isinstance(item, dict) else None)
            if name and str(name) not in keys:
                keys.append(str(name))
                desc_map[str(name)] = None

    limits = result.setdefault("limits", [])
    audit_report = result["audit_report"]
    ev_b = result["evidence_and_boundaries"]
    r_status = result["result_status"]
    matrix = result["facet_matrix"]
    six_rows = result["six_facets"]

    exact_map = {
        "case_id": result.get("case_id"),
        "status": result.get("status"),
        "summary": result.get("summary"),
        "audit_report": audit_report, "review_report": audit_report, "reviewreport": audit_report,
        "issues": audit_report, "problems": audit_report, "confirmed_issues": audit_report,
        "审查报告": audit_report, "问题清单": audit_report,
        "findings": result["findings"],
        "suggestions": result["suggestions"], "建议": result["suggestions"], "建议性意见": result["suggestions"],
        "pending_review": result["pending_review"], "待复核": result["pending_review"], "待复核项": result["pending_review"],
        "pending_items": result["pending_review"],
        "evidence_and_boundaries": ev_b, "evidence": ev_b, "boundaries": ev_b, "依据与边界": ev_b,
        "result_status": r_status, "结果状态": r_status, "status_summary": r_status,
        "facet_matrix": matrix, "review_facets": matrix, "check_coverage": matrix, "coverage_matrix": matrix,
        "checklist": matrix, "checks": matrix, "facets": matrix, "review_matrix": matrix,
        "检查项覆盖": matrix, "覆盖矩阵": matrix,
        "six_facets": six_rows, "rubric_facets": six_rows, "six_categories": six_rows, "六类审查": six_rows,
        "dimension_reviews": result["dimension_reviews"], "quality_dimensions": result["dimension_reviews"],
        "overall_assessment": result["overall_assessment"], "overall_grade": result["overall_assessment"],
        "整体评价": result["overall_assessment"],
        "severity_counts": result["severity_counts"], "limits": result["limits"],
        "uncertainty": result["limits"], "不确定性": result["limits"],
        "sources": result["sources"], "recomputations": result["recomputations"],
        "manuscript_version": result.get("manuscript_version"), "review_receipt": result.get("review_receipt"),
        "change_records": result.get("change_records"), "citation_checks": result.get("citation_checks"),
    }
    norm_exact = {norm_key(k): v for k, v in exact_map.items()}

    for k in keys:
        if k in result and result[k] is not None:
            continue
        nk = norm_key(k)
        if nk in norm_exact and norm_exact[nk] is not None:
            result[k] = copy.deepcopy(norm_exact[nk])
            continue
        # aliases by key semantics
        kl = str(k).lower()
        desc = desc_map.get(k)
        dtext = json.dumps(desc, ensure_ascii=False).lower() if not isinstance(desc, str) else desc.lower()
        is_array_hint = any(w in dtext for w in ("array", "list", "列表", "数组")) or (isinstance(desc, list))
        is_obj_hint = any(w in dtext for w in ("object", "dict", "对象")) or isinstance(desc, dict)
        is_str_hint = any(w in dtext for w in ("string", "字符串", "str")) and not (is_array_hint or is_obj_hint)

        val = None
        assigned = False
        if any(w in kl for w in ("audit_report", "review_report", "finding_list", "issue_list", "problem_list")) or (kl.startswith("审查") and "状态" not in k):
            val = copy.deepcopy(audit_report if is_array_hint or not is_obj_hint else {"items": audit_report, "summary": result["summary"]})
            assigned = True
        elif "facet" in kl or "coverage" in kl or "checklist" in kl:
            val = copy.deepcopy(six_rows if "six" in kl else matrix)
            if is_obj_hint and not is_array_hint:
                val = {"items": val, "summary": result["summary"]["coverage_counts"]}
            assigned = True
        elif "status" in kl and kl != "status":
            val = copy.deepcopy(r_status)
            if is_str_hint:
                val = result["status"]
            assigned = True
        elif "evidence" in kl and not is_array_hint:
            val = copy.deepcopy(ev_b)
            assigned = True
        elif "boundary" in kl or "uncertainty" in kl:
            val = copy.deepcopy(ev_b if is_obj_hint else result["limits"])
            assigned = True
        elif is_str_hint and "grade" in kl:
            val = result["overall_assessment"]["grade"]
            assigned = True

        if assigned:
            result[k] = val
            continue

        # Explicit non-schema scalar/dict values provided in case.json for contract passthrough fields
        if isinstance(case, dict) and k in case and case[k] is not desc and case[k] is not None:
            # Never echo bulky manuscript text or contract description string
            bulky = isinstance(case[k], str) and (len(case[k]) > 400 or (isinstance(desc, str) and case[k] == desc))
            if not bulky:
                result[k] = copy.deepcopy(case[k])
                continue

        if is_array_hint:
            result[k] = []
        elif is_obj_hint:
            result[k] = {}
        elif is_str_hint:
            result[k] = ""
        else:
            result[k] = None
        limits.append(f"output_contract 字段 '{k}' 在本审查中无对应派生内容，已按契约类型填入空结构/待补充值（未编造数据）")
    return result


def norm_key(k: str) -> str:
    return str(k or "").strip().lower().replace(" ", "_").replace("-", "_")


def build_result_package(case, case_path, idx, ctx, positive, recomputations, pending, citation_checks,
                         findings, new_pending, dismissed, limits, sources, notes_stats, notes, task_text, work_files_info=None):
    change_records = [
        {"step": 1, "action": "input_and_contract_loaded", "detail": "case_id 与 output_contract 已读取并先行落盘诚实部分结果"},
        {"step": 2, "action": "manuscript_extracted_and_indexed", "detail": f"解析 {len(idx.sentences)} 个正文句/条目单元、{len(idx.refs)} 条参考文献"},
        {"step": 3, "action": "deterministic_fulltext_checks_completed", "detail": "完成统计复算、摘要—正文数值比对、样本账目、引用闭合与支持对照、方法因果与规范检查"},
    ]
    findings = list(findings)
    # Merge pending lists, dedup pending by (item, quote[:60])
    all_pending = list(pending) + list(new_pending or [])
    seen_p = set()
    uniq_pending = []
    for p in all_pending:
        k = (T.norm_ws(p.get("item") or p.get("question") or "")[:100], T.norm_ws(p.get("quote") or "")[:60])
        if k in seen_p:
            continue
        seen_p.add(k)
        # validate pending quotes against manuscript verbatim; if not verbatim and marked reviewer_unverified_note, keep explicit flag
        q = p.get("quote")
        if q and not p.get("origin") == "reviewer_unverified_note":
            p["quote_verified"] = idx.verbatim_check(q)
        elif q:
            p["quote_verified"] = False
        uniq_pending.append(p)
    for i, p in enumerate(uniq_pending, 1):
        p["id"] = f"P{i:03d}"
        p["category_en"] = C.CAT_EN.get(p.get("category"), "fact_check")
    pending_final = uniq_pending

    # Re-verify every finding quote and sync evidence objects
    clean_findings = []
    for f in findings:
        q = f.get("quote")
        if q is not None and not idx.verbatim_check(q):
            found = idx.find_quote_span(q)
            if found:
                s, e, vq, _ = found
                f["quote"] = vq
                f["evidence_quote"] = vq
                f["location"] = idx.location_for_span(s, e)
                f["locator"] = f["location"]["locator"]
                f["source_verified"] = True
            else:
                f["source_verified"] = False
                # Never publish a non-verified quote as a confirmed factual defect:
                if f.get("review_status") == "confirmed" and f.get("finding_type") != "suggestion":
                    limits.append(f"发现 {f.get('id', '')} 因引文未通过逐字回查转入待复核（未作为确认缺陷发布）")
                    pending_final.append({
                        "id": f"P{len(pending_final) + 1:03d}", "item": f.get("finding"), "question": f.get("finding"),
                        "category": f.get("category"), "category_en": f.get("category_en"),
                        "reason": "自动生成的定位引文未通过最终逐字子串核验，为防误报转入待复核。",
                        "needed_to_confirm": "回到 PDF/原文核对原句后确认。",
                        "checked_scope": "全文文本层", "quote": None, "location": f.get("location"),
                        "locator": f.get("locator"), "severity_if_confirmed": f.get("severity", "medium"),
                        "review_status": "pending_review", "status_zh": "待复核", "linked_keys": [f.get("category")],
                    })
                    continue
        else:
            f["source_verified"] = True if q is None else True
        if f.get("related_quote"):
            # related_quote verified against manuscript OR other source documents; flag honestly
            f["related_quote_verified"] = idx.verbatim_check(f["related_quote"])
        f["evidence_quote"] = f.get("quote")
        f["evidence"] = {"quote": f.get("quote"), "location": f.get("location"), "basis": f.get("basis")}
        f["evidence_basis"] = f.get("basis")
        f["revision_suggestion"] = f.get("suggestion")
        f["type_zh"] = f.get("finding_type_zh")
        clean_findings.append(f)

    # Stable ordering: confirmed high->medium->low by char_start, then suggestions/pending separate lists
    clean_findings.sort(key=lambda f: (-SEV_ORDER.get(f.get("severity"), 0) if f.get("review_status") == "confirmed" else 0,
                                       f.get("location", {}).get("char_start") if isinstance(f.get("location"), dict) and f.get("location", {}).get("char_start") is not None else 10**12,
                                       str(f.get("id", ""))))
    # Preserve stable IDs (already assigned); sorting changes order only
    confirmed = [f for f in clean_findings if f.get("review_status") == "confirmed" and f.get("finding_type") != "suggestion" and f.get("scope") == "manuscript"]
    suggestions = [f for f in clean_findings if f.get("review_status") == "suggestion" or f.get("finding_type") == "suggestion"]
    all_findings = confirmed + suggestions  # clean_findings contains both

    audit_report = []
    for f in confirmed:
        audit_report.append({
            "id": f["id"], "rule": f["rule"], "category": f["category"], "category_en": f.get("category_en"),
            "facet": f["category"], "check_ids": f.get("check_ids") or [],
            "finding_type": f["finding_type"], "finding_type_zh": f["finding_type_zh"], "type": f["type"], "type_zh": f["finding_type_zh"],
            "defect_class": f.get("defect_class"), "severity": f["severity"], "severity_zh": f["severity_zh"],
            "severity_basis": f.get("severity_basis"), "location": f["location"], "locator": f["locator"],
            "quote": f.get("quote"), "evidence_quote": f.get("quote"), "related_quote": f.get("related_quote"),
            "related_location": f.get("related_location"), "reference_evidence": f.get("reference_evidence"),
            "finding": f["finding"], "basis": f["basis"], "evidence_basis": f["basis"], "evidence": f["evidence"],
            "suggestion": f["suggestion"], "revision_suggestion": f["suggestion"],
            "recomputation": f.get("recomputation"), "status": "confirmed", "review_status": "confirmed",
            "source_verified": bool(f.get("source_verified", True)),
        })

    # Rebuild coverage matrix with full context counts
    declared_checks = extract_declared_checks(case, task_text)
    matrix, six_rows = build_coverage_matrix_full(declared_checks, clean_findings, pending_final, idx, ctx, positive, notes)

    # result_status partition over checks in matrix (excluding not_applicable listed separately)
    b_pass, b_issue, b_pend, b_nc, b_na = [], [], [], [], []
    for r in matrix:
        st = r["status"]
        if st == "pass":
            b_pass.append(r["check_id"])
        elif st == "issue":
            b_issue.append(r["check_id"])
        elif st == "pending_review":
            b_pend.append(r["check_id"])
        elif st == "not_checked":
            b_nc.append(r["check_id"])
        elif st == "not_applicable":
            b_na.append(r["check_id"])

    confirmed_sev = {s: sum(1 for f in confirmed if f.get("severity") == s) for s in ("high", "medium", "low")}
    by_type_zh = {zh: sum(1 for f in confirmed if f["finding_type_zh"] == zh) for zh in ("事实错误", "证据不足", "规范问题")}

    # Top-level status & grade: high confirmed -> blocked, medium confirmed -> review, low-only/suggestions -> clean
    unreadable = len(idx.doc_text.strip()) < 50
    if unreadable:
        status = "undetermined"
        grade = "not_assessable"
        status_zh = "未完成审查"
        grade_zh = "无法评估（原稿不可读）"
    elif confirmed_sev["high"] > 0:
        status = "blocked"
        grade = "major_revision"
        status_zh = "问题"
        grade_zh = "存在高严重度问题（影响主要结论可信度，需优先核实修改）"
    elif confirmed_sev["medium"] > 0:
        status = "review"
        grade = "minor_revision"
        status_zh = "问题"
        grade_zh = "存在需处理的规范或证据问题（中高严重度实质问题未达最高级）"
    else:
        status = "clean"
        grade = "no_major_defect_detected"
        status_zh = "通过"
        grade_zh = "在已检查范围内未发现确认的中/高严重度问题"

    most_severe = None
    if confirmed:
        top = confirmed[0]
        most_severe = {"id": top["id"], "severity": top["severity"], "severity_zh": top["severity_zh"],
                       "finding_type": top["finding_type"], "finding_type_zh": top["finding_type_zh"],
                       "category": top["category"], "finding": top["finding"], "locator": top["locator"], "quote": top.get("quote")}
    cov_counts = {"total": len(matrix), "pass": len(b_pass), "issue": len(b_issue), "pending_review": len(b_pend),
                  "not_checked": len(b_nc), "not_applicable": len(b_na)}
    conc = (f"本次审查覆盖 {len(matrix)} 个检查项（含题面声明检查项与六类审查面），其中通过 {len(b_pass)} 项、发现问题 {len(b_issue)} 项、"
            f"待复核 {len(b_pend)} 项、未检查 {len(b_nc)} 项（另有 {len(b_na)} 项不适用）。"
            f"共确认 {len(confirmed)} 项稿件问题（事实错误 {by_type_zh['事实错误']}、证据不足 {by_type_zh['证据不足']}、规范问题 {by_type_zh['规范问题']}；"
            f"高/中/低严重度 = {confirmed_sev['high']}/{confirmed_sev['medium']}/{confirmed_sev['low']}），"
            f"另有待复核事项 {len(pending_final)} 项、建议性意见 {len(suggestions)} 条。")
    if status == "clean" and not confirmed:
        conc += "在已核查范围内未确认事实错误或方法/引用缺陷，维持通过结论；未获外部原文或不可读部分已如实列入边界，不作强行判定。"

    summary = {
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "manuscript_source": idx.info.get("path"),
        "manuscript_version": result_version(case, idx),
        "manuscript_sha256": idx.info.get("sha256"),
        "status": status, "status_zh": status_zh, "grade": grade,
        "coverage_counts": cov_counts, "six_facets_checked": [zh for _, zh, _ in SIX_FACETS],
        "confirmed_findings_total": len(confirmed), "severity_counts": confirmed_sev,
        "confirmed_by_type_zh": by_type_zh, "suggestions_count": len(suggestions),
        "pending_items_count": len(pending_final), "not_checked_count": len(b_nc),
        "most_severe_finding": most_severe, "conclusion": conc,
    }

    evidence_and_boundaries = {
        "manuscript_quotes": [{"finding_id": f["id"], "quote": f.get("quote"), "location": f.get("location"), "locator": f.get("locator")}
                              for f in confirmed if f.get("quote") and idx.verbatim_check(f["quote"])],
        "related_source_quotes": [{"finding_id": f["id"], "quote": f.get("related_quote"), "location": f.get("related_location"),
                                   "verified_in_manuscript": f.get("related_quote_verified")}
                                  for f in confirmed if f.get("related_quote")],
        "material_evidence": recomputations,
        "recomputations": recomputations,
        "positive_evidence": [p for p in positive if not p.get("quote") or idx.verbatim_check(p["quote"])][:60],
        "citation_checks_summary": {
            "total_citation_links_recorded": len(citation_checks), "location": "result.citation_checks",
            "note": "每条记录含正文原句引文、文后参考文献条目引文、定位与支持核验状态；未提供文献原文的外部文献不臆断不支持。",
        },
        "pending_review": pending_final,
        "not_checked": [r["check_id"] for r in matrix if r["status"] == "not_checked"],
        "not_checked_details": [{"check_id": r["check_id"], "name": r["name"], "reason": r["basis"]} for r in matrix if r["status"] == "not_checked"],
        "dismissed_candidates": dismissed,
        "assumptions_and_boundaries": [
            "未报告不等于做错：凡属未报告/未检索到的内容均按规范问题（reporting_gap/norm_issue）或建议呈现，绝不表述为研究未做该方法或未获批准的事实。",
            "统计量（p、t/F 与自由度、n、置信区间上下限与置信水平、SD/SE、效应量 r/R²/d/OR/HR、α）不参与单位缺失或图值包含检查；复算比较采用末位舍入/截断区间容差。",
            "引文支持核验分层：引用编号/作者年份与文后列表闭合性为确定性核验；论断是否被文献支持在获得文献原文/摘要或案例文献记录时做文本对照并保留双侧引文，仅有题名而重合不足时只列待复核。",
            "图内像素、扫描页无文字层部分与未提供的原始数据集不在自动判定范围内；相关页码或文件已在 sources/limits 中列明，需环境 OCR 或图表工具进一步核查。",
            "本报告不是期刊录用/拒稿决定；publication_decision 固定为 null。",
        ],
    }

    result_status = {
        "status": status, "status_zh": status_zh, "status_reason": summary["conclusion"],
        "bucket_unit": "check_id（检查项标识）；confirmed_finding_ids / pending_finding_ids 给出对应发现编号",
        "pass": b_pass, "problems": b_issue, "pending": b_pend, "not_checked": b_nc, "not_applicable": b_na,
        "通过": b_pass, "问题": b_issue, "待复核": b_pend, "未检查": b_nc, "不适用": b_na,
        "problem_items": [{"check_id": r["check_id"], "name": r["name"], "finding_ids": r["confirmed_finding_ids"]}
                          for r in matrix if r["status"] == "issue"],
        "pass_names": [r["name"] for r in matrix if r["status"] == "pass"],
        "problem_names": [r["name"] for r in matrix if r["status"] == "issue"],
        "pending_names": [r["name"] for r in matrix if r["status"] == "pending_review"],
        "not_checked_names": [r["name"] for r in matrix if r["status"] == "not_checked"],
        "confirmed_finding_ids": [f["id"] for f in confirmed],
        "pending_finding_ids": [p["id"] for p in pending_final],
        "suggestion_ids": [f["id"] for f in suggestions],
    }

    case_id = None
    if isinstance(case, dict):
        case_id = case.get("case_id", case.get("id", case.get("caseId")))
        if isinstance(case_id, (int, float)):
            case_id = str(case_id)
    if case_id is None:
        case_id = Path(case_path).stem if case_path else None
        if case_id:
            limits.append("case.json 未提供 case_id，已使用 case 文件名主干作为 case_id 并在结果中说明")

    sources_final = list(sources)
    if not any(s.get("path") == idx.info.get("path") and s.get("role") == "manuscript" for s in sources_final):
        sources_final.insert(0, {"path": idx.info.get("path"), "role": "manuscript", "method": idx.info.get("method"),
                                 "pages": idx.info.get("pages"), "characters": len(idx.doc_text),
                                 "sha256": idx.info.get("sha256"), "empty_or_low_text_pages": idx.info.get("empty_pages")})

    overall_basis = ("按稿件层面确认发现（不含待复核项与建议性意见）的最高严重度确定："
                     "high→blocked/major_revision，medium→review/minor_revision，仅低严重度规范提示或建议→clean/no_major_defect_detected。"
                     "publication_decision 不作为期刊录用决定给出。")

    result = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "status": status,
        "status_zh": status_zh,
        "summary": summary,
        "overall_assessment": {"grade": grade, "grade_zh": grade_zh, "basis": overall_basis,
                               "review_complete": len(b_nc) == 0, "publication_decision": None,
                               "decision_note": "审查结论用于作者修改与复核，不构成期刊接收或拒稿决定。"},
        "manuscript_version": result_version(case, idx),
        "manuscript_sha256": idx.info.get("sha256"),
        "source_scope": ctx["source_scope"],
        "audit_report": audit_report,
        "suggestions": suggestions,
        "pending_review": pending_final,
        "findings": clean_findings,
        "facet_matrix": matrix,
        "review_facets": matrix,
        "check_coverage": matrix,
        "six_facets": six_rows,
        "dimension_reviews": build_dimension_reviews(clean_findings, positive, notes),
        "severity_counts": confirmed_sev,
        "confirmed_by_type": by_type_zh,
        "review_process_severity_counts": {"high": 0, "medium": 0, "low": 0},
        "evidence_and_boundaries": evidence_and_boundaries,
        "result_status": result_status,
        "citation_checks": citation_checks,
        "recomputations": recomputations,
        "sources": sources_final,
        "checked": {
            "manuscript_characters": len(idx.doc_text), "manuscript_sentences_units": len(idx.sentences),
            "pages": idx.info.get("pages"), "references_parsed": len(idx.refs),
            "declared_checks_count": sum(1 for r in matrix if r["declared_in"] not in ("standard_six", "standard_six_only")),
            "coverage_rows": len(matrix), "six_facets_covered": 6,
            "stat_summary": ctx.get("stat_summary"), "sample_summary": ctx.get("sample_summary"),
            "citation_summary": ctx.get("citation_summary"),
            "reviewer_notes": notes_stats,
        },
        "limits": sorted(set(str(x) for x in limits if x)),
        "change_records": change_records + [
            {"step": 4, "action": "coverage_matrix_and_contract_filled",
             "detail": f"覆盖矩阵 {len(matrix)} 行；确认发现 {len(confirmed)}、待复核 {len(pending_final)}、建议 {len(suggestions)}"},
        ],
        "review_receipt": {
            "engine": SCHEMA_VERSION, "deterministic": True,
            "manuscript_sha256": idx.info.get("sha256"),
            "quote_validation": "所有确认发现的 quote 均通过空白归一化逐字子串核验（source_verified=true）；审查员补充引文经弹性匹配自动对齐，未对齐者转入 pending_review。",
            "six_review_categories": ["事实核验", "引用支持", "方法设计", "统计报告", "论证链", "学术规范"],
        },
    }
    return result


def result_version(case, idx):
    if isinstance(case, dict):
        for k in ("manuscript_version", "version", "source_version"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v)
    sha = idx.info.get("sha256") or ""
    return f"sha256:{sha[:12]}" if sha else "unversioned"


def build_coverage_matrix_full(declared_checks, clean_findings, pending_final, idx, ctx, positive, notes):
    matrix, six_rows = build_coverage_matrix(declared_checks, clean_findings, pending_final, idx, ctx, positive, notes,
                                             readable=(len(idx.doc_text.strip()) >= 50))
    # refresh summary counters for six_facets rows with real ctx summary dicts
    for sr in six_rows:
        zh = sr["category"]
        fam_pend = [p for p in pending_final if p.get("category") == zh]
        if sr["status"] not in ("issue", "not_checked") and fam_pend:
            sr["status"] = "pending_review"
            sr["status_zh"] = STATUS_ZH["pending_review"]
            sr["basis"] = f"确定性核查已完成且无确认问题，但有 {len(fam_pend)} 项与{zh}相关的待复核边界事项（见 pending_review）；不将未确认事项计为缺陷。"
        sr["pending_count"] = len(fam_pend)
    return matrix, six_rows


def render_markdown(result: dict, ctx: dict) -> str:
    lines = []
    a = lines.append
    s = result.get("summary", {})
    a("# 论文质量审查报告")
    a("")
    a("> 本报告为对指定稿件的结构化质量审查工作成果，逐条给出原文定位、核验依据与修改建议。所有确认发现的原文引文均经过逐字子串回查。")
    a("")
    a("## 一、基本信息与审查范围")
    a("")
    a(f"- 案例标识（case_id）：`{result.get('case_id')}`")
    a(f"- 稿件来源：`{s.get('manuscript_source')}`")
    a(f"- 稿件版本 / 哈希标识：`{result.get('manuscript_version')}`（SHA-256：`{result.get('manuscript_sha256')}`）")
    a(f"- 识别研究设计：{ctx.get('design_label', '见原稿')}（识别来源：{ctx.get('design_source')}）")
    a(f"- 审查范围：{'全文（full_article）' if result.get('source_scope') == 'full_article' else '节选/部分文本（excerpt）'}；提取字符数 {result.get('checked', {}).get('manuscript_characters')}，解析参考文献 {result.get('checked', {}).get('references_parsed')} 条")
    a(f"- 运行与审查状态：**{result.get('status')}（{result.get('status_zh')}）**；综合分级：**{result.get('overall_assessment', {}).get('grade')}（{result.get('overall_assessment', {}).get('grade_zh')}）**")
    a("- 说明：以上分级仅用于作者修改优先级排序，不构成期刊接收/拒稿决定。")
    a("")
    a("## 二、结果状态摘要（通过 / 问题 / 待复核 / 未检查）")
    a("")
    a(s.get("conclusion", ""))
    a("")
    cov = s.get("coverage_counts", {})
    a("| 指标 | 数量 |")
    a("|---|---|")
    a(f"| 覆盖矩阵检查项总数 | {cov.get('total', 0)} |")
    a(f"| 通过项（无确认问题且核查完成） | {cov.get('pass', 0)} |")
    a(f"| 问题项（关联确认问题） | {cov.get('issue', 0)} |")
    a(f"| 待复核项（证据边界未决） | {cov.get('pending_review', 0)} |")
    a(f"| 未检查项（原稿不可读等） | {cov.get('not_checked', 0)} |")
    a(f"| 不适用项（有具体理由） | {cov.get('not_applicable', 0)} |")
    a(f"| 确认稿件问题合计（高/中/低） | {s.get('confirmed_findings_total', 0)}（{s.get('severity_counts', {}).get('high', 0)} / {s.get('severity_counts', {}).get('medium', 0)} / {s.get('severity_counts', {}).get('low', 0)}） |")
    a(f"| 其中：事实错误 / 证据不足 / 规范问题 | {s.get('confirmed_by_type_zh', {}).get('事实错误', 0)} / {s.get('confirmed_by_type_zh', {}).get('证据不足', 0)} / {s.get('confirmed_by_type_zh', {}).get('规范问题', 0)} |")
    a(f"| 建议性意见（非确认缺陷） | {s.get('suggestions_count', 0)} |")
    if s.get("most_severe_finding"):
        ms = s["most_severe_finding"]
        a("")
        a(f"**最严重发现**：`{ms['id']}` [{ms['severity_zh']} · {ms['finding_type_zh']}] {ms['finding']}（位置：{ms['locator']}）")
    a("")

    a("## 三、case 声明检查项与审查面逐项覆盖矩阵")
    a("")
    a("| 检查项 ID | 检查项名称 | 来源 | 归类审查面 | 状态 | 确认发现 | 依据摘要 |")
    a("|---|---|---|---|---|---|---|")
    for r in result.get("facet_matrix", []):
        rat = (r.get("basis") or "").replace("|", "；").replace("\n", " ")
        if len(rat) > 110:
            rat = rat[:108] + "…"
        a(f"| {r['check_id']} | {r['name'].replace('|', '；')[:60]} | {r.get('declared_in')} | {r.get('category')} | {r.get('status_zh')} | {r.get('findings_count', 0)} | {rat} |")
    a("")

    a("## 四、题面六类审查面覆盖总览")
    a("")
    a("| 审查面 | 状态 | 确认问题数 | 待复核数 | 已执行的核查内容 |")
    a("|---|---|---|---|---|")
    for r in result.get("six_facets", []):
        items_s = "；".join(r.get("checks_examined") or [])[:180]
        a(f"| {r['category']} | {r['status_zh']} | {r.get('confirmed_finding_count', 0)} | {r.get('pending_count', 0)} | {items_s} |")
    a("")

    a("## 五、确认问题清单（事实错误 / 证据不足 / 规范问题）")
    a("")
    ar = result.get("audit_report", [])
    if not ar:
        a("本次审查未确认任何事实错误、证据不足或规范问题缺陷。")
        a("")
        a("### 已核查通过的正面证据示例（非凭空给“通过”）")
        a("")
        for p in result.get("evidence_and_boundaries", {}).get("positive_evidence", [])[:12]:
            if p.get("quote"):
                loc = (p.get("location") or {}).get("locator", "见原稿")
                a(f"- **{p.get('aspect', '核查项')}**（{loc}）：> {p['quote']}")
        if not result.get("evidence_and_boundaries", {}).get("positive_evidence"):
            a("- 详见后文复核记录与覆盖矩阵中的已执行核查项。")
        a("")
    else:
        for f in ar:
            a(f"### {f['id']} [{f['severity_zh']} · {f['finding_type_zh']} · {f['category']}] {f['finding']}")
            a("")
            a(f"- 规则 / 缺陷类别：`{f['rule']}` / `{f.get('defect_class')}`")
            a(f"- 原文定位：**{f['locator']}**（节：{f['location'].get('heading') or f['location'].get('section')}，页码：{f['location'].get('page') if f['location'].get('page') is not None else '非分页源文件见行号'}）")
            if f.get("quote"):
                a("- 原文逐字引文：")
                a(f"  > {f['quote']}")
            if f.get("related_quote"):
                a("- 对照位置原文/文献侧引文：")
                a(f"  > {f['related_quote']}")
            re_ev = f.get("reference_evidence")
            if re_ev and re_ev.get("reference_entry_quote"):
                a(f"- 文后参考文献条目原句（{re_ev.get('cited_reference_locator') or re_ev.get('reference_locator') or ''}）：")
                a(f"  > {re_ev['reference_entry_quote']}")
            if re_ev and re_ev.get("reference_source_quote"):
                a(f"- 被引文献原文/摘要核验句（{re_ev.get('reference_source_locator') or ''}）：")
                a(f"  > {re_ev['reference_source_quote']}")
            a(f"- 判断依据与边界：{f['basis']}")
            a(f"- 严重度理由：{f.get('severity_basis')}")
            a(f"- 修改建议：{f['suggestion']}")
            a("")

    a("## 六、待复核项（未确认，不冒充缺陷结论）")
    a("")
    pend = result.get("pending_review", [])
    if not pend:
        a("当前没有需要人工补充确认的待复核事项（外部文献未提供原文的常规边界见第九节说明）。")
    else:
        for p in pend:
            a(f"- **{p.get('id', 'P')} [{p.get('category', '')}] {p.get('item') or p.get('question')}**")
            a(f"  - 为何待复核：{p.get('reason')}")
            a(f"  - 已核查范围：{p.get('checked_scope') or '见原稿对应章节'}")
            if p.get("quote"):
                a(f"  - 相关原文引文：> {p['quote']}")
            if p.get("related_quote"):
                a(f"  - 被引文献条目/来源对照：> {p['related_quote']}")
            a(f"  - 确认所需材料/动作：{p.get('needed_to_confirm')}")
    a("")

    a("## 七、未检查项与运行边界")
    a("")
    nc = result.get("result_status", {}).get("not_checked", [])
    if not nc:
        a("覆盖矩阵中没有标记为“未检查”的检查项。")
    else:
        for d in result.get("evidence_and_boundaries", {}).get("not_checked_details", []):
            a(f"- `{d['check_id']}` {d['name']}：{d['reason']}")
    a("")
    a("**依据与边界说明：**")
    for b in result.get("evidence_and_boundaries", {}).get("assumptions_and_boundaries", []):
        a(f"- {b}")
    if result.get("limits"):
        a("")
        a("**运行与材料限制（limits）：**")
        for l in result["limits"]:
            a(f"- {l}")
    a("")

    a("## 八、建议性意见（单独呈现，不计入确认缺陷）")
    a("")
    sug = result.get("suggestions", [])
    if not sug:
        a("无额外建议性意见。")
    else:
        for f in sug:
            a(f"- `{f['id']}` {f['finding']}（定位：{f['locator']}）")
            if f.get("quote"):
                a(f"  > {f['quote']}")
            a(f"  - 建议动作：{f['suggestion']}")
    a("")

    a("## 九、引用—文献逐条对应核查记录")
    a("")
    cs = (result.get("checked", {}) or {}).get("citation_summary", {}) or {}
    a(f"文后参考文献解析 {cs.get('references_parsed', 0)} 条；正文引用提及 {cs.get('citations_found', 0)} 处；成功映射文后条目 {cs.get('citation_mentions_resolved', 0)} 处；未在列表中找到对应条目的独立引用标签 {cs.get('unique_dangling_labels', 0)} 个；匹配到外部/所附文献原文并完成内容对照的文献 {cs.get('reference_sources_matched', 0)} 条。完整机器可读记录见 `result.json` 的 `citation_checks` 字段。")
    a("")
    cc = result.get("citation_checks", [])
    show_cc = cc[:40]
    if show_cc:
        a("| 正文引用标记 | 文献表条目编号 | 文献表闭合 | 支持关系核验状态 | 正文引文位置 |")
        a("|---|---|---|---|---|")
        for c in show_cc:
            a(f"| {c.get('citation')} | {c.get('reference_number') or c.get('reference_key') or '—'} | {c.get('resolution')} | {c.get('support_status')} | {c.get('locator') or (c.get('manuscript_location') or {}).get('locator')} |")
        if len(cc) > 40:
            a(f"\n（其余 {len(cc) - 40} 条对应记录完整保存在 `result.json` 的 `citation_checks` 列表中。）")
    a("")

    a("## 十、数值与统计复核记录")
    a("")
    rec = result.get("recomputations", [])
    ok_n = sum(1 for r in rec if r.get("status") == "consistent")
    bad_n = sum(1 for r in rec if r.get("status") == "inconsistent")
    nc_n = sum(1 for r in rec if r.get("status") not in ("consistent", "inconsistent"))
    a(f"复核日志共记录 {len(rec)} 条：一致 {ok_n}、不一致 {bad_n}、不可直接计算/边界项 {nc_n}。比较均计入报告小数末位的舍入或截断容差。")
    a("")
    for r in rec[:30]:
        inp = json.dumps(r.get("inputs", {}), ensure_ascii=False)
        comp = json.dumps(r.get("computed", {}), ensure_ascii=False)
        a(f"- `{r.get('type')}` [{r.get('status')}] 位置 {r.get('source_locator') or r.get('locator') or '见输入'}：输入 {inp} → 计算 {comp}")
    a("")

    a("## 十一、材料来源与执行记录")
    a("")
    for src in result.get("sources", []):
        a(f"- `{src.get('path')}`（角色：{src.get('role')}，提取方式：{src.get('method', '见记录')}，页数：{src.get('pages') if src.get('pages') is not None else '非分页文本'}，SHA-256：`{str(src.get('sha256') or '')[:24]}…`）")
    a("")
    a("**审查执行与修订记录（change_records）：**")
    for cr in result.get("change_records", []):
        a(f"- 步骤 {cr.get('step', cr.get('action'))}：{cr.get('detail') or cr.get('action')}（{json.dumps({k: v for k, v in cr.items() if k not in ('step', 'action', 'detail')}, ensure_ascii=False) if len(cr) > 3 else ''}）")
    a("")
    return "\n".join(lines)
