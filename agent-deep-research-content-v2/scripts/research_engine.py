"""Offline, source-bound deep research orchestration.

Reuses the package's fixed-snapshot loader, deduplication, BM25 index and question
planner.  Scientific statements are extracted verbatim from supplied fields; no
network access, model call, or precomputed case answer is used here.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any

import question_engine as Q
import retrieval_common as C

SCHEMA_VERSION = "deep-research-engine/v1"
FACT = "fact"
INFERENCE = "inference"
UNKNOWN = "unknown"


def stable_id(prefix: str, *parts: Any) -> str:
    raw = "\0".join(str(p) for p in parts).encode("utf-8")
    return prefix + "-" + hashlib.sha256(raw).hexdigest()[:14]


def empty_result(case: dict[str, Any], run_status: str = "in_progress") -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION, "case_id": case.get("case_id"),
        "status": "review", "run_status": run_status, "research_question": None,
        "question_decomposition": {"subquestions": [], "dependencies": [], "scheduling_plan": []},
        "query_log": [], "candidate_set": [], "screening_decisions": [],
        "evidence_matrix": [], "conclusions": [], "conflicts": [], "research_gaps": [],
        "facts": [], "inferences": [], "unknowns": [], "uncertainty": [], "limits": [],
        "limitations": [], "change_records": [], "artifacts": [], "findings": [],
        "state说明": {"运行状态": run_status, "失败": None, "恢复路径": "rerun same --case/--task and --out; partial checkpoints are replaced, unrelated files retained"},
    }


def inline_payload_records(spec: dict[str, Any]) -> list[Any]:
    """Normalize supported inline/export containers to one record list."""
    for key in ("documents", "records", "corpus", "studies", "papers", "works", "candidates"):
        if not spec.get(key):
            continue
        value = spec[key]
        if isinstance(value, list):
            return value
        return C.records_from_payload(value, key)
    return []


def normalize_criteria(spec: dict[str, Any]) -> dict[str, Any]:
    """Normalize declared criteria without inventing population/domain rules."""
    protocol = spec.get("search_protocol") if isinstance(spec.get("search_protocol"), dict) else {}
    screening = spec.get("screening") if isinstance(spec.get("screening"), dict) else {}
    include = C._first(spec, "inclusion_criteria", "include_criteria", "纳入标准", "inclusion")
    exclude = C._first(spec, "exclusion_criteria", "exclude_criteria", "排除标准", "exclusion")
    if include is None:
        include = C._first(protocol, "inclusion_criteria", "include_criteria", "纳入标准")
    if exclude is None:
        exclude = C._first(protocol, "exclusion_criteria", "exclude_criteria", "排除标准")
    if include is None:
        include = C._first(screening, "include", "inclusion")
    if exclude is None:
        exclude = C._first(screening, "exclude", "exclusion")
    def clean(value: Any) -> Any:
        return copy.deepcopy(value) if value is not None else None
    return {"inclusion_criteria": clean(include), "exclusion_criteria": clean(exclude),
            "criteria_source": "case/protocol supplied; absent criteria are not inferred",
            "temporal_and_language": C.temporal_scope(spec)}


def criteria_terms(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        value = " ".join(str(v) for v in value.values())
    if isinstance(value, list):
        return list(dict.fromkeys(t for item in value for t in criteria_terms(item)))
    return C.query_terms(str(value))


def criterion_reason(work: dict[str, Any], criteria: dict[str, Any], scope: dict[str, Any]) -> tuple[bool, str]:
    passed, reason = C.temporal_match(work, scope)
    if not passed:
        return False, reason
    excluded = criteria_terms(criteria.get("exclusion_criteria"))
    matched = C.matched_terms(excluded, work["fields"])
    if matched:
        return False, "matches supplied exclusion terms: " + ", ".join(matched)
    return True, "satisfies declared temporal/language boundaries; no supplied exclusion term matched"


def sentence_span(text: str, start: int, end: int, maximum: int = 420) -> tuple[int, int]:
    """Return an exact source slice, preferring the containing sentence."""
    start = max(0, start)
    end = min(len(text), end)
    left = max(text.rfind("\n", 0, start), text.rfind("。", 0, start), text.rfind(". ", 0, start),
               text.rfind("；", 0, start), text.rfind(";", 0, start)) + 1
    right_candidates = [p for p in (text.find("\n", end), text.find("。", end), text.find(". ", end),
                                    text.find("；", end), text.find(";", end)) if p >= 0]
    right = min(right_candidates) + 1 if right_candidates else len(text)
    if right - left > maximum:
        left, right = start, min(len(text), end + maximum)
    return left, right


def source_quote(work: dict[str, Any], score: dict[str, Any], term: str, field: str) -> dict[str, Any] | None:
    text = work["fields"].get(field, "")
    spans = C.positive_spans(text, term)
    if not spans:
        spans = []
        for token in C.analyzer(term):
            spans.extend(C.positive_spans(text, token))
            if spans:
                break
    if not spans:
        return None
    start, end = min(spans)
    start, end = sentence_span(text, start, end)
    return {"source_id": work["source"].get("material_path") or work["dataset_id"],
            "record_id": work["record_id"], "work_id": work["work_id"], "field": field,
            "start": start, "end": end, "quote": text[start:end], "term": term,
            "locator": {"source_path": f"fields.{field}", "dataset_id": work["dataset_id"],
                        "dataset_row": work["dataset_row"], "start": start, "end": end},
            "offset_basis": "zero-based Python character offsets in the normalized source field; end exclusive",
            "status": "verbatim"}


def make_evidence(work: dict[str, Any], score: dict[str, Any], subquestion_id: str,
                  diagnostic: bool = False) -> list[dict[str, Any]]:
    output = []
    seen = set()
    for item in score.get("term_field_scores", []):
        evidence = source_quote(work, score, item["term"], item["field"])
        if not evidence:
            continue
        key = (evidence["field"], evidence["start"], evidence["end"], evidence["quote"])
        if key in seen:
            continue
        seen.add(key)
        evidence.update({"evidence_id": stable_id("EV", *key),
                         "subquestion_ids": [subquestion_id], "query_ids": [],
                         "role": "diagnostic_only" if diagnostic else "direct_evidence",
                         "title": work["metadata"].get("title"), "doi": work["metadata"].get("doi"),
                         "year": work["metadata"].get("year"),
                         "relevance_normalized": score.get("normalized_relevance")})
        if evidence["quote"] != work["fields"][evidence["field"]][evidence["start"]:evidence["end"]]:
            raise C.RetrievalError("research.quote_slice_mismatch", "internal quote verification failed", 5)
        output.append(evidence)
    return output


def screening_decision(work: dict[str, Any], subquestion_id: str, matched: bool,
                       criteria: dict[str, Any], scope: dict[str, Any], diagnostic: bool = False,
                       reason: str | None = None) -> dict[str, Any]:
    passed, boundary_reason = criterion_reason(work, criteria, scope)
    if not passed:
        decision, why = "exclude", boundary_reason
    elif matched:
        decision, why = "include", "direct joint-query hit with exact field evidence"
    elif diagnostic:
        decision, why = "review_partial", "diagnostic single-facet hit only; cannot answer the joint subquestion"
    else:
        decision, why = "exclude", reason or "no supplied joint-query evidence for this subquestion"
    return {"decision_id": stable_id("SD", work["work_id"], subquestion_id),
            "work_id": work["work_id"], "record_id": work["record_id"], "subquestion_id": subquestion_id,
            "decision": decision, "included": decision == "include", "reason": why,
            "criteria_evaluation": {"declared_criteria_present": bool(criteria["inclusion_criteria"] or criteria["exclusion_criteria"]),
                                    "temporal_language_passed": passed,
                                    "human_decision_supplied": work.get("raw_decision") is not None,
                                    "supplied_decision": work.get("raw_decision")},
            "missing_metadata": work["metadata_completeness"]["missing_fields"],
            "access_blocked": work.get("access_blocked", False),
            "method": "deterministic declared-boundary + joint-query screening; no machine screening accuracy claimed"}


def detect_conflicts(rows: list[dict[str, Any]], works: dict[str, dict[str, Any]],
                     subquestion_id: str) -> list[dict[str, Any]]:
    """Conservative conflict detection: explicit flags/comparison groups only.

    Different prose or numerical values in unrelated outcomes are not treated as
    contradictory.  Numeric differences are labelled differences, not resolved.
    """
    conflicts = []
    flagged = [r for r in rows if works[r["work_id"]].get("assertions", {}).get("conflicting_opinion")]
    positions = [r for r in rows if any(k in works[r["work_id"]].get("assertions", {})
                                       for k in ("direction", "stance", "answer", "conclusion", "finding"))]
    if flagged:
        # An explicit supplied conflict flag is itself a review signal.  Retain
        # the flagged source verbatim; never invent an opposing position when
        # the other record did not supply one.
        values = []
        for row in rows:
            work = works[row["work_id"]]
            values.append({"work_id": work["work_id"], "record_id": work["record_id"],
                           "conflicting_opinion": work.get("assertions", {}).get("conflicting_opinion", False),
                           "position": {k: v for k, v in work.get("assertions", {}).items()
                                        if k in {"direction", "stance", "answer", "conclusion", "finding"}},
                           "verbatim_evidence": [e["quote"] for e in row.get("evidence", [])]})
        conflicts.append({"conflict_id": stable_id("CF", subquestion_id, "explicit"), "type": "explicit_conflict_declaration",
                          "topic": subquestion_id, "subquestion_ids": [subquestion_id], "positions": values,
                          "evidence_ids": sorted({e["evidence_id"] for row in rows for e in row.get("evidence", [])}),
                          "status": "unresolved_human_review",
                          "note": "At least one supplied record explicitly flags conflicting opinion; all retrieved positions and exact quotes retained without majority vote. No unstated opposing position was invented."})
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        assertions = works[row["work_id"]].get("assertions", {})
        key = assertions.get("comparison_key")
        if key not in (None, ""):
            groups.setdefault("comparison:" + str(key), []).append(row)
    for group, members in sorted(groups.items()):
        for field in ("answer", "opinion", "stance", "direction", "conclusion", "finding"):
            values = []
            for row in members:
                assertions = works[row["work_id"]].get("assertions", {})
                if assertions.get(field) not in (None, "", []):
                    values.append({"work_id": row["work_id"], "value": assertions[field], "comparison_key": group[11:]})
            unique = {json.dumps(v["value"], ensure_ascii=False, sort_keys=True) for v in values}
            if len(unique) > 1:
                conflicts.append({"conflict_id": stable_id("CF", subquestion_id, group, field),
                                  "type": "different_declared_positions_same_comparison", "topic": group,
                                  "subquestion_ids": [subquestion_id], "field": field, "positions": values,
                                  "evidence_ids": [], "status": "unresolved_human_review",
                                  "note": "Same supplied comparison group, different declared positions; wording alone is not the trigger."})
        numeric: dict[str, list[dict[str, Any]]] = {}
        for row in members:
            assertions = works[row["work_id"]].get("assertions", {})
            for field, value in assertions.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    numeric.setdefault(field, []).append({"work_id": row["work_id"], "value": value})
        for field, values in sorted(numeric.items()):
            if len({v["value"] for v in values}) > 1:
                conflicts.append({"conflict_id": stable_id("CF", subquestion_id, group, "numeric", field),
                                  "type": "numeric_difference_same_comparison", "topic": group,
                                  "subquestion_ids": [subquestion_id], "field": field, "positions": values,
                                  "evidence_ids": [], "status": "unresolved_not_necessarily_contradiction",
                                  "note": "Different numeric values in one declared comparison group; populations/methods may differ and no adjustment was inferred."})
    for conflict in conflicts:
        ids = {p["work_id"] for p in conflict.get("positions", [])}
        conflict["evidence_ids"] = [e["evidence_id"] for row in rows if row["work_id"] in ids
                                    for e in row.get("evidence", [])]
    return conflicts


def synthesis_text(sub: dict[str, Any], selected: list[dict[str, Any]],
                   works: dict[str, dict[str, Any]]) -> str | None:
    """Build a cross-source synthesis from actual extracted quotes only.

    The text is an explicitly labelled inference and never asserts an unstated
    mechanism.  A disagreement marker is included when the source flags one.
    """
    if len(selected) < 2:
        return None
    pieces, cited_works = [], []
    for row in selected:
        quotes = [e["quote"] for e in row.get("evidence", []) if e["quote"]]
        if not quotes:
            continue
        work = works[row["work_id"]]
        cited_works.append(row["work_id"])
        pieces.append(f"{row['work_id']}：{quotes[0]}")
    if len(cited_works) < 2:
        return None
    flagged = any(works[w].get("assertions", {}).get("conflicting_opinion") for w in cited_works)
    tail = "；至少一条材料明确标记 conflicting_opinion，须人工核查，不能据此判定一方正确。" if flagged else "；这些原文之间的共同点仅限所引字段，不能外推为因果或领域总体结论。"
    return f"跨材料综合（inference）：针对 {sub['id']}，本次联合检索得到 " + "；".join(pieces) + tail


def build_result(case: dict[str, Any], case_dir: Path, checkpoint=None) -> dict[str, Any]:
    """Run the full local pipeline, saving honest intermediate states if requested."""
    started = time.monotonic()
    spec = C.merged_spec(case)
    result = empty_result(case)
    result["research_question"] = C.research_question_text(spec) or None
    result["limits"] = ["Only supplied records are searched; no network or remote database request is executed.",
                        "BM25/term matching measures lexical coverage, not methodological quality, causality or semantic truth.",
                        "No global recall, novelty, publication bias or completed-experiment claim is made."]
    result["limitations"] = list(result["limits"])
    result["uncertainty"] = ["Missing abstracts are not reconstructed from titles or domain labels.",
                             "Source metadata and DOI syntax are not independently verified online."]
    result["state说明"] = {"运行状态": "in_progress", "失败": None,
                           "恢复路径": "rerun same input and --out; checkpoints are replaced, unrelated files retained"}
    def save(phase: str) -> None:
        result["state说明"]["当前阶段"] = phase
        result["change_records"].append({"operation": "checkpoint", "phase": phase,
                                         "status": result["run_status"]})
        if checkpoint:
            checkpoint(result)
    save("initialized")
    if not result["research_question"]:
        raise C.RetrievalError("research.question_missing", "no research_question/question/query is supplied", 4)
    criteria = normalize_criteria(spec)
    result["screening_protocol"] = criteria
    scope = criteria["temporal_and_language"]
    result["change_records"].append({"operation": "criteria_freeze", "criteria": criteria})
    # Load each declared path independently so one bad material does not erase
    # readable records.  Inline containers keep the common loader's semantics.
    inline_key = next((k for k in ("documents", "records", "corpus", "studies", "papers", "works", "candidates")
                       if spec.get(k)), None)
    records, load_calls = [], []
    inline_records = inline_payload_records(spec)
    if inline_records and C._collect_paths(spec):
        # Explicit material declarations are obligations even when inline
        # records are present; a missing declared source cannot be hidden.
        for text in C._collect_paths(spec):
            path = Path(text)
            if not path.is_absolute():
                candidate = case_dir / path
                input_candidate = Path("/input") / path
                path = candidate if candidate.exists() else input_candidate if input_candidate.exists() else candidate
            C.read_material(path)
    if inline_records:
        records = C.load_records(dict(spec, records=inline_records), case_dir)
    else:
        paths = C._collect_paths(spec)
        if not paths:
            raise C.RetrievalError("research.no_documents", "case supplies neither records nor authorized material paths", 4)
        for i, text in enumerate(paths, 1):
            path = Path(text)
            if not path.is_absolute():
                candidate = case_dir / path
                input_candidate = Path("/input") / path
                path = candidate if candidate.exists() else input_candidate if input_candidate.exists() else candidate
            call = {"call_id": f"T-LOAD-{i:02d}", "tool": "read_material", "parameters": {"path": str(path),
                    "relative_to": "case directory, then /input"}, "status": "success", "error": None,
                    "record_count": 0}
            try:
                loaded = C.read_material(path)
                for j, raw in enumerate(loaded):
                    if isinstance(raw, dict):
                        raw = dict(raw)
                        raw["_material_path"] = str(path)
                    # Offset remains the row within this material; dataset id disambiguates.
                    records.append(C.normalize_record(raw, j, str(path)))
                call["record_count"] = len(loaded)
            except C.RetrievalError as exc:
                call.update({"status": "failed", "error": {"rule": exc.rule, "message": str(exc)},
                             "recovery": "continue with other readable materials; no missing content inferred"})
                C.finding(result, exc.rule, "medium", str(exc), tool_call_id=call["call_id"])
            load_calls.append(call)
    result["tool_calls"] = load_calls
    if not records:
        result["run_status"] = "blocked"
        result["status"] = "blocked"
        result["state说明"]["运行状态"] = "blocked"
        result["state说明"]["失败"] = "No readable supplied records"
        failed_rules = [call.get("error", {}).get("rule") for call in load_calls if call.get("status") == "failed"]
        result["refusal"] = {"rule": failed_rules[0] if failed_rules else "retrieval.material_unreadable",
                             "message": "No readable supplied records; see failed material tool calls"}
        save("materials_unreadable")
        return C.complete_contract(result, spec, case)
    works, duplicate_audit, version_conflicts = C.deduplicate(records)
    works_by_id = {w["work_id"]: w for w in works}
    index = C.BM25Index(works)
    result["tool_calls"].append({"call_id": "T-INDEX-01", "tool": "BM25Index/deduplicate",
                                 "parameters": {"records": len(records), "k1": index.k1, "b": index.b,
                                                "field_weights": index.FIELD_WEIGHTS},
                                 "status": "success", "record_count": len(works), "error": None})
    source_summary = {"supplied_records": len(records), "deduplicated_works": len(works),
                      "source_export_records": len(records), "answered": 0,
                      "dedup_audit": duplicate_audit, "version_conflicts": version_conflicts}
    result["source_accounting"] = source_summary
    save("materials_indexed")
    subquestions = Q.normalize_subquestions(spec)
    if not subquestions:
        # A query-only question is still executable as one frozen subquestion.
        question = result["research_question"]
        if not question:
            raise C.RetrievalError("research.no_subquestions", "research question could not be decomposed", 4)
        concepts = C.derive_concepts(spec, question)
        if not concepts:
            raise C.RetrievalError("research.no_searchable_terms", "no case-supplied or lexical search terms", 4)
        subquestions = [{"id": "S01", "question": question, "depends_on": [], "required": True,
                         "concepts": concepts, "supplied_queries": C.supplied_query_objects(spec),
                         "decomposition_rule": "single executable question; no unsupported semantic split"}]
    batches = Q.schedule(subquestions)
    result["question_decomposition"] = {
        "research_question": result["research_question"], "subquestions": subquestions,
        "dependencies": [{"subquestion_id": s["id"], "depends_on": s["depends_on"]} for s in subquestions],
        "scheduling_plan": [{"batch": i + 1, "ready_subquestions": batch,
                             "actual_execution": "deterministic sequential replay; no concurrency claim"}
                            for i, batch in enumerate(batches)],
        "dependency_order": [sid for batch in batches for sid in batch],
        "stop_rule": "execute frozen queries for every subquestion; retain bounded gaps/conflicts; do not broaden silently",
        "time_scope": scope,
    }
    result["change_records"].append({"operation": "question_decomposition_freeze",
                                     "subquestion_ids": [s["id"] for s in subquestions]})
    save("questions_planned")
    subresults, evidence_rows, conclusions, facts, unknowns = [], [], [], [], []
    conflicts, gaps, decisions, inference_rows = [], [], [], []
    # Resolve explicit dependencies to their completed prerequisite answers.
    # A downstream synthesis subquestion inherits only the exact evidence IDs
    # already extracted upstream; it never invents a new cross-source mechanism.
    completed_direct_ids: dict[str, list[str]] = {}
    completed_ev: dict[str, list[dict[str, Any]]] = {}
    inherited_rows: dict[str, list[dict[str, Any]]] = {}
    evidence_by_key: dict[tuple, dict[str, Any]] = {}
    candidate_best: dict[str, dict[str, Any]] = {}
    by_id = {s["id"]: s for s in subquestions}
    execution_order = [by_id[sid] for batch in batches for sid in batch]
    for sub in execution_order:
        deps = sub.get("depends_on", [])
        inherited = []
        for dep in deps:
            inherited.extend(completed_ev.get(dep, []))
        inherited_rows[sub["id"]] = inherited
        if time.monotonic() - started > 480:
            raise C.RetrievalError("research.time_budget", "local planning/execution budget exhausted; partial checkpoint retained", 5)
        selected: dict[str, dict[str, Any]] = {}
        diagnostics: dict[str, dict[str, Any]] = {}
        sub_logs = []
        supplied = sub.get("supplied_queries") or []
        query_items = supplied or [{"query_id": f"{sub['id']}-Q01", "query": sub["concepts"]}]
        for number, item in enumerate(query_items, 1):
            qid = str(item.get("query_id") or f"{sub['id']}-Q{number:02d}") if isinstance(item, dict) else f"{sub['id']}-Q{number:02d}"
            call = {"call_id": stable_id("TC", qid), "tool": "local_bm25_query", "parameters": {
                    "query_id": qid, "subquestion_id": sub["id"], "query": item,
                    "time_boundary": {"from": scope["start_date"], "to": scope["end_date"]},
                    "language_boundary": scope["languages"], "round": "R01"},
                    "status": "success", "error": None}
            try:
                if supplied:
                    groups, not_terms, _, hard_all = Q.normalize_query(item, qid)
                    if not any(c["all_terms"] or c["terms"] for c in groups):
                        raise C.RetrievalError("research.query_empty", f"{qid} contains no searchable terms", 4)
                else:
                    groups, not_terms, hard_all = sub["concepts"], [], len(sub["concepts"]) > 1
                log = Q.run_query(index, works_by_id, groups, scope, qid, "R01", sub["id"],
                                  "frozen joint-query evidence; no silent broadening", hard_all, not_terms)
                log["call_id"] = call["call_id"]
                sub_logs.append(log)
                call["result"] = {"hit_count": len(log["hits"]), "work_ids": log["local_snapshot_hit_work_ids"]}
                for row in log["hits"]:
                    target = selected
                    previous = target.get(row["work_id"])
                    if previous is None or row["normalized_relevance"] > previous["normalized_relevance"]:
                        target[row["work_id"]] = row
            except C.RetrievalError as exc:
                call.update({"status": "failed", "error": {"rule": exc.rule, "message": str(exc)},
                             "recovery": "record failure; continue independent queries/subquestions"})
                if exc.exit_code == 4:
                    raise
                C.finding(result, exc.rule, "medium", str(exc), subquestion_id=sub["id"], query_id=qid)
            result["tool_calls"].append(call)
            result["query_log"].append({"query_id": qid, "subquestion_id": sub["id"], "call_id": call["call_id"],
                                        "execution_status": call["status"], "parameters": call["parameters"],
                                        "error": call["error"], "remote_hit_count": None,
                                        "remote_status": "not_executed_offline"})
        if not selected and not supplied:
            for j, concept in enumerate(sub["concepts"], 1):
                qid = f"{sub['id']}-GAP{j:02d}"
                try:
                    log = Q.run_query(index, works_by_id, [concept], scope, qid, "R02", sub["id"],
                                      "diagnose missing facet; never promoted to direct evidence", False)
                    log["call_id"] = stable_id("TC", qid)
                    sub_logs.append(log)
                    for row in log["hits"]:
                        diagnostics[row["work_id"]] = row
                    result["query_log"].append({"query_id": qid, "subquestion_id": sub["id"], "call_id": log["call_id"],
                                                "execution_status": "success", "parameters": {"concepts": [concept]},
                                                "result": {"hit_count": len(log["hits"])}, "error": None,
                                                "diagnostic_partial_only": True, "remote_hit_count": None})
                    result["tool_calls"].append({"call_id": log["call_id"], "tool": "local_bm25_facet_diagnostic",
                                                 "parameters": {"query_id": qid, "concept": concept},
                                                 "status": "success", "error": None})
                except C.RetrievalError as exc:
                    result["tool_calls"].append({"call_id": stable_id("TC", qid), "tool": "local_bm25_facet_diagnostic",
                                                 "parameters": {"query_id": qid, "concept": concept},
                                                 "status": "failed", "error": {"rule": exc.rule, "message": str(exc)}})
                    C.finding(result, exc.rule, "medium", str(exc), subquestion_id=sub["id"])
        for row in selected.values():
            work = works_by_id[row["work_id"]]
            row["evidence"] = make_evidence(work, row, sub["id"])
            row["query_ids"] = [log["query_id"] for log in sub_logs if row["work_id"] in log["local_snapshot_hit_work_ids"]]
            for evidence in row["evidence"]:
                evidence["query_ids"] = list(row["query_ids"])
            best = candidate_best.get(work["work_id"])
            if best is None or row["normalized_relevance"] > best["normalized_relevance"]:
                candidate_best[work["work_id"]] = row
        for row in diagnostics.values():
            work = works_by_id[row["work_id"]]
            row["evidence"] = make_evidence(work, row, sub["id"], diagnostic=True)
        for work in works:
            wid = work["work_id"]
            if wid in selected:
                decisions.append(screening_decision(work, sub["id"], True, criteria, scope))
            elif wid in diagnostics:
                decisions.append(screening_decision(work, sub["id"], False, criteria, scope, diagnostic=True))
            else:
                decisions.append(screening_decision(work, sub["id"], False, criteria, scope))
        for evidence in [e for r in list(selected.values()) + list(diagnostics.values()) for e in r["evidence"]]:
            key = (evidence["work_id"], evidence["field"], evidence["start"], evidence["end"], evidence["role"])
            if key not in evidence_by_key:
                evidence_by_key[key] = len(evidence_rows)
                evidence_rows.append(evidence)
            else:
                previous = evidence_rows[evidence_by_key[key]]
                previous["subquestion_ids"] = sorted(set(previous["subquestion_ids"] + evidence["subquestion_ids"]))
                previous["query_ids"] = sorted(set(previous["query_ids"] + evidence["query_ids"]))
        if not selected and deps and inherited_rows[sub["id"]]:
            # Inherited evidence is explicitly a synthesis answer, not a fresh
            # lexical hit.  It is linked back to the already-emitted evidence IDs.
            inherited_unique = {e["evidence_id"]: e for e in inherited_rows[sub["id"]]}
            inherited_ev = list(inherited_unique.values())
            for ev in inherited_ev:
                evidence_by_key[(ev["work_id"], ev["field"], ev["start"], ev["end"], ev["role"])] = len(evidence_rows)
                evidence_rows.append(ev)
            selected = {ev["work_id"]: {"work_id": ev["work_id"], "evidence": [ev],
                       "normalized_relevance": 0.0, "inherited_from": deps} for ev in inherited_ev}
            for row in selected.values():
                for ev in row["evidence"]:
                    ev["subquestion_ids"] = sorted(set(ev["subquestion_ids"] + [sub["id"]]))
                    ev["role"] = "inherited_direct_evidence"
            synthesis_ids = sorted({e["evidence_id"] for row in selected.values() for e in row["evidence"]})
            synthesis = f"{sub['id']} 综合（inference）：仅汇总前置子问题 {', '.join(deps)} 已定位的原文；"
            synthesis += "；".join(f"{e['work_id']}：{e['quote']}" for e in inherited_ev[:4])
            conclusions.append({"conclusion_id": stable_id("CN", "dependency-synthesis", sub["id"]), "text": synthesis,
                                "evidence_ids": synthesis_ids, "subquestion_ids": [sub["id"]], "basis": "inference",
                                "method": "dependency_evidence_reuse", "depends_on": deps,
                                "scope": "no new mechanism asserted; only prerequisite evidence reused"})
            inference_rows.append({"inference_id": stable_id("I", "dependency-synthesis", sub["id"]), "text": synthesis,
                                   "evidence_ids": synthesis_ids, "subquestion_ids": [sub["id"]], "basis": "inference",
                                   "derivation": "reuse of exact prerequisite evidence after dependency completion"})
            sub_logs.append({"query_id": f"{sub['id']}-DEP-SYNTHESIS", "subquestion_id": sub["id"],
                             "execution_status": "dependency_evidence_reused", "depends_on": deps,
                             "evidence_ids": synthesis_ids, "local_snapshot_hit_work_ids": sorted(selected),
                             "local_snapshot_hit_count": len(selected), "hits": list(selected.values()),
                             "call_id": stable_id("TC", sub["id"], "dependency-synthesis")})
        if selected:
            direct_ev = [e for row in selected.values() for e in row["evidence"]]
            cross_text = synthesis_text(sub, list(selected.values()), works_by_id)
            if cross_text:
                cross_ids = sorted({e["evidence_id"] for row in selected.values() for e in row["evidence"]})
                cross = {"conclusion_id": stable_id("CN", "synthesis", sub["id"]), "text": cross_text,
                         "evidence_ids": cross_ids, "subquestion_ids": [sub["id"]], "basis": "inference",
                         "method": "cross_evidence_verbatim_synthesis_with_explicit_conflict_marker",
                         "scope": "comparison limited to the quoted supplied fields; no causal/general claim"}
                conclusions.append(cross)
                inference_rows.append({"inference_id": stable_id("I", "synthesis", sub["id"]), "text": cross_text,
                                       "evidence_ids": cross_ids, "subquestion_ids": [sub["id"]], "basis": "inference",
                                       "derivation": "concatenation/comparison of exact extracted quotes from at least two direct-hit works"})
            for i, evidence in enumerate(direct_ev[:4], 1):
                cid = stable_id("CN", sub["id"], evidence["evidence_id"])
                text = f"{sub['id']} 的材料原文（{evidence['field']}，{evidence['start']}:{evidence['end']}）：{evidence['quote']}"
                conclusions.append({"conclusion_id": cid, "text": text, "evidence_ids": [evidence["evidence_id"]],
                                    "subquestion_ids": [sub["id"]], "basis": "fact", "method": "verbatim_source_extraction",
                                    "scope": "only this supplied source field; no causal or generalization claim"})
                facts.append({"fact_id": stable_id("F", cid), "text": evidence["quote"],
                              "evidence_ids": [evidence["evidence_id"]], "subquestion_ids": [sub["id"]],
                              "basis": "fact", "source_id": evidence["source_id"], "work_id": evidence["work_id"]})
            if len({row["work_id"] for row in selected.values()}) > 1:
                wid_count = len({row["work_id"] for row in selected.values()})
                ids = list({e["evidence_id"] for row in selected.values() for e in row["evidence"]})
                text = f"本次固定快照中，{wid_count} 条去重材料满足 {sub['id']} 的联合查询；这是本次检索覆盖事实，不代表领域总体。"
                inference_rows.append({"inference_id": stable_id("I", sub["id"], wid_count), "text": text,
                                       "evidence_ids": sorted(ids), "subquestion_ids": [sub["id"]], "basis": "inference",
                                       "derivation": "count of distinct direct-hit work_id values in this run"})
                conclusions.append({"conclusion_id": stable_id("CN", "coverage", sub["id"]), "text": text,
                                    "evidence_ids": sorted(ids), "subquestion_ids": [sub["id"]],
                                    "basis": "inference", "method": "deterministic count of retrieved distinct works"})
        else:
            if diagnostics:
                status = "bounded_gap_partial_facets_only"
                gaps.append({"gap_id": stable_id("G", sub["id"]), "subquestion_ids": [sub["id"]],
                             "type": "missing_joint_evidence_in_supplied_materials", "status": status,
                             "description": f"{sub['id']} 仅有分面诊断命中，没有满足原联合查询的材料。",
                             "boundary": "not global absence; only supplied records and executed frozen queries",
                             "next_action": "review declared terms/mappings or obtain additional authorized materials"})
            else:
                status = "bounded_gap_in_supplied_snapshot"
                gaps.append({"gap_id": stable_id("G", sub["id"]), "subquestion_ids": [sub["id"]],
                             "type": "no_joint_evidence_in_supplied_materials", "status": status,
                             "description": f"{sub['id']} 在本次供入材料与冻结检索式下未获得联合证据。",
                             "boundary": "not global absence; remote sources were not searched",
                             "next_action": "obtain authorized additional materials; do not fabricate an answer"})
            unknowns.append({"unknown_id": stable_id("U", sub["id"]), "subquestion_ids": [sub["id"]],
                             "text": f"{sub['id']} 无法由本次材料确定。", "reason": status, "evidence_ids": []})
        sub_conflicts = detect_conflicts(list(selected.values()), works_by_id, sub["id"])
        sub_conflicts += [dict(c, subquestion_ids=[sub["id"]], conflict_id=stable_id("CF", sub["id"], c["work_id"]),
                               type="source_metadata_or_version_difference",
                               note="Supplied metadata/version discrepancy retained; scientific positions were not inferred.")
                          for c in version_conflicts if c["work_id"] in selected]
        # A material-level conflict must carry exact evidence locators too.
        for conflict in sub_conflicts:
            if not conflict.get("evidence_ids"):
                conflict_evidence = []
                for work_id in {c.get("work_id") for c in conflict.get("items", [])}:
                    if work_id in selected:
                        conflict_evidence.extend(selected[work_id]["evidence"])
                conflict["evidence_ids"] = sorted({e["evidence_id"] for e in conflict_evidence})
        conflicts.extend(sub_conflicts)
        sub_status = "answered" if selected else status
        if sub_conflicts:
            sub_status = "answered_with_conflicts_human_review"
        subresults.append({"subquestion_id": sub["id"], "question": sub["question"], "depends_on": sub["depends_on"],
                           "status": sub_status, "direct_answer_work_ids": sorted(selected),
                           "inherited_from": deps if any("inherited_from" in r for r in selected.values()) else [],
                           "partial_diagnostic_work_ids": sorted(set(diagnostics) - set(selected)),
                           "evidence_ids": sorted({e["evidence_id"] for r in selected.values() for e in r["evidence"]}),
                           "diagnostic_evidence_ids": sorted({e["evidence_id"] for r in diagnostics.values() for e in r["evidence"]}),
                           "query_ids": [log["query_id"] for log in sub_logs], "conflicts": sub_conflicts})
        if not selected or sub_conflicts:
            C.finding(result, "research.subquestion_unresolved" if not selected else "research.evidence_conflict",
                      "medium", f"{sub['id']}: {sub_status}", subquestion_id=sub["id"])
        completed_direct_ids[sub["id"]] = sorted({e["evidence_id"] for r in selected.values() for e in r["evidence"]})
        completed_ev[sub["id"]] = copy.deepcopy([e for r in selected.values() for e in r["evidence"]])
        save("subquestion_" + sub["id"])
    # Candidate set contains every deduplicated record, including exclusions, so
    # screening is independently auditable; direct/diagnostic roles are explicit.
    candidates = []
    for work in works:
        row = candidate_best.get(work["work_id"])
        candidate = C.public_candidate(work, row if row is not None else None)
        candidate["evidence"] = [e for e in candidate.get("evidence", []) if e.get("quote") is not None]
        candidate["screening_decisions"] = [d for d in decisions if d["work_id"] == work["work_id"]]
        candidate["supports_subquestion_ids"] = sorted({e["subquestion_ids"][0] for e in evidence_rows
                                                        if e["work_id"] == work["work_id"] and e["role"] == "direct_evidence"})
        candidate["retrieval_role"] = "direct_evidence" if row else "screened_or_diagnostic_only"
        candidates.append(candidate)
    candidates.sort(key=lambda c: (0 if c["retrieval_role"] == "direct_evidence" else 1,
                                   -(c["relevance"] or {}).get("normalized_relevance", 0),
                                   C.normalize_title(c["metadata"].get("title")), c["work_id"]))
    for i, candidate in enumerate(candidates, 1):
        candidate["rank"] = i
    result["candidate_set"] = candidates
    result["screening_decisions"] = decisions
    result["evidence_matrix"] = evidence_rows
    # The canonical matrix stays a list.  This explicit mapping lets consumers
    # that treat evidence_matrix as an object resolve rows without changing the
    # list contract or dropping duplicate subquestion links.
    result["evidence_matrix_index"] = {e["evidence_id"]: e for e in evidence_rows}
    result["conclusions"] = conclusions
    result["facts"] = facts
    result["inferences"] = inference_rows
    result["unknowns"] = unknowns
    result["conflicts"] = conflicts
    result["research_gaps"] = gaps
    for work in works:
        # Conflict declarations on every exported group member are scientific
        # input too; deduplication must not erase a minority flagged export.
        for member_id in work.get("member_ids", []):
            for record in records:
                if record["record_id"] == member_id:
                    for key, value in record.get("assertions", {}).items():
                        if key == "conflicting_opinion" and value:
                            work["assertions"]["conflicting_opinion"] = True
                        elif key not in work["assertions"]:
                            work["assertions"][key] = copy.deepcopy(value)
        missing = work["metadata_completeness"]["missing_fields"]
        if missing:
            result["unknowns"].append({"unknown_id": stable_id("U", "metadata", work["work_id"]),
                                       "work_id": work["work_id"], "text": f"{work['record_id']} 缺少字段：{', '.join(missing)}。",
                                       "reason": "metadata_missing", "evidence_ids": []})
        if work.get("access_blocked"):
            result["limits"].append(f"{work['record_id']} is access-restricted; only supplied metadata tombstone was screened.")
    result["status"] = "review" if gaps or conflicts or any(d["decision"] == "review_partial" for d in decisions) else "clean"
    result["run_status"] = "completed"
    result["state说明"]["运行状态"] = "completed"
    result["state说明"]["已完成"] = [log["query_id"] for log in result["query_log"]]
    result["state说明"]["未完成"] = [{"subquestion_id": r["subquestion_id"], "reason": r["status"]}
                                    for r in subresults if r["status"] != "answered"]
    result["state说明"]["空结果"] = not bool(candidate_best)
    result["state说明"]["冲突"] = conflicts
    result["state说明"]["失败"] = [f for f in result["findings"] if f["severity"] == "high"]
    result["状态说明"] = result["state说明"]
    result["stop_decision"] = {"status": "completed_fixed_snapshot_with_review" if result["status"] == "review" else "completed_fixed_snapshot",
                               "reason": "all frozen queries attempted; no remote coverage or unresolved scientific claim added"}
    result["search_plan"] = {"scope": scope, "execution_mode": "offline_supplied_snapshot",
                             "remote_plans": [{"tool": "remote_database_search", "execution_status": "not_executed",
                                               "reason": "network disabled by runtime contract", "parameters": None,
                                               "error": None, "remote_hit_count": None}],
                             "stopping": result["stop_decision"]}
    result["subquestion_results"] = subresults
    # Populate common Chinese contract aliases on failure paths as well.
    if result.get("run_status") == "blocked":
        result["研究产物"] = {"research_question": result.get("research_question"),
                              "conclusions": [], "status": "blocked"}
        result["证据矩阵"] = {"evidence": [], "screening_decisions": [], "conflicts": []}
        result["不确定性"] = {"items": ["运行阻塞，未生成科学结论"], "limits": result.get("limits", [])}
    # Fill common Chinese contract aliases with real run objects, not null
    # placeholders.  Unknown contract-only fields are still handled by C.
    result["研究产物"] = {"research_question": result["research_question"],
                          "question_decomposition": result["question_decomposition"],
                          "conclusions": conclusions, "research_gaps": gaps,
                          "research_report": "research_report.md"}
    result["证据矩阵"] = {"evidence": evidence_rows, "screening_decisions": decisions,
                          "conflicts": conflicts, "conclusion_evidence_links": [
                              {"conclusion_id": c["conclusion_id"], "evidence_ids": c["evidence_ids"]}
                              for c in conclusions]}
    result["不确定性"] = {"facts": facts, "inferences": inference_rows, "unknowns": unknowns,
                          "conflicts": conflicts, "research_gaps": gaps,
                          "items": result["uncertainty"], "limits": result["limits"]}
    result["综述"] = report_markdown(result)
    result["证据记录"] = {"query_log": result["query_log"], "evidence": evidence_rows,
                          "screening": decisions, "conclusions": conclusions}
    result["evidence_summary"] = {"records": len(records), "works": len(works), "evidence_rows": len(evidence_rows),
                                  "conclusions": len(conclusions), "conflicts": len(conflicts), "gaps": len(gaps),
                                  "source_export_records": len(records), "deduplicated_works": len(works),
                                  "answered": sum(r["status"] == "answered" for r in subresults),
                                  "remote_hit_count": None}
    source_summary["answered"] = result["evidence_summary"]["answered"]
    result["检索结果"] = {"候选文献": candidates, "排序/筛选结果": decisions,
                          "遗漏说明": [{"subquestion_id": r["subquestion_id"], "reason": r["status"]}
                                       for r in subresults if r["status"] != "answered"]}
    result["检索结果"]["研究产物"] = result["研究产物"]
    result["证据记录"]["证据矩阵"] = result["证据矩阵"]
    result["证据记录"]["不确定性"] = result["不确定性"]
    result["deliverables"] = ["result.json", "evidence_matrix.csv", "evidence_matrix.json", "screening_decisions.csv",
                              "query_log.json", "run_log.json", "research_report.md", "change_records.json"]
    save("completed")
    fields, _ = C.contract_fields(case.get("output_contract"))
    if "研究产物" in fields:
        result["研究产物"] = {"research_question": result.get("research_question"),
                              "conclusions": result.get("conclusions", []),
                              "research_gaps": result.get("research_gaps", []),
                              "status": result.get("run_status")}
    if "证据矩阵" in fields:
        result["证据矩阵"] = {"evidence": result.get("evidence_matrix", []),
                              "screening_decisions": result.get("screening_decisions", []),
                              "conflicts": result.get("conflicts", []),
                              "conclusion_evidence_links": [
                                  {"conclusion_id": c["conclusion_id"], "evidence_ids": c["evidence_ids"]}
                                  for c in result.get("conclusions", [])]}
    if "不确定性" in fields:
        result["不确定性"] = {"items": result.get("uncertainty", []), "limits": result.get("limits", []),
                              "facts": result.get("facts", []), "inferences": result.get("inferences", []),
                              "unknowns": result.get("unknowns", []), "conflicts": result.get("conflicts", []),
                              "research_gaps": result.get("research_gaps", [])}
    return C.complete_contract(result, spec, case)


def report_markdown(result: dict[str, Any]) -> str:
    lines = ["# 深度研究报告（固定供入材料）", "", f"- case_id: {result.get('case_id')}",
             f"- status: {result.get('status')} / {result.get('run_status')}",
             f"- research_question: {result.get('research_question')}", "",
             "## 结论（仅来自实际抽取）", ""]
    if result.get("conclusions"):
        for row in result["conclusions"]:
            lines.append(f"- **{row['basis']}** {row['text']} （evidence: {', '.join(row['evidence_ids'])}；subquestions: {', '.join(row['subquestion_ids'])}）")
    else:
        lines.append("无有证据支持的结论；不以常识或领域标签补写。")
    lines += ["", "## 事实 / 推断 / 未知", "", f"- facts: {len(result.get('facts', []))}",
              f"- inferences: {len(result.get('inferences', []))}", f"- unknowns: {len(result.get('unknowns', []))}", "",
              "## 冲突", ""]
    lines += [f"- {c['type']} / {c['topic']} / {c['status']}：{c['note']}" for c in result.get("conflicts", [])] or ["未发现满足保守触发条件的冲突；这不证明不存在冲突。"]
    lines += ["", "## 研究空白与检索边界", ""]
    lines += [f"- {g['description']} 边界：{g['boundary']}" for g in result.get("research_gaps", [])] or ["本次未记录联合证据缺口。"]
    lines += ["", "## 限制", ""] + [f"- {x}" for x in result.get("limits", [])]
    lines += ["", "## 运行与恢复", "", json.dumps(result.get("state说明", {}), ensure_ascii=False, indent=2), "",
              "所有证据的零基字符偏移、字段、原文和 source_id 见 evidence_matrix.csv/json。工具参数、错误与未执行远程计划见 query_log.json/run_log.json。"]
    return "\n".join(lines) + "\n"
