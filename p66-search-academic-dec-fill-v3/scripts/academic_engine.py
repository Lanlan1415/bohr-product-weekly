"""Academic retrieval over actual supplied scholarly exports.

The output separates (1) lexical relevance, (2) metadata completeness and
(3) provenance trace quality.  No score is a scientific-quality judgement.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import retrieval_common as C

SCHEMA_VERSION = "academic-search/v3"


def expression_terms(expression: Any) -> list[str]:
    if isinstance(expression, list):
        return list(dict.fromkeys(str(t).strip() for t in expression if str(t).strip()))
    text = str(expression or "")
    quoted = re.findall(r'"([^"\n]+)"', text)
    if quoted:
        return list(dict.fromkeys(q.strip() for q in quoted if q.strip()))
    terms = C.query_terms(text)
    ignored = {"and", "or", "not", "title", "abs", "title_abs", "mesh", "lang", "first_pdate",
               "from", "to", "publication", "date", "query", "filter"}
    return [t for t in terms if t.casefold() not in ignored]


def concept_for_terms(terms: list[str], cid: str = "Q", label: str = "supplied query", role: str = "query") -> dict[str, Any]:
    return {"concept_id": cid, "label": label, "role": role, "terms": list(terms), "all_terms": list(terms),
            "synonyms": [], "controlled_terms": [], "required": True, "provenance": "case_supplied_query"}


def score_hits(index: C.BM25Index, works_by_id: dict[str, dict[str, Any]], rows: list[dict[str, Any]],
               best: dict[str, dict[str, Any]], links: dict[str, list[str]], query_id: str) -> None:
    for row in rows:
        work_id = row["work_id"]
        links.setdefault(work_id, []).append(query_id)
        previous = best.get(work_id)
        if previous is None or (row["normalized_relevance"], row["facet_coverage"], row["bm25"]) > (
                previous["normalized_relevance"], previous["facet_coverage"], previous["bm25"]):
            best[work_id] = copy.deepcopy(row)


def execute_concept_query(index: C.BM25Index, records: list[dict[str, Any]], works_by_id: dict[str, dict[str, Any]],
                          concepts: list[dict[str, Any]], scope: dict[str, Any], query_id: str,
                          round_id: str, purpose: str, best: dict[str, dict[str, Any]],
                          links: dict[str, list[str]], planned_sources: bool = True,
                          hard_all: bool = False, excluded_terms: list[str] | None = None) -> dict[str, Any]:
    rows = C.query_for_concepts(index, concepts, scope, hard_all=hard_all)
    if excluded_terms:
        rows = [r for r in rows if not C.matched_terms(excluded_terms, works_by_id[r["work_id"]]["fields"])]
    score_hits(index, works_by_id, rows, best, links, query_id)
    supplied = []
    for concept in concepts:
        supplied.append({"concept_id": concept["concept_id"], "label": concept["label"],
                         "role": concept["role"], "terms": concept["terms"], "synonyms": concept["synonyms"],
                         "controlled_terms": concept["controlled_terms"], "all_terms": concept["all_terms"]})
    log = {
        "query_id": query_id, "round": round_id, "purpose": purpose,
        "execution_status": "fixed_snapshot_scanned", "snapshot_scope": "only case-supplied records",
        "search_date": scope.get("search_date"), "time_boundary": {"from": scope.get("start_date"), "to": scope.get("end_date")},
        "language_boundary": scope.get("languages"), "fields": ["title", "abstract", "keywords", "body"],
        "boolean_logic": {"required_concept_groups_all": hard_all,
                          "terms_within_a_concept": "OR", "not_terms": excluded_terms or []},
        "concepts": supplied, "local_snapshot_hit_count": len(rows),
        "local_snapshot_hit_work_ids": [r["work_id"] for r in rows],
        "remote_hit_count": None, "excluded_from_boundary_or_boolean": [],
        "source_queries": C.source_query_plans(concepts, scope) if planned_sources else [],
    }
    # Boundary and NOT omissions are explicit, not global-database exclusions.
    for work in works_by_id.values():
        if work["work_id"] in {r["work_id"] for r in rows}:
            continue
        passed, why = C.temporal_match(work, scope)
        if not passed:
            log["excluded_from_boundary_or_boolean"].append({"work_id": work["work_id"], "reason": why})
        elif excluded_terms and C.matched_terms(excluded_terms, work["fields"]):
            log["excluded_from_boundary_or_boolean"].append({"work_id": work["work_id"],
                                                              "reason": "matched a NOT term; snapshot-local exclusion"})
    if not rows:
        log["empty_result"] = {
            "status": "empty_within_fixed_snapshot", "remote_hit_count": None,
            "explanation": "No supplied record satisfied this query and the declared boundaries. This is not global absence or a failed remote query.",
            "next_action": "A reviewer may execute the separate planned source queries or add a versioned synonym; neither has already been done by this run."
        }
    return log


def supplied_queries(spec: dict[str, Any]) -> list[dict[str, Any]]:
    objects = C.supplied_query_objects(spec)
    if isinstance(spec.get("query"), str) and not objects:
        objects = [{"query_id": "Q00", "query": spec["query"]}]
    elif isinstance(spec.get("query"), dict) and not objects \
            and any(key in spec["query"] for key in ("all", "any", "not")):
        objects = [{"query_id": "Q00", "query": spec["query"]}]
    return objects


def normalize_supplied(item: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str], Any]:
    query = item.get("query", item.get("q", item.get("search_query", item)))
    excluded = item.get("not", item.get("exclude", []))
    excluded_terms = expression_terms(excluded)
    if isinstance(query, dict):
        if not excluded:
            excluded = query.get("not", query.get("exclude", []))
            excluded_terms = expression_terms(excluded)
        concepts = []
        for i, term in enumerate(expression_terms(query.get("all", []))):
            concepts.append(concept_for_terms([term], f"{item['query_id']}-A{i + 1}", f"ALL {term}"))
        any_terms = expression_terms(query.get("any", []))
        if any_terms:
            concepts.append(concept_for_terms(any_terms, f"{item['query_id']}-OR", "ANY alternatives"))
        return concepts, excluded_terms, query
    # A structured item with a query string preserves that exact string; its
    # surrounding database/filters stay in the raw query record.
    terms = expression_terms(query)
    concepts = [concept_for_terms(terms, f"{item['query_id']}-OR", str(query))] if terms else []
    return concepts, excluded_terms, query


def _merge_best_scores_with_metadata(best: dict[str, dict[str, Any]], works_by_id: dict[str, dict[str, Any]],
                                     links: dict[str, list[str]]) -> list[dict[str, Any]]:
    candidates = []
    for work_id, score in best.items():
        work = works_by_id[work_id]
        item = C.public_candidate(work, score)
        item["retrieved_by_query_ids"] = sorted(set(links.get(work_id, [])))
        item["relevance_explanation"] = {
            "method": "hard query/boundary gates, then field-weighted BM25 over actually matched terms",
            "separate_dimensions": {
                "topical_relevance_normalized": score["normalized_relevance"],
                "metadata_completeness": work["metadata_completeness"]["score"],
                "source_trace_quality": work["source_quality"]["score"],
            },
            "not_inferred": ["global recall", "research quality", "peer-review status", "DOI existence beyond supplied metadata"],
        }
        candidates.append(item)
    candidates.sort(key=lambda item: (-item["relevance"]["normalized_relevance"],
                                      -item["relevance"]["facet_coverage"],
                                      C.normalize_title(item["metadata"].get("title")), item["work_id"]))
    for i, item in enumerate(candidates, 1):
        item["rank"] = i
    return candidates


def item_scope(base: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """Query-specific filters refine the frozen global scope, never widen it."""
    scope = copy.deepcopy(base)
    filters = item.get("filters") if isinstance(item.get("filters"), dict) else {}
    start = item.get("start_date", item.get("date_from")) or filters.get("from_publication_date") or filters.get("from-pub-date")
    end = item.get("end_date", item.get("date_to")) or filters.get("to_publication_date") or filters.get("until-pub-date")
    languages = item.get("languages", item.get("language", filters.get("language")))
    if start:
        scope["start_date"] = start
    if end:
        scope["end_date"] = end
    if languages:
        scope["languages"] = C._as_list(languages)
    return C.temporal_scope({"start_date": scope.get("start_date"), "end_date": scope.get("end_date"),
                             "languages": scope.get("languages", []), "search_date": scope.get("search_date")})


_PROTOCOL_KEYS = {
    "reference_graph": "reference_graph", "reference_graphs": "reference_graph",
    "query_workflow": "query_workflow", "query_workflows": "query_workflow",
    "reference_workflow": "reference_workflow", "reference_workflows": "reference_workflow",
    "iteration_workflow": "iteration_workflow", "iteration_workflows": "iteration_workflow",
    "quality_workflow": "quality_workflow", "quality_workflows": "quality_workflow",
    "incremental_state": "incremental_states", "incremental_states": "incremental_states",
    "import_state": "incremental_states", "import_states": "incremental_states",
    "incremental_import_state": "incremental_states", "incremental_import_states": "incremental_states",
    "previous_state": "incremental_states", "previous_import_state": "incremental_states",
}


def _protocol_sources(spec: dict[str, Any]) -> dict[str, Any]:
    sources = {name: [] for name in ("reference_graph", "query_workflow", "reference_workflow",
                                     "iteration_workflow", "quality_workflow", "incremental_states")}
    def walk(value: Any, location: str, hint: str | None = None) -> None:
        if isinstance(value, dict):
            nested_hint = hint
            for key, item in value.items():
                target = _PROTOCOL_KEYS.get(str(key).casefold())
                if target:
                    sources[target].append((f"{location}.{key}", item))
                else:
                    walk(item, f"{location}.{key}", nested_hint)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, f"{location}[{i}]", hint)
    walk(spec, "case")
    return sources


def _workflow_entry(value: Any, location: str, index: int) -> dict[str, Any]:
    if isinstance(value, str):
        return {"item_id": f"item-{index + 1:03d}", "definition": value, "source_locator": location,
                "execution_status": "mapped_not_executed", "result": None}
    if isinstance(value, dict):
        return {"item_id": str(value.get("id") or value.get("step_id") or f"item-{index + 1:03d}"),
                "definition": copy.deepcopy(value), "source_locator": location,
                "execution_status": "mapped_not_executed", "result": None,
                "depends_on": copy.deepcopy(value.get("depends_on", value.get("requires", [])))}
    return {"item_id": f"item-{index + 1:03d}", "definition": copy.deepcopy(value), "source_locator": location,
            "execution_status": "unsupported_shape_mapped_not_executed", "result": None}


def _map_workflow(sources: list[tuple[str, Any]], result: dict[str, Any], field: str) -> dict[str, Any]:
    entries = []
    for location, value in sources:
        items = value if isinstance(value, list) else [value]
        for i, item in enumerate(items[:C.MATERIAL_LIMITS["max_workflow_items"]]):
            entries.append(_workflow_entry(item, f"{location}[{i}]", len(entries)))
    if entries:
        result["limits"].append(f"{field} definitions were mapped, not executed; their scientific/human decisions remain null.")
        C.finding(result, f"academic.{field}_mapped", "low",
                  f"{len(entries)} organizer-supplied {field} item(s) retained without claiming execution")
    return {"execution_status": "mapped_not_executed" if entries else "not_supplied",
            "organizer_local": True, "items": entries, "results": [None] * len(entries),
            "limits": C.MATERIAL_LIMITS["max_workflow_items"] if entries else 0}


def _edge_endpoint(value: Any, side: str) -> tuple[str | None, str | None]:
    if isinstance(value, str):
        return value, value
    if isinstance(value, dict):
        node = value.get("id", value.get("doc_id", value.get("record_id", value.get("work_id"))))
        label = value.get("doi", value.get("DOI", value.get("title")))
        return (str(node) if node is not None else None,
                str(label) if label is not None else (str(node) if node is not None else None))
    return None, None


def map_protocol(spec: dict[str, Any], records: list[dict[str, Any]], works: list[dict[str, Any]],
                 result: dict[str, Any]) -> dict[str, Any]:
    """Map actual organizer protocol objects; never infer missing semantics."""
    sources = _protocol_sources(spec)
    by_id: dict[str, dict[str, Any]] = {}
    by_doi: dict[str, dict[str, Any]] = {}
    for work in works:
        for record_id in work["member_ids"]:
            by_id[str(record_id)] = work
        doi = work["metadata"].get("doi")
        if doi:
            by_doi[C.normalize_doi(doi)] = work
    edges = []
    seen_edges = set()
    truncated = 0
    for location, graph in sources["reference_graph"]:
        candidates = []
        if isinstance(graph, dict):
            for key in ("retained_edges", "edges", "links", "references", "citations", "nodes"):
                if isinstance(graph.get(key), list):
                    candidates.extend(graph[key])
                    break
            else:
                candidates = [graph]
        elif isinstance(graph, list):
            candidates = graph
        for i, raw in enumerate(candidates):
            if len(edges) >= C.MATERIAL_LIMITS["max_graph_edges"]:
                truncated += 1
                continue
            if not isinstance(raw, dict):
                edges.append({"edge_id": f"edge-{len(edges) + 1:03d}", "source_locator": f"{location}[{i}]",
                              "from": None, "to": None, "from_resolved_work_id": None, "to_resolved_work_id": None,
                              "status": "unsupported_edge_shape", "kind": None})
                continue
            fr = raw.get("from", raw.get("source", raw.get("from_id", raw.get("citing"))))
            to = raw.get("to", raw.get("target", raw.get("to_id", raw.get("cited"))))
            from_id, from_label = _edge_endpoint(fr, "from")
            to_id, to_label = _edge_endpoint(to, "to")
            resolved_from = by_id.get(from_id or "") or by_doi.get(C.normalize_doi(from_id or ""))
            resolved_to = by_id.get(to_id or "") or by_doi.get(C.normalize_doi(to_id or ""))
            endpoint_status = ("resolved" if resolved_from and resolved_to else
                               "partially_resolved" if resolved_from or resolved_to else "unresolved")
            signature = json.dumps([fr, to, raw.get("kind"), raw.get("type")], ensure_ascii=False, sort_keys=True)
            if signature in seen_edges:
                continue
            seen_edges.add(signature)
            edges.append({"edge_id": f"edge-{len(edges) + 1:03d}", "source_locator": f"{location}[{i}]",
                          "from": from_id, "to": to_id, "from_label": from_label, "to_label": to_label,
                          "from_resolved_work_id": resolved_from["work_id"] if resolved_from else None,
                          "to_resolved_work_id": resolved_to["work_id"] if resolved_to else None,
                          "status": endpoint_status, "kind": raw.get("kind", raw.get("type", raw.get("relation"))),
                          "retained_attributes": {k: copy.deepcopy(v) for k, v in raw.items()
                                                  if k not in {"from", "source", "to", "target", "from_id", "to_id", "citing", "cited"}}})
    unresolved = [e for e in edges if e["status"] != "resolved"]
    if unresolved:
        result["limits"].append("Reference-graph edges without both endpoints in the supplied candidate set remain unresolved; no citation relationship was invented.")
        C.finding(result, "academic.reference_graph_unresolved", "medium",
                  f"{len(unresolved)} retained reference edge(s) could not be resolved to two supplied works")
    graph_map = {"execution_status": "retained_and_mapped", "organizer_local": True,
                 "nodes": [{"record_id": r["record_id"], "work_id": w["work_id"]}
                           for w in works for r in records if r["record_id"] in w["member_ids"]],
                 "edges": edges, "edge_count": len(edges), "unresolved_edge_count": len(unresolved),
                 "edges_truncated": truncated, "interpretation": "retained source-bound links only; not a complete citation graph or citation-count verification"}
    workflows = {name: _map_workflow(sources[name], result, name)
                 for name in ("query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow")}
    states = []
    for location, value in sources["incremental_states"]:
        items = value if isinstance(value, list) else [value]
        for i, item in enumerate(items[:C.MATERIAL_LIMITS["max_incremental_items"]]):
            state_id = str(item.get("id") or item.get("state_id") or item.get("scope") or f"state-{len(states) + 1:03d}") if isinstance(item, dict) else f"state-{len(states) + 1:03d}"
            states.append({"state_id": state_id, "source_locator": f"{location}[{i}]",
                           "scope": item.get("scope", "organizer-local") if isinstance(item, dict) else "organizer-local",
                           "declared_state": copy.deepcopy(item), "read_status": "retained_read_only",
                           "applied": False, "newly_imported": None, "reused": None,
                           "next_cursor": copy.deepcopy(item.get("next_cursor", item.get("cursor"))) if isinstance(item, dict) else None,
                           "limits": ["Organizer-local previous/import state is evidence of a declared local snapshot, not a writable remote cursor or proof of completeness."]})
    if states:
        result["limits"].append("Incremental/import states were retained read-only; no organizer-local state was applied, advanced or persisted.")
        C.finding(result, "academic.incremental_state_read_only", "low",
                  f"{len(states)} organizer-local incremental state(s) retained without mutation")
    known_keys = set(_PROTOCOL_KEYS)
    unknown_fields = {}
    def collect_unknown(value: Any, location: str) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                lowered = str(key).casefold()
                if any(token in lowered for token in ("workflow", "graph", "incremental", "import_state")) and lowered not in known_keys:
                    unknown_fields[f"{location}.{key}"] = None
                elif isinstance(item, (dict, list)):
                    collect_unknown(item, f"{location}.{key}")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                collect_unknown(item, f"{location}[{i}]")
    collect_unknown(spec, "case")
    if unknown_fields:
        result["limits"].append("Unknown protocol-shaped fields were not interpreted; protocol_mapping.unknown_fields retains their locators with null values.")
    return {"execution_status": "mapped_retained_read_only", "organizer_local": True,
            "reference_graph": graph_map, **workflows,
            "incremental_states": {"execution_status": "retained_read_only", "items": states,
                                   "count": len(states), "applied_count": 0, "newly_imported": None},
            "mapping_policy": "Known protocol fields map to explicit structures. Unknown fields stay null with limits; definitions are not execution evidence.",
            "unknown_fields": unknown_fields}


def build_result(case: dict[str, Any], case_dir: Path) -> dict[str, Any]:
    spec = C.merged_spec(case)
    records, material_report = C.load_records_with_report(spec, case_dir)
    for sidecar in material_report.pop("parsed_protocol_sidecars", []):
        payload = sidecar["payload"]
        target = C._PROTOCOL_SIDECAR_TARGETS.get(Path(sidecar["path"]).stem.casefold())
        if target:
            spec.setdefault(target, payload)
        if isinstance(payload, dict):
            for key, value in payload.items():
                spec.setdefault(str(key), value)
        else:
            spec.setdefault(Path(sidecar["path"]).stem, payload)
    works, duplicate_audit, conflicts = C.deduplicate(records)
    works_by_id = {work["work_id"]: work for work in works}
    index = C.BM25Index(works)
    scope = C.temporal_scope(spec)
    supplied = supplied_queries(spec)
    question = C.research_question_text(spec)
    concepts = C.derive_concepts(spec, question)
    if not concepts:
        for item in supplied:
            c, _, _ = normalize_supplied(item)
            for concept in c:
                if concept["all_terms"]:
                    concepts.append(concept)
    if not supplied and not concepts:
        raise C.RetrievalError("academic.query_missing", "neither a research question/concepts nor an executable supplied query was provided", 4)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "status": "clean", "case_id": case.get("case_id"),
        "findings": [], "limits": [], "uncertainty": [],
    }
    best: dict[str, dict[str, Any]] = {}
    links: dict[str, list[str]] = {}
    query_log: list[dict[str, Any]] = []
    # R00: execute every actual supplied query without silently changing it.
    for i, item in enumerate(supplied):
        qconcepts, not_terms, raw_query = normalize_supplied(item)
        if not qconcepts:
            C.finding(result, "academic.query_not_executable", "medium",
                      f"supplied query {item['query_id']} has no usable terms", query_id=item["query_id"])
            continue
        query = execute_concept_query(index, records, works_by_id, qconcepts, item_scope(scope, item), item["query_id"], "R00",
                                      "execute supplied query literally with disclosed lexical normalization",
                                      best, links, planned_sources=False, hard_all=len(qconcepts) > 1,
                                      excluded_terms=not_terms)
        query["input_query"] = copy.deepcopy(item)
        query["normalized_query"] = raw_query
        query_log.append(query)
    # R01: baseline question terms, only when this adds a distinct executable query.
    seen_termsets = {tuple(sorted(t.casefold() for c in log["concepts"] for t in c["all_terms"])) for log in query_log}
    if concepts and (not supplied or question):
        if question:
            base_terms = C.query_terms(question)
        else:
            base_terms = list(dict.fromkeys(t for c in concepts for t in c["terms"]))
        baseline_key = tuple(sorted(t.casefold() for t in base_terms))
        if base_terms and baseline_key not in seen_termsets:
            baseline = [concept_for_terms(base_terms, "QBASE", "literal question lexical probe")]
            query_log.append(execute_concept_query(index, records, works_by_id, baseline, scope, "QBASE", "R01",
                                                   "literal question baseline for explicit expansion comparison",
                                                   best, links, planned_sources=False))
            seen_termsets.add(baseline_key)
        expanded_terms = list(dict.fromkeys(t.casefold() for c in concepts for t in c["all_terms"] or c["terms"]))
        if expanded_terms and tuple(sorted(expanded_terms)) not in seen_termsets:
            query_log.append(execute_concept_query(index, records, works_by_id, concepts, scope, "QEXP", "R02",
                                                   "expand declared synonyms/translations within concept groups; OR across concepts for recall",
                                                   best, links, planned_sources=True))
            seen_termsets.add(tuple(sorted(expanded_terms)))
        # Gap-driven third round: separately probe each concept that no earlier hit
        # covered.  A covered facet is not re-queried just to inflate query counts.
        covered_labels = {facet["label"] for score in best.values() for facet in score.get("facet_matches", []) if facet["matched"]}
        for j, concept in enumerate(concepts, 1):
            if concept["label"] in covered_labels:
                continue
            terms = concept["all_terms"] or concept["terms"]
            if not terms:
                continue
            query_log.append(execute_concept_query(index, records, works_by_id, [concept], scope,
                                                   f"QGAP{j:02d}", "R03",
                                                   "separate probe for a previously uncovered concept/gap",
                                                   best, links, planned_sources=False))
    # Deduplicate frozen planned source queries at the plan level.
    plan_sources = C.source_query_plans(concepts, scope) if concepts else []
    controlled_pending = []
    for concept in concepts:
        for item in concept.get("controlled_terms", []):
            if "candidate" in str(item.get("mapping", "")).casefold() or "verify" in str(item.get("mapping", "")).casefold():
                controlled_pending.append({"concept_id": concept["concept_id"], **item,
                                           "execution_status": "not_executed_requires_vocabulary_review"})
    material_issues = material_report.get("material_issues", [])
    if material_issues:
        result["limits"].append("Some declared directory files were skipped as malformed/non-scientific/unsupported; see material_provenance.material_issues. Their contents were not treated as hits.")
        C.finding(result, "academic.material_partial", "medium",
                  f"{len(material_issues)} declared material file(s) were skipped", entries=material_issues)
    protocol_mapping = map_protocol(spec, records, works, result)
    result["limits"].append("Reference/workflow/incremental protocol objects are organizer-local retained inputs, not evidence of live remote execution, human quality review, citation completeness or state mutation.")
    result["limits"].append("Material loading is bounded and text is not truncated; oversized files/records fail explicitly. Per-file SHA-256 and short source summaries are retained without wholesale copying.")
    result["material_provenance"] = material_report
    result["protocol_mapping"] = protocol_mapping
    candidates = _merge_best_scores_with_metadata(best, works_by_id, links)
    k_value = spec.get("top_k", spec.get("k", 10))
    try:
        if isinstance(k_value, bool) or int(k_value) != k_value or int(k_value) < 0:
            raise ValueError("negative, boolean or non-integral top_k")
        top_k = int(k_value)
    except (TypeError, ValueError):
        raise C.RetrievalError("academic.top_k_invalid", "top_k/k must be a non-negative integer", 4)
    for item in candidates:
        item["protocol_mapping"] = {
            "reference_edges": [e["edge_id"] for e in protocol_mapping["reference_graph"]["edges"]
                                if item["work_id"] in {e["from_resolved_work_id"], e["to_resolved_work_id"]}],
            "workflow_links": {name: [] for name in ("query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow")},
            "incremental_state_ids": [],
            "execution_status": "links_only_no_workflow_or_state_application",
        }
        item["in_top_k"] = item["rank"] <= top_k
        missing = item["metadata_completeness"]["missing_fields"]
        if missing:
            C.finding(result, "academic.metadata_incomplete", "medium",
                      f"candidate {item['work_id']} lacks {', '.join(missing)}",
                      work_id=item["work_id"], missing_fields=missing)
        unresolved = [e for e in item.get("evidence", []) if e.get("status") != "verbatim"]
        if unresolved:
            C.finding(result, "academic.evidence_locator_unresolved", "high",
                      f"candidate {item['work_id']} has {len(unresolved)} unresolved score locators",
                      work_id=item["work_id"])
    for conflict in conflicts:
        C.finding(result, "academic.source_version_conflict", "medium",
                  f"work {conflict['work_id']} has conflicting version/source metadata", **conflict)
    for record in records:
        if record.get("access_blocked"):
            C.finding(result, "academic.access_blocked", "medium",
                      f"record {record['record_id']} is access restricted; metadata only and no full-text claim",
                      record_id=record["record_id"])
        if not record.get("doi_valid_syntax"):
            C.finding(result, "academic.doi_syntax_invalid", "medium",
                      f"record {record['record_id']} has invalid DOI syntax; DOI not used for deduplication claim",
                      record_id=record["record_id"])
    matched_work_ids = set(best)
    unmatched = [{"work_id": work["work_id"], "record_id": work["record_id"],
                  "reason": "no supplied query matched under the fixed snapshot and declared boundaries"}
                 for work in works if work["work_id"] not in matched_work_ids]
    if not candidates:
        C.finding(result, "academic.empty_result", "medium",
                  "query battery returned no records from the supplied snapshot; remote/global absence is unknown")
    if plan_sources:
        result["limits"].append("OpenAlex/Crossref/Europe PMC URLs are reproducible plans only and were not executed; remote_hit_count remains null.")
    result["limits"].append("Lexical matching is language-aware but not semantic inference; paraphrases outside declared synonyms can be missed.")
    result["limits"].append("DOI normalization and syntax checks do not prove registration, publication status, retraction status or current online availability.")
    result["uncertainty"] = ["Completeness is bounded by the supplied exports, query variants and snapshot; no global Recall@k is claimed."]
    stop_decision = ({"status": "completed_supplied_structured_queries_no_implicit_widening",
                      "reason": "Only declared structured queries ran. No natural-language question authorised a separate broad expansion; final candidates were unioned only from those queries."}
                     if supplied and not question else
                     {"status": "stopped_after_frozen_query_battery",
                      "reason": "Every supplied/expanded query and every previously uncovered facet was evaluated; no uncovered facet remained for R04. Additional remote coverage was not executed."})
    query_plan = {
        "research_question": question or None, "concepts": concepts, "time_scope": scope,
        "source_queries": plan_sources, "controlled_vocabulary_pending_review": controlled_pending,
        "query_order": [row["query_id"] for row in query_log],
        "stop_decision": stop_decision,
    }
    top_rows = [{"doc_id": item["record_id"], "work_id": item["work_id"], "rank": item["rank"],
                 "top_k": item["in_top_k"], "score": item["relevance"]["normalized_relevance"],
                 "metadata_completeness": item["metadata_completeness"]["score"],
                 "source_trace_quality": item["source_quality"]["score"],
                 "retrieved_by_query_ids": item["retrieved_by_query_ids"]} for item in candidates]
    retrieval = {
        "候选文献": candidates, "排序/筛选结果": top_rows, "元数据": {item["work_id"]: item["metadata"] for item in candidates},
        "来源定位": {item["work_id"]: item["sources"] for item in candidates},
        "遗漏说明": unmatched + [{"reason": "Only fixed supplied exports were scanned; no live remote or global coverage claim."}],
        "top_k": top_k,
    }
    status_explanation = {
        "运行状态": result["status"], "已完成": [log["query_id"] for log in query_log],
        "未完成": [p["source"] for p in plan_sources],
        "空结果": not bool(candidates), "冲突": conflicts,
        "权限或接口异常": [f for f in result["findings"] if f["rule"] in {"academic.access_blocked", "academic.query_not_executable"}],
        "不确定性": result["uncertainty"],
        "无结果处理": "fixed-snapshot empty + exact query log + not-yet-executed source plans; never padded",
    }
    result.update({
        "query_plan": query_plan, "query_log": query_log, "candidate_set": candidates,
        "dedup_audit": duplicate_audit, "source_conflicts": conflicts,
        "检索结果": retrieval,
        "证据记录": {"query_plan": query_plan, "query_log": query_log, "dedup_audit": duplicate_audit,
                   "evidence_ledger": [e for item in candidates for e in item.get("evidence", [])],
                   "score_definition": "BM25 k1=1.2 b=0.75, weights title/abstract/keywords/body=4/2/2.5/1; hard date/language and Boolean filters precede ranking",
                   "核验方法": "For every verbatim evidence row require quote == fields.<field>[start:end]; recompute ranks from per-field contributions. Null remote counts mean not executed."},
        "状态说明": status_explanation,
        "candidate_set_summary": {
            "source_export_records": len(records), "deduplicated_works": len(works),
            "duplicate_or_version_export_records": len(records) - len(works),
            "candidate_works": len(candidates), "top_k_count": sum(1 for x in top_rows if x["top_k"]),
            "unmatched_works": len(unmatched), "completed_local_queries": len(query_log),
            "remote_hit_count": None,
        },
        "sources": [source for work in works for source in work["sources"]],
        "change_records": [{"operation": "deduplicate_without_deleting_input_rows", "work_id": row["work_id"],
                            "record_id": row["record_id"], "duplicate_of": row["duplicate_of"]} for row in duplicate_audit],
        "deliverables": ["result.json", "query_plan.json", "query_log.json", "candidate_set.json",
                         "material_provenance.json", "protocol_mapping.json",
                         "query_log.csv", "candidate_set.csv", "dedup_audit.csv", "retrieval_report.md"],
    })
    return C.complete_contract(result, spec, case)


def report_markdown(result: dict[str, Any]) -> str:
    summary = result["candidate_set_summary"]
    lines = [
        "# 学术文献检索结果（固定快照）", "",
        f"- case_id：{result.get('case_id')}", f"- 状态：{result.get('status')}",
        "- 范围：仅实际供入的记录/响应。API 请求均已生成但未执行，远程命中数为 null；不是全球检索或全球召回证明。", "",
        "## 查询与迭代", "",
        "| 查询 | 轮次 | 目的 | 本地快照命中 | 远程命中 |", "|-|-|-|-|-|",
    ]
    for row in result.get("query_log", []):
        lines.append(f"| {row['query_id']} | {row['round']} | {row['purpose']} | {row['local_snapshot_hit_count']} | null |")
    lines += ["", "原查询、布尔概念、时间/语言边界和 OpenAlex/Crossref/Europe PMC 请求计划见 query_plan.json 与 query_log.json。", "",
              "## 去重候选与排序", "",
              "| rank | 文献 | DOI | 年 | BM25相关度 | 元数据完整性 | 来源可追溯性 | 查询 |", "|-|-|-|-|-|-|-|-|"]
    for item in result.get("candidate_set", []):
        md = item["metadata"]
        lines.append(f"| {item['rank']} | {str(md.get('title') or '').replace('|', '/')} | {md.get('doi') or 'undetermined'} | "
                     f"{md.get('year') or 'undetermined'} | {item['relevance']['normalized_relevance']:.6f} | "
                     f"{item['metadata_completeness']['score']:.3f} | {item['source_quality']['score']:.2f} | "
                     f"{','.join(item['retrieved_by_query_ids'])} |")
    protocol_mapping = result.get("protocol_mapping", {})
    graph_summary = protocol_mapping.get("reference_graph", {})
    lines += ["", "三个分数分别表示词面主题相关性、元数据存在性、来源可追溯性；不能互相替代，也不是论文研究质量评分。", "",
              "## 组织方协议映射（保留，不冒充执行）", "",
              f"- 参考图：{graph_summary.get('edge_count', 0)} 条保留边，{graph_summary.get('unresolved_edge_count', 0)} 条未双端解析；不是完整引用图。",
              "- query/reference/iteration/quality workflows：仅映射原定义，execution_status=mapped_not_executed，结果 null。",
              f"- organizer-local incremental states：{protocol_mapping.get('incremental_states', {}).get('count', 0)} 项只读保留，applied_count=0。",
              "- 每个材料文件/raw_response_ref 的 SHA-256、字节数、字符数和短摘要见 material_provenance.json；未整份复制。", "",
              f"输入导出 {summary['source_export_records']} 条，去重/版本组 {summary['deduplicated_works']} 个，候选 {summary['candidate_works']} 个。"
              "所有原始记录仍在 dedup_audit.csv 中，预印本/正式版本或来源冲突不被静默删除。", "",
              "## 空结果、冲突与限制", ""]
    for row in result.get("query_log", []):
        if row.get("empty_result"):
            lines.append(f"- {row['query_id']}：{row['empty_result']['explanation']}")
    for item in result.get("limits", []):
        lines.append(f"- {item}")
    for item in result.get("findings", []):
        lines.append(f"- {item['severity']} / {item['rule']}：{item.get('message', '')}")
    return "\n".join(lines) + "\n"
