"""Frozen-known-set coverage, miss attribution and supplementary-search accounting.

Keeps the original public engine surface (`analyze`, `attach_rubric`,
`coverage_matrix` per-reference rows, `reference_freeze`, `supplementary_search`
with before/after and marginal gain) and adds source-bound miss taxonomy,
reference graph & local import state evidence, local-pool simulation of proposed
supplementary queries, typed findings and declared-item coverage mapping.
"""
from __future__ import annotations

import copy
import difflib
import functools
import re
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from typing import Any

import case_common as C
import case_intake as I
import coverage_insights as CI

SCHEMA_VERSION = "search-coverage/v3"

REVIEW_RULES = {
    "coverage.candidate_records_skipped",
    "coverage.reference_records_unusable",
    "coverage.match_adjudication_required",
    "coverage.contract_field_missing",
}


def _norm_id(value: Any) -> str:
    text = C.as_text(value).strip().casefold()
    text = re.sub(r"^pmid:\s*", "", text)
    return C.normalize_doi(text)


def _id_set(values: list[Any]) -> set[str]:
    return {_norm_id(v) for v in values if _norm_id(v)}


def _doc_key(doc: dict[str, Any]) -> str:
    if doc.get("doi"):
        return "doi:" + doc["doi"]
    if doc.get("work_id"):
        return "work:" + doc["work_id"].casefold()
    return "record:" + doc["doc_id"].casefold()


def _ref_key(ref: dict[str, Any]) -> str:
    if ref.get("doi"):
        return "doi:" + ref["doi"]
    if ref.get("work_id"):
        return "work:" + ref["work_id"].casefold()
    if ref.get("pmid"):
        return "pmid:" + C.normalize_pmid(ref["pmid"])
    if ref["normalized_title"] and (ref["year"] or ref["first_author"]):
        return "title:" + ref["normalized_title"] + "|" + ref["year"] + "|" + ref["first_author"]
    return "reference:" + ref["doc_id"].casefold()


def _is_supplementary(doc: dict[str, Any]) -> bool:
    text = C.as_text(doc.get("retrieval_round")).lower()
    return any(x in text for x in ("supplement", "expan", "suppl", "补检", "补充", "扩展"))


def _freeze_references(raw_refs: list[Any], sources: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    refs, omissions = C.normalize_documents(raw_refs, sources)
    frozen: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    positions: dict[str, int] = {}
    for ref in refs:
        raw = ref.get("original") if isinstance(ref.get("original"), dict) else {}
        ref["ref_id"] = C.as_text(C.first(raw, "ref_id", "reference_id", "id", "doc_id") or ref["doc_id"])
        ref["availability"] = C.first(raw, "availability", "access", "access_level", "accessStatus") or ref.get("availability")
        ref["retracted"] = bool(ref.get("retracted"))
        ref["inclusion_reason"] = C.first(raw, "inclusion_reason", "reason", "relevance_reason")
        ref_src = C.first(raw, "reference_source", "source_database", "database", "origin_database")
        if ref_src is None and raw.get("source") and C.as_text(raw["source"]).casefold() not in C.EPMC_SOURCE_CODES \
                and len(C.as_text(raw["source"]).strip()) > 3:
            ref_src = raw["source"]
        ref["reference_source"] = ref_src
        ref["source"] = dict(ref["source"])
        if ref["reference_source"]:
            ref["source"]["reference_source"] = ref["reference_source"]
        key = _ref_key(ref)
        if key in positions:
            at = positions[key]
            master = frozen[at]
            duplicates.append({"duplicate_ref_id": ref["ref_id"], "kept_ref_id": master["ref_id"],
                               "merge_key": key, "reason": "same normalized reference work"})
            if ref["ref_id"] not in master["alternate_ref_ids"]:
                master["alternate_ref_ids"].append(ref["ref_id"])
            if not master["inclusion_reason"]:
                master["inclusion_reason"] = ref["inclusion_reason"]
            # Fill missing year/author from duplicate metadata without changing frozen identity.
            if not master["year"] and ref["year"]:
                master["year"] = ref["year"]
            if not master["first_author"] and ref["first_author"]:
                master["first_author"] = ref["first_author"]
                master["author_surname"] = ref.get("author_surname", "")
            continue
        ref["alternate_ref_ids"] = []
        ref["frozen_index"] = len(frozen)
        positions[key] = len(frozen)
        frozen.append(ref)
    kept_aliases = {r["ref_id"] for r in frozen} | {a for r in frozen for a in r["alternate_ref_ids"]}
    unusable = [o for o in omissions if C.as_text(o.get("id")) not in kept_aliases]
    return frozen, duplicates, unusable


def _load_references(spec: dict[str, Any], case_dir: Path, candidate_docs: list[dict[str, Any]] | None = None,
                     intake_meta: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    candidate_docs = candidate_docs or []
    intake_meta = intake_meta if intake_meta is not None else {"reference_material_payloads": [], "reference_material_sources": []}
    rows, sources, _ref_paths = I.load_reference_raw(spec, case_dir, candidate_docs, intake_meta)
    if not rows:
        return [], [], []
    # Merge extra references supplied through validated manual overlay.
    extra = spec.get("_extra_reference_items")
    if isinstance(extra, list) and extra:
        rows = list(rows) + extra
        sources = list(sources) + ["manual_overlay"] * len(extra)
    frozen, duplicates, unusable = _freeze_references(rows, sources)
    frozen_meta = {
        "frozen_reference_records": [
            {"ref_id": r["ref_id"], "doi": r["doi"] or None, "pmid": r["pmid"] or None,
             "title": r["title"] or None, "year": r["year"] or None,
             "author": (r.get("original") or {}).get("author") or (r.get("original") or {}).get("authorString") if isinstance(r.get("original"), dict) else None,
             "inclusion_reason": r.get("inclusion_reason"), "reference_source": r.get("reference_source"),
             "availability": r.get("availability"), "retracted": bool(r.get("retracted")),
             "freeze_key": _ref_key(r), "alternate_ref_ids": r.get("alternate_ref_ids", [])}
            for r in frozen
        ],
        "reference_source_labels": sorted({s for s in sources if s and s != "inline"} | ({"inline"} if "inline" in sources else set())),
    }
    for r, fm in zip(frozen, frozen_meta["frozen_reference_records"]):
        fm["author"] = fm["author"] or (r.get("original") or {}).get("author") or None
    _load_references.last_frozen_meta = frozen_meta
    return frozen, duplicates, unusable


_load_references.last_frozen_meta = {}


def _load_candidates(spec: dict[str, Any], case_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    raw_docs, sources, meta = I.collect_raw_candidates(spec, case_dir)
    docs, omissions = C.normalize_documents(raw_docs, sources)
    extra = spec.get("_extra_candidate_items")
    if isinstance(extra, list) and extra:
        edocs, eom = C.normalize_documents(extra, ["manual_overlay"] * len(extra))
        docs.extend(edocs)
        omissions.extend(eom)
    return docs, omissions, meta


def _cluster_documents(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    clusters: dict[str, dict[str, Any]] = {}
    for doc in docs:
        key = _doc_key(doc)
        if key not in clusters:
            clusters[key] = {
                "cluster_id": key, "identifiers": set(), "dois": set(), "pmids": set(),
                "titles": [], "years": set(), "authors": set(), "views": [], "keys": {key},
                "record_ids": set(), "work_ids": set(),
            }
        cluster = clusters[key]
        cluster["identifiers"].update(_norm_id(x) for x in doc["identifiers"] if _norm_id(x))
        cluster["record_ids"].add(_norm_id(doc["doc_id"]))
        if doc.get("work_id"):
            cluster["work_ids"].add(_norm_id(doc["work_id"]))
            cluster["keys"].add("work:" + _norm_id(doc["work_id"]))
        if doc.get("doi"):
            cluster["dois"].add(doc["doi"])
        if doc.get("pmid"):
            cluster["pmids"].add(C.normalize_pmid(doc["pmid"]))
        if doc["normalized_title"]:
            cluster["titles"].append(doc)
        if doc["year"]:
            cluster["years"].add(doc["year"])
        if doc["first_author"]:
            cluster["authors"].add(doc["first_author"])
        cluster["views"].append(doc)
    by_work: dict[str, list[dict[str, Any]]] = {}
    for cluster in clusters.values():
        for work in sorted(cluster["work_ids"]):
            by_work.setdefault(work, []).append(cluster)
    merged: list[dict[str, Any]] = []
    used: set[int] = set()
    for cluster in clusters.values():
        if id(cluster) in used:
            continue
        root = cluster
        for work in sorted(cluster["work_ids"]):
            for other in by_work.get(work, []):
                if other is root or id(other) in used:
                    continue
                root["identifiers"].update(other["identifiers"])
                root["dois"].update(other["dois"])
                root["pmids"].update(other["pmids"])
                root["titles"].extend(other["titles"])
                root["years"].update(other["years"])
                root["authors"].update(other["authors"])
                root["views"].extend(other["views"])
                root["keys"].update(other["keys"])
                root["record_ids"].update(other["record_ids"])
                root["work_ids"].update(other["work_ids"])
                used.add(id(other))
        used.add(id(root))
        merged.append(root)
    return merged


@functools.lru_cache(maxsize=200000)
def _token_jaccard_cached(a: str, b: str) -> tuple[float, int, int]:
    ta, tb = set(C.text_terms(a)), set(C.text_terms(b))
    inter = len(ta & tb)
    uni = len(ta | tb)
    return (inter / uni if uni else 0.0), inter, len(ta)


@functools.lru_cache(maxsize=200000)
def _title_similarity_cached(a: str, b: str) -> tuple[float, float]:
    jaccard, _, _ = _token_jaccard_cached(a, b)
    if a == b and a:
        return 1.0, 1.0
    # Exact threshold rule is exact_title or (sequence >= 0.92 and jaccard >= 0.70):
    # skip expensive SequenceMatcher when jaccard < 0.70 (cannot pass title_ok).
    sequence = difflib.SequenceMatcher(None, a, b).ratio() if (a and b and jaccard >= 0.70) else 0.0
    return sequence, jaccard


def _title_similarity(a: str, b: str) -> tuple[float, float]:
    return _title_similarity_cached(a, b)


def _manual_map(spec: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    raw = C.first(spec, "manual_adjudications", "match_adjudications", "coverage_adjudications") or []
    if not isinstance(raw, list):
        return {}
    out = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        ref = C.as_text(C.first(item, "ref_id", "reference_id", "known_id"))
        cand = C.as_text(C.first(item, "candidate_id", "doc_id", "record_id", "cluster_id"))
        if ref:
            out[(ref.casefold(), cand.casefold())] = item
    return out


def _match_one(ref: dict[str, Any], cluster: dict[str, Any]) -> dict[str, Any] | None:
    ref_ids = {_norm_id(x) for x in ref["identifiers"] if _norm_id(x)}
    ref_ids.add(_norm_id(ref["ref_id"]))
    if ref.get("pmid"):
        ref_ids.add(_norm_id(ref["pmid"]))
    exact = sorted(ref_ids & (cluster["identifiers"] | cluster["record_ids"] | cluster["work_ids"]))
    if ref.get("doi") and ref["doi"] in cluster["dois"]:
        exact.append("doi:" + ref["doi"])
    if ref.get("pmid") and C.normalize_pmid(ref["pmid"]) in cluster["pmids"]:
        exact.append("pmid:" + ref["pmid"])
    if exact:
        return {"covered": True, "method": "identifier_exact", "confidence": "high",
                "matched_identifiers": sorted(set(exact)), "needs_adjudication": False}

    best = None
    ref_surname = ref.get("author_surname") or ""
    ref_nums = set(re.findall(r"\d+", ref["normalized_title"]))
    for other in cluster["titles"]:
        if not ref["normalized_title"] or not other["normalized_title"]:
            continue
        # Numeric tokens in titles (sample sizes, doses, phase numbers, study numbers) must agree
        # for approximate title matching — '30 patients' never auto-matches '300 patients'.
        other_nums = set(re.findall(r"\d+", other["normalized_title"]))
        if ref_nums != other_nums:
            continue
        sequence, jaccard = _title_similarity(ref["normalized_title"], other["normalized_title"])
        exact_title = ref["normalized_title"] == other["normalized_title"]
        year_ok = bool(ref["year"] and other["year"] and ref["year"] == other["year"])
        other_surname = other.get("author_surname") or ""
        if ref_surname and other_surname:
            author_ok = ref_surname == other_surname
            author_conflict = ref_surname != other_surname
        else:
            author_ok = bool(ref["first_author"] and other["first_author"] and ref["first_author"] == other["first_author"])
            author_conflict = bool(ref["first_author"] and other["first_author"] and ref["first_author"] != other["first_author"])
        year_conflict = bool(ref["year"] and other["year"] and ref["year"] != other["year"])
        title_ok = exact_title or (sequence >= 0.92 and jaccard >= 0.70)
        candidate = {
            "covered": title_ok and (year_ok or author_ok) and not year_conflict and not author_conflict,
            "method": "title_exact_with_corroboration" if exact_title else "title_approximate_with_corroboration",
            "confidence": "high" if exact_title and year_ok and author_ok else "medium",
            "title_similarity": round(sequence, 6), "title_token_jaccard": round(jaccard, 6),
            "year_match": year_ok, "author_match": author_ok,
            "year_conflict": year_conflict, "author_conflict": author_conflict,
            "matched_doc_id": other["doc_id"],
            "needs_adjudication": title_ok and not (year_ok or author_ok),
        }
        if ref.get("doi") and cluster["dois"] and ref["doi"] not in cluster["dois"]:
            candidate["doi_conflict_note"] = {
                "reference_doi": ref["doi"], "candidate_dois": sorted(cluster["dois"]),
                "note": "题名与作者/年份佐证一致但 DOI 不同，可能为预印本/期刊版本差异或元数据冲突，需核对版本",
            }
        if best is None or (candidate["covered"], sequence + jaccard) > (best["covered"], best["title_similarity"] + best["title_token_jaccard"]):
            best = candidate
    if best is not None and not best.get("covered") and not best.get("needs_adjudication"):
        return None  # non-matching clusters are not matches and must not flood alternative_matches
    return best


def _candidate_clusters_for_ref(ref: dict[str, Any], clusters: list[dict[str, Any]],
                                cluster_tokens: list[set[str]] | None = None) -> list[dict[str, Any]]:
    if len(clusters) <= 250 or cluster_tokens is None:
        return clusters
    ref_toks = set(C.text_terms(ref["normalized_title"]))
    ref_ids = {_norm_id(x) for x in ref.get("identifiers", [])} | {_norm_id(ref.get("doi")), _norm_id(ref.get("pmid")), _norm_id(ref.get("ref_id"))}
    scored = []
    for idx, c in enumerate(clusters):
        id_hit = bool(ref_ids & (c["identifiers"] | c["record_ids"] | c["work_ids"] | c["dois"] | c["pmids"]))
        shared = len(ref_toks & cluster_tokens[idx]) if ref_toks else 0
        if id_hit or shared >= 2 or (ref["normalized_title"] and shared >= 1 and len(ref_toks) <= 2):
            scored.append((2 if id_hit else 0, shared, idx, c))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
    return [x[3] for x in scored[:100]]


def _match_refs(refs: list[dict[str, Any]], clusters: list[dict[str, Any]], manual: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    need_block = len(clusters) > 250
    cluster_tokens = [set(t for tok in (v["normalized_title"] for v in c["titles"]) for t in C.text_terms(tok)) for c in clusters] if need_block else None
    ledger = []
    for ref in refs:
        cand_clusters = _candidate_clusters_for_ref(ref, clusters, cluster_tokens)
        matches = []
        for cluster in cand_clusters:
            match = _match_one(ref, cluster)
            if match:
                match = dict(match)
                match["cluster_id"] = cluster["cluster_id"]
                match["candidate_ids"] = [v["doc_id"] for v in cluster["views"]]
                matches.append(match)
        # Resolve manual adjudications deterministically.
        manual_items = sorted(manual.items(), key=lambda kv: (kv[0][0], kv[0][1]))
        for adjudication_key, decision in manual_items:
            ref_key, cand_key = adjudication_key
            if not cand_key:
                continue
            if ref_key not in {ref["ref_id"].casefold(), ref["doc_id"].casefold(),
                              *[a.casefold() for a in ref["alternate_ref_ids"]]}:
                continue
            target_cluster = next(
                (c for c in clusters if cand_key in ({c["cluster_id"].casefold()}
                 | {v["doc_id"].casefold() for v in c["views"]}
                 | {x.casefold() for x in c["identifiers"]}
                 | {x.casefold() for x in c["dois"]})),
                None,
            )
            selected = next((m for m in matches if cand_key in {m["cluster_id"].casefold(), *[x.casefold() for x in m["candidate_ids"]]}), None)
            verdict = C.as_text(C.first(decision, "decision", "verdict", "status")).lower()
            if verdict in {"covered", "include", "match", "yes", "true", "hit", "confirm", "confirmed"}:
                if selected is None:
                    if target_cluster is None:
                        # Never fabricate coverage from a candidate ID absent from the supplied pool.
                        continue
                    cid = target_cluster["cluster_id"]
                    cands = [v["doc_id"] for v in target_cluster["views"]]
                    selected = {"cluster_id": cid, "candidate_ids": cands,
                                "matched_doc_id": target_cluster["views"][0]["doc_id"] if target_cluster["views"] else cands[0]}
                selected = dict(selected)
                selected.update({"covered": True, "method": "manual_adjudication", "confidence": "reviewed",
                                 "needs_adjudication": False, "manual": decision})
                matches = [selected] + [m for m in matches if m.get("cluster_id") != selected["cluster_id"]]
            elif verdict in {"not_covered", "exclude", "different_work", "no", "false", "miss", "reject", "rejected"}:
                reject_ids = {cand_key}
                if target_cluster:
                    reject_ids.add(target_cluster["cluster_id"].casefold())
                matches = [m for m in matches if m["cluster_id"].casefold() not in reject_ids
                           and not (reject_ids & {x.casefold() for x in m.get("candidate_ids", [])})]
        covered = [m for m in matches if m.get("covered")]
        pending = [m for m in matches if m.get("needs_adjudication") and not m.get("covered")]
        selected = covered[0] if covered else pending[0] if pending else None
        alts = (matches[1:] if selected else matches)[:5]
        entry = {
            "ref_id": ref["ref_id"], "reference": {
                "doi": ref["doi"] or None, "pmid": ref["pmid"] or None, "title": ref["title"] or None,
                "year": ref["year"] or None, "first_author": ref["first_author"] or None,
                "alternate_ref_ids": ref["alternate_ref_ids"], "inclusion_reason": ref["inclusion_reason"],
                "availability": ref["availability"], "retracted": ref["retracted"],
                "reference_source": ref.get("reference_source"),
            },
            "status": "covered" if covered else "awaiting_adjudication" if pending else "missed",
            "covered": bool(covered), "match": selected,
            "alternative_matches": alts,
            "alternative_match_count": max(0, len(matches) - 1) if selected else len(matches),
            "evidence": [], "attempted_queries": [], "miss_analysis": None,
        }
        if selected:
            best_doc_id = selected.get("matched_doc_id") or (selected["candidate_ids"][0] if selected.get("candidate_ids") else "")
            terms = [ref["title"], ref.get("doi"), ref.get("pmid"), ref["ref_id"]]
            for cluster in clusters:
                if cluster["cluster_id"] == selected["cluster_id"]:
                    doc = next((v for v in cluster["views"] if v["doc_id"] == best_doc_id), cluster["views"][0])
                    entry["evidence"] = C.evidence_for(doc, [C.as_text(t) for t in terms if C.as_text(t)], limit=6)
                    if not entry["evidence"]:
                        unit = next((u for u in doc["units"] if u["field"] in ("doi", "DOI", "pmid", "id", "doc_id", "title")), doc["units"][0])
                        end = min(len(unit["text"]), 80)
                        entry["evidence"] = [{
                            "term": "matched_candidate_locator", "quote": unit["text"][:end],
                            "locator": {"document_id": doc["doc_id"], "unit": unit["unit"],
                                        "source_field": unit["field"], "start": 0, "end": end},
                            "text_origin": "supplied_original_field",
                            "source_name": (doc.get("source") or {}).get("name"),
                            "evidence_kind": "candidate_record_locator_slice_for_bridged_identity",
                            "note": "定位命中该参考的候选记录字段原文切片；参考与候选文本不同但由标识规则或人工裁决判为同一作品。",
                        }]
                    entry["matched_record"] = {"doc_id": doc["doc_id"], "source": doc["source"],
                                               "title": doc["title"], "year": doc["year"],
                                               "doi": doc["doi"], "pmid": doc["pmid"],
                                               "text_scope": doc.get("text_scope")}
                    break
        ledger.append(entry)
    return ledger


def _metrics(ledger: list[dict[str, Any]], judged_candidate_count: int | None = None,
             precision_info: dict[str, Any] | None = None) -> dict[str, Any]:
    total = len(ledger)
    covered = sum(1 for x in ledger if x["covered"])
    unmatched = sum(1 for x in ledger if x["status"] == "missed")
    awaiting = sum(1 for x in ledger if x["status"] == "awaiting_adjudication")
    matched_clusters = {x["match"]["cluster_id"] for x in ledger if x["covered"] and x.get("match")}
    precision = None
    precision_denom = None
    precision_num = None
    if precision_info is not None:
        precision = precision_info.get("candidate_precision")
        precision_denom = precision_info.get("precision_denominator")
        precision_num = precision_info.get("precision_numerator")
    elif judged_candidate_count is not None and judged_candidate_count > 0:
        precision = min(len(matched_clusters), judged_candidate_count) / judged_candidate_count
        precision_denom = judged_candidate_count
        precision_num = min(len(matched_clusters), judged_candidate_count)
    return {
        "scope": "frozen_known_relevant_set_only",
        "reference_total_after_internal_dedup": total,
        "covered_references": covered, "missed_references": total - covered,
        "unmatched_references": unmatched,
        "awaiting_adjudication": awaiting,
        "known_set_recall": covered / total if total else None,
        "known_set_miss_rate": (total - covered) / total if total else None,
        "candidate_precision": precision,
        "precision_denominator": precision_denom,
        "precision_numerator": precision_num,
        "absolute_coverage": None,
        "scope_note": "Recall uses the frozen supplied relevant set, not retrieved hits. Absolute corpus/global coverage is unknowable from this snapshot and is not estimated. Precision is computed only when every candidate has an explicit relevance judgement.",
    }


def _candidate_provenance(clusters: list[dict[str, Any]], queries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {c["cluster_id"]: [] for c in clusters}
    lookup = {}
    for c in clusters:
        for key in sorted(c["identifiers"] | c["record_ids"] | c["work_ids"] | c["keys"]):
            lookup[_norm_id(key)] = c["cluster_id"]
    for query in queries:
        for value in query["returned_ids"]:
            key = lookup.get(_norm_id(value))
            if key is not None:
                entry = {"query_id": query["query_id"], "source": query["source"],
                         "fields": query["fields"], "query": query["query"],
                         "supplementary": query["supplementary"]}
                if entry not in out[key]:
                    out[key].append(entry)
    for c in clusters:
        seen_queries = {p["query_id"] for p in out[c["cluster_id"]]}
        for view in c["views"]:
            if view.get("query_id") and C.as_text(view["query_id"]) not in seen_queries:
                qd = C.as_text(view["query_id"])
                out[c["cluster_id"]].append({"query_id": view["query_id"], "query": view.get("query"),
                                             "fields": [view["query_field"]] if view.get("query_field") else [],
                                             "source": view["source"].get("name"), "supplementary": _is_supplementary(view)})
                seen_queries.add(qd)
            elif not out[c["cluster_id"]]:
                # Record with no query provenance (hand search / supplied snapshot).
                pass
    for c in clusters:
        if not out[c["cluster_id"]]:
            out[c["cluster_id"]] = [{"query_id": None, "source": C.as_text(c["views"][0]["source"].get("name")) or None,
                                     "fields": [], "query": None, "supplementary": _is_supplementary(c["views"][0]),
                                     "provenance_note": "supplied_local_record_without_query_id_or_returned_ids_link"}]
    return out


def _cluster_has_any_key(c: dict[str, Any], keys_norm: set[str]) -> bool:
    hay = {_norm_id(x) for x in (c["identifiers"] | c["record_ids"] | c["work_ids"] | c["keys"] | c["dois"] | c["pmids"])}
    return bool(hay & keys_norm)


def _iteration_comparison(refs: list[dict[str, Any]], clusters: list[dict[str, Any]], queries: list[dict[str, Any]],
                          manual: dict[tuple[str, str], dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    baseline_queries = [q for q in queries if not q["supplementary"]]
    supplementary_queries = [q for q in queries if q["supplementary"]]
    supp_qids = {q["query_id"] for q in supplementary_queries}

    has_any_returned = any(q["has_returned_ids"] and q["returned_ids"] for q in queries)
    if queries and has_any_returned:
        baseline_keys = {_norm_id(p) for q in baseline_queries for p in q["returned_ids"]}
        baseline_clusters = [c for c in clusters if _cluster_has_any_key(c, baseline_keys)]
        # Views explicitly tagged with baseline query_id also belong to baseline.
        base_qids = {q["query_id"] for q in baseline_queries}
        if not baseline_clusters and baseline_queries:
            baseline_clusters = [c for c in clusters if any(v.get("query_id") in base_qids and not _is_supplementary(v) for v in c["views"])]
        basis = "query_returned_ids"
    else:
        baseline_clusters = [c for c in clusters if not any(_is_supplementary(v) for v in c["views"])
                             and v_qid_not_supp(c, supp_qids)]
        basis = "supplied_corpus_and_supplementary_round_tags"
    if not supplementary_queries and not any(_is_supplementary(v) for c in clusters for v in c["views"]):
        basis = "single_snapshot_no_supplementary_round"
        baseline_clusters = [c for c in clusters if not any(_is_supplementary(v) for v in c["views"])]

    before_matrix = _match_refs(refs, baseline_clusters, manual)
    after_matrix = _match_refs(refs, clusters, manual)
    before_covered = {x["ref_id"] for x in before_matrix if x["covered"]}
    after_covered = {x["ref_id"] for x in after_matrix if x["covered"]}

    cum_map = {c["cluster_id"]: c for c in baseline_clusters}
    rounds = []
    cumulative_covered = set(before_covered)
    for query in supplementary_queries:
        returned = _id_set(query["returned_ids"]) if query["has_returned_ids"] else set()
        selected_clusters = [c for c in clusters if returned and _cluster_has_any_key(c, returned)]
        # Also include records carrying this query_id tag.
        for c in clusters:
            if any(C.as_text(v.get("query_id")) == query["query_id"] for v in c["views"]) and c not in selected_clusters:
                selected_clusters.append(c)
        for c in selected_clusters:
            cum_map[c["cluster_id"]] = c
        result = _match_refs(refs, [cum_map[k] for k in sorted(cum_map)], manual)
        round_covered = {x["ref_id"] for x in result if x["covered"]}
        new = sorted(round_covered - cumulative_covered)
        all_cluster_ids = {_norm_id(x) for c in clusters for x in (c["identifiers"] | c["record_ids"])}
        unresolved_ret = [v for v in query["returned_ids"] if _norm_id(v) not in all_cluster_ids]
        confirmed_zero = (not new) and query["has_returned_ids"] and len(unresolved_ret) == 0
        rounds.append({"query_id": query["query_id"], "query": query["query"], "source": query["source"],
                       "fields": query["fields"], "date_from": query["date_from"], "date_to": query["date_to"],
                       "origin": "declared_supplementary_query",
                       "returned_ids_exported": query["has_returned_ids"],
                       "returned_ids_count": len(query["returned_ids"]) if query["has_returned_ids"] else None,
                       "unresolved_returned_ids_count": len(unresolved_ret),
                       "newly_covered_ref_ids": new, "marginal_gain": len(new),
                       "no_new_coverage": not new,
                       "zero_gain_confirmed_in_local_pool": confirmed_zero})
        cumulative_covered.update(round_covered)

    # Account for supplied supplementary/unlinked records not covered by declared query returned_ids so that
    # round marginal gains sum EXACTLY to after-minus-before covered set difference.
    final_new = sorted(after_covered - before_covered)
    leftover_new = sorted(after_covered - cumulative_covered)
    unlinked_round_added = False
    if leftover_new:
        unlinked_ids: list[str] = []
        for c in clusters:
            if not all(C.as_text(v.get("query_id")) in {q["query_id"] for q in baseline_queries} for v in c["views"] if v.get("query_id")):
                unlinked_ids.extend(v["doc_id"] for v in c["views"])
        has_unlinked_supp = any(_is_supplementary(v) for c in clusters for v in c["views"] if v["doc_id"] in set(unlinked_ids))
        qid_label = ("supplied_supplementary_records_unlinked_to_query" if has_unlinked_supp
                     else "unlinked_supplied_candidate_records")
        rounds.append({
            "query_id": qid_label, "query": None, "source": None, "fields": [],
            "origin": ("supplied_supplementary_records_without_matching_query_log" if has_unlinked_supp
                       else "supplied_candidate_records_not_in_query_returned_ids"),
            "linked_declared_query_executed": False,
            "newly_covered_ref_ids": leftover_new, "marginal_gain": len(leftover_new), "no_new_coverage": False,
            "note": "These reference works are covered by supplied candidate records not linked to declared baseline/supplementary returned_ids; listed separately from declared query rounds.",
        })
        cumulative_covered.update(leftover_new)
        unlinked_round_added = True

    declared_round_gain = sum(r["marginal_gain"] for r in rounds if r["origin"] == "declared_supplementary_query")
    comparison = {
        "basis": basis, "before": _metrics(before_matrix), "after": _metrics(after_matrix),
        "before_covered_ref_ids": sorted(before_covered), "after_covered_ref_ids": sorted(after_covered),
        "newly_covered_ref_ids": final_new, "marginal_gain": len(final_new),
        "miss_reduction": (len(before_matrix) - len(before_covered)) - (len(after_matrix) - len(after_covered)),
        "supplementary_rounds": rounds,
        "declared_query_marginal_gain": declared_round_gain,
        "unlinked_records_marginal_gain": len(final_new) - declared_round_gain,
        "unlinked_accounting_round_added": unlinked_round_added,
        "zero_gain_supplementary_query_ids": [r["query_id"] for r in rounds
                                              if r["origin"] == "declared_supplementary_query" and r["no_new_coverage"]],
        "confirmed_zero_gain_query_ids": [r["query_id"] for r in rounds if r.get("zero_gain_confirmed_in_local_pool")],
        "baseline_missed_ref_ids": sorted(x["ref_id"] for x in before_matrix if not x["covered"]),
        "baseline_awaiting_adjudication_ref_ids": sorted(x["ref_id"] for x in before_matrix if x.get("status") == "awaiting_adjudication"),
        "remaining_missed_ref_ids": sorted({x["ref_id"] for x in after_matrix if not x["covered"]}),
        "stop_rule": "Stop when an actually executed new-source/new-term round adds zero newly covered references; a lexical rewrite alone is not evidence of gain.",
        "stop_rule_zh": "当一次实际执行的新来源/新术语/新字段/新窗口补检轮次新增覆盖 ref_id 为 0，或剩余未覆盖条目均已确认不在可用本地候选池内且远程未接入时，停止补检并如实报告残余遗漏；单纯换同义词而新增 ref_id 为 0 不构成增益。",
        "basis_note_zh": "before 为基线查询（非 supplementary 轮次）的 returned_ids 覆盖的候选簇所命中的参考集；after 为当前已导入/可用本地候选快照覆盖的参考集；marginal_gain 为 after 减 before 的参考 ref_id 集合差。若部分给定候选记录未出现在任何声明查询的 returned_ids 中（例如未标注来源的补充记录），其贡献在 unlinked_records_marginal_gain 与 origin 标明的独立核算轮中单列，绝不冒充已执行声明查询的命中。",
    }
    return comparison, before_matrix, after_matrix


def v_qid_not_supp(c: dict[str, Any], supp_qids: set[str]) -> bool:
    for v in c["views"]:
        if v.get("query_id") and C.as_text(v["query_id"]) in supp_qids and not any(vv.get("query_id") not in supp_qids for vv in c["views"] if vv.get("query_id")):
            return False
    return True


# ------------------------- Checklist mapping -------------------------

FACET_ZH_STATUS = {"pass": "通过", "problem": "问题", "pending": "待复核", "not_checked": "未检查"}

REMOTE_GLOBAL_RX = re.compile(r"(全球覆盖|全球新颖性|实时远程|远程数据库实时|global coverage|global novelty|live remote|real-time database coverage)", re.I)

CATEGORY_KEYWORDS = [
    ("process_protocol", re.compile(r"(闭环复核|可复跑|判定一致性|人工抽检|复核结论)")),
    ("reference_graph", re.compile(r"(引文追踪|引用链|参考文献回溯|被引追踪|reference graph|citation graph|citation chasing)", re.I)),
    ("synonym_term", re.compile(r"(同义|术语|词表|拼写|中英文|跨语言|上位词|下位词|受控词| synonym|synonym|terminolog|spelling variant)")),
    ("import_state", re.compile(r"(增量导入|导入状态|本地导入|incremental import|import state)")),
    ("supplementary", re.compile(r"(补检|补充检索|补充查询|扩展检索|边际收益|迭代补|supplementary|marginal gain|stop rule|停止补检|停止条件)")),
    ("freeze_reference", re.compile(r"(参考集构建|参考集冻结|冻结参考|参考集去重|已知集构建|参考集来源|纳入理由|reference set construction|freeze|frozen reference|reference_set|qrels)")),
    ("query_protocol", re.compile(r"(检索策略|检索式|查询式|查询字段|检索字段|字段限制|时间窗|日期窗口|检索来源|数据库选择|查询历史|query string|search strateg|search field|time window|date limit)")),
    ("miss_classify", re.compile(r"(漏检|遗漏|漏掉|归因|未命中|残余遗漏|miss attribution|missed reference|omission)")),
    ("quality_screen", re.compile(r"(筛选|排序|相关性判定|相关性标签|精确率|质量评价|撤稿|无全文|权限|precision|screening|ranking|retracted|quality appraisal)")),
    ("coverage_measure", re.compile(r"(覆盖率|命中状态|逐条比对|命中判定|分母|分子|覆盖测量|known.?set recall|coverage|recall)")),
    ("process_protocol", re.compile(r"(研究问题|检索范围|流程|可复跑|复核|一致性|抽检|reproducib|protocol)")),
]


def _classify_item(text: str, hint: str = "") -> str:
    both = text + " " + (hint or "")
    if REMOTE_GLOBAL_RX.search(both):
        return "remote_global"
    for cat, rx in CATEGORY_KEYWORDS:
        if rx.search(both):
            return cat
    return "general_coverage"


def build_checklist_coverage(spec: dict[str, Any], task_text: str, metrics: dict[str, Any],
                             comparison: dict[str, Any], ledger: list[dict[str, Any]],
                             findings: list[dict[str, Any]], ref_unusable: list[dict[str, Any]],
                             precision_info: dict[str, Any], ref_graph: dict[str, Any],
                             import_states: dict[str, Any], term_groups: list[dict[str, Any]],
                             research_question: str, queries: list[dict[str, Any]] | None = None,
                             ref_duplicates_count: int = 0, retracted_candidates_count: int = 0) -> tuple[list[str], list[dict[str, Any]]]:
    declared = I.discover_declared_items(spec, task_text)
    item_ids: list[str] = []
    items = []
    if declared:
        for d in declared:
            item_ids.append(d["item_id"])
            items.append({"item_id": d["item_id"], "text": d["text"], "source_key": d["source_key"],
                          "optional_origin": d.get("optional_origin", False), "detail_hint": d.get("detail_hint", "")})
    else:
        defaults = [
            ("C01", "参考集构建与冻结（标识核对、去重、纳入理由、撤稿/不可用记录保留在分母）", "default_core_facets"),
            ("C02", "覆盖测量（命中判定规则、覆盖率与遗漏率、逐条命中状态）", "default_core_facets"),
            ("C03", "漏检分类（未命中文献按可操作原因归类并给出判定证据）", "default_core_facets"),
            ("C04", "补充检索（依据遗漏类别设计补检、记录新增查询与新增命中、评估边际收益与停止条件）", "default_core_facets"),
            ("C05", "检索字段、时间窗与来源库对遗漏的影响", "default_core_facets"),
            ("C06", "闭环复核与状态说明（同参考集重算、残余遗漏解释、空结果/冲突/权限/接口异常）", "default_core_facets"),
        ]
        for iid, text, sk in defaults:
            item_ids.append(iid)
            items.append({"item_id": iid, "text": text, "source_key": sk, "optional_origin": False, "detail_hint": ""})

    total = metrics["reference_total_after_internal_dedup"]
    cov = metrics["covered_references"]
    recall = metrics["known_set_recall"]
    unmatched_ids = sorted(r["ref_id"] for r in ledger if r["status"] == "missed")
    pending_ids = sorted(r["ref_id"] for r in ledger if r["status"] == "awaiting_adjudication")
    queries = queries or []
    baseline_q_count = sum(1 for q in queries if not q["supplementary"])
    non_info = [f for f in findings if f.get("severity") != "info"]
    fact_findings = [f for f in non_info if f.get("finding_type") == "fact_error"]
    norm_findings = [f for f in non_info if f.get("finding_type") == "norm_issue"]

    rows_out = []
    for it in items:
        iid, text = it["item_id"], it["text"]
        cat = _classify_item(text, it.get("detail_hint", ""))
        st = "pass"
        limitations: list[str] = []
        related_rules: list[str] = []
        summary = ""
        supporting = []

        if cat == "remote_global":
            st = "not_checked"
            summary = "该项要求全球覆盖/实时远程库或全球新颖性核查；本环境仅核对组织方提供的本地快照与声明查询记录，远程实时覆盖未核查（not_checked），不做全球覆盖声明。"
            supporting = ["limits", "uncertainty"]
            limitations.append("no_live_remote_search_performed")

        elif cat == "freeze_reference":
            supporting = ["reference_freeze", "coverage_matrix"]
            if ref_unusable:
                st = "problem"
                related_rules.append("coverage.reference_records_unusable")
                summary = f"冻结去重后 {total} 个参考作品（合并重复 {ref_duplicates_count} 条已留痕），但有 {len(ref_unusable)} 条参考记录不可解析未进入分母，需人工核对。"
            else:
                summary = f"参考集已冻结为 {total} 个唯一参考作品（合并重复 {ref_duplicates_count} 条并保留 alias）；分母来自冻结参考集而非检索结果；撤稿/无全文/不可用记录保留在分母。"

        elif cat == "coverage_measure":
            supporting = ["coverage_metrics", "coverage_matrix"]
            if pending_ids:
                st = "pending"
                related_rules.append("coverage.match_adjudication_required")
                summary = f"冻结参考集 {total} 个作品中确认命中 {cov} 个（known_set_recall={recall:.4f}），另有 {len(pending_ids)} 个身份待裁决（{', '.join(pending_ids[:8])}），暂不能给出完全确认的覆盖率。"
            else:
                asks_problem = bool(re.search(r"(是否|有无).*(遗漏|漏检|全部找到|全覆盖)|are there (any )?misses", text, re.I))
                if asks_problem and unmatched_ids:
                    st = "problem"
                    summary = f"参考集 {total} 个作品中有 {len(unmatched_ids)} 个未被检索覆盖（known_set_recall={recall}），未命中 ref_id 已逐条列出并归因。"
                else:
                    summary = (f"参考集覆盖率为 {cov}/{total} = {recall if recall is not None else 'null'}"
                               f"（分子为冻结参考集中已确认覆盖的唯一作品数，分母为冻结去重参考作品数，不是检索命中总数）。")

        elif cat == "miss_classify":
            supporting = ["missed_references", "miss_classification", "coverage_matrix"]
            if pending_ids and unmatched_ids:
                st = "pending"
                related_rules.append("coverage.match_adjudication_required")
                summary = f"已逐条列出 {len(unmatched_ids) + len(pending_ids)} 个未确认覆盖参考并完成原因分类；其中 {len(pending_ids)} 个存在近似候选待人工裁决（{', '.join(pending_ids[:6])}），{len(unmatched_ids)} 个为未命中。"
            elif unmatched_ids:
                summary = f"已逐条列出全部 {len(unmatched_ids)} 篇未命中参考并给出可操作归因分类（主归因分布见 miss_classification.primary_category_counts），每篇附具体查询、字段、来源、时间窗和快照证据。"
            else:
                summary = f"冻结参考集 {total} 个作品均已确认覆盖，确定未命中 0 篇（missed=0）；未把任何检索结果强行解释为遗漏。"

        elif cat == "supplementary":
            supporting = ["supplementary_search"]
            s_gain = comparison.get("marginal_gain", 0)
            s_before = comparison.get("before", {}).get("known_set_recall")
            s_after = comparison.get("after", {}).get("known_set_recall")
            zero_qids = comparison.get("confirmed_zero_gain_query_ids") or []
            unver_zero_qids = [q for q in (comparison.get("zero_gain_supplementary_query_ids") or []) if q not in zero_qids]
            related_rules.extend(r.get("rule", "") for r in fact_findings)
            if fact_findings:
                st = "problem"
                summary = f"发现 {len(fact_findings)} 条补检/覆盖声明与复算结果不一致的事实性问题（详见 fact_error 发现）；按同参考集重算 marginal_gain={s_gain}。"
            elif s_gain > 0:
                summary = f"同参考集对照：补检前命中 {comparison['before']['covered_references']}/{total}（recall={s_before}）→ 补检后 {comparison['after']['covered_references']}/{total}（recall={s_after}），净新增覆盖 ref_id {s_gain} 个（其中声明补充查询轮贡献 {comparison.get('declared_query_marginal_gain', 0)} 个），遗漏减少 {comparison.get('miss_reduction', 0)} 篇。" + \
                          (f"确认零新增补检查询 {zero_qids}（边际收益为 0）。" if zero_qids else "") + \
                          (f"另有 {len(unver_zero_qids)} 个补充查询本地可核验新增为 0 但返回明细未完整导出，未断言其远程无效。" if unver_zero_qids else "")
            else:
                if total and cov == total:
                    summary = "补检前参考集已 100% 覆盖（无残余漏检需要消除）；补检净新增覆盖 0 属正常状态，补检停止规则已明确给出。"
                else:
                    summary = f"本次提供材料中补检净新增覆盖为 0（known_set_recall 仍为 {s_after}，剩余未覆盖 {len(comparison.get('remaining_missed_ref_ids') or [])} 篇）；未虚构补检收益，已给出定向补检式与停止条件。"
                    if zero_qids:
                        related_rules.append("coverage.supplementary_zero_gain_round")

        elif cat == "synonym_term":
            supporting = ["miss_classification", "missed_references", "limits"]
            syn_ref_ids = sorted({r["ref_id"] for r in ledger if not r["covered"] and any(
                rr["reason_code"] == "synonym_or_term_not_covered" for rr in (r.get("miss_analysis") or {}).get("reasons", []))})
            if syn_ref_ids:
                summary = f"检出 {len(syn_ref_ids)} 篇参考（{', '.join(syn_ref_ids[:10])}）的漏检与查询未覆盖术语表同义表达有关（依据给定术语表验证）；其余未命中原因另列。"
            elif term_groups:
                summary = f"已使用调用方提供的 {len(term_groups)} 个概念/同义词组核对查询式与参考文本；当前未覆盖漏检中未发现由术语表同义词缺失直接导致的条目。"
            else:
                summary = "未提供外部术语/同义词表；已对查询与参考做词面判别词及英拼写变体（UK/US）词面线索核对（线索级，不冒充唯一因果）；未虚构领域同义词翻译。"

        elif cat == "query_protocol":
            supporting = ["sources", "search_protocol", "miss_classification", "missed_references"]
            verified_misses = sum(1 for r in ledger if not r["covered"] and any(
                rr["reason_code"] in CI.STRUCTURAL_NORM_REASONS for rr in (r.get("miss_analysis") or {}).get("reasons", [])))
            if verified_misses:
                st = "problem"
                related_rules.append("coverage.protocol_window_or_field_limits_miss")
                summary = f"核查声明的 {baseline_q_count} 条基线查询记录发现：{verified_misses} 篇当前未覆盖参考与已证实的时间窗截断、字段限制、未检索来源、分页截断或同义词缺失有关（详见漏检归因中的 query_id/fields/date_from/date_to 证据）。"
            else:
                summary = f"已对声明的 {baseline_q_count} 条基线查询（共 {len(queries)} 条查询记录）的查询式、字段、来源、时间窗与语法完整性做核对；当前参考集覆盖未显示由字段限制或时间窗截断导致的漏检。"

        elif cat == "reference_graph":
            supporting = ["reference_graph_summary", "evidence_ledger"]
            m_with = ref_graph.get("missed_refs_with_inbound_citation_evidence") or []
            summary = (f"已解析参考引用关系：连接参考集的引用证据边 {ref_graph.get('links_to_reference_works', 0)} 条；"
                       f"其中 {len(m_with)} 篇未覆盖参考可从已提供的候选参考文献列表/引用图中指认引用来源，支持定向引文回溯补检"
                       f"{('（ref_id: ' + ', '.join(m_with[:8]) + '）') if m_with else '（当前无未覆盖参考具本地引用链接）'}。")

        elif cat == "import_state":
            supporting = ["import_state_summary", "状态说明"]
            cnts = import_states.get("counts", {})
            summary = (f"本地记录导入状态统计：已导入 {cnts.get('imported', 0)} 条，未标注状态 {cnts.get('unspecified', 0)} 条，"
                       f"本地待导入 {cnts.get('not_imported_locally', 0)} 条，导入失败/超时 {cnts.get('import_failed_or_timeout', 0)} 条。"
                       "organizer-local 待导入记录不归因于远程库未收录；批次推进覆盖见 import_state_summary.batch_progression。")

        elif cat == "quality_screen":
            supporting = ["candidate_set", "ranking_and_screening", "coverage_metrics"]
            retracted_n = retracted_candidates_count
            if precision_info.get("candidate_precision") is not None:
                p_summary = f"candidate_precision={precision_info['candidate_precision']:.4f}（分母 {precision_info['precision_denominator']} 个有完整标签的唯一候选作品）；"
            else:
                p_summary = "候选相关性标签不完整，candidate_precision 如实留空（null）未伪造；"
            summary = f"已对候选作品去重并给出带相关性依据的排序/筛选结果（见 ranking_and_screening 与 检索结果）；{p_summary}撤稿记录标记数 {retracted_n}、无全文与重复版本均保留标记与来源定位。"

        elif cat == "process_protocol":
            supporting = ["independent_recompute", "arithmetic_recompute", "change_records", "状态说明"]
            summary = ("已记录参考集冻结指纹、逐篇命中与证据切片、查询/筛选/追踪依据、增量变更记录与独立复算入口；"
                       "相同输入可字节级重放，分子分母与矩阵闭合由独立脚本复核。")

        else:  # general_coverage / research question / scope
            supporting = ["summary", "coverage_metrics", "coverage_matrix", "状态说明"]
            summary = (f"围绕给定研究问题与检索范围完成参考集核对：冻结参考集 {cov}/{total} 命中（recall={recall}），"
                       f"未命中 {len(unmatched_ids)} 篇、待裁决 {len(pending_ids)} 篇；候选文献、来源与筛选依据均已保留。")
            if pending_ids:
                st = "pending"
                related_rules.append("coverage.match_adjudication_required")

        rows_out.append({
            "item_id": str(iid), "text": text,
            "source_key": it.get("source_key"), "category": cat,
            "optional_origin_in_task_md": bool(it.get("optional_origin")),
            "status": st, "status_zh": FACET_ZH_STATUS[st], "verdict": st,
            "summary": summary, "supporting_fields": supporting,
            "related_rules": sorted({r for r in related_rules if r}),
            "limitations": limitations,
        })
    return item_ids, rows_out


# ------------------------- Findings & result assembly -------------------------

def _mk_finding(rule: str, ftype: str, severity: str, message: str, affects_status: bool = False,
                ref_ids: list[str] | None = None, location: Any = None, evidence: Any = None,
                recommendation: str = "", **extra: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "rule": rule, "finding_type": ftype, "finding_type_zh": CI.FINDING_TYPES[ftype],
        "severity": severity, "message": message, "affects_status": affects_status,
        "ref_ids": ref_ids or [], "recommendation": recommendation,
    }
    if location is not None:
        d["location"] = location
    if evidence is not None:
        d["evidence"] = evidence
    for k, v in extra.items():
        d[k] = v
    return d


def _build_core_findings(omissions: list[dict[str, Any]], ref_unusable: list[dict[str, Any]],
                         unresolved: list[str], precision_info: dict[str, Any],
                         ledger: list[dict[str, Any]], comparison: dict[str, Any],
                         queries: list[dict[str, Any]], spec: dict[str, Any],
                         label_conflicts: list[dict[str, Any]], clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    # Duplicates are NOT defects: only genuinely unusable dropped records generate status-affecting findings.
    if ref_unusable:
        findings.append(_mk_finding(
            "coverage.reference_records_unusable", "insufficient_evidence", "medium",
            f"{len(ref_unusable)} 条参考条目无法解析为可识别作品，未进入冻结分母，可能影响覆盖率分母准确性",
            affects_status=True,
            evidence=[o.get("id") for o in ref_unusable[:20]],
            recommendation="回查参考集原始来源补全这些条目的 DOI/PMID/题名，修正后重跑；勿静默缩小分母",
            entries=ref_unusable))
    if omissions:
        access_om = [o for o in omissions if o.get("kind") == "access_restricted_no_metadata"]
        findings.append(_mk_finding(
            "coverage.candidate_records_skipped", "insufficient_evidence", "medium",
            f"{len(omissions)} 条候选记录无法归一化为可匹配记录（含权限受限无元数据 {len(access_om)} 条），未计入候选作品匹配",
            affects_status=True, evidence=[o.get("id") for o in omissions[:20]],
            recommendation="核对这些候选条目的原始格式或访问权限；不可解析记录不补造题名/标识",
            entries=omissions))
    if unresolved:
        findings.append(_mk_finding(
            "coverage.match_adjudication_required", "insufficient_evidence", "medium",
            f"{len(unresolved)} 个参考作品存在近似/同题名候选但缺作者或年份佐证，判为 awaiting_adjudication（未擅自算命中或确定漏检）",
            affects_status=True, ref_ids=sorted(unresolved),
            location={"matrix_field": "coverage_matrix", "status": "awaiting_adjudication"},
            recommendation="对照候选与参考的 DOI/PMID、作者、年份、全文或调用方 manual_adjudications 逐对确认",
            action="Confirm or reject each candidate pair explicitly via manual_adjudications."))
    if precision_info.get("candidate_precision") is None:
        findings.append(_mk_finding(
            "coverage.precision_not_estimable", "insufficient_evidence", "info",
            "候选相关性标签不完整，candidate_precision 留空（不伪造 precision）；不影响 known_set_recall 计算",
            affects_status=False))

    # Fact error: supplementary gain claims contradicted by recomputed set difference.
    round_by_qid = {r["query_id"]: r for r in comparison.get("supplementary_rounds", [])
                    if r.get("origin") == "declared_supplementary_query"}
    for q in queries:
        orig = q.get("original") if isinstance(q.get("original"), dict) else {}
        claim_key = next((k for k in ("claimed_marginal_gain", "claimed_newly_covered_count", "declared_marginal_gain",
                                      "claimed_miss_reduction", "reported_marginal_gain") if k in orig), None)
        if not claim_key or q["query_id"] not in round_by_qid:
            continue
        claimed = orig[claim_key]
        try:
            claimed_n = int(claimed)
        except (TypeError, ValueError):
            continue
        r = round_by_qid[q["query_id"]]
        actual = r["marginal_gain"]
        if claimed_n != actual:
            sev = "high" if (claimed_n > 0 and actual == 0) else "medium"
            findings.append(_mk_finding(
                "coverage.supplementary_gain_claim_contradicted", "fact_error", sev,
                f"查询轮次 {q['query_id']} 声明 {claim_key}={claimed_n}，但按冻结参考集 ref_id 集合差重算实际新增覆盖为 {actual}",
                affects_status=False, location={"query_id": q["query_id"], "field": claim_key, "query": q["query"]},
                evidence={"claimed": claimed_n, "recomputed_marginal_gain": actual,
                          "recomputed_newly_covered_ref_ids": r["newly_covered_ref_ids"],
                          "query_fields": q["fields"], "query_source": q["source"]},
                recommendation="删除或更正未发生的补检增益声明，按同一冻结参考集输出 before/after covered ref_id 集合与差集。"))

    # Confirmed zero-gain supplementary rounds (all returned IDs resolved locally): suggestion, never a run defect.
    zero_rounds = [r for r in comparison.get("supplementary_rounds", [])
                   if r.get("zero_gain_confirmed_in_local_pool")]
    if zero_rounds:
        findings.append(_mk_finding(
            "coverage.supplementary_zero_gain_round", "suggestion", "low",
            f"{len(zero_rounds)} 个补充检索轮次在已导出本地候选范围内新增覆盖 ref_id 为 0（确认的零边际收益轮次）："
            + ", ".join(r["query_id"] for r in zero_rounds[:8]),
            affects_status=False,
            location=[{"query_id": r["query_id"], "query": r["query"], "source": r["source"], "fields": r["fields"]} for r in zero_rounds[:10]],
            recommendation="不要重复换近义词重跑；改用参考 DOI/PMID 精确探针、放宽字段至 Title/Abstract、扩展时间窗或增加未检索来源，并用新增 ref_id 验证。"))

    # Consolidated protocol norm issues ONLY from currently un-covered references with verified structural reasons.
    cause_to_refs: dict[str, list[str]] = {}
    cause_examples: dict[str, Any] = {}
    for row in ledger:
        if row["covered"]:
            continue
        for r in (row.get("miss_analysis") or {}).get("reasons", []):
            rc = r["reason_code"]
            if rc in CI.STRUCTURAL_NORM_REASONS and r.get("certainty") in {
                "verified_from_declared_protocol", "verified_from_supplied_reference_fields_and_declared_fields",
                "verified_against_supplied_term_table",
            }:
                cause_to_refs.setdefault(rc, [])
                if row["ref_id"] not in cause_to_refs[rc]:
                    cause_to_refs[rc].append(row["ref_id"])
                cause_examples.setdefault(rc, r)
    if cause_to_refs:
        parts = [f"{CI.REASON_CATEGORY_ZH[c]} {len(ids)} 篇" for c, ids in sorted(cause_to_refs.items())]
        all_refs = sorted({x for ids in cause_to_refs.values() for x in ids})
        findings.append(_mk_finding(
            "coverage.protocol_window_or_field_limits_miss", "norm_issue", "medium",
            "当前参考集残余未覆盖中，有已证实的检索协议因素：" + "；".join(parts),
            affects_status=False, ref_ids=all_refs,
            location={"reason_codes": {c: cause_examples[c].get("query_ids", []) for c in sorted(cause_to_refs)}},
            evidence={c: {"ref_ids": sorted(ids), "reason": cause_examples[c].get("summary")}
                      for c, ids in sorted(cause_to_refs.items())},
            recommendation="按各原因对应的补检建议分别处理：放宽时间窗、放宽字段至 Title/Abstract、补检未检索来源、补同义词 OR 组或分页导全，并记录新增 ref_id。"))

    # DOI/title conflicts across candidate records (verified contradiction in supplied metadata).
    doi_titles: dict[str, list[dict[str, Any]]] = {}
    for c in clusters:
        for v in c["views"]:
            if v.get("doi") and v.get("normalized_title"):
                lst = doi_titles.setdefault(v["doi"], [])
                if all(v["normalized_title"] != x["normalized_title"] for x in lst):
                    lst.append({"doc_id": v["doc_id"], "title": v["title"], "normalized_title": v["normalized_title"],
                                "units": v["units"], "source": v["source"]})
    conflict_dois = []
    for doi, items in sorted(doi_titles.items()):
        if len(items) < 2:
            continue
        bad_pair = None
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                seq, jac = _title_similarity(items[i]["normalized_title"], items[j]["normalized_title"])
                if seq < 0.5 and jac < 0.35:
                    bad_pair = (items[i], items[j])
                    break
            if bad_pair:
                break
        if bad_pair:
            conflict_dois.append((doi, bad_pair[0], bad_pair[1]))
    if conflict_dois:
        ev = []
        for doi, a, b in conflict_dois[:10]:
            ea = C.evidence_for(a, [a["title"]], limit=1)
            eb = C.evidence_for(b, [b["title"]], limit=1)
            ev.append({"doi": doi, "records": [{"doc_id": a["doc_id"], "title": a["title"], "evidence": ea},
                                              {"doc_id": b["doc_id"], "title": b["title"], "evidence": eb}]})
        findings.append(_mk_finding(
            "coverage.same_doi_conflicting_titles", "fact_error", "medium",
            f"{len(conflict_dois)} 个 DOI 在提供的数据中对应标题严重不一致的不同记录（元数据/标识冲突）",
            affects_status=False, location={"doi_field": [x[0] for x in conflict_dois[:20]]},
            evidence=ev, recommendation="回查来源库核对这些 DOI 与题名的绑定关系；冲突未解决前相关命中需人工确认。"))

    if label_conflicts:
        findings.append(_mk_finding(
            "coverage.screening_label_conflict", "insufficient_evidence", "medium",
            f"{len(label_conflicts)} 处候选相关性标签/筛选决定互相冲突，未擅自取舍",
            affects_status=False, evidence=label_conflicts[:20],
            recommendation="由人工裁决冲突标签并记录 reviewer/rationale；冲突候选不纳入 precision 确定分子。"))

    # Identifier divergence on covered title matches (possible preprint/journal DOI versions).
    div_refs = [(r["ref_id"], (r.get("match") or {}).get("doi_conflict_note")) for r in ledger
                if r.get("covered") and isinstance((r.get("match") or {}).get("doi_conflict_note"), dict)]
    if div_refs:
        findings.append(_mk_finding(
            "coverage.reference_candidate_doi_differs", "insufficient_evidence", "low",
            f"{len(div_refs)} 个参考作品通过题名+作者/年份匹配命中，但参考与候选 DOI 不同（可能为预印本/正式发表版本差异或元数据冲突）",
            affects_status=False,
            evidence=[{"ref_id": rid, "doi_note": note} for rid, note in div_refs[:20]],
            recommendation="核对两 DOI 是否同一研究的不同版本；若是，在参考记录 relation/work_id 中登记版本关系。"))

    # Query syntax self-audit issues (PRESS-like deterministic checks).
    syn_q = [q for q in queries if q.get("syntax_issues")]
    if syn_q:
        findings.append(_mk_finding(
            "coverage.query_syntax_issue", "norm_issue", "low",
            f"{len(syn_q)} 条查询式存在确定性语法问题（括号不配对、引号未闭合、布尔算符相邻或置于首尾），可能导致漏检或语法拒绝",
            affects_status=False,
            location=[{"query_id": q["query_id"], "query": q["query"], "syntax_issues": q["syntax_issues"]} for q in syn_q[:12]],
            recommendation="修正括号与布尔算符配对、闭合引号后重跑，并用同参考集比较修正前后的命中差异。"))

    # Attribution limits only where misses exist and query protocol lacks provenance.
    if any(not r["covered"] for r in ledger):
        base_qs = [q for q in queries if not q["supplementary"]]
        missing_prov = sum(1 for q in base_qs if not q["source"] or not q["fields"] or not (q["date_from"] or q["date_to"]))
        if not base_qs or missing_prov == len(base_qs):
            findings.append(_mk_finding(
                "coverage.attribution_provenance_incomplete", "insufficient_evidence", "low",
                "未命中参考所需的完整查询来源/字段/时间窗记录缺失，部分漏检只能确认本地快照未命中，无法唯一归因到具体字段或窗口",
                affects_status=False,
                recommendation="补充查询日志的来源库、检索字段、日期范围、检索日期与完整查询式（对齐 PRISMA-S 检索报告要素）。"))
    return findings


def _research_question_text(spec: dict[str, Any]) -> str:
    for k in ("research_question", "question", "research_topic", "topic", "pico", "keywords"):
        v = spec.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, dict) and v:
            return CI.json_dumps_safe(v)
        if isinstance(v, list) and v:
            return " ".join(C.as_text(x) for x in v if isinstance(x, str))
    for cont in I.container_chain(spec)[1:]:
        v = cont.get("research_question") or cont.get("question")
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def analyze(spec: dict[str, Any], case_dir: Path) -> dict[str, Any]:
    case_dir = Path(case_dir)
    docs, omissions, intake_meta = _load_candidates(spec, case_dir)
    if not docs:
        raise C.MaterialError("coverage.no_candidates", "no candidate document could be normalized")
    refs, ref_dups, ref_unusable = _load_references(spec, case_dir, candidate_docs=docs, intake_meta=intake_meta)
    if not refs:
        raise C.MaterialError("coverage.no_reference_set",
                              "reference_set/known_relevant is absent or has no identifiable works")
    queries = I.extract_queries(spec, case_dir, intake_meta)
    # Explicit organizer-local non-imported records are not counted as hits in the current local search index.
    index_docs = [d for d in docs if CI.doc_available_locally(d)]
    staging_docs = [d for d in docs if not CI.doc_available_locally(d)]
    manual = _manual_map(spec)
    clusters = _cluster_documents(index_docs)
    staging_clusters = _cluster_documents(staging_docs) if staging_docs else []
    all_clusters = _cluster_documents(docs) if staging_docs else clusters
    staging_matrix = _match_refs(refs, staging_clusters, manual) if staging_clusters else []
    staging_by_id = {r["ref_id"]: r for r in staging_matrix}
    all_matrix = _match_refs(refs, all_clusters, manual) if staging_clusters else None

    ledger = _match_refs(refs, clusters, manual)

    comparison, before_matrix, _after_matrix = _iteration_comparison(refs, clusters, queries, manual)
    before_by_id = {r["ref_id"]: r for r in before_matrix}
    baseline_queries_only = [q for q in queries if not q["supplementary"]]
    doc_norm_by_id = {d["doc_id"]: d for d in docs}

    term_groups = CI.load_term_groups(spec)
    ref_by_id = {r["ref_id"]: r for r in refs}
    rq_text = _research_question_text(spec)
    for entry in ledger:
        cand_ids = []
        if entry.get("match"):
            cand_ids.extend(entry["match"].get("candidate_ids") or [])
        for m in entry.get("alternative_matches") or []:
            cand_ids.extend(m.get("candidate_ids") or [])
        pool_docs = [doc_norm_by_id[cid] for cid in dict.fromkeys(cand_ids) if cid in doc_norm_by_id]
        s_row = staging_by_id.get(entry["ref_id"])
        s_ev = None
        if s_row and s_row.get("covered") and not entry["covered"]:
            s_cids = (s_row.get("match") or {}).get("candidate_ids") or []
            s_states = sorted({C.as_text(d.get("import_state")) for d in staging_docs if d["doc_id"] in set(s_cids)})
            s_ev = {"staging_candidate_ids": s_cids, "staging_import_states": s_states,
                    "staging_evidence": (s_row.get("evidence") or [])[:3],
                    "recoverable_by_completing_local_import": True}
        b_row = before_by_id.get(entry["ref_id"]) or {"status": "missed", "match": None, "candidate_ids": []}
        entry["baseline_status"] = b_row["status"]
        if b_row["status"] != "covered":
            b_cand_ids = (b_row.get("match") or {}).get("candidate_ids") or []
            b_pool_docs = pool_docs or [doc_norm_by_id[cid] for cid in b_cand_ids if cid in doc_norm_by_id]
            bres = CI.build_miss_analysis(ref_by_id[entry["ref_id"]], b_row, baseline_queries_only,
                                          term_groups, b_pool_docs, rq_text, local_import_evidence=s_ev)
            entry["baseline_miss_analysis"] = bres["miss_analysis"]
        else:
            entry["baseline_miss_analysis"] = None

        if entry["covered"]:
            entry["attempted_queries"] = []
            entry["miss_analysis"] = None
        else:
            res = CI.build_miss_analysis(ref_by_id[entry["ref_id"]], entry, queries, term_groups, pool_docs, rq_text,
                                         local_import_evidence=s_ev)
            entry["attempted_queries"] = res["attempted_queries"]
            entry["miss_analysis"] = res["miss_analysis"]

    provenance = _candidate_provenance(clusters, queries)
    screening_rows, precision_info, label_conflicts = CI.build_candidate_screening_and_precision(
        spec, clusters, ledger, rq_text, term_groups)
    metrics = _metrics(ledger, None, precision_info=precision_info)

    # Candidate summary list (original keys retained).
    candidates = []
    for cluster in clusters:
        representative = cluster["views"][0]
        imp_states = sorted({CI._doc_import_category(v) for v in cluster["views"]})
        candidates.append({
            "work_key": cluster["cluster_id"], "record_ids": [v["doc_id"] for v in cluster["views"]],
            "title": representative["title"] or None, "doi": representative["doi"] or None,
            "pmid": representative["pmid"] or None, "year": representative["year"] or None,
            "metadata": [v["metadata"] for v in cluster["views"]],
            "sources": [{"name": v["source"].get("name"), "database": v["source"].get("database"),
                         "material_path": v["source"].get("material_path"), "url": v["source"].get("url")}
                        for v in cluster["views"]],
            "versions": [{"record_id": v["doc_id"], "version": v["metadata"].get("version"),
                          "language": v["metadata"].get("language"),
                          "text_scope": v.get("text_scope"),
                          "source_scope": "abstract_only" if v["abstract_only"] else "full_or_supplied_text"} for v in cluster["views"]],
            "text_scope": representative.get("text_scope"),
            "full_text_available": representative.get("full_text_available"),
            "retracted": bool(representative.get("retracted")),
            "import_states": imp_states,
            "retrieval_provenance": provenance[cluster["cluster_id"]],
        })

    # Reference freeze metadata (kept original keys + explicit duplicates/unusable split).
    fmeta = getattr(_load_references, "last_frozen_meta", {}) or {}
    ref_issues_combined = ref_dups + ref_unusable
    reference_freeze = {
        "sha256": C.fingerprint([{k: r[k] for k in ("ref_id", "doi", "pmid", "title", "year", "first_author", "inclusion_reason")} for r in refs]),
        "reference_count_raw_after_unusable_omissions": len(refs) + len(ref_issues_combined),
        "reference_count_unique": len(refs), "issues": ref_issues_combined,
        "duplicates_merged": ref_dups, "duplicates_merged_count": len(ref_dups),
        "unusable_reference_records": ref_unusable, "unusable_reference_count": len(ref_unusable),
        "frozen_reference_records_field": "frozen_reference_set",
        "denominator_rule": "One frozen relevant work after internal reference dedup; retracted/unavailable/no-full-text records stay in the denominator (unavailable kept in denominator).",
        "denominator_rule_zh": "分母为冻结后去重的已知相关参考作品数；撤稿、无全文、访问受限记录不从分母删除；重复导出合并为一篇参考作品并保留 alias；绝不以检索命中结果反推分母。",
    }
    comparison["denominator_frozen_sha256"] = reference_freeze["sha256"]
    comparison["closure_holds"] = (comparison["before"]["covered_references"] + comparison["marginal_gain"]
                                   == comparison["after"]["covered_references"] == metrics["covered_references"])

    ref_graph = CI.build_reference_graph_context(spec, refs, docs, clusters, ledger)
    link_ev = ref_graph.get("reference_link_evidence") or {}
    for entry in ledger:
        if entry["ref_id"] in link_ev:
            entry["citation_context"] = link_ev[entry["ref_id"]][:12]

    def _match_refs_allowed(ref_list: list[dict[str, Any]], allowed_doc_ids: set[str]) -> list[dict[str, Any]]:
        allowed_norm = {_norm_id(x) for x in allowed_doc_ids}
        filtered_clusters = []
        for c in all_clusters:
            views = [v for v in c["views"] if _norm_id(v["doc_id"]) in allowed_norm
                     or (v.get("doi") and _norm_id(v["doi"]) in allowed_norm)
                     or (v.get("pmid") and _norm_id(v["pmid"]) in allowed_norm)]
            if views:
                cc = dict(c)
                cc["views"] = views
                filtered_clusters.append(cc)
        return _match_refs(ref_list, filtered_clusters, manual)

    import_states = CI.analyze_import_states(spec, docs, refs, manual, _match_refs_allowed)
    if staging_docs or all_matrix is not None:
        index_cov_ids = {r["ref_id"] for r in ledger if r["covered"]}
        stg_recoverable = sorted(r["ref_id"] for r in staging_matrix if r["covered"] and r["ref_id"] not in index_cov_ids)
        all_after = _metrics(all_matrix or [], None)
        import_states["staging_only_records_summary"] = [
            {"doc_id": d["doc_id"], "doi": d["doi"], "title": d["title"],
             "import_state": d.get("import_state"), "import_batch": d.get("import_batch")}
            for d in staging_docs[:100]
        ]
        import_states["staging_only_recoverable_ref_ids"] = stg_recoverable
        import_states["staging_only_recoverable_count"] = len(stg_recoverable)
        import_states["coverage_if_local_import_completed_on_supplied_files"] = {
            "covered_references": all_after["covered_references"],
            "reference_total_after_internal_dedup": all_after["reference_total_after_internal_dedup"],
            "known_set_recall": all_after["known_set_recall"],
            "basis": "counterfactual_set_match_if_supplied_staging_records_were_imported_locally",
        }

    findings = _build_core_findings(omissions, ref_unusable, [x["ref_id"] for x in ledger if x["status"] == "awaiting_adjudication"],
                                    precision_info, ledger, comparison, queries, spec, label_conflicts, clusters)

    # Material and offline boundary notes -> limits (non-defect).
    limits = ["Only supplied local records and declared query history were used; no live source or global coverage is claimed."]
    if intake_meta.get("unreadable_materials"):
        for u in intake_meta["unreadable_materials"][:30]:
            limits.append(f"Material not checked ({u.get('path')}): {u.get('reason')} [{u.get('rule')}]; marked not_checked, content not fabricated.")
    if intake_meta.get("skipped_remote_urls"):
        limits.append(f"{len(intake_meta['skipped_remote_urls'])} remote URL material(s) were not fetched (offline local snapshot scope): "
                      + "; ".join(intake_meta["skipped_remote_urls"][:5]))
    if intake_meta.get("auto_discovered_files"):
        limits.append("Candidate files auto-discovered from local case directory (not explicitly listed inline): "
                      + "; ".join(intake_meta["auto_discovered_files"][:20]))
    # Report ignored incomplete/unknown manual adjudications without ever fabricating matches.
    cluster_lookup_all = {x for c in all_clusters for x in (
        {c["cluster_id"].casefold()} | {v["doc_id"].casefold() for v in c["views"]}
        | {x.casefold() for x in c["identifiers"]} | {x.casefold() for x in c["dois"]})}
    ignored_manual = []
    raw_manual_list = C.first(spec, "manual_adjudications", "match_adjudications", "coverage_adjudications") or []
    if isinstance(raw_manual_list, list):
        for it in raw_manual_list:
            if not isinstance(it, dict):
                continue
            m_ref = C.as_text(C.first(it, "ref_id", "reference_id", "known_id")).strip()
            m_cand = C.as_text(C.first(it, "candidate_id", "doc_id", "record_id", "cluster_id")).strip()
            m_dec = C.as_text(C.first(it, "decision", "verdict", "status")).strip().lower()
            if not m_ref or m_dec in {"covered", "include", "match", "yes", "true", "hit", "confirm", "confirmed"} and (
                    not m_cand or m_cand.casefold() not in cluster_lookup_all):
                ignored_manual.append({"ref_id": m_ref or None, "candidate_id": m_cand or None, "decision": m_dec or None})
    if ignored_manual:
        limits.append(f"{len(ignored_manual)} manual adjudication entry/entries were not applied because candidate_id is missing or absent from supplied candidate pool (no candidates fabricated).")
    for note in (intake_meta.get("material_notes") or [])[:30]:
        limits.append(str(note))
    if not queries:
        limits.append("No query history was supplied, so source/field/time attribution is limited to the final candidate snapshot.")
    else:
        unexported = [q["query_id"] for q in queries if not q["has_returned_ids"]]
        if unexported:
            limits.append(f"{len(unexported)} query/queries lack returned_ids/result record lists ({', '.join(unexported[:10])}); "
                          "their hits are not assumed to be zero and unmatched returned IDs cannot be cross-checked for them.")
        # Check declared returned_ids that do not map to supplied candidate records.
        lookup_ids = {_norm_id(x) for c in clusters for x in (c["identifiers"] | c["record_ids"])}
        total_ret_ids, unmatched_ret_ids = 0, set()
        for q in queries:
            for v in q["returned_ids"]:
                total_ret_ids += 1
                if _norm_id(v) not in lookup_ids:
                    unmatched_ret_ids.add(_norm_id(v))
        if unmatched_ret_ids and total_ret_ids:
            limits.append(f"{len(unmatched_ret_ids)} distinct returned identifier(s) in declared returned_ids are not present in supplied local candidate records "
                          f"(out of {total_ret_ids} returned ID references); those records were not available for local matching and remain an uncertainty boundary.")
    if comparison["basis"] == "single_snapshot_no_supplementary_round":
        limits.append("No supplementary search was supplied; before/after gain is zero rather than a fabricated expansion.")

    status = "review" if (any(f.get("affects_status") for f in findings)
                          or any(f["rule"] in REVIEW_RULES and f.get("severity") != "info" for f in findings)) else "clean"

    uncertainty = ["Known-set recall is not absolute corpus coverage.", "Uncovered references remain relevant-set members, not irrelevant works."]
    unresolved = [x["ref_id"] for x in ledger if x["status"] == "awaiting_adjudication"]
    if unresolved:
        uncertainty.append("Some exact/near-title candidates lack identifier/author/year corroboration and need human adjudication.")
    if any(q["has_returned_ids"] for q in queries):
        lookup_ids = {_norm_id(x) for c in clusters for x in (c["identifiers"] | c["record_ids"])}
        missing_ret = any(_norm_id(v) not in lookup_ids for q in queries for v in q["returned_ids"])
        if missing_ret:
            uncertainty.append("Some declared returned_ids do not resolve to supplied candidate records; coverage within unexported return pages is not verified.")
    if ref_graph.get("missed_refs_with_inbound_citation_evidence"):
        uncertainty.append("Citation-graph links identify citing sources for residual misses, but do not themselves retrieve remote records.")
    uncertainty.append("Live remote database indexing, global novelty and full-text status were not checked remotely (not_checked).")

    miss_classification = CI.summarize_miss_classification(ledger, comparison["before_covered_ref_ids"])
    before_unres_ids = {r["ref_id"] for r in before_matrix if not r["covered"]}
    after_unres_ids = {r["ref_id"] for r in ledger if not r["covered"]}
    recovered_ids = sorted(before_unres_ids - after_unres_ids)
    residual_from_baseline_ids = sorted(before_unres_ids & after_unres_ids)
    b_primary: dict[str, int] = {}
    for r in ledger:
        if r["ref_id"] in before_unres_ids:
            code = (r.get("baseline_miss_analysis") or {}).get("primary_reason") or "not_present_in_supplied_candidate_snapshot"
            b_primary[code] = b_primary.get(code, 0) + 1
    miss_classification["baseline_to_supplementary_transition"] = {
        "baseline_unresolved_count": len(before_unres_ids),
        "baseline_unmatched_count": (comparison.get("before") or {}).get("unmatched_references"),
        "baseline_awaiting_count": (comparison.get("before") or {}).get("awaiting_adjudication"),
        "baseline_primary_category_counts": {k: b_primary[k] for k in sorted(b_primary)},
        "recovered_by_supplementary_count": len(recovered_ids),
        "recovered_ref_ids": recovered_ids,
        "residual_from_baseline_count": len(residual_from_baseline_ids),
        "residual_from_baseline_ref_ids": residual_from_baseline_ids,
        "residual_total_after_count": len(after_unres_ids),
        "residual_from_baseline_plus_new_after_equals_after": len(residual_from_baseline_ids) == len(after_unres_ids),
        "closure_baseline_equals_recovered_plus_still_unresolved": len(before_unres_ids) == len(recovered_ids) + len(residual_from_baseline_ids),
    }
    supp_plan = CI.build_supplementary_recommendations(
        [r for r in ledger if not r["covered"]], ref_by_id, docs, comparison, spec, term_groups,
        citation_links=link_ev)
    comparison["targeted_supplementary_plan"] = supp_plan

    sources_out = [{
        "query_id": q["query_id"], "query": q["query"], "source": q["source"], "source_raw": q.get("source_raw"),
        "platform": q.get("platform"), "fields": q["fields"],
        "date_searched": q["date_searched"], "date_from": q["date_from"], "date_to": q["date_to"],
        "returned_ids": q["returned_ids"] if q["has_returned_ids"] else None,
        "has_returned_ids": q["has_returned_ids"], "returned_ids_count": len(q["returned_ids"]) if q["has_returned_ids"] else None,
        "result_count_declared": q.get("result_count_declared"),
        "supplementary": q["supplementary"], "syntax_issues": q.get("syntax_issues", []), "origin": q.get("origin"),
    } for q in queries]

    change_records = [
        {"operation": "freeze_reference_set", "sha256": C.fingerprint([r["ref_id"] for r in refs]),
         "reference_count_unique": len(refs), "duplicates_merged": len(ref_dups), "unusable_excluded": len(ref_unusable)},
        {"operation": "deduplicate_candidates", "input_records": len(index_docs), "unique_candidate_works": len(clusters),
         "staging_unimported_records_not_in_index": len(staging_docs),
         "duplicate_or_version_records_merged": max(0, len(index_docs) - len(clusters))},
        {"operation": "match_reference_set", "covered": metrics["covered_references"],
         "missed_unmatched": metrics["unmatched_references"], "awaiting_adjudication": metrics["awaiting_adjudication"]},
        {"operation": "measure_supplementary_gain", "basis": comparison["basis"],
         "newly_covered": comparison["newly_covered_ref_ids"], "marginal_gain": comparison["marginal_gain"]},
    ]
    if intake_meta.get("auto_discovered_files"):
        change_records.append({"operation": "load_local_materials_auto_discovered", "files": intake_meta["auto_discovered_files"]})

    search_protocol = {
        "scope": "supplied finite local snapshot and declared query logs; no live remote search performed",
        "research_question": rq_text or None,
        "sources_and_queries": sources_out,
        "reference_freeze_summary": {"sha256": reference_freeze["sha256"], "unique_works": len(refs),
                                     "duplicates_merged": len(ref_dups), "unusable_excluded": len(ref_unusable)},
        "prisma_s_domain_facts": {
            "queries_total": len(queries),
            "queries_with_source": sum(1 for q in queries if q["source"]),
            "queries_with_fields": sum(1 for q in queries if q["fields"]),
            "queries_with_date_window": sum(1 for q in queries if q["date_from"] or q["date_to"]),
            "queries_with_date_searched": sum(1 for q in queries if q["date_searched"]),
            "queries_with_full_expression": sum(1 for q in queries if C.as_text(q["query"]).strip()),
            "candidate_deduplication_method": "DOI exact, else explicit work_id, else record ID; record exports merged to work clusters without merging by title alone",
            "supplementary_search_methods_recorded": sorted({q["source"] for q in supplementary_list(sources_out) if q.get("source")}),
        },
    }

    result = {
        "schema_version": SCHEMA_VERSION, "status": status,
        "reference_freeze": reference_freeze,
        "input_fingerprint": C.fingerprint({k: v for k, v in spec.items() if k != "_task_md_text"}),
        "coverage_metrics": metrics, "coverage_matrix": ledger,
        "missed_references": [x for x in ledger if not x["covered"]],
        "miss_classification": miss_classification,
        "supplementary_search": comparison,
        "candidate_set": candidates,
        "ranking_and_screening": screening_rows,
        "frozen_reference_set": fmeta.get("frozen_reference_records", []),
        "reference_graph_summary": {k: v for k, v in ref_graph.items() if k != "reference_link_evidence"},
        "import_state_summary": import_states,
        "search_protocol": search_protocol,
        "documents_indexed": len(index_docs), "unique_candidate_works": len(clusters),
        "records_in_staging_not_imported": len(staging_docs),
        "findings": findings, "limits": limits, "uncertainty": uncertainty,
        "sources": sources_out,
        "change_records": change_records,
        "omissions": omissions,
        "independent_recompute": {
            "recall_numerator": metrics["covered_references"],
            "recall_denominator": metrics["reference_total_after_internal_dedup"],
            "expected_miss_plus_covered": len(ledger),
            "closure_holds": metrics["covered_references"] + metrics["unmatched_references"] + metrics["awaiting_adjudication"] == len(ledger),
            "baseline_covered_numerator": comparison["before"]["covered_references"],
            "marginal_gain_set_difference": comparison["marginal_gain"],
            "before_plus_gain_equals_after": comparison["before"]["covered_references"] + comparison["marginal_gain"] == metrics["covered_references"],
            "verify_command": "python -B /skills/weekly-skill/scripts/verify_coverage.py --result /app/output/result.json",
        },
        "evidence_ledger": [{"ref_id": row["ref_id"], "evidence": row["evidence"]} for row in ledger],
    }
    # Map declared check items (task.md text supplied by CLI via spec['_task_md_text']).
    task_text = C.as_text(spec.get("_task_md_text"))
    _, checklist = build_checklist_coverage(
        spec, task_text, metrics, comparison, ledger, findings, ref_unusable,
        precision_info, ref_graph, import_states, term_groups, rq_text, queries=queries,
        ref_duplicates_count=len(ref_dups),
        retracted_candidates_count=sum(1 for c in candidates if c.get("retracted")))
    result["checklist_coverage"] = checklist
    result["facet_coverage"] = [{"item_id": r["item_id"], "category": r["category"], "status": r["status"],
                                 "status_zh": r["status_zh"]} for r in checklist]
    from verify_coverage import verify as _verify
    arith = _verify(result)
    result["arithmetic_recompute"] = arith
    if not arith.get("valid"):
        result["status"] = "blocked"
        findings.append(_mk_finding("coverage.arithmetic_mismatch", "insufficient_evidence", "high",
                                    "Internal arithmetic recompute failed: " + "; ".join(arith.get("errors", [])),
                                    affects_status=True, recommendation="Inspect coverage_matrix and supplementary_search closure."))
    _sort_and_id_findings(result)
    attach_rubric(result)
    attach_summary(result)
    return result


def supplementary_list(sources_out: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in sources_out if s.get("supplementary")]


def _sort_and_id_findings(result: dict[str, Any]) -> None:
    findings = result.get("findings") or []
    # De-duplicate exact (rule, severity, field/message, ref_ids tuple) while preserving distinct contract fields.
    seen = set()
    unique = []
    for f in findings:
        if not isinstance(f, dict):
            continue
        sig = (f.get("rule"), f.get("severity"), f.get("field") or C.as_text(f.get("message"))[:120],
               tuple(f.get("ref_ids") or []))
        if sig in seen:
            continue
        seen.add(sig)
        if "finding_type" not in f or f["finding_type"] not in CI.FINDING_TYPES:
            f["finding_type"] = "insufficient_evidence"
        f["finding_type_zh"] = CI.FINDING_TYPES[f["finding_type"]]
        unique.append(f)
    unique.sort(key=lambda f: (CI.SEVERITY_ORDER.get(f.get("severity"), 4),
                               0 if f.get("affects_status") else 1,
                               f.get("finding_type", ""), C.as_text(f.get("rule")), C.as_text(f.get("field"))))
    for i, f in enumerate(unique, 1):
        f["finding_id"] = f"F{i:03d}"
    result["findings"] = unique
    by_rule: dict[str, list[str]] = {}
    for f in unique:
        by_rule.setdefault(f["rule"], []).append(f["finding_id"])
    for row in result.get("checklist_coverage") or []:
        ids: list[str] = []
        for rule in row.get("related_rules") or []:
            for fid in by_rule.get(rule, []):
                if fid not in ids:
                    ids.append(fid)
        row["related_finding_ids"] = ids


def contract_aliases(result: dict[str, Any]) -> dict[str, Any]:
    """Tolerant alias map for output_contract field names (engine values always win)."""
    m = result.get("coverage_metrics") or {}
    limits_boundary = {"limits": result.get("limits", []), "uncertainty": result.get("uncertainty", []),
                       "scope_note": m.get("scope_note"), "denominator_rule": (result.get("reference_freeze") or {}).get("denominator_rule")}
    aliases: dict[str, Any] = {
        "summary": result.get("summary"), "摘要": result.get("summary"), "结果摘要": result.get("summary"),
        "coverage_metrics": m, "metrics": m, "coverage": m, "覆盖率": m, "coverage_summary": result.get("summary"),
        "known_set_recall": m.get("known_set_recall"), "recall": m.get("known_set_recall"), "coverage_rate": m.get("known_set_recall"),
        "coverage_matrix": result.get("coverage_matrix"), "hit_matrix": result.get("coverage_matrix"),
        "reference_hit_matrix": result.get("coverage_matrix"), "per_reference_status": result.get("coverage_matrix"),
        "missed_references": result.get("missed_references"), "missed": result.get("missed_references"),
        "misses": result.get("missed_references"), "miss_list": result.get("missed_references"),
        "miss_classification": result.get("miss_classification"), "miss_categories": result.get("miss_classification"),
        "遗漏分析": result.get("miss_classification"), "漏检说明": result.get("missed_references"),
        "supplementary_search": result.get("supplementary_search"), "supplementary": result.get("supplementary_search"),
        "supplement_results": result.get("supplementary_search"), "supplementary_results": result.get("supplementary_search"),
        "iteration_results": result.get("supplementary_search"),
        "reference_freeze": result.get("reference_freeze"), "frozen_references": result.get("frozen_reference_set"),
        "reference_set": result.get("frozen_reference_set"), "known_set": result.get("frozen_reference_set"),
        "reference_set_frozen": result.get("frozen_reference_set"),
        "candidate_set": result.get("candidate_set"), "candidates": result.get("candidate_set"),
        "candidate_results": result.get("candidate_set"), "search_results": result.get("candidate_set"),
        "retrieved_candidates": result.get("candidate_set"), "candidate_documents": result.get("candidate_set"),
        "ranking": result.get("ranking_and_screening"), "ranked_candidates": result.get("ranking_and_screening"),
        "ranking_and_screening": result.get("ranking_and_screening"), "screening_results": result.get("ranking_and_screening"),
        "screening": result.get("ranking_and_screening"), "排序筛选结果": result.get("ranking_and_screening"),
        "search_protocol": result.get("search_protocol"), "query_log": result.get("sources"), "query_history": result.get("sources"),
        "queries": result.get("sources"), "queries_log": result.get("sources"), "检索协议": result.get("search_protocol"),
        "sources": result.get("sources"), "evidence_ledger": result.get("evidence_ledger"),
        "evidence": result.get("evidence_ledger"), "checklist_coverage": result.get("checklist_coverage"),
        "declared_items": result.get("checklist_coverage"), "checklist": result.get("checklist_coverage"),
        "检查项覆盖": result.get("checklist_coverage"), "检查项覆盖矩阵": result.get("checklist_coverage"),
        "facets": result.get("checklist_coverage"), "facet_coverage": result.get("facet_coverage") or result.get("checklist_coverage"),
        "findings": result.get("findings"), "typed_findings": result.get("findings"),
        "status": result.get("status"), "运行状态": result.get("status"), "result_status": result.get("status"),
        "status_info": result.get("状态说明"), "结果状态": result.get("状态说明") or result.get("status"),
        "uncertainty": result.get("uncertainty"), "uncertainties": result.get("uncertainty"),
        "limits": result.get("limits"), "limitations": result.get("limits"), "依据与边界": limits_boundary,
        "change_records": result.get("change_records"), "changes": result.get("change_records"),
        "coverage_report_path": "coverage_report.md", "coverage_report_file": "coverage_report.md",
        "报告文件": "coverage_report.md",
        "审查报告": {"summary": result.get("summary"), "检索结果": result.get("检索结果"),
                     "证据记录": result.get("证据记录"), "状态说明": result.get("状态说明")},
        "分析报告": {"summary": result.get("summary"), "coverage_metrics": m,
                     "miss_classification": result.get("miss_classification"),
                     "supplementary_search": result.get("supplementary_search")},
    }
    # Normalized-name lookup for tolerant matching of output_contract keys.
    norm_aliases: dict[str, Any] = {}
    for k, v in aliases.items():
        if v is not None:
            norm_aliases[_ckey_norm(k)] = v

    class _NormAliasDict(dict):
        def __contains__(self, key: Any) -> bool:
            return super().__contains__(key) or _ckey_norm(key) in norm_aliases

        def __getitem__(self, key: Any) -> Any:
            if super().__contains__(key):
                return super().__getitem__(key)
            nk = _ckey_norm(key)
            if nk in norm_aliases:
                return norm_aliases[nk]
            # Conservative keyword fallback for unknown contract keys -> real computed section.
            return _fallback_alias(key, result)

        def get(self, key: Any, default: Any = None) -> Any:
            try:
                val = self[key]
            except KeyError:
                return default
            return default if val is None else val

    return _NormAliasDict(aliases)


def _ckey_norm(k: Any) -> str:
    return re.sub(r"[_\-\s]+", "", C.as_text(k)).casefold()


def _fallback_alias(name: Any, result: dict[str, Any]) -> Any:
    n = _ckey_norm(name)
    if not n or name in ("case_id", "output_contract", "output_contract_fields"):
        return None
    m = result.get("coverage_metrics") or {}
    if any(t in n for t in ("marginalgain", "补检增益")):
        return (result.get("supplementary_search") or {}).get("marginal_gain")
    if "recall" in n or ("覆盖" in n and "矩阵" not in n and "检查" not in n):
        if "rate" in n or "recall" in n or "率" in n:
            return m.get("known_set_recall")
        return m
    if "matrix" in n or "矩阵" in n:
        return result.get("coverage_matrix") if "检查" not in n and "check" not in n else result.get("checklist_coverage")
    if any(t in n for t in ("miss", "omission", "遗漏", "漏检")):
        return result.get("miss_classification") if "class" in n or "分类" in n else result.get("missed_references")
    if any(t in n for t in ("supplement", "iteration", "补检", "补充", "迭代")):
        return result.get("supplementary_search")
    if any(t in n for t in ("candidate", "检索结果", "候选", "文献列表")):
        return result.get("candidate_set") if "结果" not in n and "screen" not in n else result.get("检索结果")
    if any(t in n for t in ("query", "queries", "protocol", "查询", "检索式", "协议")):
        return result.get("search_protocol")
    if any(t in n for t in ("reference", "参考集", "参考作品")):
        return result.get("frozen_reference_set") if "freeze" not in n and "冻结" not in n else result.get("reference_freeze")
    if any(t in n for t in ("check", "检查", "question", "问题")):
        return result.get("checklist_coverage")
    if any(t in n for t in ("evidence", "证据")):
        return result.get("evidence_ledger") or result.get("证据记录")
    if any(t in n for t in ("status", "状态")):
        return result.get("状态说明")
    if any(t in n for t in ("limit", "uncertain", "限制", "不确定", "边界")):
        return {"limits": result.get("limits"), "uncertainty": result.get("uncertainty")}
    return None


def attach_rubric(result: dict[str, Any]) -> dict[str, Any]:
    metrics = result.get("coverage_metrics") or {}
    cand_list = result.get("candidate_set") or []
    matrix_list = result.get("coverage_matrix") or []
    rank_list = result.get("ranking_and_screening") or []
    sources_list = result.get("sources") or []
    checklist_list = result.get("checklist_coverage") or []
    findings_list = result.get("findings") or []
    comp = result.get("supplementary_search") or {}
    rf = result.get("reference_freeze") or {}
    imp = result.get("import_state_summary") or {}
    rg = result.get("reference_graph_summary") or {}
    result["检索结果"] = {
        "候选文献": [{"work_key": r.get("work_key"), "rank": r.get("rank"), "title": r.get("title"),
                      "doi": r.get("doi"), "pmid": r.get("pmid"), "year": r.get("year"),
                      "sources": r.get("sources"), "record_ids": r.get("record_ids"),
                      "screening_decision": r.get("screening_decision"),
                      "matched_reference_ids": r.get("matched_reference_ids"),
                      "text_scope": r.get("text_scope")}
                     for r in rank_list if isinstance(r, dict)],
        "排序/筛选结果": [{"rank": r.get("rank"), "work_key": r.get("work_key"),
                          "screening_decision": r.get("screening_decision"),
                          "relevance_rationale": r.get("relevance_rationale")} for r in rank_list if isinstance(r, dict)],
        "排序与筛选完整证据位置": "顶层 ranking_and_screening 字段（含证据切片 locator）",
        "逐参考命中状态摘要": [{"ref_id": r.get("ref_id"), "status": r.get("status"), "covered": r.get("covered"),
                              "baseline_status": r.get("baseline_status"),
                              "match_method": (r.get("match") or {}).get("method")} for r in matrix_list if isinstance(r, dict)],
        "逐参考命中矩阵位置": "顶层 coverage_matrix 字段与 coverage_matrix.jsonl 文件",
        "元数据": [{"doi": c.get("doi"), "pmid": c.get("pmid"), "year": c.get("year"), "title": c.get("title"),
                    "journal": (c.get("metadata") or [{}])[0].get("journal") if c.get("metadata") else None,
                    "text_scope": c.get("text_scope"), "retracted": c.get("retracted")}
                   for c in cand_list if isinstance(c, dict)],
        "来源定位": [{"work_key": c.get("work_key"), "record_ids": c.get("record_ids"),
                      "source_names": sorted({C.as_text((s or {}).get("name")) for s in (c.get("sources") or []) if isinstance(s, dict)}),
                      "query_ids": sorted({C.as_text(p.get("query_id")) for p in (c.get("retrieval_provenance") or [])
                                           if isinstance(p, dict) and p.get("query_id")})}
                     for c in cand_list if isinstance(c, dict)],
        "覆盖率": metrics,
        "遗漏说明": [{"ref_id": r.get("ref_id"), "title": (r.get("reference") or {}).get("title"),
                      "status": r.get("status"),
                      "primary_reason": (r.get("miss_analysis") or {}).get("primary_reason"),
                      "primary_category_zh": (r.get("miss_analysis") or {}).get("primary_category_zh")}
                     for r in (result.get("missed_references") or []) if isinstance(r, dict)],
        "漏检分类汇总": {"unresolved_total": (result.get("miss_classification") or {}).get("unresolved_total"),
                         "primary_category_counts": (result.get("miss_classification") or {}).get("primary_category_counts"),
                         "baseline_to_supplementary_transition": (result.get("miss_classification") or {}).get("baseline_to_supplementary_transition"),
                         "完整分类表字段": "miss_classification / miss_classification.json"},
        "补检增益": {k: comp.get(k) for k in ("before", "after", "marginal_gain", "newly_covered_ref_ids",
                                             "miss_reduction", "basis", "declared_query_marginal_gain",
                                             "unlinked_records_marginal_gain", "remaining_missed_ref_ids")},
        "补检完整轮次位置": "顶层 supplementary_search 字段与 supplementary_search.json",
        "残余遗漏ref_ids": comp.get("remaining_missed_ref_ids") or [],
        "参考集冻结概况": {"reference_count_unique": rf.get("reference_count_unique"),
                          "duplicates_merged_count": rf.get("duplicates_merged_count"),
                          "unusable_reference_count": rf.get("unusable_reference_count"),
                          "denominator_rule": rf.get("denominator_rule")},
        "候选质量标记": {"retracted_candidates": sum(1 for c in cand_list if isinstance(c, dict) and c.get("retracted")),
                         "candidate_works_unique": result.get("unique_candidate_works"),
                         "candidate_records_imported": result.get("documents_indexed"),
                         "staging_unimported_records": result.get("records_in_staging_not_imported")},
    }
    result["证据记录"] = {
        "参考集冻结摘要": {k: rf.get(k) for k in ("sha256", "reference_count_unique", "duplicates_merged_count",
                                                  "unusable_reference_count", "denominator_rule", "denominator_rule_zh")},
        "参考集冻结完整台账位置": "顶层 reference_freeze 与 frozen_reference_set 字段",
        "逐条命中与证据": {"条数": len(matrix_list), "证据字段位置": "顶层 evidence_ledger（[{ref_id, evidence}]）与 coverage_matrix[].evidence"},
        "核验方法": "Each evidence quote equals original source field text[start:end]; locator.document_id identifies the candidate record and locator.unit indexes its normalized units (for PDF pages also carries page). recall = covered / frozen unique reference works; marginal gain = |covered_after - covered_before| on ref_id sets.",
        "查询字段来源": [{"query_id": q.get("query_id"), "query": q.get("query"), "source": q.get("source"),
                          "fields": q.get("fields"), "date_from": q.get("date_from"), "date_to": q.get("date_to"),
                          "date_searched": q.get("date_searched"), "has_returned_ids": q.get("has_returned_ids"),
                          "returned_ids_count": q.get("returned_ids_count")} for q in sources_list if isinstance(q, dict)],
        "检索协议摘要": (result.get("search_protocol") or {}).get("prisma_s_domain_facts"),
        "排序与筛选依据": "rank 按 relevance_score（参考命中/判相关标签加权 + 范围词重叠证据）及年份、work_key 稳定排序；各候选相关性引文见 ranking_and_screening[].evidence",
        "补检前后摘要": {"before": comp.get("before"), "after": comp.get("after"), "marginal_gain": comp.get("marginal_gain"),
                        "basis_note": comp.get("basis_note_zh")},
        "检查项覆盖矩阵摘要": {"总数": len(checklist_list),
                              "计数": (result.get("summary") or {}).get("checklist_counts") or _cl_counts(checklist_list),
                              "明细字段": "顶层 checklist_coverage"},
        "类型化发现规则索引": [{"finding_id": f.get("finding_id"), "finding_type": f.get("finding_type"),
                              "severity": f.get("severity"), "rule": f.get("rule"), "message": f.get("message")}
                             for f in findings_list if isinstance(f, dict) and f.get("severity") != "info"],
        "本地导入状态计数": imp.get("counts"),
        "引用追踪证据计数": {"links_to_reference_works": rg.get("links_to_reference_works"),
                            "missed_refs_with_inbound_citation_evidence": rg.get("missed_refs_with_inbound_citation_evidence")},
        "复算入口": result.get("independent_recompute"),
        "核验方法": "Each evidence quote is the exact source_field[start:end] on the original supplied field unit (locator.unit indexes normalized record units); recall = covered / frozen unique reference works; supplementary marginal gain = |covered_after - covered_before| over ref_id sets. 证据切片可按 locator.document_id + source_field 回查原始字段。",
    }
    completed = [
        f"参考集冻结：{metrics.get('reference_total_after_internal_dedup')} 个唯一参考作品（去重规则已记录）",
        f"逐篇命中核验：确认覆盖 {metrics.get('covered_references')}，确定未命中 {metrics.get('unmatched_references')}，待身份裁决 {metrics.get('awaiting_adjudication')}",
        "漏检分类与补检边际收益核算（见 coverage_metrics / miss_classification / supplementary_search）",
        "候选去重、相关性依据与排序/筛选输出",
    ]
    unfinished: list[str] = []
    if metrics.get("awaiting_adjudication"):
        unfinished.append(f"{metrics['awaiting_adjudication']} 个参考作品的身份匹配待人工裁决（ref_id 见 未完成明细/missed_references）")
    if (result.get("reference_freeze") or {}).get("unusable_reference_count"):
        unfinished.append("部分不可解析参考条目未进入分母，需补全标识后复核")
    rec_by_state = (result.get("import_state_summary") or {}).get("record_ids_by_state") or {}
    stg_rec = result.get("import_state_summary") or {}
    if stg_rec.get("staging_only_recoverable_count"):
        unfinished.append(f"{stg_rec['staging_only_recoverable_count']} 篇未覆盖参考在本地未导入暂存文件中存在匹配记录，完成本地增量导入后可覆盖（非远程库漏收，ref_ids 见 import_state_summary）")
    for u in (rec_by_state.get("import_failed_or_timeout") or [])[:20]:
        unfinished.append(f"本地导入失败/超时记录 {u} 未完成索引导入（organizer-local state）")
    if result.get("status") == "blocked":
        unfinished.append("内部算术复核未通过，结果已标记 blocked，勿直接采信未通过项")
    empty_q = [q["query_id"] for q in sources_list if isinstance(q, dict) and q.get("query_id") and q.get("has_returned_ids") and not q.get("returned_ids")]
    empty_items: list[Any] = list(empty_q)
    if not cand_list and result.get("status") not in ("undetermined",):
        empty_items.append("candidate_set")
    conflicts: list[Any] = []
    for f in findings_list:
        if isinstance(f, dict) and (f.get("finding_type") == "fact_error" or f.get("rule") in {"coverage.screening_label_conflict", "coverage.reference_candidate_doi_differs"}):
            conflicts.append({"rule": f.get("rule"), "message": f.get("message"),
                              "location": f.get("location"), "ref_ids": f.get("ref_ids")})
    access: list[Any] = []
    for o in (result.get("omissions") or []):
        if isinstance(o, dict) and o.get("kind") == "access_restricted_no_metadata":
            access.append({"type": "access_restricted_metadata_missing", "record": o.get("id"), "reason": o.get("reason")})
    for msg in (result.get("limits") or []):
        if isinstance(msg, str) and ("Material not checked" in msg or "remote URL material" in msg):
            access.append(msg)
    result["状态说明"] = C.status_block(
        result.get("status"), completed, unfinished, empty_items, conflicts, access, result.get("uncertainty") or [])
    result["状态说明"]["未完成明细"] = {
        "awaiting_adjudication_ref_ids": sorted(r["ref_id"] for r in matrix_list if isinstance(r, dict) and r.get("ref_id") and r.get("status") == "awaiting_adjudication"),
        "unmatched_missed_ref_ids": sorted(r["ref_id"] for r in matrix_list if isinstance(r, dict) and r.get("ref_id") and r.get("status") == "missed"),
        "returned_ids_not_exported_query_ids": [q["query_id"] for q in sources_list if isinstance(q, dict) and q.get("query_id") and not q.get("has_returned_ids")],
    }
    result["evidence_ledger"] = [{"ref_id": row.get("ref_id"), "evidence": row.get("evidence") or []}
                                 for row in matrix_list if isinstance(row, dict)]
    result["运行状态"] = result.get("status")
    return result


def _cl_counts(checklist_list: list[Any]) -> dict[str, int]:
    out = {"pass": 0, "problem": 0, "pending": 0, "not_checked": 0}
    for row in checklist_list:
        if isinstance(row, dict) and row.get("status") in out:
            out[row["status"]] += 1
    return out


def attach_summary(result: dict[str, Any]) -> dict[str, Any]:
    m = result.get("coverage_metrics") or {}
    comp = result.get("supplementary_search") or {}
    total = m.get("reference_total_after_internal_dedup") or 0
    cov = m.get("covered_references") or 0
    base_cov = (comp.get("before") or {}).get("covered_references")
    unmatched = m.get("unmatched_references") or 0
    awaiting = m.get("awaiting_adjudication") or 0
    recall = m.get("known_set_recall")
    gain = comp.get("marginal_gain") or 0
    if total and cov == total and awaiting == 0:
        cov_status = "complete_coverage"
        cov_label = "冻结参考集全部命中"
        concl = (f"冻结参考集 {total} 个唯一作品全部命中（基线命中 {base_cov}/{total}，补检后 {cov}/{total}，known_set_recall=1.0）；"
                 f"确定未命中 0 篇，待裁决 0 篇；残余遗漏为 0。")
    elif unmatched == 0 and awaiting > 0:
        cov_status = "identity_adjudication_pending"
        cov_label = "无确定未命中，但存在身份待裁决项"
        concl = f"冻结参考集 {total} 个作品已确认命中 {cov} 个，另 {awaiting} 个近似候选待人工身份裁决，无确定未命中记录。"
    else:
        cov_status = "residual_omissions_present"
        cov_label = "存在参考集未命中/残余遗漏"
        concl = (f"冻结参考集 {total} 个唯一作品中确认覆盖 {cov} 个（known_set_recall={recall}）："
                 f"基线覆盖 {base_cov}/{total}，补检后净新增覆盖 {gain} 篇（边际增益 marginal_gain={gain}），"
                 f"剩余确定未命中 {unmatched} 篇、身份待裁决 {awaiting} 篇；所有未确认覆盖条目均已逐条列出并分类归因。")

    checklist = result.get("checklist_coverage") or []
    cl_counts = {"pass": 0, "problem": 0, "pending": 0, "not_checked": 0}
    for row in checklist:
        st = row.get("status")
        if st in cl_counts:
            cl_counts[st] += 1
    non_info = [f for f in result.get("findings", []) if isinstance(f, dict) and f.get("severity") != "info"]
    ft_counts = {k: 0 for k in CI.FINDING_TYPES}
    for f in non_info:
        ft = f.get("finding_type")
        if ft in ft_counts:
            ft_counts[ft] += 1
    sev_counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    for f in result.get("findings", []):
        if isinstance(f, dict) and f.get("severity") in sev_counts:
            sev_counts[f["severity"]] += 1

    top_findings = []
    for f in non_info[:5]:
        top_findings.append({
            "finding_id": f.get("finding_id"), "finding_type": f.get("finding_type"),
            "finding_type_zh": f.get("finding_type_zh"), "severity": f.get("severity"),
            "rule": f.get("rule"), "message": f.get("message"), "ref_ids": f.get("ref_ids") or [],
            "recommendation": f.get("recommendation"),
        })
    arith = result.get("arithmetic_recompute") or {}
    result["summary"] = {
        "结论概述": concl,
        "运行状态": result.get("status"),
        "覆盖状态": cov_status, "覆盖结论": cov_label,
        "reference_total": total, "covered_references": cov,
        "baseline_covered_references": base_cov,
        "baseline_known_set_recall": (comp.get("before") or {}).get("known_set_recall"),
        "known_set_recall": recall, "known_set_miss_rate": m.get("known_set_miss_rate"),
        "missed_references": m.get("missed_references"),
        "unmatched_references": unmatched, "awaiting_adjudication": awaiting,
        "supplementary_marginal_gain": gain,
        "supplementary_newly_covered_ref_ids": comp.get("newly_covered_ref_ids") or [],
        "remaining_missed_ref_ids": comp.get("remaining_missed_ref_ids") or [],
        "candidate_works_unique": result.get("unique_candidate_works"),
        "candidate_records_imported": result.get("documents_indexed"),
        "candidate_precision": m.get("candidate_precision"),
        "absolute_coverage": m.get("absolute_coverage"),
        "checklist_counts": cl_counts, "checklist_total": len(checklist),
        "finding_type_counts": ft_counts,
        "finding_type_counts_scope": "仅统计 severity 为 high/medium/low 的实质发现；severity=info 的口径说明单列 informational_notes_count",
        "informational_notes_count": sev_counts["info"],
        "severity_counts": sev_counts,
        "most_severe_findings": top_findings,
        "arithmetic_verified": bool(arith.get("valid", (result.get("independent_recompute") or {}).get("closure_holds"))),
        "scope_note": "分子分母来自冻结参考集与声明命中规则；只使用组织方提供的本地快照与查询/导入记录，未执行实时远程检索，不声称全球覆盖率、全球新颖性或未核验的全文/引用状态。",
        "status_semantics": "status=clean 表示本覆盖分析交付完整且无待人工接管的数据异常（允许存在已逐条如实列出的残余漏检）；status=review 表示存在待身份裁决、不可解析丢弃记录或不可推导契约字段；undetermined 表示材料/输入不可运行。checklist 的 pass/problem/pending/not_checked 分别表示通过/该检查项查实问题或确认漏检/待人工或标签复核/超出本地快照边界未检查。",
    }
    # Put summary and core verdict fields at the very top of JSON insertion order for file readers.
    priority = ["schema_version", "case_id", "status", "运行状态", "summary", "arithmetic_recompute", "coverage_metrics",
                "miss_classification", "missed_references", "checklist_coverage", "findings",
                "supplementary_search", "coverage_matrix", "reference_freeze", "frozen_reference_set",
                "candidate_set", "ranking_and_screening", "检索结果", "证据记录", "状态说明",
                "limits", "uncertainty", "change_records", "sources", "search_protocol"]
    ordered: dict[str, Any] = {}
    for k in priority:
        if k in result:
            ordered[k] = result[k]
    for k, v in result.items():
        if k not in ordered:
            ordered[k] = v
    result.clear()
    result.update(ordered)
    return result
