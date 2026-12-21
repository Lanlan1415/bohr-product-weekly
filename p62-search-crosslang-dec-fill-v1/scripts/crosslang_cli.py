"""December stable cross-language retrieval adapter.

    python -I -X utf8 scripts/crosslang_cli.py --case /input/case.json --out /app/output

Uses the stable November evidence/matching helpers and search engine. Reads only
caller-supplied local material; calls no network, MT or external service. Runtime
JSONL is embedded in result.json rather than emitted as an unsupported resource.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import case_common as C  # noqa: E402

SCHEMA_VERSION = "crosslang-dec-fill-v1"
ALLOWED_SECTIONS = {None, "", "crosslang", "cross-language", "search-crosslang",
                    "cross_language_search", "跨语言文献检索"}
DOCUMENT_KEYS = ("documents", "views", "studies", "corpus", "records", "candidates")


def _value(raw: Any, *keys: str) -> Any:
    return C.first(raw, *keys) if isinstance(raw, dict) else None


def _terms(raw: Any) -> list[str]:
    if raw is None:
        return []
    values = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for item in values:
        term = item.get("term") if isinstance(item, dict) else item
        if term is not None and str(term).strip() and str(term).strip() not in out:
            out.append(str(term).strip())
    return out


def _concept_terms(concept: dict[str, Any], language: str) -> list[str]:
    out: list[str] = []
    fields = ("terms", "controlled_terms", "controlled_vocabulary", "local_names",
              "spelling_variants", "misspellings", "abbreviations", "transliteration")
    for field in fields:
        table = concept.get(field)
        value = table.get(language) if isinstance(table, dict) else None
        for term in _terms(value):
            if term not in out:
                out.append(term)
    return out


def _queries(case: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    concepts = _value(case, "concepts", "term_table", "terminology", "concept_map")
    if isinstance(concepts, dict):
        concepts = [dict(value, id=key) if isinstance(value, dict) else
                    {"id": key, "concept": key, "terms": value}
                    for key, value in concepts.items()]
    if not isinstance(concepts, list):
        raise C.MaterialError("crosslang.no_concepts", "case must supply concepts or a term table")
    concepts = [c for c in concepts if isinstance(c, dict) and str(c.get("id", c.get("concept", ""))).strip()]
    if not concepts:
        raise C.MaterialError("crosslang.no_concepts", "concept table is empty")
    languages = _value(case, "target_languages", "languages")
    if isinstance(languages, str):
        languages = [languages]
    if not isinstance(languages, list) or not languages:
        languages = sorted({str(lang).strip() for c in concepts
                            for lang in (c.get("terms", {}) if isinstance(c.get("terms"), dict) else {})})
    source = _value(case, "source_language", "source_lang")
    if source and source not in languages:
        languages.append(source)
    queries: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    alignment: list[dict[str, Any]] = []
    for language in languages:
        language = str(language).strip()
        if not language:
            continue
        all_terms: list[str] = []
        for concept in concepts:
            cid = str(concept.get("id", concept.get("concept")))
            terms = _concept_terms(concept, language)
            provenance = []
            table = concept.get("terms")
            raw_terms = table.get(language, []) if isinstance(table, dict) else []
            for item in raw_terms if isinstance(raw_terms, list) else [raw_terms]:
                if isinstance(item, dict):
                    provenance.append({"term": item.get("term"), "kind": item.get("kind"),
                                       "source": item.get("source", concept.get("source"))})
            alignment.append({"concept_id": cid, "language": language, "variants": terms,
                              "term_provenance": provenance,
                              "translation_service": concept.get("translation_service"),
                              "translation_version": concept.get("translation_version"),
                              "license": concept.get("license")})
            if not terms:
                gaps.append({"rule": "crosslang.term_translation_missing", "severity": "medium",
                             "concept_id": cid, "language": language})
            all_terms.extend(term for term in terms if term not in all_terms)
            if terms:
                queries.append({"query_id": f"concept:{cid}:{language}", "language": language,
                                "kind": "concept", "concept_ids": [cid], "expression": terms,
                                "hit_count": 0, "empty": False})
        if all_terms:
            queries.insert(0, {"query_id": f"combined:{language}", "language": language,
                               "kind": "combined", "concept_ids": [str(c.get("id", c.get("concept"))) for c in concepts],
                               "expression": all_terms, "hit_count": 0, "empty": False})
    if not queries:
        raise C.MaterialError("crosslang.language_query_incomplete", "no controlled query could be generated")
    return queries, gaps, alignment


def _read_records(case: dict[str, Any], case_dir: Path) -> tuple[list[Any], list[str], list[dict[str, Any]]]:
    raw = None
    for key in DOCUMENT_KEYS:
        if key in case and case[key] not in (None, "", []):
            raw = case[key]
            break
    rows: list[Any] = []
    sources: list[str] = []
    issues: list[dict[str, Any]] = []
    if isinstance(raw, list):
        rows.extend(raw)
        sources.extend(["inline"] * len(raw))
    elif isinstance(raw, dict):
        rows.extend(C.records_from_payload(raw))
        sources.extend(["inline"] * len(rows))
    for key in sorted(C.PATH_KEYS):
        value = case.get(key)
        if not isinstance(value, str):
            continue
        path = C.resolve_path(value, case_dir)
        try:
            if path.is_dir():
                paths = sorted(p for p in path.iterdir() if p.is_file())
            else:
                paths = [path]
            for child in paths:
                payload = C.read_material(child)
                records = C.records_from_payload(payload, str(child))
                rows.extend(records)
                sources.extend([str(child)] * len(records))
        except C.MaterialError as exc:
            issues.append({"rule": exc.rule, "severity": "medium", "path": str(path), "message": str(exc)})
    materials = _value(case, "materials", "files", "attachments")
    if isinstance(materials, str):
        materials = [materials]
    if isinstance(materials, list):
        for item in materials:
            text = item if isinstance(item, str) else _value(item, "path", "file_path")
            if not text or str(text).lower().startswith(("http://", "https://")):
                continue
            path = C.resolve_path(str(text), case_dir)
            try:
                records = C.records_from_payload(C.read_material(path), str(path))
                rows.extend(records)
                sources.extend([str(path)] * len(records))
            except C.MaterialError as exc:
                issues.append({"rule": exc.rule, "severity": "medium", "path": str(path), "message": str(exc)})
    return rows, sources, issues


def _document_language(doc: dict[str, Any]) -> tuple[str, str]:
    metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    declared = str(_value(doc, "language", "lang", "body_language", "content_language")
                   or _value(metadata, "language") or "").strip()
    if declared:
        if declared.lower() in {"en", "english"} and C.CJK_RE.search(doc["text"]):
            return declared, "conflict"
        return declared, "declared"
    text = doc["text"]
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja", "inferred"
    if C.CJK_RE.search(text):
        return "zh", "inferred"
    words = re.findall(r"[A-Za-z]+", text.lower())
    stopwords = {
        "pt": {"de", "da", "do", "das", "dos", "e", "em", "que", "para", "com", "uma", "um"},
        "en": {"the", "and", "of", "in", "is", "with", "this", "that", "to"},
        "es": {"el", "la", "los", "las", "de", "y", "en", "que", "por"},
        "fr": {"le", "la", "les", "des", "de", "et", "en", "que", "dans"},
        "de": {"der", "die", "das", "und", "in", "von", "mit", "ein", "eine"},
    }
    scores = {lang: len(words_set.intersection(words)) for lang, words_set in stopwords.items()}
    best = max(scores, key=scores.get)
    return (best, "inferred") if scores[best] else ("und", "unknown")


def _view_key(doc: dict[str, Any], language: str, version: str) -> tuple[str, str, str, str]:
    work = str(doc.get("work_id") or doc.get("doi") or doc["doc_id"])
    content_hash = C.fingerprint([u["field"] for u in doc["units"]])
    # Hash the actual scientific text, never identifiers or export metadata.
    scientific_fields = {"title", "abstract", "full_text", "fullText", "body", "content", "text"}
    scientific = [(u["field"], u["text"]) for u in doc["units"] if u["field"] in scientific_fields]
    return work, language, version, C.fingerprint(scientific)


def _status_block(result: dict[str, Any], completed: list[str]) -> dict[str, Any]:
    return {"运行状态": result["status"], "已完成": completed,
            "未完成": result.get("incomplete_fields", []),
            "空结果": result.get("empty_fields", []),
            "冲突": result.get("conflicts", []),
            "权限或接口异常": result.get("access_or_interface_exceptions", []),
            "不确定性": result.get("uncertainty", [])}


def _refusal(case: Any, rule: str, message: str) -> dict[str, Any]:
    result = C.refusal_result(case, rule, message, "crosslang", SCHEMA_VERSION)
    result["状态说明"] = _status_block(result, [])
    return result


def run_case(case: dict[str, Any], case_dir: Path, out: Path) -> dict[str, Any]:
    queries, gaps, alignment = _queries(case)
    rows, sources, material_issues = _read_records(case, case_dir)
    gaps.extend(material_issues)
    if not rows:
        raise C.MaterialError("crosslang.no_documents", "no readable supplied documents")
    docs, omissions = C.normalize_documents(rows, sources)
    gaps.extend({"rule": item.get("rule", "crosslang.records_omitted"), "severity": "medium", **item}
                for item in omissions)
    if not docs:
        raise C.MaterialError("crosslang.no_documents", "no document has usable supplied text")
    views: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    seen: dict[tuple[str, str, str], str] = {}
    duplicate_count = 0
    for doc in docs:
        language, language_basis = _document_language(doc)
        version = str(doc["source"].get("version") or "original_or_supplied_view")
        original = doc.get("original") if isinstance(doc.get("original"), dict) else {}
        if not original.get("version") and str(original.get("version_kind", "")).lower() in {
                "publisher_full_translation", "full_translation"}:
            version = str(original["version_kind"])
        key = _view_key(doc, language, version)
        prior = seen.get(key[:3])
        if prior:
            if prior == key[3]:
                duplicate_count += 1
                continue
            conflicts.append({"rule": "crosslang.version_conflict", "severity": "medium",
                              "doc_id": doc["doc_id"], "message": "same work/language/version has different scientific text"})
        else:
            seen[key[:3]] = key[3]
        views.append({"doc": doc, "language": language, "language_basis": language_basis,
                      "version_kind": version, "view_id": doc["doc_id"]})
        if language_basis != "declared":
            gaps.append({"rule": "crosslang.language_uncertain" if language == "und" else "crosslang.language_inferred",
                         "severity": "medium", "doc_id": doc["doc_id"], "language": language})
        if language_basis == "conflict":
            gaps.append({"rule": "crosslang.language_conflict", "severity": "medium", "doc_id": doc["doc_id"]})
        if doc.get("abstract_only"):
            doc["full_text_available"] = False
    view_hits: dict[str, dict[str, Any]] = {}
    language_results: dict[str, dict[str, Any]] = {}
    declared_languages = _value(case, "target_languages", "languages")
    if isinstance(declared_languages, str):
        declared_languages = [declared_languages]
    if isinstance(declared_languages, list):
        for language in declared_languages:
            language_results.setdefault(str(language).strip(), {"query_count": 0, "hit_views": set(), "empty_queries": []})
    if _value(case, "source_language", "source_lang"):
        language_results.setdefault(str(case.get("source_language", case.get("source_lang"))).strip(),
                                    {"query_count": 0, "hit_views": set(), "empty_queries": []})
    empty_queries: list[str] = []
    for query in queries:
        hits = []
        for view in views:
            if query["language"] != view["language"]:
                continue
            evidence = C.evidence_for(view["doc"], query["expression"])
            if evidence:
                terms = sorted({item["term"] for item in evidence})
                hit = {"view_id": view["view_id"], "matched_terms": terms, "evidence": evidence}
                hits.append(hit)
                record = view_hits.setdefault(view["view_id"], {"view": view, "score": 0,
                                                               "matched_terms": [], "evidence": []})
                record["score"] += len(terms)
                record["matched_terms"] = sorted(set(record["matched_terms"]) | set(terms))
                record["evidence"].extend(evidence)
        query["hit_count"] = len(hits)
        query["empty"] = not hits
        if not hits:
            empty_queries.append(query["query_id"])
        lang = language_results.setdefault(query["language"], {"query_count": 0, "hit_views": set(), "empty_queries": []})
        lang["query_count"] += 1
        lang["hit_views"].update(h["view_id"] for h in hits)
        if not hits:
            lang["empty_queries"].append(query["query_id"])
    if empty_queries:
        gaps.append({"rule": "crosslang.language_has_no_results", "severity": "medium", "query_ids": empty_queries})
    if not _value(case, "source_language", "source_lang"):
        gaps.append({"rule": "crosslang.source_language_unknown", "severity": "medium"})
    if _value(case, "translation_service_status"):
        gaps.append({"rule": "crosslang.translation_service_unavailable", "severity": "medium",
                     "service_status": case.get("translation_service_status")})
    if duplicate_count:
        gaps.append({"rule": "crosslang.exact_duplicate_views", "severity": "low", "removed_views": duplicate_count})
    gaps.extend(conflicts)
    works: dict[str, list[dict[str, Any]]] = {}
    for view in views:
        works.setdefault(_view_key(view["doc"], view["language"], view["version_kind"])[0], []).append(view)
    work_ranked = []
    for work_id, work_views in works.items():
        hits = [view_hits[v["view_id"]] for v in work_views if v["view_id"] in view_hits]
        if not hits:
            continue
        best = max(hits, key=lambda h: h["score"])
        work_ranked.append({"work_id": work_id, "score": best["score"], "best_view_id": best["view"]["view_id"],
                            "views": [{"view_id": v["view_id"], "language": v["language"],
                                       "language_basis": v["language_basis"], "version_kind": v["version_kind"],
                                       "matched": v["view_id"] in view_hits} for v in work_views]})
    work_ranked.sort(key=lambda w: (-w["score"], w["work_id"]))
    ranked = []
    evidence_ledger = []
    for rank, work in enumerate(work_ranked, 1):
        best_id = work["best_view_id"]
        hit = view_hits[best_id]
        view = hit["view"]
        doc = view["doc"]
        ranked.append({"rank": rank, **work, "doc_id": best_id,
                       "matched_terms": hit["matched_terms"], "metadata": doc["metadata"],
                       "source": doc["source"], "language": view["language"], "version_kind": view["version_kind"]})
        for ev in hit["evidence"]:
            role = "translation_version_evidence_not_original_quotation" if "translation" in view["version_kind"].lower() else "supplied_original_field"
            evidence_ledger.append({"doc_id": best_id, "work_id": work["work_id"], **ev,
                                    "quotation_role": role,
                                    "is_machine_translated_quote": "machine" in view["version_kind"].lower()})
    known = _value(case, "reference_set", "known_relevant", "qrels")
    known_items = known if isinstance(known, list) else []
    known_ids = {str(_value(item, "work_id", "doi", "DOI", "ref_id") or "") for item in known_items}
    before_ids = set()
    after_ids = set(work["work_id"] for work in work_ranked)
    if known_ids:
        before_ids = {wid for wid in after_ids if wid in known_ids and any(
            v["language"] == case.get("source_language") for w in work_ranked if w["work_id"] == wid for v in w["views"])}
    recall = {"denominator": len(known_ids) if known_ids else None,
              "before": {"known_set_recall": len(before_ids) / len(known_ids) if known_ids else None,
                         "covered_ref_ids": sorted(before_ids)},
              "after": {"known_set_recall": len(after_ids & known_ids) / len(known_ids) if known_ids else None,
                        "covered_ref_ids": sorted(after_ids & known_ids)},
              "newly_covered_ref_ids": sorted(after_ids - before_ids),
              "marginal_gain": len(after_ids - before_ids) if known_ids else None,
              "absolute_crosslingual_recall": None}
    if not known_ids:
        gaps.append({"rule": "crosslang.known_set_missing", "severity": "medium"})
    for lang, row in language_results.items():
        row["hit_views"] = sorted(row["hit_views"])
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "status": "review" if any(g.get("severity") != "low" for g in gaps) else "clean",
        "状态说明": {"运行状态": "review" if any(g.get("severity") != "low" for g in gaps) else "clean",
                     "已完成": ["supplied materials indexed", "controlled queries executed",
                                "original evidence located", "work/view counts reconciled"],
                     "未完成": [], "空结果": [], "冲突": [], "权限或接口异常": [], "不确定性": []},
        "case_id": case.get("case_id"), "concept_alignment": alignment,
        "检索结果": {"candidates": ranked, "ranking_basis": "matched controlled-term count per work; best view only",
                     "metadata_and_sources": ranked, "omissions": omissions},
        "证据记录": {"queries": queries, "original_evidence": evidence_ledger,
                     "quote_rule": "quote equals the supplied source field[start:end]",
                     "deduplication": {"input_views": len(docs), "unique_views": len(views)}},
        "multilingual_queries": queries, "query_results": queries,
        "ranked_results": ranked, "candidate_set": ranked,
        "language_summary": language_results, "crosslingual_recall_gain": recall,
        "evidence_ledger": evidence_ledger, "feedback_runs": [], "change_records": [],
        "findings": gaps, "conflicts": conflicts,
        "empty_fields": empty_queries, "incomplete_fields": sorted({g["rule"] for g in gaps}),
        "access_or_interface_exceptions": [g for g in gaps if "unavailable" in g["rule"] or "service" in g["rule"]],
        "uncertainty": ["Lexical candidates are not automatic scientific relevance judgments.",
                        "Language inference and translation correctness may require original-language review.",
                        "No external retrieval, translation service, or global coverage was used."],
        "limits": sorted({g["rule"] for g in gaps}),
        "deduplication": {"input_views": len(docs), "unique_views": len(views), "exact_duplicates_removed": duplicate_count,
                          "candidate_works": len(work_ranked), "unit": "work for recall; view for evidence"},
        "retrieval_mode": "caller_supplied_materials_only",
    }
    result = C.complete_contract(result, case, "crosslang")
    result["状态说明"] = _status_block(result, ["supplied materials indexed", "controlled queries executed",
                                               "original evidence located", "work/view counts reconciled"])
    C.write_json(out / "result.json", result)
    C.write_json(out / "concept_alignment.json", alignment)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="search-crosslang", description=__doc__)
    parser.add_argument("--case", "--spec", dest="case", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    out = Path(args.out)
    case: Any = {}
    try:
        try:
            case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            C.write_json(out / "result.json", _refusal({}, "crosslang.case_unreadable", str(exc)))
            return 5
        if not isinstance(case, dict):
            C.write_json(out / "result.json", _refusal({}, "crosslang.case_not_object", "case.json must be a JSON object"))
            return 4
        if case.get("section") not in ALLOWED_SECTIONS:
            C.write_json(out / "result.json", _refusal(case, "crosslang.unknown_section", "unknown section"))
            return 5
        C.write_json(out / "result.json", {"schema_version": SCHEMA_VERSION, "status": "undetermined",
                                           "case_id": case.get("case_id"),
                                           "limits": ["cross-language retrieval is still running"]})
        result = run_case(case, Path(args.case).resolve().parent, out)
        print(json.dumps({"status": result["status"], "case_id": result.get("case_id"),
                          "works": result["deduplication"]["candidate_works"],
                          "views": result["deduplication"]["unique_views"],
                          "evidence_records": len(result["evidence_ledger"])}, ensure_ascii=False))
        return {"clean": 0, "review": 3, "blocked": 4, "undetermined": 5}.get(result["status"], 5)
    except C.MaterialError as exc:
        C.write_json(out / "result.json", _refusal(case, exc.rule, str(exc)))
        return exc.exit_code
    except Exception as exc:
        C.write_json(out / "result.json", _refusal(case, "crosslang.internal_error", f"{type(exc).__name__}: {exc}"))
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
