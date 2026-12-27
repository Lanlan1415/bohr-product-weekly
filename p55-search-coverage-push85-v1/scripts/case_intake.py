"""Tolerant, source-bound intake for case.json and local materials.

Never uses retrieved search hits to invent a reference denominator.  Explicitly
declared top-level keys take precedence over nested workflow containers; invalid
explicit scalar shapes (e.g. documents=42) and missing explicit *_path files keep
the documented MaterialError refusal rules, while unrelated material entries
degrade to per-file notes instead of aborting the whole run.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import case_common as C

CANDIDATE_KEYS = (
    "documents", "candidates", "corpus", "candidate_records", "retrieved_records",
    "search_results", "retrieval_results", "studies", "result_records",
    "candidate_pool", "records", "pool", "retrieved", "search_hits", "hits",
)
GENERIC_CANDIDATE_KEYS = {"records", "pool", "retrieved", "results"}
REFERENCE_KEYS = (
    "reference_set", "known_relevant", "known_relevant_set", "known_set",
    "gold_references", "gold_set", "benchmark_references", "relevant_references",
    "expert_reference_list", "expert_list", "reference_list", "references",
    "qrels", "seed_references", "review_references", "guideline_references",
)
QUERY_KEYS = (
    "search_history", "iterations", "queries", "query_history", "search_log",
    "query_log", "query_runs", "runs", "search_rounds",
)
ENVELOPE_KEYS = (
    "crossref_response", "crossref_responses", "europepmc_response", "europepmc_responses",
    "pubmed_response", "pubmed_responses", "responses", "api_responses", "search_responses",
)
NESTED_CONTAINERS = ("input", "inputs", "data", "payload", "workflow", "task", "search", "coverage_workflow",
                     "query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow", "spec")
SKIP_DIR_NAMES = {"out", "output", "work", ".git", "__pycache__", ".pytest_cache", "node_modules", "scripts"}
MATERIAL_SUFFIXES = {".json", ".jsonl", ".csv", ".xml", ".txt", ".pdf"}


def _key_norm(key: Any) -> str:
    return re.sub(r"[_\-\s]+", "", str(key)).casefold()


def _find_real_key(d: dict[str, Any], key: str) -> str | None:
    if key in d:
        return key
    target = _key_norm(key)
    for k in d:
        if _key_norm(k) == target:
            return str(k)
    return None


def container_chain(spec: dict[str, Any]) -> list[dict[str, Any]]:
    chain = [spec]
    seen = {id(spec)}
    for key in NESTED_CONTAINERS:
        sub = spec.get(key)
        if isinstance(sub, dict) and id(sub) not in seen:
            chain.append(sub)
            seen.add(id(sub))
            for k2 in NESTED_CONTAINERS:
                sub2 = sub.get(k2)
                if isinstance(sub2, dict) and id(sub2) not in seen:
                    chain.append(sub2)
                    seen.add(id(sub2))
    # Protocol sub-dicts are valid homes for declared queries / reference lists.
    for pk in ("search_protocol", "protocol", "retrieval_protocol"):
        p = spec.get(pk)
        if isinstance(p, dict) and id(p) not in seen:
            chain.append(p)
            seen.add(id(p))
    return chain


def _looks_like_query_row(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    has_q = C.first(item, "query", "query_string", "search_query", "expression", "query_text") is not None
    has_ret = any(k in item for k in ("returned_ids", "result_ids", "returned_dois", "hit_count", "result_count"))
    has_biblio = any(k in item for k in ("title", "DOI", "doi", "abstract", "authorString", "container-title"))
    return has_q and (has_ret or not has_biblio)


def _is_reference_role(role: str) -> bool:
    r = role.casefold()
    if "candidate" in r or "search_result" in r or "retriev" in r or "corpus" in r:
        return False
    return any(x in r for x in ("reference_set", "known_relevant", "known_set", "qrels", "gold",
                                "benchmark_ref", "ground_truth", "expert_list", "reference_list",
                                "reference_pool", "seed_ref"))


def _is_query_role(role: str) -> bool:
    r = role.casefold()
    return any(x in r for x in ("quer", "search_log", "search_history", "protocol", "iteration", "history")) \
        and not any(x in r for x in ("candidate", "record", "document"))


def _is_context_role(role: str) -> bool:
    r = role.casefold()
    return any(x in r for x in ("guideline", "instruction", "task_description", "prompt", "review_background",
                                "background_pdf", "question_text", "criteria_text"))


def _payload_to_rows(payload: Any, source_label: str, allow_dict_map: bool = True) -> list[Any]:
    if isinstance(payload, dict) and allow_dict_map:
        try:
            return C.records_from_payload(payload, source_label)
        except C.MaterialError:
            vals = list(payload.values())
            if vals and all(isinstance(v, dict) for v in vals) and \
                    any(any(k in v for k in ("title", "DOI", "doi", "abstract", "pmid")) for v in vals):
                rows = []
                for k, v in payload.items():
                    row = dict(v)
                    row.setdefault("id", str(k))
                    rows.append(row)
                return rows
            raise
    return C.records_from_payload(payload, source_label)


def _material_entries(spec: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen = set()
    for container in container_chain(spec):
        for mk in ("materials", "files", "attachments", "input_files", "source_files", "local_files"):
            real = _find_real_key(container, mk)
            if not real:
                continue
            raw = container[real]
            if isinstance(raw, str):
                raw = [raw]
            if not isinstance(raw, list):
                continue
            for item in raw:
                if isinstance(item, str):
                    entry = {"path": item, "role": ""}
                elif isinstance(item, dict):
                    entry = dict(item)
                else:
                    continue
                ident = C.as_text(C.first(entry, "path", "file_path", "filename", "id", "name")) + "|" + C.as_text(entry.get("role"))
                if ident not in seen:
                    seen.add(ident)
                    entries.append(entry)
    return entries


def _read_path_rows(path: Path) -> tuple[list[Any], str]:
    if path.suffix.lower() in {".txt", ".md"}:
        # Text file: treat as a single text record (or list of IDs/DOIs if every line is short).
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines and len(lines) <= 2000 and all(len(ln) < 300 for ln in lines) and \
                sum(1 for ln in lines if C.looks_like_doi(ln) or ln.upper().startswith("PMID")) >= max(1, len(lines) // 2):
            return [{"id": re.sub(r"^(?:[-*•]\s+|\d{1,3}[.)]\s+)", "", ln)} for ln in lines], "text_lines"
        return C.read_material(path), "text"
    payload = C.read_material(path)
    return _payload_to_rows(payload, str(path)), "payload"


def _extract_inline_results_from_queries(containers: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str, str]]:
    found: list[tuple[dict[str, Any], str, str]] = []
    for container in containers:
        for qk in QUERY_KEYS:
            real = _find_real_key(container, qk)
            if not real:
                continue
            raw = container[real]
            items: list[Any] = []
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(v, dict):
                        d = dict(v)
                        d.setdefault("query_id", str(k))
                        items.append(d)
                    else:
                        items.append({"query": v, "query_id": str(k)})
            elif isinstance(raw, list):
                items = list(raw)
            if not isinstance(items, list):
                continue
            for qi, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                qid = C.as_text(C.first(item, "query_id", "id", "name") or f"{qk}-q{qi + 1}")
                for rk in ("results", "hits", "documents", "records", "returned_records", "items"):
                    sub = item.get(rk)
                    if isinstance(sub, dict):
                        sub = sub.get("items") or sub.get("docs") or []
                    if isinstance(sub, list):
                        for rec in sub:
                            if isinstance(rec, dict) and any(k in rec for k in ("title", "DOI", "doi", "abstract", "pmid", "PMID")):
                                r = dict(rec)
                                r.setdefault("query_id", qid)
                                r.setdefault("retrieval_round", C.as_text(C.first(item, "phase", "round", "kind")) or qk)
                                found.append((r, "inline_query_results", f"{qk}[{qi}].{rk}"))
    return found


def collect_raw_candidates(spec: dict[str, Any], case_dir: Path) -> tuple[list[Any], list[str], dict[str, Any]]:
    """Return raw candidate rows, their source labels, and intake diagnostics."""
    containers = container_chain(spec)
    meta: dict[str, Any] = {
        "material_notes": [], "unreadable_materials": [], "skipped_remote_urls": [],
        "reference_material_payloads": [], "reference_material_sources": [],
        "query_material_payloads": [], "query_material_sources": [],
        "context_materials": [], "auto_discovered_files": [], "used_file_paths": [],
        "explicit_candidate_source": None, "reference_candidate_keys": [],
    }
    raw_rows: list[Any] = []
    sources: list[str] = []

    def add_rows(rows: list[Any], label: str, source_names: list[str] | None = None) -> None:
        raw_rows.extend(rows)
        sources.extend(source_names if source_names is not None else [label] * len(rows))

    # 1. Explicit inline candidate keys in container priority order.
    for container in containers:
        for ck in CANDIDATE_KEYS:
            real = _find_real_key(container, ck)
            if not real:
                continue
            value = container[real]
            if value in (None, ""):
                continue
            if value == []:
                continue
            if isinstance(value, str):
                p = C.resolve_path(value, case_dir)
                if p.is_file():
                    rows, _m = _read_path_rows(p)
                    add_rows(rows, str(p))
                    meta["explicit_candidate_source"] = real
                    meta["reference_candidate_keys"].append(real)
                    meta["used_file_paths"].append(str(p.resolve()))
                    break
                if value.strip().lower().endswith((".json", ".jsonl", ".csv", ".pdf", ".txt", ".xml")) or "/" in value or "\\" in value:
                    raise C.MaterialError("search.material_missing", f"declared candidate material path does not exist: {value}")
                continue
            rows = _payload_to_rows(value, f"inline:{real}")
            if ck in GENERIC_CANDIDATE_KEYS and rows and \
                    sum(1 for r in rows if _looks_like_query_row(r)) > len(rows) / 2:
                # It is actually a query log, not candidate records.
                continue
            add_rows(rows, "inline")
            meta["explicit_candidate_source"] = real
            meta["reference_candidate_keys"].append(real)
            break
        if raw_rows:
            break

    # 2. Explicit candidate *_path keys (missing explicit file keeps documented exit-5 rule).
    if not raw_rows:
        for container in containers:
            for ck in CANDIDATE_KEYS:
                path_key = ck + "_path"
                real = _find_real_key(container, path_key)
                if not real or not isinstance(container[real], str) or not container[real].strip():
                    continue
                path = C.resolve_path(container[real], case_dir)
                rows, _mode = _read_path_rows(path)  # raises MaterialError on missing file
                add_rows(rows, str(path))
                meta["explicit_candidate_source"] = path_key
                meta["reference_candidate_keys"].append(path_key)
                meta["used_file_paths"].append(str(path.resolve()))
            if raw_rows:
                break

    # 3. Response envelopes (Crossref message.items / Europe PMC resultList.result / etc.).
    for container in containers:
        for ek in ENVELOPE_KEYS:
            real = _find_real_key(container, ek)
            if not real:
                continue
            val = container[real]
            if isinstance(val, list) and (not val or not isinstance(val[0], dict) or "message" in val[0] or "resultList" in val[0]):
                items = val
            else:
                items = [val]
            for payload in items:
                try:
                    rows = _payload_to_rows(payload, ek)
                    add_rows(rows, f"inline:{ek}")
                    meta["explicit_candidate_source"] = meta["explicit_candidate_source"] or ek
                except C.MaterialError as exc:
                    meta["material_notes"].append(f"{ek}: {exc}")

    # 4. Inline query item results (queries[].results carrying full records).
    inline_q_rows = _extract_inline_results_from_queries(containers)
    for row, label, origin in inline_q_rows:
        add_rows([row], label)
        meta["explicit_candidate_source"] = meta["explicit_candidate_source"] or origin

    # 5. Supplementary candidate collections (always appended so before/after set difference works).
    for container in containers:
        for sk in ("supplementary_documents", "supplemental_documents", "extended_corpus",
                   "supplement_records", "expansion_documents", "added_documents"):
            real = _find_real_key(container, sk)
            if not real or container[real] in (None, "", []):
                continue
            val = container[real]
            try:
                rows = _payload_to_rows(val, f"inline:{sk}") if not isinstance(val, str) else _read_path_rows(C.resolve_path(val, case_dir))[0]
            except C.MaterialError as exc:
                meta["material_notes"].append(f"{sk}: {exc}")
                continue
            tagged = []
            for r in rows:
                if isinstance(r, dict):
                    r = dict(r)
                    r.setdefault("retrieval_round", "supplementary")
                tagged.append(r)
            add_rows(tagged, "inline_supplementary")
            meta["reference_candidate_keys"].append(sk)

    # 6. materials / files / attachments entries (role-aware; per-file failure never aborts).
    used_paths = {str(Path(p).resolve()) for p in meta["used_file_paths"]}
    explicit_ref_paths = set()
    for container in containers:
        for rk in REFERENCE_KEYS:
            real = _find_real_key(container, rk + "_path")
            if real and isinstance(container[real], str):
                explicit_ref_paths.add(str(C.resolve_path(container[real], case_dir).resolve()))
    for entry in _material_entries(spec):
        role = C.as_text(C.first(entry, "role", "kind", "type", "material_type", "category")).strip()
        # Inline payload directly inside the material entry.
        inline_payload = None
        for pk in ("records", "documents", "items", "results", "payload", "data"):
            if isinstance(entry.get(pk), (list, dict)):
                inline_payload = entry[pk]
                break
        if inline_payload is not None:
            if _is_reference_role(role):
                meta["reference_material_payloads"].append(inline_payload)
                meta["reference_material_sources"].append("materials_inline:" + role)
            elif _is_query_role(role):
                meta["query_material_payloads"].append(inline_payload)
                meta["query_material_sources"].append("materials_inline:" + role)
            elif not _is_context_role(role):
                try:
                    add_rows(_payload_to_rows(inline_payload, "materials_inline"), "materials_inline")
                except C.MaterialError as exc:
                    meta["material_notes"].append(f"materials inline ({role}): {exc}")
            continue
        path_text = C.first(entry, "path", "file_path", "filename", "uri")
        if not path_text or not isinstance(path_text, str):
            continue
        if re.match(r"^https?://", path_text.strip(), flags=re.I):
            meta["skipped_remote_urls"].append(path_text.strip())
            continue
        path = C.resolve_path(path_text, case_dir)
        resolved_str = str(path.resolve()) if path.exists() else str(path)
        if resolved_str in explicit_ref_paths:
            continue
        if _is_context_role(role):
            meta["context_materials"].append({"path": path_text, "role": role})
            continue
        try:
            rows, mode = _read_path_rows(path)
        except C.MaterialError as exc:
            item = {"path": path_text, "rule": exc.rule, "reason": str(exc)}
            meta["unreadable_materials"].append(item)
            meta["material_notes"].append(f"material skipped ({path_text}): {exc}")
            continue
        used_paths.add(resolved_str)
        if mode == "text_lines" or _is_reference_role(role):
            if _is_reference_role(role):
                meta["reference_material_payloads"].append(rows)
                meta["reference_material_sources"].append(str(path))
                continue
        if _is_query_role(role):
            meta["query_material_payloads"].append(rows)
            meta["query_material_sources"].append(str(path))
            continue
        # Filename hints for reference/query material when role omitted.
        fn = path.name.casefold()
        if mode == "text_lines":
            meta["reference_material_payloads"].append(rows)
            meta["reference_material_sources"].append(str(path))
            continue
        if any(tok in fn for tok in ("reference_set", "known_relevant", "qrels", "gold_set", "gold_reference")):
            meta["reference_material_payloads"].append(rows)
            meta["reference_material_sources"].append(str(path))
            continue
        if rows and isinstance(rows[0], dict) and sum(1 for r in rows if isinstance(r, dict) and _looks_like_query_row(r)) > len(rows) / 2:
            meta["query_material_payloads"].append(rows)
            meta["query_material_sources"].append(str(path))
            continue
        add_rows(rows, str(path))

    # 7. Bounded sibling discovery ONLY if still no candidate records anywhere.
    if not raw_rows:
        ref_paths_resolved = {str(Path(p).resolve()) for p in meta["used_file_paths"]}
        scan_dirs = [case_dir]
        for sub in ("materials", "data", "files", "sources", "documents", "corpus", "search_results", "inputs"):
            p = case_dir / sub
            try:
                if p.is_dir():
                    scan_dirs.append(p)
            except OSError:
                continue
        discovery_notes = 0
        for d in scan_dirs:
            try:
                children = sorted(d.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for child in children:
                try:
                    if child.is_dir():
                        if child.name.casefold() in SKIP_DIR_NAMES or child.name.startswith("_"):
                            continue
                        continue
                except OSError:
                    continue
                suffix = child.suffix.lower()
                if suffix not in MATERIAL_SUFFIXES:
                    continue
                fn = child.name.casefold()
                if fn in {"case.json", "task.json", "task.md", "output_contract.json"} or fn.startswith("result") \
                        or fn.startswith("report_") or fn in {"readme.md", "skill.md"} or "coverage_matrix" in fn \
                        or "supplementary_search" in fn or "search_protocol" in fn:
                    continue
                resolved_str = str(child.resolve())
                if resolved_str in used_paths or resolved_str in explicit_ref_paths:
                    continue
                # Skip probable reference files during candidate discovery.
                if any(tok in fn for tok in ("reference_set", "known_relevant", "qrels", "gold_ref", "gold_set")):
                    continue
                try:
                    rows, mode = _read_path_rows(child)
                except C.MaterialError:
                    discovery_notes += 1
                    continue
                except Exception:
                    discovery_notes += 1
                    continue
                if mode == "text_lines":
                    meta["reference_material_payloads"].append(rows)
                    meta["reference_material_sources"].append(str(child))
                    meta["used_file_paths"].append(str(child.resolve()))
                    continue
                if rows and isinstance(rows[0], dict) and sum(1 for r in rows if isinstance(r, dict) and _looks_like_query_row(r)) > len(rows) / 2:
                    meta["query_material_payloads"].append(rows)
                    meta["query_material_sources"].append(str(child))
                    continue
                if rows and isinstance(rows[0], dict) and not any(
                    k in rows[0] for k in ("title", "DOI", "doi", "pmid", "PMID", "abstract", "text", "pages", "article-title")
                ):
                    continue
                add_rows(rows, str(child))
                meta["auto_discovered_files"].append(str(child))
                used_paths.add(resolved_str)
        if discovery_notes:
            meta["material_notes"].append(f"{discovery_notes} sibling file(s) skipped during auto-discovery (unreadable or non-record format)")

    return raw_rows, sources, meta


def _is_relevant_rel(rel: Any) -> bool:
    if isinstance(rel, bool):
        return rel
    if isinstance(rel, (int, float)):
        return rel >= 1
    s = C.as_text(rel).strip().casefold()
    if s in {"relevant", "yes", "true", "include", "included", "highly_relevant", "partially_relevant"}:
        return True
    try:
        return float(s) >= 1
    except ValueError:
        return False


def _build_candidate_lookup(candidate_docs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    ambiguous: set[str] = set()
    for d in candidate_docs:
        keys = {C.normalize_doi(d["doi"]), C.normalize_pmid(d["pmid"]),
                C.as_text(d["doc_id"]).strip().casefold()}
        for k in sorted(x for x in keys if x):
            if k in lookup and lookup[k]["doc_id"] != d["doc_id"]:
                ambiguous.add(k)
            else:
                lookup[k] = d
    for k in ambiguous:
        lookup.pop(k, None)
    return lookup


def _enrich_from_candidate(row: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out = dict(row)
    raw_cand = out.get("original") if isinstance(out.get("original"), dict) else None
    keys = []
    doi = C.normalize_doi(C.first(out, "doi", "DOI"))
    pmid = C.normalize_pmid(C.first(out, "pmid", "PMID"))
    did = C.as_text(C.first(out, "id", "doc_id", "ref_id", "candidate_id", "document_id", "docid")).strip()
    for k in (doi, pmid, did.casefold() if did else ""):
        if k:
            keys.append(k)
    match = None
    for k in keys:
        if k in lookup:
            match = lookup[k]
            break
    if match is None:
        return out
    cand_meta = match["metadata"]
    if not C.first(out, "title", "article-title") and cand_meta.get("title"):
        out["title"] = cand_meta["title"]
    if not C.first(out, "doi", "DOI") and cand_meta.get("doi"):
        out["doi"] = cand_meta["doi"]
    if not C.first(out, "pmid", "PMID") and cand_meta.get("pmid"):
        out["pmid"] = cand_meta["pmid"]
    if not C.first(out, "year", "pubYear") and cand_meta.get("year"):
        out["year"] = cand_meta["year"]
    if not C.first(out, "author", "authorString", "authors") and cand_meta.get("authors"):
        out["author"] = cand_meta["authors"]
    return out


def _qrels_map_to_rows(payload: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]] | None:
    vals = list(payload.values())
    if not vals:
        return []
    # {qid: {docid: rel}} shape
    if all(isinstance(v, dict) for v in vals):
        inner_lists = []
        for v in vals:
            iv = list(v.values())
            if iv and all(isinstance(x, (int, float)) or (isinstance(x, str) and re.fullmatch(r"\d+(?:\.\d+)?", x.strip())) for x in iv):
                inner_lists.append(v)
            else:
                inner_lists = []
                break
        if inner_lists:
            grouped: dict[str, dict[str, Any]] = {}
            for qid, inner in payload.items():
                for docid, rel in inner.items():
                    if not _is_relevant_rel(rel):
                        continue
                    key = C.normalize_doi(docid) if C.looks_like_doi(docid) else C.as_text(docid).strip().casefold()
                    entry = grouped.setdefault(key, {
                        "id": C.as_text(docid), "ref_id": C.as_text(docid),
                        "qrel_query_ids": [], "qrel_max_relevance": 0,
                        "inclusion_reason": "supplied qrels positive relevance judgement",
                    })
                    if C.looks_like_doi(docid):
                        entry["doi"] = C.normalize_doi(docid)
                    q_s = C.as_text(qid)
                    if q_s not in entry["qrel_query_ids"]:
                        entry["qrel_query_ids"].append(q_s)
                    try:
                        entry["qrel_max_relevance"] = max(entry["qrel_max_relevance"], float(rel))
                    except (TypeError, ValueError):
                        pass
            rows = []
            for key in sorted(grouped):
                rows.append(_enrich_from_candidate(grouped[key], lookup))
            return rows
        return None  # handled as {id: metadata_dict}
    # Flat {docid: rel} where rel is small integer relevance (0/1/2), not publication year.
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals) and \
            all(-1 <= float(v) <= 5 for v in vals):
        grouped = {}
        for docid, rel in payload.items():
            if not _is_relevant_rel(rel):
                continue
            key = C.normalize_doi(docid) if C.looks_like_doi(docid) else C.as_text(docid).strip().casefold()
            row = {"id": C.as_text(docid), "ref_id": C.as_text(docid), "qrel_max_relevance": float(rel),
                   "inclusion_reason": "supplied qrels positive relevance judgement"}
            if C.looks_like_doi(docid):
                row["doi"] = C.normalize_doi(docid)
            grouped[key] = _enrich_from_candidate(row, lookup)
        return [grouped[k] for k in sorted(grouped)]
    return None


def _raw_reference_rows(payload: Any, source_label: str, lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(payload, list) and payload and isinstance(payload[0], str):
        # Plain list of DOIs / PMIDs / identifiers / titles.
        for item in payload:
            s = C.as_text(item).strip()
            if not s:
                continue
            if C.looks_like_doi(s):
                row = {"id": C.normalize_doi(s), "doi": C.normalize_doi(s)}
            elif s.upper().startswith("PMID") or (s.isdigit() and 5 <= len(s) <= 10):
                row = {"id": s, "pmid": C.normalize_pmid(s)}
            else:
                row = {"id": s, "title": s if len(s.split()) >= 3 else "", "ref_id": s}
            if row.get("title") == "":
                row.pop("title", None)
            rows.append(_enrich_from_candidate(row, lookup))
        return rows
    if isinstance(payload, dict):
        # Unwrap standard list wrappers first (except qrels maps).
        has_wrapper = any(isinstance(payload.get(k), list) for k in (
            "reference_set", "references", "known_relevant", "items", "results", "documents", "records", "candidates"
        )) or isinstance(payload.get("message"), dict) or isinstance(payload.get("resultList"), dict) or "referenceList" in payload
        if not has_wrapper:
            qm = _qrels_map_to_rows(payload, lookup)
            if qm is not None:
                return qm
            # {ref_key: metadata_dict}
            if payload and all(isinstance(v, dict) for v in payload.values()):
                out = []
                for k, v in payload.items():
                    r = dict(v)
                    r.setdefault("id", str(k))
                    r.setdefault("ref_id", str(k))
                    out.append(_enrich_from_candidate(r, lookup))
                return out
    items = _payload_to_rows(payload, source_label)
    for idx, item in enumerate(items):
        if isinstance(item, str):
            s = item.strip()
            if C.looks_like_doi(s):
                row = {"id": C.normalize_doi(s), "doi": C.normalize_doi(s)}
            elif s.isdigit():
                row = {"id": s, "pmid": C.normalize_pmid(s)}
            else:
                row = {"id": s, "title": s if len(s.split()) >= 3 else ""}
                if not row["title"]:
                    row.pop("title")
            rows.append(_enrich_from_candidate(row, lookup))
            continue
        if not isinstance(item, dict):
            rows.append(item)  # let normalize_documents record invalid items honestly
            continue
        # qrels triple rows: {query_id, doc_id, relevance}
        has_rel = "relevance" in item or "rel" in item
        has_doc_ref = any(k in item for k in ("doc_id", "candidate_id", "document_id", "docid"))
        has_qid = any(k in item for k in ("query_id", "qid"))
        if has_rel and (has_doc_ref or has_qid) and "ref_id" not in item and "reference_id" not in item:
            if not _is_relevant_rel(C.first(item, "relevance", "rel")):
                continue  # non-relevant qrels judgement is NOT a relevant reference!
            did = C.first(item, "doc_id", "candidate_id", "document_id", "docid", "id", "DOI", "doi")
            key = C.as_text(did).strip().casefold()
            row = {"id": C.as_text(did), "ref_id": C.as_text(did),
                   "inclusion_reason": C.as_text(C.first(item, "inclusion_reason", "reason")) or "supplied qrels relevance"}
            if C.looks_like_doi(did):
                row["doi"] = C.normalize_doi(did)
            rows.append(_enrich_from_candidate(row, lookup))
            continue
        row = dict(item)
        rid = C.first(row, "ref_id", "reference_id", "id", "key", "doc_id")
        if rid is not None and "ref_id" not in row:
            row["ref_id"] = C.as_text(rid)
        rows.append(_enrich_from_candidate(row, lookup))
    # Merge duplicate qrels triples pointing to the same doc_id so denominator is per work.
    merged: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for r in rows:
        if isinstance(r, dict) and r.get("ref_id") and r.get("inclusion_reason") == "supplied qrels relevance":
            k = C.as_text(r["ref_id"]).casefold()
            if k in merged:
                continue
            merged[k] = r
        ordered.append(r)
    return ordered


def load_reference_raw(spec: dict[str, Any], case_dir: Path, candidate_docs: list[dict[str, Any]],
                       intake_meta: dict[str, Any]) -> tuple[list[Any], list[str], list[str]]:
    """Return raw reference rows, source labels, and reference file paths used.

    Raises nothing on absent reference set (returns []) so caller emits the stable
    coverage.no_reference_set refusal.  Missing explicit reference *_path files
    propagate search.material_missing as in the original contract.
    """
    containers = container_chain(spec)
    lookup = _build_candidate_lookup(candidate_docs)
    used_candidate_files: set[str] = set()

    for container in containers:
        for rk in REFERENCE_KEYS:
            real = _find_real_key(container, rk)
            if real:
                value = container[real]
                if value not in (None, ""):
                    # strings: path if exists, else single identifier string.
                    if isinstance(value, str):
                        p = C.resolve_path(value, case_dir)
                        if p.is_file():
                            rows, _m = _read_path_rows(p)
                            payload = rows
                            source_label = str(p)
                        elif value.strip().lower().endswith((".json", ".jsonl", ".csv", ".txt", ".pdf")):
                            raise C.MaterialError("search.material_missing", f"declared reference file does not exist: {value}")
                        else:
                            payload = [value]
                            source_label = "inline_string_reference"
                    else:
                        payload = value
                        source_label = f"inline:{real}"
                    rows = _raw_reference_rows(payload, source_label, lookup)
                    return rows, [source_label] * len(rows), [source_label]
            pkey_real = _find_real_key(container, rk + "_path")
            if pkey_real and isinstance(container[pkey_real], str) and container[pkey_real].strip():
                path = C.resolve_path(container[pkey_real], case_dir)
                rows_raw, mode = _read_path_rows(path)  # raises search.material_missing if absent
                source_label = str(path)
                if mode == "text_lines" and isinstance(rows_raw, list):
                    # Turn short line strings into identifier/title rows.
                    payload = [C.as_text(r.get("id") if isinstance(r, dict) else r) for r in rows_raw]
                else:
                    payload = rows_raw
                rows = _raw_reference_rows(payload, source_label, lookup)
                intake_meta["used_file_paths"].append(str(path.resolve()))
                return rows, [source_label] * len(rows), [str(path.resolve())]

    # Reference payloads discovered from materials entries or sibling reference files.
    ref_payloads = intake_meta.get("reference_material_payloads") or []
    if ref_payloads:
        all_rows: list[dict[str, Any]] = []
        all_sources: list[str] = []
        srcs = intake_meta.get("reference_material_sources") or ["materials"] * len(ref_payloads)
        for i, payload in enumerate(ref_payloads):
            label = srcs[i] if i < len(srcs) else "materials"
            sub = _raw_reference_rows(payload, label, lookup)
            all_rows.extend(sub)
            all_sources.extend([label] * len(sub))
        return all_rows, all_sources, [s for s in all_sources if s and s != "materials"]

    # Bounded filename-based sibling discovery for reference files.
    candidates_dirs = [case_dir, case_dir / "materials", case_dir / "data", case_dir / "inputs"]
    used_paths = set(intake_meta.get("used_file_paths") or [])
    for d in candidates_dirs:
        try:
            files = sorted(d.glob("*.json"), key=lambda p: p.name) + sorted(d.glob("*.jsonl"), key=lambda p: p.name) \
                + sorted(d.glob("*.csv"), key=lambda p: p.name) + sorted(d.glob("*.txt"), key=lambda p: p.name)
        except OSError:
            continue
        for p in files:
            fn = p.name.casefold()
            if p.resolve() in {Path(x).resolve() for x in used_paths}:
                continue
            if fn in {"case.json", "task.json", "task.md", "readme.md"} or fn.startswith("result") or fn.startswith("report_"):
                continue
            if not any(tok in fn for tok in ("reference", "known_relevant", "qrels", "gold", "benchmark_set", "seed_list")):
                continue
            try:
                raw_rows, mode = _read_path_rows(p)
            except Exception:
                continue
            if mode == "text_lines":
                payload = [C.as_text(r.get("id") if isinstance(r, dict) else r) for r in raw_rows]
            else:
                payload = raw_rows
            rows = _raw_reference_rows(payload, str(p), lookup)
            if rows:
                intake_meta["used_file_paths"].append(str(p.resolve()))
                return rows, [str(p)] * len(rows), [str(p.resolve())]
    return [], [], []


def canonical_source_name(value: Any) -> str:
    raw = C.as_text(value).strip()
    s = raw.casefold().strip()
    mapping = {
        "europe pmc": "Europe PMC", "europepmc": "Europe PMC", "europe_pmc": "Europe PMC",
        "europe-pmc": "Europe PMC", "epmc": "Europe PMC",
        "crossref": "Crossref", "cross ref": "Crossref",
        "pubmed": "PubMed", "medline": "PubMed", "pubmed/medline": "PubMed",
        "scopus": "Scopus", "web of science": "Web of Science", "wos": "Web of Science",
        "webofscience": "Web of Science", "publisher snapshot": "Publisher snapshot",
        "publisher": "Publisher", "cnki": "CNKI", "万方": "万方", "wanfang": "万方",
    }
    return mapping.get(s, raw)


def parse_query_window_from_string(query: str) -> tuple[str | None, str | None]:
    q = query or ""
    # FIRST_PDATE:[2020-01-01 TO 2023-12-31] or [2020-01-01 TO 2023-12-31]
    m = re.search(r"(?:19|20)\d{2}-\d{1,2}-\d{1,2}\s+TO\s+(?:19|20)\d{2}-\d{1,2}-\d{1,2}", q, flags=re.I)
    if m:
        years = re.findall(r"(?:19|20)\d{2}", m.group(0))
        return years[0] + "-01-01" if len(years) >= 2 else None, years[1] + "-12-31" if len(years) >= 2 else None
    # 2020:2023[dp] or 2020:2023[Date - Publication]
    m = re.search(r"\b((?:18|19|20|21)\d{2})\s*:\s*((?:18|19|20|21)\d{2})\s*(?:\[[^\]]*\])?", q)
    if m:
        return m.group(1), m.group(2)
    # PY=(2020-2023) or PY=2020-2023
    m = re.search(r"\bPY\s*=\s*\(?\s*((?:18|19|20|21)\d{2})\s*[-–:]\s*((?:18|19|20|21)\d{2})", q, flags=re.I)
    if m:
        return m.group(1), m.group(2)
    return None, None


def parse_inline_fields(query: str) -> list[str]:
    q = query or ""
    fields: list[str] = []
    patterns = [
        (r"\[tiab\]", "Title/Abstract"), (r"\[title/abstract\]", "Title/Abstract"),
        (r"\[ta\]", "Title/Abstract"), (r"\[ti\]", "Title"), (r"\[title\]", "Title"),
        (r"\[ab\]", "Abstract"), (r"\[abstract\]", "Abstract"), (r"\[tw\]", "Text Word"),
        (r"\[mh\]", "MeSH Terms"), (r"\bmesh\s*terms\b", "MeSH Terms"),
        (r"\btitle\s*:", "Title"), (r"\bab\s*:", "Abstract"), (r"\bdoi\s*:", "DOI"),
        (r"\bti\s*=", "Title"), (r"\bab\s*=", "Abstract"), (r"\bk\s*=", "Keyword"),
    ]
    for pat, label in patterns:
        if re.search(pat, q, flags=re.I) and label not in fields:
            fields.append(label)
    return fields


def check_query_syntax(query: str) -> list[str]:
    """Deterministic PRESS-like syntax self-check on the query string (no semantic judgement)."""
    q = query or ""
    issues: list[str] = []
    if not q.strip():
        return issues
    if q.count("(") != q.count(")"):
        issues.append("unbalanced_parentheses")
    if q.count('"') % 2 != 0:
        issues.append("unclosed_quotation_mark")
    if re.search(r"\b(?:AND|OR)\s+(?:AND|OR)\b", q, flags=re.I):
        issues.append("adjacent_boolean_operators")
    if re.match(r"^\s*(?:AND|OR)\b", q, flags=re.I) or re.search(r"\b(?:AND|OR)\s*$", q, flags=re.I):
        issues.append("leading_or_trailing_boolean_operator")
    return issues


def _unwrap_query_collection(raw: Any, origin_label: str) -> list[tuple[Any, str]]:
    """Flatten dict maps, round wrappers ({round, queries: [...]}) and string queries into (item, origin) pairs."""
    items: list[Any] = []
    if isinstance(raw, str):
        items = [{"query": raw}]
    elif isinstance(raw, dict):
        # Single query object vs mapping of qid -> query
        if C.first(raw, "query", "query_string", "search_query", "expression", "query_text") is not None:
            items = [raw]
        elif isinstance(raw.get("queries"), list):
            items = raw["queries"]
        else:
            for k, v in raw.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("query_id", str(k))
                    items.append(d)
                else:
                    items.append({"query_id": str(k), "query": v})
    elif isinstance(raw, list):
        items = raw

    out: list[tuple[Any, str]] = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("queries"), list) and \
                C.first(item, "query", "query_string", "search_query", "expression") is None:
            # Round wrapper: propagate round/phase/source/window defaults to child queries.
            ctx = {k: v for k, v in item.items() if k not in ("queries", "returned_ids", "results")}
            for sub in item["queries"]:
                if isinstance(sub, dict):
                    merged = dict(ctx)
                    merged.update(sub)
                    out.append((merged, origin_label))
                else:
                    out.append((dict(ctx, query=sub), origin_label))
        else:
            out.append((item, origin_label))
    return out


def extract_queries(spec: dict[str, Any], case_dir: Path, intake_meta: dict[str, Any]) -> list[dict[str, Any]]:
    containers = container_chain(spec)
    collected: list[tuple[Any, str]] = []
    for container in containers:
        for qk in QUERY_KEYS:
            real = _find_real_key(container, qk)
            if not real or container[real] in (None, "", []):
                continue
            collected.extend(_unwrap_query_collection(container[real], real))

    # Include protocol searches (deduplicated below against history by qid / expr+source).
    seen_prot = set()
    for container in containers:
        for pk in ("search_protocol", "protocol", "retrieval_protocol"):
            p = container.get(pk)
            if not isinstance(p, dict) or id(p) in seen_prot:
                continue
            seen_prot.add(id(p))
            for qk in ("searches", "queries"):
                extra = p.get(qk)
                if isinstance(extra, list) and extra:
                    collected.extend(_unwrap_query_collection(extra, f"{pk}.{qk}"))

    if not collected:
        for payload in intake_meta.get("query_material_payloads") or []:
            rows = payload if isinstance(payload, list) else []
            cand_qs = [r for r in rows if isinstance(r, dict) and (
                C.first(r, "query", "query_string", "search_query", "expression") is not None)]
            if cand_qs:
                collected.extend((r, "material_history") for r in cand_qs)

    # Normalize each raw item.
    norm_items: list[dict[str, Any]] = []
    for i, (item, origin_label) in enumerate(collected):
        if isinstance(item, str):
            item = {"query": item}
        if not isinstance(item, dict):
            continue
        results = C.first(item, "returned_ids", "result_ids", "candidate_ids", "record_ids", "hit_ids", "returned_dois")
        returned_origin = "declared_id_list"
        if results is None:
            nested = item.get("results") or item.get("hits") or item.get("documents") or item.get("records")
            if isinstance(nested, list):
                results = [C.first(x, "id", "doc_id", "doi", "DOI", "pmid") if isinstance(x, dict) else x for x in nested]
                returned_origin = "inline_results_records"
        has_returned_ids = results is not None
        if isinstance(results, str):
            results = [results] if results.strip() else []
        if isinstance(results, dict):
            results = list(results.keys())
        if not isinstance(results, list):
            results = []

        fields = C.first(item, "fields", "field", "search_fields", "query_field", "field_tags", "fields_searched")
        fields_explicit = fields is not None
        if isinstance(fields, str):
            parts = [p.strip() for p in re.split(r"[,;|]+", fields) if p.strip()]
            fields = parts if len(parts) > 1 else [fields.strip()]
        if not isinstance(fields, list):
            fields = [C.as_text(fields)] if C.as_text(fields).strip() else []
        expression = C.as_text(C.first(item, "query", "search_query", "expression", "query_string", "string", "query_text", "term"))
        inline_fields = parse_inline_fields(expression)
        if not fields and inline_fields:
            fields = inline_fields
            fields_explicit = False

        source_raw = C.first(item, "database", "source", "source_name", "database_name")
        platform = C.first(item, "platform", "interface", "provider")
        source = canonical_source_name(source_raw)
        kind = C.as_text(C.first(item, "phase", "kind", "iteration_type", "type", "stage")).lower()
        round_num = item.get("round", item.get("iteration_number", item.get("round_index", item.get("iteration") if not isinstance(item.get("iteration"), dict) else None)))
        round_int = None
        try:
            if round_num is not None and C.as_text(round_num).strip().isdigit():
                round_int = int(C.as_text(round_num).strip())
        except Exception:
            round_int = None
        supplementary_flag = C.first(item, "supplementary", "is_supplementary", "is_expansion", "expansion")
        explicit_supp = (C.parse_bool_flag(supplementary_flag) if supplementary_flag is not None else False) or \
            any(x in kind for x in ("supplement", "suppl", "expan", "snowball", "citation_chasing", "补检", "补充", "扩展", "引文追溯"))
        supplementary = explicit_supp or (round_int is not None and round_int >= 2)

        date_from = C.first(item, "date_from", "from_date", "start_year", "year_from", "coverage_from", "start_date")
        date_to = C.first(item, "date_to", "until_date", "end_year", "year_to", "coverage_to", "end_date")
        inline_from, inline_to = parse_query_window_from_string(expression)
        window_origin = "declared_fields" if (date_from or date_to) else ("query_string" if (inline_from or inline_to) else None)
        if not date_from:
            date_from = inline_from
        if not date_to:
            date_to = inline_to

        explicit_qid = C.first(item, "query_id", "queryId", "id", "name")
        qid = C.as_text(explicit_qid or f"query-{i + 1:02d}")
        norm_items.append({
            "query_id": qid, "_auto_qid": explicit_qid is None,
            "query": expression or C.first(item, "query", "search_query"),
            "fields": fields, "fields_explicit": fields_explicit,
            "source": source or None, "source_raw": C.as_text(source_raw).strip() or None,
            "platform": C.as_text(platform).strip() or None,
            "date_searched": C.first(item, "date_searched", "search_date", "date", "run_date", "searched_at"),
            "date_from": date_from, "date_to": date_to, "window_origin": window_origin,
            "supplementary": supplementary, "_explicit_supp": explicit_supp, "round_index": round_int,
            "parent_query_id": C.first(item, "parent_query_id", "parent_query", "base_query_id", "replaces_query"),
            "returned_ids": [C.as_text(x).strip() for x in results if C.as_text(x).strip()],
            "has_returned_ids": has_returned_ids, "returned_ids_origin": returned_origin if has_returned_ids else None,
            "result_count_declared": C.first(item, "result_count", "hit_count", "n_results", "total_hits", "totalResults", "hitCount", "total"),
            "syntax_issues": check_query_syntax(expression),
            "origin": origin_label or "material_history",
            "original": dict(item),
        })

    # Merge/deduplicate: exact explicit query_id + same expression, or identical (expression, source).
    out: list[dict[str, Any]] = []
    by_qid: dict[str, int] = {}
    by_expr_src: dict[tuple[str, str], int] = {}
    for q in norm_items:
        expr_n = (q["query"] or "").strip().casefold() if isinstance(q["query"], str) else ""
        src_n = (q["source"] or "").casefold()
        idx = None
        if not q["_auto_qid"] and q["query_id"] in by_qid:
            cand = by_qid[q["query_id"]]
            ex_expr = (out[cand]["query"] or "").strip().casefold() if isinstance(out[cand]["query"], str) else ""
            if not expr_n or not ex_expr or expr_n == ex_expr:
                idx = cand
        if idx is None and expr_n and (expr_n, src_n) in by_expr_src:
            cand_idx = by_expr_src[(expr_n, src_n)]
            ex_c = out[cand_idx]
            # Merge plan+history pairs (one lacks returned_ids) or exact duplicate logs; keep distinct runs separate.
            if (not ex_c["has_returned_ids"] or not q["has_returned_ids"]
                    or ex_c["returned_ids"] == q["returned_ids"]):
                idx = cand_idx
        if idx is not None:
            ex = out[idx]
            if not ex["has_returned_ids"] and q["has_returned_ids"]:
                ex["returned_ids"] = q["returned_ids"]
                ex["has_returned_ids"] = True
                ex["returned_ids_origin"] = q["returned_ids_origin"]
            if not ex["fields"] and q["fields"]:
                ex["fields"] = q["fields"]
            for k in ("source", "source_raw", "platform", "date_searched", "date_from", "date_to", "window_origin", "result_count_declared"):
                if not ex.get(k) and q.get(k):
                    ex[k] = q[k]
            if q["_explicit_supp"]:
                ex["supplementary"] = True
            for ck in ("claimed_marginal_gain", "claimed_newly_covered_count", "declared_marginal_gain",
                       "claimed_miss_reduction", "reported_marginal_gain"):
                if ck in q["original"] and ck not in ex["original"]:
                    ex["original"][ck] = q["original"][ck]
            continue
        # Ensure unique query_id even if caller reused an id for different query strings.
        base_qid = q["query_id"]
        k2 = 2
        used_qids = {o["query_id"] for o in out}
        while q["query_id"] in used_qids:
            q["query_id"] = f"{base_qid}_run{k2}"
            k2 += 1
        by_qid[q["query_id"]] = len(out)
        if not q["_auto_qid"]:
            by_qid[base_qid] = len(out)
        if expr_n:
            by_expr_src[(expr_n, src_n)] = len(out)
        out.append(q)
    for q in out:
        q.pop("_auto_qid", None)
        q.pop("_explicit_supp", None)
    return out


# --------------------------- Declared check items ---------------------------

DECLARED_ITEM_KEYS = (
    "review_facets", "facets", "review_dimensions", "checklist", "review_checklist",
    "check_items", "checks", "review_items", "audit_items", "required_checks",
    "questions", "review_questions", "task_questions", "evaluation_questions",
    "tasks", "subtasks", "required_tasks", "requirements", "rubric_items",
    "aspects", "review_aspects", "objectives", "deliverables_checklist",
)
NESTED_ITEM_CONTAINERS = ("task", "spec", "input", "review", "requirements", "metadata", "audit", "workflow")

TEXT_ID_KEYS = ("question", "item", "check", "check_item", "checkItem", "requirement", "criterion",
                "task", "title", "label", "name", "text", "description", "point", "item_text", "要点", "内容", "检查项")


def _looks_like_process_line(text: str) -> bool:
    t = text.strip().lower()
    if not t or len(t) < 4 or len(t) > 600:
        return True
    meta_tokens = (
        "result.json", "output_contract", "/app/output", "/app/work", "/input/case.json",
        "github", "github_url", "submit", "submission.md", "harbor", "json 格式", "json格式",
        "输出格式", "文件命名", "保存路径", "写入 /", "满分", "score", "rubric",
    )
    return any(tok in t for tok in meta_tokens)


def _extract_from_item_container(raw: Any, skey: str, found: list[dict[str, Any]]) -> None:
    if isinstance(raw, str):
        # Multi-line block of bullets/numbered items is split; single label is kept whole.
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if len(lines) >= 2 and all(re.match(r"^(?:[-*•]|\d+[.)])\s+", ln) for ln in lines):
            for ln in lines:
                clean = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", ln).strip()
                if not _looks_like_process_line(clean):
                    found.append({"id": None, "text": clean, "source_key": skey})
        elif not _looks_like_process_line(raw.strip()):
            found.append({"id": None, "text": raw.strip(), "source_key": skey})
        return
    if isinstance(raw, dict):
        # Map of id -> text/dict
        for k, v in raw.items():
            if isinstance(v, str) and v.strip() and not _looks_like_process_line(v):
                found.append({"id": str(k), "text": v.strip(), "source_key": skey})
            elif isinstance(v, dict):
                text = None
                for tk in TEXT_ID_KEYS:
                    tv = v.get(tk)
                    if isinstance(tv, str) and tv.strip():
                        text = tv.strip()
                        break
                if text and not _looks_like_process_line(text):
                    found.append({"id": C.as_text(C.first(v, "id", "key", "code", "item_id")) or str(k),
                                  "text": text, "source_key": skey})
        return
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                s = item.strip()
                if s and not _looks_like_process_line(s):
                    found.append({"id": None, "text": s, "source_key": skey})
            elif isinstance(item, dict):
                # Skip pure statistical/config dicts without human-readable item text.
                text = None
                chosen_tk = None
                for tk in TEXT_ID_KEYS:
                    tv = item.get(tk)
                    if isinstance(tv, str) and tv.strip():
                        text = tv.strip()
                        chosen_tk = tk
                        if tk in ("question", "item", "check", "check_item", "requirement"):
                            break
                if not text:
                    continue
                if _looks_like_process_line(text):
                    continue
                iid = C.first(item, "id", "item_id", "key", "code", "facet_id", "number")
                facet = C.first(item, "facet", "dimension", "category", "type")
                row = {"id": C.as_text(iid) if iid is not None else None, "text": text, "source_key": skey}
                if chosen_tk in ("title", "name", "label") and item.get("description") and isinstance(item["description"], str) \
                        and len(item["description"]) <= 500 and item["description"].strip() not in text:
                    # Keep exact declared label/question text; put description in hint separately.
                    row["detail_hint"] = item["description"].strip()
                if isinstance(facet, str) and facet.strip() and _key_norm(facet) != _key_norm(text):
                    row["facet_label"] = facet.strip()
                found.append(row)


TASK_HEADING_RX = re.compile(r"(任务|检查|审查|要求|问题|研究方向|突破方向|工作内容|目标|task|question|requirement|focus|workflow|scope|objective|direction)", re.I)
TASK_SKIP_HEADING_RX = re.compile(
    r"(提交|交付材料|github|harbor|runtime|评分|分值|rubric|提交说明|deliverables?|submission|resources|environment|技术提交约定|评分维度|版本|来源修订|source repair)",
    re.I,
)


def extract_task_md_items(task_text: str, source_key: str = "task.md") -> list[dict[str, Any]]:
    """Extract concrete numbered/bulleted task items from task.md, excluding meta boilerplate."""
    found: list[dict[str, Any]] = []
    active_heading_ok = False
    heading_stack_level: int | None = None
    optional_section = False
    for raw_line in (task_text or "").splitlines():
        line = raw_line.rstrip()
        s = line.strip()
        if not s:
            continue
        hm = re.match(r"^(#{1,6})\s+(.*)$", s)
        if hm:
            level = len(hm.group(1))
            title = hm.group(2).strip()
            if TASK_SKIP_HEADING_RX.search(title):
                active_heading_ok = False
                heading_stack_level = level
                optional_section = False
                continue
            if heading_stack_level is not None and level <= heading_stack_level:
                active_heading_ok = False
                heading_stack_level = None
            if TASK_HEADING_RX.search(title) or "题目介绍" in title or "breakthrough" in title.casefold():
                active_heading_ok = True
                optional_section = bool(re.search(r"(可选择|可选|突破方向|optional)", title, flags=re.I))
            continue
        if re.match(r"^(?:可选择的突破方向|optional directions)\s*[：:]?$", s, flags=re.I):
            active_heading_ok = True
            optional_section = True
            continue
        m = re.match(r"^(\s*)(?:[-*•]|\d+[.)])\s+(.+)$", line)
        if m and active_heading_ok:
            text = m.group(2).strip()
            # Strip leading bold label wrapper only when label is a known prefix? Keep original wording intact.
            if _looks_like_process_line(text):
                continue
            row = {"id": None, "text": text[:400], "source_key": source_key}
            if optional_section:
                row["optional_origin"] = True
            found.append(row)
    return found


def discover_declared_items(spec: dict[str, Any], task_text: str = "") -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    norm_keys = {_key_norm(k) for k in DECLARED_ITEM_KEYS}

    def scan(d: dict[str, Any], prefix: str) -> None:
        for k, v in d.items():
            if _key_norm(k) in norm_keys:
                # 'checks' with purely numeric/statistical dicts will be skipped inside extractor.
                _extract_from_item_container(v, prefix + str(k), found)

    scan(spec, "")
    for nk in NESTED_ITEM_CONTAINERS:
        sub = spec.get(nk)
        if isinstance(sub, dict):
            scan(sub, nk + ".")

    if task_text:
        for row in extract_task_md_items(task_text):
            found.append(row)

    out: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    used_ids: set[str] = set()
    for idx, it in enumerate(found):
        text = " ".join(C.as_text(it.get("text")).split())
        key = text.casefold()
        if not key or key in seen_texts:
            continue
        seen_texts.add(key)
        raw_id = C.as_text(it.get("id")).strip() if it.get("id") is not None else ""
        iid = raw_id or f"D{len(out) + 1:02d}"
        base = iid
        n = 2
        while iid in used_ids:
            iid = f"{base}_{n}"
            n += 1
        used_ids.add(iid)
        row = {
            "item_id": iid, "text": text, "source_key": it.get("source_key"),
            "optional_origin": bool(it.get("optional_origin", False)),
        }
        if it.get("detail_hint"):
            row["detail_hint"] = it["detail_hint"]
        if it.get("facet_label"):
            row["facet_label"] = it["facet_label"]
        out.append(row)
        if len(out) >= 80:
            break
    return out


def read_task_md(case_path: Path | None, explicit_task_md: str | None = None) -> tuple[str, str | None, str | None]:
    """Return (text, resolved_path_or_None, warning_or_None). Never raises."""
    candidates: list[Path] = []
    if explicit_task_md:
        p = Path(explicit_task_md)
        if not p.is_absolute() and case_path is not None:
            p = C.resolve_path(str(p), case_path.resolve().parent)
        candidates.append(p)
    if case_path is not None:
        candidates.append(case_path.resolve().parent / "task.md")
    for default_dir in (Path("/input"), Path("/app/input")):
        candidates.append(default_dir / "task.md")
    for p in candidates:
        try:
            if p.is_file():
                raw = p.read_bytes()
                return raw.decode("utf-8-sig", errors="replace"), str(p), None
        except OSError as exc:
            if explicit_task_md:
                return "", None, f"task.md unreadable: {type(exc).__name__}"
            continue
    if explicit_task_md:
        return "", None, f"explicit task.md not found: {explicit_task_md}"
    return "", None, None
