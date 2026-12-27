"""Source-bound miss taxonomy, terminology clues, reference graph, local import
states, candidate screening/ranking, typed findings and checklist mapping.

All claims carry explicit certainty levels and verifiable source slices.  Remote
database execution and global novelty are never claimed.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import case_common as C
import case_intake as I

REASON_CATEGORY_ZH = {
    "record_not_imported_locally": "本地增量导入未完成/未入库",
    "returned_id_not_in_local_export": "查询已返回该标识但本地候选导出缺失",
    "returned_record_metadata_mismatch": "查询返回记录与参考元数据不一致",
    "time_window_excludes_reference": "时间窗截断",
    "reference_source_not_queried": "来源库未检索",
    "result_limit_or_pagination_cutoff": "结果截断或分页上限",
    "field_restriction_too_narrow": "检索字段限制过窄",
    "synonym_or_term_not_covered": "查询词未覆盖同义表达",
    "language_or_spelling_variant_clue": "拼写变体或语种表达差异线索",
    "query_lacks_reference_title_discriminators": "查询词与参考题名判别词差异线索",
    "record_identifier_or_metadata_anomaly": "记录标识或元数据异常",
    "not_retrieved_in_queried_source": "已检索来源但未命中（收录或排序原因待查）",
    "match_requires_manual_adjudication": "命中身份待人工裁决",
    "not_present_in_supplied_candidate_snapshot": "当前本地候选快照未包含",
}

REASON_PRIORITY = [
    "record_not_imported_locally",
    "returned_id_not_in_local_export",
    "returned_record_metadata_mismatch",
    "time_window_excludes_reference",
    "reference_source_not_queried",
    "result_limit_or_pagination_cutoff",
    "field_restriction_too_narrow",
    "synonym_or_term_not_covered",
    "language_or_spelling_variant_clue",
    "query_lacks_reference_title_discriminators",
    "record_identifier_or_metadata_anomaly",
    "not_retrieved_in_queried_source",
    "not_present_in_supplied_candidate_snapshot",
]

STRUCTURAL_NORM_REASONS = {
    "time_window_excludes_reference", "reference_source_not_queried",
    "field_restriction_too_narrow", "synonym_or_term_not_covered",
    "result_limit_or_pagination_cutoff",
}

UK_US_PAIRS = [
    ("tumour", "tumor"), ("tumours", "tumors"), ("oesophageal", "esophageal"),
    ("oesophagus", "esophagus"), ("randomised", "randomized"), ("randomise", "randomize"),
    ("randomisation", "randomization"), ("centre", "center"), ("centres", "centers"),
    ("paediatric", "pediatric"), ("paediatrics", "pediatrics"), ("haematology", "hematology"),
    ("haemorrhage", "hemorrhage"), ("ischaemia", "ischemia"), ("anaemia", "anemia"),
    ("oedema", "edema"), ("colour", "color"), ("behaviour", "behavior"),
    ("modelling", "modeling"), ("labelled", "labeled"), ("analyse", "analyze"),
    ("analysed", "analyzed"), ("optimisation", "optimization"), ("localisation", "localization"),
]

FINDING_TYPES = {
    "fact_error": "事实错误",
    "insufficient_evidence": "证据不足",
    "norm_issue": "规范问题",
    "suggestion": "建议",
}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


def _window_year(value: Any) -> str:
    m = re.search(r"(?:18|19|20|21)\d{2}", C.as_text(value))
    return m.group(0) if m else ""


def _norm_id(v: Any) -> str:
    s = C.as_text(v).strip().casefold()
    s = re.sub(r"^pmid:\s*", "", s)
    return C.normalize_doi(s)


def _id_set(values: list[Any]) -> set[str]:
    return {_norm_id(v) for v in values if _norm_id(v)}


def load_term_groups(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Read caller-supplied synonym/term tables (never invent domain translations)."""
    groups: list[dict[str, Any]] = []
    containers = I.container_chain(spec)

    def add_group(cid: str, terms: list[Any], source_label: str) -> None:
        clean: list[str] = []
        seen = set()
        for t in terms:
            s = C.as_text(t).strip() if not isinstance(t, dict) else C.as_text(C.first(t, "term", "label", "name", "value")).strip()
            if s and s.casefold() not in seen and len(s) <= 120:
                seen.add(s.casefold())
                clean.append(s)
        if len(clean) >= 2:
            groups.append({"concept_id": cid, "terms": clean, "source": source_label})

    for cont in containers:
        for key in ("synonyms", "term_synonyms", "synonym_map"):
            val = cont.get(key)
            if isinstance(val, dict):
                for k, v in val.items():
                    vals = v if isinstance(v, list) else ([v] if isinstance(v, str) else [])
                    add_group(str(k), [k] + list(vals), f"{key}")
            elif isinstance(val, list):
                for i, item in enumerate(val):
                    if isinstance(item, dict):
                        cid = C.as_text(C.first(item, "concept", "id", "label", "name") or f"syn-{i + 1}")
                        vals = C.first(item, "terms", "synonyms", "values") or []
                        base = C.first(item, "term", "canonical")
                        add_group(cid, ([base] if base else []) + list(vals), f"{key}")
        for key in ("concepts", "term_table", "terminology", "concept_map", "search_terms"):
            val = cont.get(key)
            if isinstance(val, dict):
                for k, v in val.items():
                    if isinstance(v, list):
                        add_group(str(k), v, f"{key}")
                    elif isinstance(v, dict):
                        sub = []
                        for vk, vv in v.items():
                            if isinstance(vv, list):
                                sub.extend(vv)
                            elif isinstance(vv, str):
                                sub.append(vv)
                        add_group(str(k), [str(k)] + sub, f"{key}")
            elif isinstance(val, list):
                for i, item in enumerate(val):
                    if not isinstance(item, dict):
                        continue
                    cid = C.as_text(C.first(item, "id", "concept_id", "concept", "label", "name") or f"concept-{i + 1}")
                    vals = C.first(item, "terms", "synonyms", "translations", "values", "language_terms")
                    terms: list[Any] = []
                    if isinstance(vals, dict):
                        for sub in vals.values():
                            if isinstance(sub, list):
                                terms.extend(sub)
                            elif isinstance(sub, str):
                                terms.append(sub)
                    elif isinstance(vals, list):
                        for x in vals:
                            if isinstance(x, dict):
                                t = C.first(x, "term", "text", "value", "label", "name")
                                if t:
                                    terms.append(t)
                            elif x:
                                terms.append(x)
                    elif isinstance(vals, str):
                        terms.append(vals)
                    orig = C.first(item, "original", "canonical", "term")
                    if orig and isinstance(orig, str):
                        terms.insert(0, orig)
                    add_group(cid, terms, f"{key}")
        if groups:
            break
    # Deduplicate identical term sets and annotate research-question scope.
    rq_raw = spec.get("research_question") or spec.get("question") or spec.get("topic") or ""
    rq_text = C.as_text(rq_raw) if isinstance(rq_raw, str) else CI_json(rq_raw)
    out, seen_sets = [], set()
    for g in groups:
        sig = tuple(sorted(t.casefold() for t in g["terms"]))
        if sig in seen_sets:
            continue
        seen_sets.add(sig)
        g["in_research_scope"] = True if not rq_text else bool(_terms_in_text(g["terms"], rq_text, limit=1)[0])
        out.append(g)
    return out


def CI_json(v: Any) -> str:
    import json
    try:
        return json.dumps(v, ensure_ascii=False)
    except (TypeError, ValueError):
        return C.as_text(v)


def _terms_in_text(terms: list[str], text: str, limit: int = 6) -> tuple[list[str], list[dict[str, Any]]]:
    present, ev = [], []
    for t in terms:
        spans = C.term_occurrences(text, t, limit=2)
        if spans:
            present.append(t)
            for s, e in spans[:1]:
                ev.append({"term": t, "quote": text[s:e], "start": s, "end": e})
                if len(ev) >= limit:
                    break
        if len(ev) >= limit:
            break
    return present, ev


def _abstract_units_text_and_quotes(doc_norm: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    units = [u for u in doc_norm["units"] if u["field"].startswith("abstract")]
    text = "\n".join(u["text"] for u in units)
    return text, units


def _title_units_text(doc_norm: dict[str, Any]) -> str:
    return "\n".join(u["text"] for u in doc_norm["units"] if u["field"] in ("title", "article-title", "articleTitle")) or doc_norm.get("title", "")


def _is_title_only_fields(fields: list[str]) -> bool:
    if not fields:
        return False
    for f in fields:
        fl = C.as_text(f).casefold()
        if any(tok in fl for tok in ("abstract", "tiab", "all", "text", "kw", "topic", "any")):
            return False
        if not any(tok in fl for tok in ("title", "ti", "题名", "标题")):
            return False
    return True


def _query_content_terms(expression: str) -> list[str]:
    q = re.sub(r"\b(?:AND|OR|NOT)\b", " ", expression or "", flags=re.I)
    q = re.sub(r"\[(?:[^\]]*)\]", " ", q)
    q = re.sub(r"\b(?:title|ti|ab|tiab|doi|pmid|tw|mh)\s*[:=]\s*", " ", q, flags=re.I)
    q = re.sub(r"(?:18|19|20|21)\d{2}[-/:]\S*", " ", q)
    return [t for t in C.text_terms(q) if len(t) >= 4]


def _source_matches(a: str, b: str) -> bool:
    ca, cb = I.canonical_source_name(a).casefold(), I.canonical_source_name(b).casefold()
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    # PubMed and MEDLINE treated together only when both refer to MEDLINE/PubMed.
    return {ca, cb} <= {"pubmed", "medline"}


def build_miss_analysis(ref_norm: dict[str, Any], entry: dict[str, Any], queries: list[dict[str, Any]],
                        term_groups: list[dict[str, Any]], pool_docs: list[dict[str, Any]] | None = None,
                        spec_research_hint: str = "", local_import_evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """Produce attempted_queries (per query) and compact aggregated reasons per reason_code.

    pool_docs: candidate-pool records for the same work (used only when reference's own
    abstract is absent, with slices pointing to the real candidate doc units).
    """
    pool_docs = pool_docs or []
    checks: list[dict[str, Any]] = []
    title_terms = [t for t in C.text_terms(ref_norm["title"]) if len(t) >= 4]
    ref_dois = {C.normalize_doi(ref_norm["doi"])} - {""}
    ref_pmids = {C.normalize_pmid(ref_norm["pmid"])} - {""}
    ref_ids_norm = _id_set(list(ref_norm.get("identifiers") or []) + [ref_norm.get("doc_id"), entry["ref_id"]]) | ref_dois | ref_pmids

    ref_source_raw = ref_norm.get("reference_source")
    ref_source = I.canonical_source_name(ref_source_raw) if ref_source_raw else ""
    baseline_queries = [q for q in queries if not q["supplementary"]]
    supp_queries = [q for q in queries if q["supplementary"]]

    ref_abstract_text, ref_abs_units = _abstract_units_text_and_quotes(ref_norm)
    ref_title_text = _title_units_text(ref_norm)
    evidence_doc_for_abstract = ref_norm if ref_abstract_text.strip() else (pool_docs[0] if pool_docs else ref_norm)
    abs_origin_label = "reference_record_field" if ref_abstract_text.strip() else "supplied_candidate_pool_record_field"
    if not ref_abstract_text.strip() and pool_docs:
        ref_abstract_text, _ = _abstract_units_text_and_quotes(pool_docs[0])
    if not ref_title_text.strip() and pool_docs:
        ref_title_text = _title_units_text(pool_docs[0])

    # Per-query checks (schema compatible with original coverage_matrix.attempted_queries).
    for q in queries:
        expression = C.as_text(q["query"])
        normalized_expr = expression.casefold()
        present = [t for t in title_terms if t in normalized_expr]
        missing = [t for t in title_terms if t not in normalized_expr]
        ret_norm = _id_set(q["returned_ids"])
        returned_ref_id = bool(ref_ids_norm & ret_norm) if q["has_returned_ids"] else False
        yr = ref_norm["year"]
        start, end = _window_year(q["date_from"]), _window_year(q["date_to"])
        win_excl = bool(yr and ((start and yr < start) or (end and yr > end)))
        checks.append({
            "query_id": q["query_id"], "query": expression or None, "source": q["source"],
            "fields": q["fields"], "date_from": q["date_from"], "date_to": q["date_to"],
            "supplementary": q["supplementary"],
            "title_terms_present": present, "title_terms_absent": missing,
            "returned_reference_identifier": returned_ref_id,
            "window_excludes_reference": win_excl,
            "has_returned_ids": q["has_returned_ids"],
        })

    if entry["covered"]:
        return {"attempted_queries": [{k: q[k] for k in ("query_id", "query", "source", "fields", "returned_ids")}
                                      for q in queries], "miss_analysis": None}

    # Aggregate reason buckets keyed by reason_code (at most one dict per code per reference).
    buckets: dict[str, dict[str, Any]] = {}
    if local_import_evidence is not None:
        buckets["record_not_imported_locally"] = {
            "reason_code": "record_not_imported_locally",
            "category_zh": REASON_CATEGORY_ZH["record_not_imported_locally"],
            "certainty": "verified_from_organizer_local_import_state",
            "summary": "给定材料中存在可匹配该参考的本地记录，但 organizer-local 导入状态为未导入/待导入/导入失败，尚未进入本地可用检索快照",
            "query_ids": [], "source": None, "fields": None,
            "evidence_list": [local_import_evidence],
            "action": "完成 organizer-local 本地增量导入并更新本地索引后重跑覆盖测量；不要将未导入误判为远程数据库未收录",
        }

    def put(code: str, certainty: str, summary: str, evidence: Any, action: str,
            query_ids: list[str] | None = None, source: Any = None, fields: list[str] | None = None) -> None:
        if code in buckets:
            b = buckets[code]
            for qid in query_ids or []:
                if qid not in b["query_ids"]:
                    b["query_ids"].append(qid)
            b["evidence_list"].append(evidence) if evidence and evidence not in b["evidence_list"] else None
            return
        buckets[code] = {
            "reason_code": code, "category_zh": REASON_CATEGORY_ZH.get(code, code),
            "certainty": certainty, "summary": summary,
            "query_ids": list(query_ids or []), "source": source, "fields": fields,
            "evidence_list": ([evidence] if evidence is not None else []),
            "action": action,
        }

    year = ref_norm["year"]
    pending_match = entry["status"] == "awaiting_adjudication"

    # A. Queries whose declared returned_ids already contain the reference identifier.
    id_hit_queries = [q for q in queries if q["has_returned_ids"] and ref_ids_norm & _id_set(q["returned_ids"])]
    if id_hit_queries and not pending_match:
        # Determine whether those returned IDs map to any candidate record or are absent from local export.
        put("returned_id_not_in_local_export", "verified_from_declared_returned_ids",
            "查询声明返回了该参考的标识，但最终候选记录未能匹配到该参考（可能本地导出缺记录或返回记录元数据异常）",
            {"matched_query_ids": [q["query_id"] for q in id_hit_queries],
             "reference_identifiers": sorted(ref_dois | ref_pmids)},
            "核对这些 query_id 的原始返回记录是否完整导出到本地候选集；若导出缺失则补齐记录而非改写检索式",
            query_ids=[q["query_id"] for q in id_hit_queries])

    # B. Baseline window exclusions (and separately list supplementary exclusions).
    win_q = []
    for q in baseline_queries:
        start, end = _window_year(q["date_from"]), _window_year(q["date_to"])
        if year and ((start and year < start) or (end and year > end)):
            win_q.append(q)
    if win_q and not pending_match:
        put("time_window_excludes_reference", "verified_from_declared_protocol",
            f"基线查询时间窗排除了参考年份 {year}",
            {"reference_year": year,
             "windows": [{"query_id": q["query_id"], "date_from": q["date_from"], "date_to": q["date_to"],
                          "window_origin": q.get("window_origin")} for q in win_q[:10]]},
            f"将补检时间窗扩展至覆盖 {year} 年（例如 {year}-01-01 起）后重跑并统计新增覆盖 ref_id",
            query_ids=[q["query_id"] for q in win_q],
            source=win_q[0]["source"], fields=win_q[0]["fields"])
        b = buckets["time_window_excludes_reference"]
        b["date_from"] = win_q[0]["date_from"]
        b["date_to"] = win_q[0]["date_to"]
        b["reference_year"] = year

    # C. Source never queried (baseline vs supplementary distinguished).
    if ref_source:
        base_queried_sources = sorted({C.as_text(q["source"]) for q in baseline_queries if q["source"]})
        base_match = any(_source_matches(ref_source, q["source"] or "") for q in baseline_queries if q["source"])
        supp_match = any(_source_matches(ref_source, q["source"] or "") for q in supp_queries if q["source"])
        if not base_match and not pending_match:
            if supp_match:
                put("reference_source_not_queried", "verified_from_declared_protocol",
                    f"基线未检索参考来源 '{ref_source_raw}'（后续补充轮已检索该来源但未在基线覆盖）",
                    {"expected_source": ref_source_raw, "baseline_queried_sources": base_queried_sources,
                       "queried_in_supplementary": True},
                    f"保留来源 '{ref_source_raw}' 的补检记录并与基线分开报告边际增益",
                    query_ids=[q["query_id"] for q in supp_queries if _source_matches(ref_source, q["source"] or "")])
            else:
                put("reference_source_not_queried", "verified_from_declared_protocol",
                    f"声明查询来源未覆盖参考来源 '{ref_source_raw}'（仅说明未检索该源，不推断该库未收录）",
                    {"expected_source": ref_source_raw, "baseline_queried_sources": base_queried_sources,
                       "queried_in_supplementary": False},
                    f"在未检索的来源 '{ref_source_raw}' 执行定向补检（DOI/题名探针），或明确记录该库未接入/未授权",
                    query_ids=[], source=None, fields=None)
            b = buckets["reference_source_not_queried"]
            b["queried_in_supplementary"] = supp_match

    # D. Pagination / declared result cap.
    trunc_q = []
    for q in baseline_queries:
        cnt = q.get("result_count_declared")
        try:
            n_cnt = int(cnt)
        except (TypeError, ValueError):
            continue
        if q["has_returned_ids"] and n_cnt > len(q["returned_ids"]) and n_cnt > 0:
            trunc_q.append((q, n_cnt))
    if trunc_q and not pending_match:
        put("result_limit_or_pagination_cutoff", "verified_from_declared_protocol",
            "查询声明命中总数大于已导出的 returned_ids 数量，存在结果截断或分页未导全",
            [{"query_id": q["query_id"], "result_count_declared": n, "exported_returned_ids": len(q["returned_ids"])} for q, n in trunc_q],
            "按 offset/cursor 分页导出完整返回集或提高导出上限，不要用换同义词代替翻页",
            query_ids=[q["query_id"] for q, _ in trunc_q], fields=trunc_q[0][0]["fields"])

    # E. Field restriction too narrow (verified from supplied reference abstract + declared Title-only fields).
    field_q = []
    field_ev = []
    if ref_abstract_text and not pending_match:
        q_terms_all = _query_content_terms(" ".join(C.as_text(q["query"]) for q in baseline_queries))
        # Also include terms from supplied term groups linked to the query.
        for g in term_groups:
            g_in_query, _ = _terms_in_text(g["terms"], " ".join(C.as_text(q["query"]) for q in baseline_queries))
            if g_in_query:
                q_terms_all.extend(t for t in g["terms"] if len(t) >= 2)
        q_terms_all = list(dict.fromkeys(q_terms_all))
        for q in baseline_queries:
            if not _is_title_only_fields(q["fields"]):
                continue
            in_abs, _ = _terms_in_text(q_terms_all, ref_abstract_text)
            in_title, _ = _terms_in_text(q_terms_all, ref_title_text)
            only_abs = [t for t in in_abs if t not in in_title]
            if only_abs:
                # Evidence slices from reference or matched candidate-pool abstract units.
                evs = C.evidence_for(evidence_doc_for_abstract, only_abs, limit=3)
                for ev_item in evs:
                    ev_item["abstract_origin"] = abs_origin_label
                field_q.append(q)
                field_ev.append({"query_id": q["query_id"], "fields": q["fields"],
                                 "abstract_only_matched_terms": only_abs, "source_slices": evs})
    if field_q:
        put("field_restriction_too_narrow", "verified_from_supplied_reference_fields_and_declared_fields",
            "查询字段仅限题名，而参考的相关判别词出现在其摘要中",
            field_ev,
            "将字段限制从 Title 放宽到 Title/Abstract（并保留同义词 OR 组）后执行补检",
            query_ids=[q["query_id"] for q in field_q], fields=field_q[0]["fields"])

    # F. Synonym / terminology coverage from supplied term table.
    if term_groups and not pending_match:
        syn_hits = []
        query_all_text = " ".join(C.as_text(q["query"]) for q in baseline_queries)
        rq_text = C.as_text(spec_research_hint)
        title_only_any = any(_is_title_only_fields(q["fields"]) for q in baseline_queries)
        for g in term_groups:
            in_query_terms, _ = _terms_in_text(g["terms"], query_all_text)
            if not in_query_terms and not g.get("in_research_scope", True):
                continue
            in_ref_terms = []
            for t in g["terms"]:
                spans = C.term_occurrences(ref_title_text, t, limit=1) or C.term_occurrences(ref_abstract_text, t, limit=1)
                if spans:
                    in_ref_terms.append(t)
            if not in_ref_terms:
                continue
            # Reference must use group wording absent from query AND lack the query branch's exact term(s) for this concept.
            ref_only_terms = [t for t in in_ref_terms if t not in in_query_terms and not C.term_occurrences(query_all_text, t)]
            ref_uses_query_branch_term = any(C.term_occurrences(ref_title_text + "\n" + ref_abstract_text, qt, limit=1) for qt in in_query_terms)
            if ref_only_terms and not ref_uses_query_branch_term and (in_query_terms or g.get("in_research_scope", True)):
                syn_hits.append({"concept_id": g["concept_id"],
                                 "query_branch_terms_used": in_query_terms,
                                 "reference_synonyms_present": ref_only_terms,
                                 "reference_terms_present_all": in_ref_terms,
                                 "missing_synonym_options": ref_only_terms,
                                 "term_table_source": g["source"],
                                 "evidence_record_origin": abs_origin_label,
                                 "reference_evidence_slices": C.evidence_for(evidence_doc_for_abstract, ref_only_terms, limit=3),
                                 "also_restricted_by_title_only_field": bool(title_only_any and
                                     not any(C.term_occurrences(ref_title_text, t) for t in ref_only_terms))})
        if syn_hits:
            # Only flag when reference is also absent from returned_ids of matching-term queries (already uncovered here).
            put("synonym_or_term_not_covered", "verified_against_supplied_term_table",
                "参考使用了术语表中的同义表达，而基线查询该概念分支使用的词形未在参考文本出现（同义表达未覆盖）",
                syn_hits,
                "把缺失的同义表达以 OR 组并入对应概念分支后补检，并核对新增覆盖的 ref_id",
                query_ids=[q["query_id"] for q in baseline_queries][:10])

    # G. Spelling variants / script clues (lexical clue only, never unique cause).
    variant_ev = []
    if not pending_match:
        expr_lower = " ".join(C.as_text(q["query"]) for q in queries).casefold()
        ref_text_low = (ref_title_text + "\n" + ref_abstract_text).casefold()
        for a, b in UK_US_PAIRS:
            if a in expr_lower and b in ref_text_low and a not in ref_text_low:
                variant_ev.append({"query_form": a, "reference_form": b, "type": "uk_us_spelling_variant"})
            elif b in expr_lower and a in ref_text_low and b not in ref_text_low:
                variant_ev.append({"query_form": b, "reference_form": a, "type": "uk_us_spelling_variant"})
        ref_has_cjk = bool(C.CJK_RE.search(ref_title_text))
        expr_has_cjk = bool(C.CJK_RE.search(" ".join(C.as_text(q["query"]) for q in baseline_queries)))
        if ref_has_cjk and baseline_queries and not expr_has_cjk:
            variant_ev.append({"type": "script_language_gap_clue", "reference_script": "CJK", "query_script": "non-CJK",
                               "note": "参考题名为中文而查询无中文词；未提供术语对照表时仅作线索"})
        elif (not ref_has_cjk) and ref_title_text and any(C.CJK_RE.search(C.as_text(q["query"])) for q in baseline_queries) \
                and not any(C.LATIN_RE.search(C.as_text(q["query"])) for q in baseline_queries):
            variant_ev.append({"type": "script_language_gap_clue", "reference_script": "Latin", "query_script": "CJK-only"})
    if variant_ev:
        put("language_or_spelling_variant_clue", "lexical_clue_not_sole_cause",
            "查询与参考在拼写变体或文字语种上存在差异（仅词面线索，非唯一因果）",
            variant_ev[:8],
            "核对术语表/受控词表是否同时包含变体拼写或对应语种词形，再以本地新增 ref_id 验证",
            query_ids=[q["query_id"] for q in baseline_queries][:10])

    # H. Lexical discriminator clue (original reason code and certainty retained for bench compatibility).
    lex_qids = [c["query_id"] for c in checks if c["title_terms_present"] == [] and c["query"]]
    if title_terms and lex_qids and not pending_match:
        all_absent = [t for t in title_terms if all(t in [x for x in c["title_terms_absent"]] for c in checks if c["query_id"] in lex_qids)]
        put("query_lacks_reference_title_discriminators", "lexical_clue_not_sole_cause",
            "部分查询式不含参考题名的判别词（词面线索而非唯一因果）",
            {"required_title_terms_considered": title_terms, "absent_terms": all_absent,
             "queries_with_no_shared_title_terms": lex_qids[:12]},
            "核对是否需要加入参考中的判别词或同义词分支；不要凭词面差异断言数据库未收录",
            query_ids=lex_qids[:12])
        # Top-level evidence key expected by original bench/schema: expose required_title_terms_considered & absent_terms directly.
        buckets["query_lacks_reference_title_discriminators"]["evidence"] = {
            "required_title_terms_considered": title_terms, "absent_terms": all_absent}

    # I. Identifier anomaly on reference record itself.
    if not pending_match:
        raw_ref = ref_norm.get("original") if isinstance(ref_norm.get("original"), dict) else {}
        declared_doi = C.first(raw_ref, "doi", "DOI")
        anomalies = []
        if declared_doi and not ref_dois:
            anomalies.append("declared DOI failed normalization")
        elif declared_doi and ref_dois and not C.looks_like_doi(list(ref_dois)[0]):
            anomalies.append("DOI format does not match 10.<registrant>/<suffix>")
        if not ref_dois and not ref_pmids and not ref_norm.get("work_id"):
            anomalies.append("reference has no DOI/PMID/work_id; identifier matching unavailable")
        if anomalies:
            put("record_identifier_or_metadata_anomaly", "verified_from_reference_record",
                "参考记录自身缺少可用唯一标识或标识格式异常，限制了标识符精确匹配",
                anomalies,
                "回查参考来源补全 DOI/PMID 并保留原始字符串与修正依据",
                query_ids=[])

    # J. Queried source/window covers reference, yet reference not in returned_ids -> indexing/ranking unconfirmed.
    if not pending_match:
        covering_queries = []
        for q in baseline_queries:
            start, end = _window_year(q["date_from"]), _window_year(q["date_to"])
            win_ok = not (year and ((start and year < start) or (end and year > end)))
            src_ok = (not ref_source) or any(_source_matches(ref_source, qq["source"] or "") for qq in [q])
            term_overlap = bool(C.text_terms(C.as_text(q["query"])) and
                                set(t for t in C.text_terms(C.as_text(q["query"])) if len(t) >= 4) &
                                set(t for t in C.text_terms(ref_title_text + " " + ref_abstract_text) if len(t) >= 4))
            if win_ok and src_ok and (term_overlap or not ref_source) and q["has_returned_ids"]:
                covering_queries.append(q)
        if covering_queries:
            put("not_retrieved_in_queried_source", "verified_absence_in_returned_ids_cause_unconfirmed",
                "参考年份在时间窗内、来源已检索且查询词与参考有重叠，但其标识未出现在声明的 returned_ids 中（收录/排序/布尔限制待查）",
                {"queries": [{"query_id": q["query_id"], "source": q["source"], "fields": q["fields"],
                              "returned_count": len(q["returned_ids"])} for q in covering_queries[:8]]},
                "对该来源做参考 DOI/PMID 精确探针核对是否收录；若精确探针命中，则原查询式布尔/字段/排序是漏检原因",
                query_ids=[q["query_id"] for q in covering_queries[:8]])

    # Order reason buckets deterministically by priority.
    ordered_reasons: list[dict[str, Any]] = []
    for code in REASON_PRIORITY:
        if code not in buckets:
            continue
        b = buckets[code]
        item = {
            "reason_code": code, "category_zh": b["category_zh"], "certainty": b["certainty"],
            "summary": b["summary"], "query_ids": b["query_ids"],
            "query_id": b["query_ids"][0] if b["query_ids"] else None,
            "source": b["source"], "fields": b["fields"],
            "evidence": b.get("evidence") if b.get("evidence") is not None else (b["evidence_list"][0] if len(b["evidence_list"]) == 1 else b["evidence_list"]),
            "action": b["action"],
        }
        if code == "time_window_excludes_reference":
            for k in ("date_from", "date_to", "reference_year"):
                if k in b:
                    item[k] = b[k]
            item["evidence"] = {"reference_year": b.get("reference_year", year),
                                "date_from": b.get("date_from"), "date_to": b.get("date_to"),
                                "query_ids": b["query_ids"]}
        if code == "reference_source_not_queried" and b["evidence_list"]:
            ev0 = b["evidence_list"][0]
            item["expected_source"] = ev0.get("expected_source")
            item["queried_in_supplementary"] = ev0.get("queried_in_supplementary")
        ordered_reasons.append(item)

    if pending_match:
        primary = "match_requires_manual_adjudication"
    elif ordered_reasons:
        primary = ordered_reasons[0]["reason_code"]
    else:
        primary = "not_present_in_supplied_candidate_snapshot"

    absence_reason = [] if pending_match else [{
        "reason_code": "not_present_in_supplied_candidate_snapshot",
        "category_zh": REASON_CATEGORY_ZH["not_present_in_supplied_candidate_snapshot"],
        "certainty": "verified_for_supplied_snapshot",
        "query_ids": [], "query_id": None, "source": None, "fields": None,
        "evidence": "No final candidate satisfied the declared identifier/title+corroboration/manual rule.",
        "summary": "最终给定本地候选集中没有满足声明命中规则的记录。",
        "action": "Search a new source or add validated terms; absence here says nothing about global relevance.",
    }]

    full_reasons = ordered_reasons + absence_reason
    if pending_match:
        full_reasons.append({
            "reason_code": "match_requires_manual_adjudication",
            "category_zh": REASON_CATEGORY_ZH["match_requires_manual_adjudication"],
            "certainty": "candidate_exists_but_identity_unresolved",
            "query_ids": [], "query_id": None, "source": None, "fields": None,
            "candidate": entry["match"],
            "evidence": entry["match"],
            "summary": "存在近似题名候选但缺作者/年份佐证，不能自动算命中或确定漏检。",
            "action": "Confirm or reject the candidate; neither coverage nor exclusion is inferred automatically.",
        })

    unavailable = bool(ref_norm["retracted"]) or C.as_text(ref_norm["availability"]).lower() in {
        "unavailable", "restricted", "paywalled", "no_full_text", "retracted",
    }
    category_codes = list(dict.fromkeys([r["reason_code"] for r in full_reasons]))
    primary_zh = REASON_CATEGORY_ZH.get(primary, primary)
    attempted_for_entry = []
    for q in queries:
        attempted_for_entry.append({
            "query_id": q["query_id"], "query": q["query"], "source": q["source"],
            "fields": q["fields"], "date_from": q["date_from"], "date_to": q["date_to"],
            "supplementary": q["supplementary"],
            "has_returned_ids": q["has_returned_ids"],
            "returned_ids_count": len(q["returned_ids"]) if q["has_returned_ids"] else None,
            "returned_reference_identifier": next((c["returned_reference_identifier"] for c in checks if c["query_id"] == q["query_id"]), False),
        })
    return {
        "attempted_queries": attempted_for_entry,
        "miss_analysis": {
            "primary_reason": primary, "primary_category_zh": primary_zh,
            "reason_codes": category_codes, "reasons": full_reasons,
            "record_availability": ref_norm["availability"], "retracted": ref_norm["retracted"],
            "unavailable_record_kept_in_denominator": unavailable,
            "note": "A miss is not a judgement of irrelevance. Verified query-window/source/field facts are separated from lexical clues.",
        },
    }


def summarize_miss_classification(ledger: list[dict[str, Any]], before_covered: Any) -> dict[str, Any]:
    if isinstance(before_covered, (set, frozenset)):
        before_cov = set(before_covered)
    elif isinstance(before_covered, list) and (not before_covered or isinstance(before_covered[0], str)):
        before_cov = set(before_covered)
    else:
        before_cov = {r["ref_id"] for r in (before_covered or []) if isinstance(r, dict) and r.get("covered")}
    after_covered_ids = {r["ref_id"] for r in ledger if r.get("covered")}
    after_unresolved = [r for r in ledger if not r["covered"]]
    by_cat: dict[str, dict[str, Any]] = {}
    for row in after_unresolved:
        ma = row.get("miss_analysis") or {}
        codes = [r["reason_code"] for r in ma.get("reasons", []) if r["reason_code"] != "not_present_in_supplied_candidate_snapshot"]
        if not codes:
            codes = [ma.get("primary_reason") or "not_present_in_supplied_candidate_snapshot"]
        for code in dict.fromkeys(codes):
            b = by_cat.setdefault(code, {
                "reason_code": code, "category_zh": REASON_CATEGORY_ZH.get(code, code),
                "ref_ids": [], "reference_count": 0, "certainties": [],
            })
            if row["ref_id"] not in b["ref_ids"]:
                b["ref_ids"].append(row["ref_id"])
        # Primary category assignment so primary_category_counts sum to unresolved total.
    primary_counts: dict[str, int] = {}
    for row in after_unresolved:
        ma = row.get("miss_analysis") or {}
        code = ma.get("primary_reason") or "not_present_in_supplied_candidate_snapshot"
        primary_counts[code] = primary_counts.get(code, 0) + 1
    for code, b in by_cat.items():
        b["ref_ids"] = sorted(b["ref_ids"])
        b["reference_count"] = len(b["ref_ids"])
        b["is_primary_for_count"] = primary_counts.get(code, 0)
        # Merge certainty values from matching reason entries.
        cert_set = set()
        for row in after_unresolved:
            for r in (row.get("miss_analysis") or {}).get("reasons", []):
                if r["reason_code"] == code and row["ref_id"] in b["ref_ids"]:
                    cert_set.add(r.get("certainty"))
        b["certainties"] = sorted(c for c in cert_set if c)
    ordered_cats = sorted(by_cat.values(), key=lambda x: (-x["is_primary_for_count"], x["reason_code"]))
    unmatched_ids = sorted(r["ref_id"] for r in after_unresolved if r.get("status") == "missed")
    pending_ids = sorted(r["ref_id"] for r in after_unresolved if r.get("status") == "awaiting_adjudication")
    return {
        "unresolved_total": len(after_unresolved),
        "unmatched_missed_count": len(unmatched_ids), "unmatched_missed_ref_ids": unmatched_ids,
        "awaiting_adjudication_count": len(pending_ids), "awaiting_adjudication_ref_ids": pending_ids,
        "newly_covered_since_baseline_count": len(after_covered_ids - before_cov),
        "primary_category_counts": {k: primary_counts[k] for k in sorted(primary_counts)},
        "categories": ordered_cats,
        "closure_check": len(unmatched_ids) + len(pending_ids) == len(after_unresolved),
        "note": "categories[].reference_count 允许跨类重叠（一篇漏检可同时受时间窗与字段限制影响）；primary_category_counts 按主归因互斥求和等于 unresolved_total。",
    }


# ------------------------- Reference graph -------------------------

def build_reference_graph_context(spec: dict[str, Any], refs: list[dict[str, Any]],
                                  docs: list[dict[str, Any]], clusters: list[dict[str, Any]],
                                  ledger: list[dict[str, Any]]) -> dict[str, Any]:
    """Parse supplied reference graph / Crossref reference arrays into verified links to ref set."""
    doi_to_ref: dict[str, str] = {}
    pmid_to_ref: dict[str, str] = {}
    title_to_ref: dict[str, str] = {}
    id_to_ref: dict[str, str] = {}
    for r in refs:
        if r.get("doi"):
            doi_to_ref[r["doi"]] = r["ref_id"]
        if r.get("pmid"):
            pmid_to_ref[C.normalize_pmid(r["pmid"])] = r["ref_id"]
        if r.get("normalized_title"):
            title_to_ref[r["normalized_title"]] = r["ref_id"]
        id_to_ref[r["ref_id"].casefold()] = r["ref_id"]
        id_to_ref[r["doc_id"].casefold()] = r["ref_id"]

    edges: list[dict[str, Any]] = []
    seen_edges = set()

    def add_edge(src_key: str, src_kind: str, dst_ref_id: str | None, dst_raw: Any, evidence_loc: dict[str, Any]) -> None:
        sig = (src_key, dst_ref_id or C.fingerprint(dst_raw)[:12], src_kind, evidence_loc.get("field", ""), evidence_loc.get("index", -1))
        if sig in seen_edges:
            return
        seen_edges.add(sig)
        edges.append({"from": src_key, "from_type": src_kind, "to_ref_id": dst_ref_id,
                      "to_raw": dst_raw if dst_ref_id is None else None, "evidence_locator": evidence_loc})

    # 1. Explicit reference_graph nodes/edges.
    rg = spec.get("reference_graph")
    graph_nodes_count = 0
    graph_declared_edges = 0
    if isinstance(rg, dict):
        nodes = rg.get("nodes")
        if isinstance(nodes, list):
            graph_nodes_count = len(nodes)
        raw_edges = rg.get("edges") or rg.get("links") or []
        if isinstance(raw_edges, dict):
            tmp = []
            for k, vs in raw_edges.items():
                for v in (vs if isinstance(vs, list) else [vs]):
                    tmp.append({"from": k, "to": v})
            raw_edges = tmp
        if isinstance(raw_edges, list):
            graph_declared_edges = len(raw_edges)
            for ei, e in enumerate(raw_edges):
                if isinstance(e, dict):
                    s = C.as_text(C.first(e, "from", "source", "citing", "src", "citing_id"))
                    t = C.first(e, "to", "target", "cited", "dst", "cited_id")
                elif isinstance(e, (list, tuple)) and len(e) >= 2:
                    s, t = C.as_text(e[0]), e[1]
                else:
                    continue
                t_doi = C.normalize_doi(t.get("DOI") if isinstance(t, dict) else t if C.looks_like_doi(t) else "")
                t_norm = C.as_text(t).strip().casefold()
                dst_ref = doi_to_ref.get(t_doi) or id_to_ref.get(t_norm)
                if dst_ref is None and t_norm:
                    dst_ref = id_to_ref.get(t_norm)
                add_edge(s or "unknown", "reference_graph_edge", dst_ref, C.as_text(t)[:120],
                         {"field": "reference_graph.edges", "index": ei})
    elif isinstance(rg, list):
        graph_declared_edges = len(rg)
        for ei, e in enumerate(rg):
            if isinstance(e, dict):
                s = C.as_text(C.first(e, "from", "source", "citing", "citing_id"))
                t = C.as_text(C.first(e, "to", "target", "cited", "cited_id"))
                dst_ref = doi_to_ref.get(C.normalize_doi(t)) or id_to_ref.get(t.strip().casefold())
                add_edge(s, "reference_graph_edge", dst_ref, t, {"field": "reference_graph", "index": ei})

    # 2. Per-document Crossref/EuropePMC reference arrays in supplied candidates and refs.
    scanned_docs = 0
    for d in docs:
        orig = d.get("original") if isinstance(d.get("original"), dict) else {}
        ref_list = orig.get("reference") or orig.get("references") or orig.get("cited_references")
        if isinstance(ref_list, dict):
            ref_list = ref_list.get("reference") or ref_list.get("references") or []
        if not isinstance(ref_list, list):
            continue
        scanned_docs += 1
        for ri, item in enumerate(ref_list):
            dst_ref = None
            label = ""
            if isinstance(item, dict):
                d_doi = C.normalize_doi(C.first(item, "DOI", "doi"))
                d_pmid = C.normalize_pmid(C.first(item, "PMID", "pmid"))
                d_title = C.normalize_title(C.first(item, "article-title", "title", "articleTitle"))
                d_id = C.as_text(C.first(item, "key", "id", "ref_id")).strip()
                dst_ref = (doi_to_ref.get(d_doi) or pmid_to_ref.get(d_pmid) or
                           title_to_ref.get(d_title) or id_to_ref.get(d_id.casefold()))
                label = C.as_text(C.first(item, "article-title", "title", "DOI", "doi"))[:120]
            elif isinstance(item, str):
                t_doi = C.normalize_doi(item) if C.looks_like_doi(item) else ""
                dst_ref = doi_to_ref.get(t_doi)
                label = item[:120]
            if dst_ref is not None:
                add_edge(d["doc_id"], "candidate_reference_list", dst_ref, label,
                         {"document_id": d["doc_id"], "field": "reference", "index": ri})

    by_ref: dict[str, list[dict[str, Any]]] = {r["ref_id"]: [] for r in refs}
    doc_to_cluster = {v["doc_id"]: c["cluster_id"] for c in clusters for v in c["views"]}
    for e in edges:
        dst = e.get("to_ref_id")
        if dst and dst in by_ref:
            citing_cluster = doc_to_cluster.get(e["from"])
            by_ref[dst].append({"citing_record_or_node": e["from"], "citing_work_key": citing_cluster,
                                "via": e["from_type"], "evidence_locator": e["evidence_locator"]})

    # Also reverse-map doc IDs to canonical reference IDs via title/DOI if node IDs match candidate IDs.
    for r in refs:
        rid = r["ref_id"]
        for alt in r.get("alternate_ref_ids", []):
            pass
        if len(by_ref[rid]) > 0:
            # deduplicate citing entries
            seen_c, ded = set(), []
            for c in by_ref[rid]:
                k = (c["citing_record_or_node"], c["via"])
                if k not in seen_c:
                    seen_c.add(k)
                    ded.append(c)
            by_ref[rid] = ded

    matched_ref_ids = {r["ref_id"] for r in ledger if r["covered"]}
    missed_with_citations = [rid for rid, links in sorted(by_ref.items()) if rid not in matched_ref_ids and links]
    links_for_matrix = {rid: links for rid, links in sorted(by_ref.items()) if links}
    return {
        "nodes_declared": graph_nodes_count, "edges_declared": graph_declared_edges,
        "candidate_records_with_reference_lists": scanned_docs,
        "links_to_reference_works": len(edges),
        "reference_link_evidence": links_for_matrix,
        "missed_refs_with_inbound_citation_evidence": missed_with_citations,
        "note": "Citation links show which supplied candidate/reference-list or reference_graph edge cites a frozen reference; they never add search hits or shrink the denominator.",
    }


# ------------------------- Local import states -------------------------

NEG_IMPORT_STATES = {"pending", "not_imported", "unimported", "queued", "queue", "not_yet_imported",
                     "待导入", "未导入", "incomplete", "not_indexed"}
FAIL_IMPORT_STATES = {"failed", "error", "timeout", "timed_out", "rejected", "aborted", "失败", "超时"}
POS_IMPORT_STATES = {"imported", "indexed", "ingested", "loaded", "ready", "complete", "completed",
                     "已导入", "已索引", "成功"}


def _doc_import_category(d: dict[str, Any]) -> str:
    flag = d.get("imported_flag")
    st = C.as_text(d.get("import_state")).strip().casefold()
    if flag is not None and flag != "":
        b = C.parse_bool_flag(flag)
        if not b:
            if st in FAIL_IMPORT_STATES or any(x in st for x in ("fail", "error", "timeout", "失败", "超时")):
                return "import_failed_or_timeout"
            return "not_imported_locally"
        if st in NEG_IMPORT_STATES:
            return "not_imported_locally"
        return "imported"
    if st in FAIL_IMPORT_STATES or any(x in st for x in ("fail", "error", "timeout", "失败", "超时")):
        return "import_failed_or_timeout"
    if st in NEG_IMPORT_STATES:
        return "not_imported_locally"
    if st in POS_IMPORT_STATES:
        return "imported"
    return "unspecified"


def doc_available_locally(d: dict[str, Any]) -> bool:
    return _doc_import_category(d) in ("imported", "unspecified")


def analyze_import_states(spec: dict[str, Any], docs: list[dict[str, Any]], refs: list[dict[str, Any]],
                          manual: dict[tuple[str, str], dict[str, Any]], match_refs_fn) -> dict[str, Any]:
    cats: dict[str, list[str]] = {"imported": [], "not_imported_locally": [], "import_failed_or_timeout": [], "unspecified": []}
    for d in docs:
        cats[_doc_import_category(d)].append(d["doc_id"])
    for k in cats:
        cats[k] = sorted(cats[k])

    # Match refs restricted to imported local records only vs all records.
    imported_ids = set(cats["imported"])
    # Records with unspecified import state are part of the supplied candidate corpus (original semantics).
    available_local_ids = imported_ids | set(cats["unspecified"])
    non_available_docs = [d for d in docs if d["doc_id"] not in available_local_ids]
    non_avail_clusters_keys = set()
    # Use doc_id sets via _match_refs over filtered clusters in coverage.py; simpler: match_refs_fn on doc subsets.
    imported_refs_matrix = match_refs_fn(refs, available_local_ids)
    pending_only_refs = sorted(r["ref_id"] for r in imported_refs_matrix if not r["covered"])

    batch_progression = []
    raw_batches = C.first(spec, "import_batches", "incremental_imports", "import_states", "import_history", "batches")
    if isinstance(raw_batches, dict):
        tmp = []
        for k, v in raw_batches.items():
            if isinstance(v, dict):
                vv = dict(v)
                vv.setdefault("batch_id", str(k))
                tmp.append(vv)
        raw_batches = tmp
    if isinstance(raw_batches, list) and raw_batches:
        cumulative_ids: set[str] = set()
        cumul_covered: set[str] = set()
        for bi, b in enumerate(raw_batches):
            if not isinstance(b, dict):
                continue
            recs = C.first(b, "record_ids", "doc_ids", "ids", "returned_ids")
            inline_docs = C.first(b, "documents", "records", "items")
            batch_ids = {C.as_text(x) for x in recs} if isinstance(recs, list) else set()
            if isinstance(inline_docs, list):
                inline_norm, _ = C.normalize_documents(inline_docs, ["import_batch"] * len(inline_docs))
                for nd in inline_norm:
                    for existing in docs:
                        if existing["doc_id"] == nd["doc_id"]:
                            batch_ids.add(existing["doc_id"])
            cumulative_ids |= batch_ids
            allowed = cumulative_ids if cumulative_ids else available_local_ids
            mat = match_refs_fn(refs, allowed)
            now_cov = {r["ref_id"] for r in mat if r["covered"]}
            new_cov = sorted(now_cov - cumul_covered)
            cumul_covered |= now_cov
            batch_progression.append({
                "batch_index": bi, "batch_id": C.first(b, "batch_id", "id", "name", "snapshot_id") or f"batch-{bi + 1}",
                "declared_status": C.first(b, "status", "state", "import_status"),
                "declared_imported_count": C.first(b, "imported_count", "count", "record_count"),
                "matched_local_record_count": len(cumulative_ids),
                "covered_after_batch": len(now_cov), "reference_total": len(refs),
                "known_set_recall_after_batch": len(now_cov) / len(refs) if refs else None,
                "newly_covered_ref_ids": new_cov, "marginal_gain": len(new_cov),
            })

    return {
        "has_explicit_import_states": bool(cats["not_imported_locally"] or cats["import_failed_or_timeout"] or batch_progression),
        "counts": {k: len(v) for k, v in cats.items()},
        "record_ids_by_state": cats,
        "refs_not_covered_when_only_imported_records_used": pending_only_refs,
        "batch_progression": batch_progression,
        "note": "Organizer-local import states describe what is loaded in the local snapshot; pending/unimported records are not evidence of remote database non-indexing.",
    }


# -------------------- Boolean evaluator & local pool simulation --------------------

def _tokenize_bool(expr: str) -> list[str]:
    return re.findall(r'\(|\)|"[^"]+"|\bAND\b|\bOR\b|\bNOT\b|[^\s()"]+', expr or "", flags=re.I)


def _parse_bool(tokens: list[str]) -> Any:
    pos = 0

    def parse_or():
        nonlocal pos
        node = parse_and()
        while pos < len(tokens) and tokens[pos].upper() == "OR":
            pos += 1
            rhs = parse_and()
            node = ("OR", node, rhs)
        return node

    def parse_and():
        nonlocal pos
        node = parse_factor()
        while pos < len(tokens):
            t = tokens[pos].upper()
            if t == "AND":
                pos += 1
                node = ("AND", node, parse_factor())
            elif t in ("OR", ")"):
                break
            else:
                # Implicit AND between adjacent terms.
                node = ("AND", node, parse_factor())
        return node

    def parse_factor():
        nonlocal pos
        if pos >= len(tokens):
            return ("TERM", "")
        t = tokens[pos]
        if t == "(":
            pos += 1
            node = parse_or()
            if pos < len(tokens) and tokens[pos] == ")":
                pos += 1
            return node
        if t.upper() == "NOT":
            pos += 1
            return ("NOT", parse_factor())
        pos += 1
        # Strip inline field prefix like title: or DOI:
        m = re.match(r"^(?:title|ti|ab|abstract|doi|pmid|tw)\s*:\s*(.+)$", t, flags=re.I)
        if m:
            t = m.group(1)
        return ("TERM", t.strip('"').strip())

    try:
        tree = parse_or()
        return tree
    except Exception:
        return ("TERM", expr_fallback(tokens))


def expr_fallback(tokens: list[str]) -> str:
    return " ".join(t for t in tokens if t not in ("(", ")"))


def _eval_tree(node: Any, text: str) -> bool:
    if not node:
        return True
    kind = node[0]
    if kind == "TERM":
        t = node[1]
        if not t:
            return True
        return bool(C.term_occurrences(text, t, limit=1))
    if kind == "NOT":
        return not _eval_tree(node[1], text)
    if kind == "AND":
        return _eval_tree(node[1], text) and _eval_tree(node[2], text)
    if kind == "OR":
        return _eval_tree(node[1], text) or _eval_tree(node[2], text)
    return False


def query_matches_doc_local(q_expr: str, q_fields: list[str], q_from: Any, q_to: Any, doc: dict[str, Any]) -> bool:
    yr = C.as_text(doc.get("year"))
    sf, st = _window_year(q_from), _window_year(q_to)
    if yr and ((sf and yr < sf) or (st and yr > st)):
        return False
    # Pure DOI probe -> exact DOI match.
    q_clean = (q_expr or "").strip().strip('"')
    if C.looks_like_doi(q_clean) and not re.search(r"\b(?:AND|OR)\b", q_clean, flags=re.I):
        return C.normalize_doi(q_clean) == doc.get("doi") or C.normalize_doi(q_clean) in {_norm_id(x) for x in doc.get("identifiers", [])}
    fl = [C.as_text(f).casefold() for f in (q_fields or [])]
    selected_texts = []
    for u in doc.get("units", []):
        field = u["field"].casefold()
        if not fl:
            selected_texts.append(u["text"])
            continue
        ok = False
        for f in fl:
            if f in ("title", "ti") and field in ("title", "article-title", "articletitle"):
                ok = True
            elif f in ("abstract", "ab") and field.startswith("abstract"):
                ok = True
            elif "title/abstract" in f or f == "tiab" or f == "text word" or f == "tw":
                if field in ("title", "article-title", "articletitle") or field.startswith("abstract") or field in ("text", "full_text"):
                    ok = True
            elif f in ("doi",) and field in ("doi", "id", "doc_id"):
                ok = True
            elif f in ("pmid",) and field in ("pmid", "id"):
                ok = True
            elif f in ("all fields", "all", "any") or "mesh" in f or "keyword" in f:
                ok = True
        if ok:
            selected_texts.append(u["text"])
    hay = "\n".join(selected_texts)
    tree = _parse_bool(q_expr or "")
    return _eval_tree(tree, hay)


def build_supplementary_recommendations(missed_entries: list[dict[str, Any]], refs_by_id: dict[str, dict[str, Any]],
                                        docs: list[dict[str, Any]], comparison: dict[str, Any],
                                        spec: dict[str, Any], term_groups: list[dict[str, Any]],
                                        citation_links: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    proposals: list[dict[str, Any]] = []
    citation_links = citation_links or {}
    residual_absent_from_local_pool: list[str] = []
    for row in missed_entries:
        rid = row["ref_id"]
        ref_norm = refs_by_id.get(rid, {})
        doi = ref_norm.get("doi") or (row.get("reference") or {}).get("doi")
        pmid = ref_norm.get("pmid") or (row.get("reference") or {}).get("pmid")
        title = ref_norm.get("title") or (row.get("reference") or {}).get("title") or ""
        ma = row.get("miss_analysis") or {}
        primary = ma.get("primary_reason")
        reasons = ma.get("reasons") or []

        # Local-import and pagination causes get specific non-query actions first.
        for r0 in reasons:
            if r0["reason_code"] == "record_not_imported_locally" and isinstance(r0.get("evidence"), dict):
                ev0 = r0["evidence"]
                proposals.append({
                    "proposal_id": f"prop-{len(proposals) + 1:03d}", "target_ref_id": rid,
                    "action_type": "complete_local_incremental_import", "query": None, "fields": [],
                    "staging_candidate_ids": ev0.get("staging_candidate_ids") or [],
                    "staging_import_states": ev0.get("staging_import_states") or [],
                    "rationale": "匹配记录已存在于本地未导入暂存文件中；完成 organizer-local 本地增量导入即可在本地索引覆盖（确定性本地动作，不需远程重检）",
                    "local_verified_recoverable": True, "remote_expected_gain": "not_checked",
                })
                break
        if reasons and reasons[0]["reason_code"] == "result_limit_or_pagination_cutoff":
            qids = reasons[0].get("query_ids") or []
            proposals.append({
                "proposal_id": f"prop-{len(proposals) + 1:03d}", "target_ref_id": rid,
                "action_type": "paginate_export_full_returned_records", "query": None, "fields": [],
                "target_query_ids": qids[:5],
                "rationale": "查询声明命中总数大于已导出 returned_ids 数；用 offset/cursor 翻页导全原查询返回记录，不改写检索词",
                "remote_execution_status": "proposed_reexport_or_remote_fetch", "remote_expected_gain": "not_checked",
            })

        c_links = citation_links.get(rid) or []
        if c_links:
            citing_ids = sorted({C.as_text(c.get("citing_record_or_node")) for c in c_links if c.get("citing_record_or_node")})
            proposals.append({
                "proposal_id": f"prop-{len(proposals) + 1:03d}", "target_ref_id": rid,
                "action_type": "citation_chasing_from_local_reference_evidence",
                "query": None, "fields": [], "citing_records_or_nodes": citing_ids[:10],
                "evidence_locators": [c.get("evidence_locator") for c in c_links[:5]],
                "rationale": "给定候选参考文献列表或引用图明确引用了该未覆盖参考；可从引用文献所在来源回溯其参考文献表或做被引追踪补检",
                "remote_execution_status": "proposed_not_executed_remotely",
                "remote_expected_gain": "not_checked",
            })

        if row.get("status") == "awaiting_adjudication":
            proposals.append({
                "proposal_id": f"prop-{len(proposals) + 1:03d}", "target_ref_id": rid,
                "action_type": "manual_adjudication", "query": None, "fields": [],
                "candidate_ids_to_compare": (row.get("match") or {}).get("candidate_ids", []),
                "rationale": "存在近似题名候选但缺作者/年份佐证，需人工确认而非直接纳入或排除",
                "remote_execution_status": "not_applicable_manual_step",
                "local_pool_verification": "not_applicable",
            })
            continue

        # Candidate set of concrete query proposals tailored to miss causes (ordered by priority).
        cand_queries: list[dict[str, Any]] = []
        # 1. DOI or PMID exact identifier probe (cheapest and least ambiguous).
        if doi:
            cand_queries.append({"query": doi, "fields": ["DOI"], "date_from": None, "date_to": None,
                                 "action_type": "doi_exact_probe", "rationale": "DOI 精确探针核对目标来源是否收录该作品",
                                 "target_source_recommendation": (row.get("reference") or {}).get("availability")})
        elif pmid:
            cand_queries.append({"query": f"PMID:{pmid}", "fields": ["PMID"], "date_from": None, "date_to": None,
                                 "action_type": "pmid_exact_probe", "rationale": "PMID 精确探针核对是否收录"})

        target_source = None
        field_relax = False
        window_relax = False
        synonym_expansion = False
        for r in reasons:
            rc = r["reason_code"]
            if rc == "reference_source_not_queried" and not target_source:
                target_source = r.get("expected_source")
                if not target_source and isinstance(r.get("evidence"), dict):
                    target_source = r["evidence"].get("expected_source")
                if not target_source and isinstance(r.get("evidence"), list):
                    for ev_item in r["evidence"]:
                        if isinstance(ev_item, dict) and ev_item.get("expected_source"):
                            target_source = ev_item["expected_source"]
                            break
            if rc == "field_restriction_too_narrow":
                field_relax = True
            if rc == "time_window_excludes_reference":
                window_relax = True
            if rc == "synonym_or_term_not_covered":
                synonym_expansion = True

        core_title_terms = [t for t in C.text_terms(title) if len(t) >= 4 and t not in ("this", "that", "from", "with", "were", "have", "been")][:3]
        phrase = title[:180] if title else ""
        date_from = f"{ref_norm['year']}-01-01" if (window_relax and ref_norm.get("year")) else None
        date_to = None  # open upper bound when relaxing window (or declared max year if desired)
        if window_relax:
            date_to = f"{ref_norm['year']}-12-31" if ref_norm.get("year") else None

        if window_relax or field_relax or target_source:
            label_parts = []
            action_type = "targeted_protocol_relaxation"
            if target_source:
                label_parts.append(f"目标来源未在基线检索（{target_source}）")
            if window_relax:
                label_parts.append(f"放宽时间窗至覆盖 {ref_norm.get('year')}")
            if field_relax:
                label_parts.append("检索字段由 Title 放宽至 Title/Abstract")
            fields = ["Title", "Abstract"] if field_relax or target_source else None
            # Build OR expression combining exact title phrase and core terms OR synonyms.
            syn_terms = []
            for g in term_groups:
                in_ref = any(C.term_occurrences(title, t) for t in g["terms"])
                if in_ref:
                    syn_terms.extend(g["terms"][:4])
            term_branch = " OR ".join(dict.fromkeys(syn_terms + core_title_terms)) if (syn_terms or core_title_terms) else phrase
            q_expr = f'"{phrase}"' if phrase else doi or title
            if term_branch and phrase:
                q_expr = f'"{phrase}" OR ({term_branch})'
            cand_queries.append({
                "query": q_expr, "fields": fields or ["Title", "Abstract"],
                "date_from": date_from, "date_to": date_to,
                "action_type": action_type, "target_source_proposed": target_source,
                "rationale": "；".join(label_parts) or "针对主要漏检原因定向调整查询来源/字段/时间窗",
            })
        elif synonym_expansion:
            pass

        # Generic term-expansion query if none generated above and no DOI.
        if len(cand_queries) == 0 or (synonym_expansion and len(cand_queries) < 2):
            syn_terms = []
            for g in term_groups:
                if any(C.term_occurrences(title, t) or C.term_occurrences(C.as_text(ref_norm.get("text")), t) for t in g["terms"]):
                    syn_terms.extend(g["terms"][:4])
            terms = list(dict.fromkeys(syn_terms + core_title_terms))[:8]
            q_expr = f'"{phrase}"' if phrase and not terms else (" OR ".join(terms) if terms else (doi or ""))
            if q_expr:
                cand_queries.append({"query": q_expr, "fields": ["Title", "Abstract"], "date_from": date_from, "date_to": date_to,
                                     "action_type": "term_or_synonym_expansion", "rationale": "加入参考判别词/同义词 OR 分支补检"})

        # Deduplicate proposals per ref (max 2 queries + optional manual handled above).
        uniq = []
        seen_q = set()
        for cq in cand_queries:
            sig = (cq["query"], tuple(cq["fields"]), C.as_text(cq["date_from"]))
            if sig not in seen_q:
                seen_q.add(sig)
                uniq.append(cq)
        for cq in uniq[:2]:
            sim_ids = [d["doc_id"] for d in docs if query_matches_doc_local(cq["query"], cq["fields"], cq["date_from"], cq["date_to"], d)]
            # Verify simulated local retrieval on target's identity via matching rows in simulated pool.
            sim_doc_set = set(sim_ids)
            target_locally_retrieved = any(
                (d["doi"] and d["doi"] == ref_norm.get("doi")) or
                (d["pmid"] and ref_norm.get("pmid") and d["pmid"] == C.normalize_pmid(ref_norm.get("pmid"))) or
                d["doc_id"] in {m.get("matched_doc_id") for m in [row.get("match") or {}] if m}
                for d in docs if d["doc_id"] in sim_doc_set
            )
            target_already_matched_by_ref_title = False
            if not target_locally_retrieved and ref_norm.get("normalized_title"):
                for d in docs:
                    if d["doc_id"] in sim_doc_set and d.get("normalized_title") == ref_norm.get("normalized_title"):
                        target_already_matched_by_ref_title = True
                        break
            verified_local_hit = target_locally_retrieved or target_already_matched_by_ref_title
            if not sim_ids:
                residual_absent_from_local_pool.append(rid)
            proposals.append({
                "proposal_id": f"prop-{len(proposals) + 1:03d}", "target_ref_id": rid,
                "action_type": cq["action_type"], "query": cq["query"], "fields": cq["fields"],
                "date_from": cq["date_from"], "date_to": cq["date_to"],
                "target_source_proposed": cq.get("target_source_proposed"),
                "rationale": cq["rationale"],
                "local_pool_simulation": {
                    "executed_on_local_supplied_pool": True, "remote_search_executed": False,
                    "simulated_matching_local_record_count": len(sim_ids),
                    "simulated_matching_record_ids_sample": sim_ids[:12],
                    "target_reference_found_in_simulated_local_pool": verified_local_hit,
                    "interpretation": (
                        "该建议检索式在本地候选池中能检索到目标参考记录；远程来源是否收录未实时核查（not_checked）"
                        if verified_local_hit else
                        "该建议检索式在当前本地候选池内未命中目标参考，说明目标记录不在本地候选池（需远程来源补检或核实标识）；远程检索未执行"
                    ),
                },
                "remote_expected_gain": "not_checked",
            })

    residual_absent_from_local_pool = sorted(set(residual_absent_from_local_pool))
    remaining = comparison.get("remaining_missed_ref_ids") or []
    return {
        "proposals": proposals,
        "proposal_count": len(proposals),
        "simulation_scope_note": "local_pool_simulation 只在给定本地候选记录池上真实执行布尔/字段/时间窗求值，用来验证建议检索式本身能否命中目标；不代表已在 Crossref/EuropePMC 等远程库执行，远程增益一律标 not_checked。",
        "remaining_missed_ref_ids": sorted(set(remaining)),
        "proposals_with_zero_local_pool_hits_ref_ids": residual_absent_from_local_pool,
        "stop_rule": comparison.get("stop_rule"),
    }


# -------------------- Candidate ranking, screening & precision --------------------

def _extract_candidate_labels(spec: dict[str, Any]) -> tuple[dict[str, bool], bool, list[dict[str, Any]]]:
    """Return (label_by_record_id, explicitly_complete, conflicts_list)."""
    labels: dict[str, bool] = {}
    conflicts: list[dict[str, Any]] = []
    explicit_complete = C.first(spec, "candidate_labels_complete", "all_candidates_judged") is True
    raw = C.first(spec, "candidate_relevance_judgements", "relevance_judgements", "candidate_labels", "screening_labels")
    pairs: list[tuple[Any, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                rid = C.first(item, "doc_id", "candidate_id", "record_id", "id", "doi", "DOI", "pmid")
                val = C.first(item, "relevant", "is_relevant", "judged_relevant", "label", "decision", "relevance")
                pairs.append((rid, val))
    elif isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                v = C.first(v, "relevant", "is_relevant", "label", "decision")
            pairs.append((k, v))
    # Reviewer screening decisions with conflicts -> record conflict rather than arbitrary pick.
    scr = C.first(spec, "screening_decisions", "reviewer_decisions")
    by_doc_dec: dict[str, set[str]] = {}
    if isinstance(scr, list):
        for s in scr:
            if not isinstance(s, dict):
                continue
            rid = C.first(s, "doc_id", "record_id", "candidate_id", "cluster_id", "id")
            dec = C.as_text(C.first(s, "decision", "label", "verdict", "screening_decision")).strip().casefold()
            if rid is not None and dec in {"include", "included", "exclude", "excluded", "relevant", "not_relevant", "irrelevant", "true", "false", "1", "0"}:
                by_doc_dec.setdefault(C.as_text(rid).casefold(), set()).add(dec)
    for rid_key, decisions in sorted(by_doc_dec.items()):
        norm_dec = {"relevant": "include", "included": "include", "true": "include", "1": "include",
                    "not_relevant": "exclude", "irrelevant": "exclude", "excluded": "exclude", "false": "exclude", "0": "exclude"}
        mapped = {norm_dec.get(d, d) for d in decisions}
        if len(mapped) > 1:
            conflicts.append({"record_id": rid_key, "decisions": sorted(decisions), "type": "reviewer_screening_disagreement"})
        else:
            val = next(iter(mapped)) == "include"
            pairs.append((rid_key, val))

    for rid, val in pairs:
        if rid is None:
            continue
        key = C.as_text(rid).strip().casefold()
        rel = None
        if isinstance(val, bool):
            rel = val
        elif isinstance(val, (int, float)):
            rel = val >= 1
        elif isinstance(val, str):
            s = val.strip().casefold()
            if s in {"true", "yes", "relevant", "include", "included", "1", "y"}:
                rel = True
            elif s in {"false", "no", "not_relevant", "irrelevant", "exclude", "excluded", "0", "n"}:
                rel = False
        if rel is not None:
            labels[key] = rel
    return labels, explicit_complete, conflicts


def build_candidate_screening_and_precision(spec: dict[str, Any], clusters: list[dict[str, Any]],
                                            ledger: list[dict[str, Any]], research_question: str,
                                            term_groups: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    labels, explicit_complete, label_conflicts = _extract_candidate_labels(spec)
    # Reverse map cluster_id -> matched ref_ids and match methods.
    cluster_to_refs: dict[str, list[str]] = {}
    for row in ledger:
        for m in [row.get("match")] + list(row.get("alternative_matches") or []):
            if m and m.get("covered") and m.get("cluster_id"):
                cluster_to_refs.setdefault(m["cluster_id"], [])
                if row["ref_id"] not in cluster_to_refs[m["cluster_id"]]:
                    cluster_to_refs[m["cluster_id"]].append(row["ref_id"])

    # Also include record-level labels from original doc fields.
    rq_text = research_question or ""
    if isinstance(spec.get("research_question"), dict):
        rq_text = json_dumps_safe(spec["research_question"])
    rq_terms = [t for t in C.text_terms(rq_text) if len(t) >= 3][:30]
    for g in term_groups[:15]:
        for t in g["terms"][:3]:
            if t not in rq_terms and len(t) >= 3:
                rq_terms.append(t)

    rows: list[dict[str, Any]] = []
    cluster_labels: dict[str, bool] = {}
    unjudged_labelled_clusters: set[str] = set()
    for c in clusters:
        rep = c["views"][0]
        # Map labels by cluster identifiers / record ids / DOI.
        c_keys = {_norm_id(x) for x in (c["identifiers"] | c["record_ids"] | c["keys"])} | \
                 {C.as_text(v["doc_id"]).casefold() for v in c["views"]}
        matched_vals = []
        for lk, lv in labels.items():
            if lk in c_keys or _norm_id(lk) in c_keys:
                matched_vals.append(lv)
        # Raw per-record relevance field when labels dict empty.
        if not matched_vals:
            for v in c["views"]:
                orig = v.get("original") if isinstance(v.get("original"), dict) else {}
                rv = C.first(orig, "relevant", "is_relevant", "judged_relevant")
                if isinstance(rv, bool):
                    matched_vals.append(rv)
        if matched_vals:
            # Unanimous or single label -> cluster label; conflicting labels on same work -> conflict.
            if len(set(matched_vals)) == 1:
                cluster_labels[c["cluster_id"]] = matched_vals[0]
            else:
                label_conflicts.append({"cluster_id": c["cluster_id"], "labels": matched_vals, "type": "inconsistent_labels_for_same_work"})
        rel_to_ref = sorted(cluster_to_refs.get(c["cluster_id"], []))
        has_label = c["cluster_id"] in cluster_labels
        judged_rel = cluster_labels.get(c["cluster_id"])
        if has_label:
            unjudged_labelled_clusters.add(c["cluster_id"])

        # Scope overlap evidence against research question terms (exact slices).
        ev: list[dict[str, Any]] = []
        overlap_terms: list[str] = []
        for u in rep["units"]:
            if u["field"] not in ("title", "article-title", "abstract", "author.family"):
                continue
            for t in rq_terms:
                spans = C.term_occurrences(u["text"], t, limit=1)
                if spans:
                    if t not in overlap_terms:
                        overlap_terms.append(t)
                    if len(ev) < 4:
                        s, e = spans[0]
                        loc = {"document_id": rep["doc_id"], "unit": u["unit"], "source_field": u["field"],
                               "start": s, "end": e}
                        ev.append({"term": t, "quote": u["text"][s:e], "locator": loc})

        retracted = bool(c.get("retracted")) or any(bool(v.get("retracted")) for v in c["views"])
        if rel_to_ref:
            decision = "reference_matched_include"
            rel_basis = f"命中冻结参考集作品 {', '.join(rel_to_ref)}"
        elif has_label:
            decision = "labelled_relevant_outside_reference_set" if judged_rel else "labelled_not_relevant"
            rel_basis = "调用方提供的候选相关性标签为相关（不在冻结参考集内）" if judged_rel else "调用方提供的候选相关性标签为不相关"
        else:
            decision = "candidate_pool_unjudged"
            rel_basis = "无显式相关性标签且不在冻结参考集内；仅给出范围词重叠证据，不擅自判不相关"
        if retracted:
            decision = decision + "|retracted_flag_caution"
            rel_basis += "；该记录来源元数据标记撤稿（retracted），保留并提示核查"

        quality_flags = []
        if retracted:
            quality_flags.append("retracted_in_source_metadata")
        if not rep.get("full_text_available"):
            quality_flags.append("no_full_text_supplied_metadata_only_match_allowed")
        if len(c["views"]) > 1:
            quality_flags.append(f"{len(c['views'])}_record_versions_merged_to_one_work")

        score = (2.0 if has_label and judged_rel else 0.0) + (3.0 if rel_to_ref else 0.0) + min(len(overlap_terms), 20) * 0.1
        rows.append({
            "work_key": c["cluster_id"], "record_ids": [v["doc_id"] for v in c["views"]],
            "title": rep["title"] or None, "doi": rep["doi"] or None, "pmid": rep["pmid"] or None,
            "year": rep["year"] or None, "sources": sorted({C.as_text(v["source"].get("name")) for v in c["views"] if v["source"].get("name")}),
            "text_scope": rep.get("text_scope"), "full_text_available": rep.get("full_text_available"),
            "retracted": retracted, "quality_flags": quality_flags,
            "matched_reference_ids": rel_to_ref,
            "judged_relevant_label": judged_rel if has_label else None,
            "screening_decision": decision, "relevance_rationale": rel_basis,
            "scope_overlap_terms": overlap_terms[:20], "relevance_score": round(score, 4),
            "evidence": ev,
        })

    # Deterministic rank: relevant/matched and scope evidence first; stable tie-break by year desc then work_key.
    rows_sorted = sorted(rows, key=lambda r: (-r["relevance_score"], -(int(r["year"]) if C.as_text(r["year"]).isdigit() else 0), r["work_key"]))
    for i, r in enumerate(rows_sorted, 1):
        r["rank"] = i

    precision_info: dict[str, Any] = {
        "candidate_precision": None, "precision_denominator": None, "precision_numerator": None,
        "precision_basis": "not_estimable_incomplete_candidate_labels",
        "precision_label_coverage": {"labelled_candidate_works": len(unjudged_labelled_clusters),
                                     "total_candidate_works": len(clusters)},
    }
    complete = explicit_complete or (len(clusters) > 0 and len(unjudged_labelled_clusters) == len(clusters))
    if complete and unjudged_labelled_clusters:
        # Standard IR precision over judged relevant unique candidate works; if explicit labels given, denominator = judged works.
        if explicit_complete:
            denom = len(unjudged_labelled_clusters)
        else:
            denom = len(clusters)
        numer = sum(1 for cid in unjudged_labelled_clusters if cluster_labels.get(cid))
        # Keep within cluster set size.
        if explicit_complete and denom == 0:
            denom = len(clusters)
        precision_info = {
            "candidate_precision": numer / denom if denom else None,
            "precision_denominator": denom, "precision_numerator": numer,
            "precision_basis": "judged_relevant_unique_candidate_works_over_judged_denominator",
            "precision_label_coverage": {"labelled_candidate_works": len(unjudged_labelled_clusters),
                                         "total_candidate_works": len(clusters)},
        }
    return rows_sorted, precision_info, label_conflicts


def json_dumps_safe(v: Any) -> str:
    import json
    try:
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return C.as_text(v)
