"""One-command, source-bound paper quality audit for Harbor / local cases.

Usage (main path):
  python -B scripts/audit_case.py --case /input/case.json --out /app/output --work /app/work
Optional reviewer pass (after reading /app/work/review_digest.json):
  python -B scripts/audit_case.py --case /input/case.json --out /app/output --work /app/work \
      --notes /app/work/review_notes.json

Deliverables always written early and overwritten atomically as a whole file:
  <out>/result.json        (case_id + every output_contract key + full evidence-bound review)
  <out>/review_report.md   (human-readable Chinese review report with quotes, locations, suggestions)

Exit code is 0 whenever deliverables are written (even degraded/partial runs); honest run
status lives in result.json. Never raises a traceback to the caller.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ft_checks as C  # noqa: E402
import ft_engine as E  # noqa: E402
import ft_text as T  # noqa: E402

NON_PAPER_NAMES = {
    "task.md", "instructions.md", "instruction.md", "prompt.md", "readme.md", "readme.txt",
    "rubric.md", "rubric.txt", "output_contract.json", "case.json",
}


def _read_json_safe(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            return data, None
        return {"_non_object_input": data}, "case JSON top level is not an object; wrapped for processing"
    except Exception as exc:
        return {}, f"case.json could not be parsed as JSON: {exc}"


def _case_id_of(case, case_path):
    cid = None
    if isinstance(case, dict):
        for k in ("case_id", "id", "caseId"):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                cid = str(v)
                break
        if cid is None:
            for parent_k in ("input", "meta", "metadata", "task_info"):
                sub = case.get(parent_k)
                if isinstance(sub, dict) and isinstance(sub.get("case_id"), (str, int)):
                    cid = str(sub["case_id"])
                    break
    if cid is None and case_path:
        cid = Path(case_path).stem
    return cid


def _read_task_text(case_path, task_arg):
    candidates = []
    if task_arg:
        candidates.append(Path(task_arg))
    if case_path:
        candidates.append(Path(case_path).resolve().parent / "task.md")
    candidates.append(Path("/input/task.md"))
    candidates.append(Path.cwd() / "task.md")
    candidates.append(Path("/app/work/task.md"))
    candidates.append(Path("/app/task.md"))
    for p in candidates:
        try:
            if p.exists() and p.is_file() and p.name.lower() != "case.json":
                txt, _ = T.read_text_file(p)
                if txt.strip():
                    return txt[:250_000], str(p)
        except OSError:
            continue
    # fallback: inline task/instruction text from case.json is appended by caller if needed
    return "", None


def _partial_result(case, case_id, message, limits):
    res = {
        "schema_version": E.SCHEMA_VERSION,
        "case_id": case_id,
        "status": "undetermined",
        "status_zh": "未完成审查",
        "summary": {
            "case_id": case_id, "status": "undetermined", "status_zh": "未完成审查",
            "coverage_counts": {"total": 0, "pass": 0, "issue": 0, "pending_review": 0, "not_checked": 0, "not_applicable": 0},
            "confirmed_findings_total": 0, "suggestions_count": 0, "pending_items_count": 0, "not_checked_count": 0,
            "most_severe_finding": None, "conclusion": message,
        },
        "overall_assessment": {"grade": "not_assessable", "grade_zh": "无法评估（部分/初始交付）",
                               "basis": message, "review_complete": False, "publication_decision": None},
        "manuscript_version": case.get("manuscript_version") if isinstance(case, dict) else None,
        "source_scope": case.get("source_scope") if isinstance(case, dict) else None,
        "audit_report": [], "suggestions": [], "pending_review": [],
        "findings": [{
            "id": "P000", "rule": "ft.partial_deliverable", "category": "事实核验", "finding_type": "insufficient_evidence",
            "finding_type_zh": "证据不足", "severity": "medium", "severity_zh": "中", "finding": message,
            "basis": message, "suggestion": "按 SKILL.md 主命令重新运行以生成完整审查结果。",
            "quote": None, "locator": "运行边界", "location": {"locator": "运行边界"},
            "scope": "review_process", "review_status": "pending_review",
        }],
        "facet_matrix": [], "review_facets": [], "check_coverage": [],
        "six_facets": [{"id": en, "facet": zh, "name": zh, "category": zh, "status": "not_checked",
                        "status_zh": "未检查", "confirmed_finding_count": 0, "finding_ids": [],
                        "checks_examined": [], "basis": "初始/部分交付：完整审查尚未完成。"}
                       for en, zh, _ in E.SIX_FACETS],
        "dimension_reviews": [{"dimension": d, "dimension_zh": z, "reviewer_rating": "not_assessable",
                               "status": "not_assessed", "finding_ids": [], "rationale": "初始/部分交付"} for d, z in E.DIM11],
        "severity_counts": {"high": 0, "medium": 0, "low": 0},
        "confirmed_by_type": {"事实错误": 0, "证据不足": 0, "规范问题": 0},
        "review_process_severity_counts": {"high": 0, "medium": 0, "low": 0},
        "evidence_and_boundaries": {"manuscript_quotes": [], "material_evidence": [], "recomputations": [],
                                   "positive_evidence": [], "pending_review": [], "not_checked": [zh for _, zh, _ in E.SIX_FACETS],
                                   "assumptions_and_boundaries": ["当前为提前保存的部分/降级交付，未完成部分不凭空补齐结论。"]},
        "result_status": {"status": "undetermined", "status_zh": "未完成审查", "status_reason": message,
                          "pass": [], "problems": [], "pending": [], "not_checked": [zh for _, zh, _ in E.SIX_FACETS],
                          "通过": [], "问题": [], "待复核": [], "未检查": [zh for _, zh, _ in E.SIX_FACETS],
                          "confirmed_finding_ids": [], "pending_finding_ids": ["P000"], "suggestion_ids": []},
        "citation_checks": [], "recomputations": [], "sources": [],
        "checked": {"dimensions_assessed": 0},
        "limits": list(limits or []) + [message],
        "change_records": [{"step": 1, "action": "partial_result_saved_early", "detail": message}],
        "review_receipt": {"engine": E.SCHEMA_VERSION, "partial": True},
    }
    if case and isinstance(case.get("output_contract"), (dict, list)):
        E.apply_output_contract(case, res)
    else:
        # Ensure default three rubric sections exist even if case.json unreadable
        for k in ("audit_report", "evidence_and_boundaries", "result_status"):
            res.setdefault(k, [] if k == "audit_report" else {})
    return res


def _atomic_write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(str(tmp), str(path))


def _write_deliverables(out_dir: Path, result: dict, ctx: dict | None):
    out_dir.mkdir(parents=True, exist_ok=True)
    js = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    _atomic_write_text(out_dir / "result.json", js)
    md = E.render_markdown(result, ctx or {}) if result.get("schema_version") == E.SCHEMA_VERSION and result.get("audit_report") is not None else _partial_md(result)
    _atomic_write_text(out_dir / "review_report.md", md)


def _partial_md(result: dict) -> str:
    s = result.get("summary", {})
    lines = [
        "# 论文质量审查报告（部分/降级交付）",
        "",
        f"- 案例标识（case_id）：`{result.get('case_id')}`",
        f"- 运行状态：{result.get('status')}（{result.get('status_zh')}）",
        "",
        "## 状态说明",
        "",
        str(s.get("conclusion") or result.get("result_status", {}).get("status_reason") or "部分交付"),
        "",
        "## 边界与限制（limits）",
        "",
    ]
    lines.extend(f"- {x}" for x in result.get("limits", []))
    lines.append("")
    return "\n".join(lines)


def _work_dir(work_arg, out_dir: Path) -> Path:
    candidates = [Path(work_arg)] if work_arg else [Path("/app/work")]
    candidates.append(out_dir.parent / "work")
    for d in candidates:
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return d
        except OSError:
            continue
    import tempfile
    d = Path(tempfile.mkdtemp(prefix="pqa_work_"))
    return d


def _combine_extracts(extracts: list[dict]) -> dict:
    if not extracts:
        return {"path": None, "method": "none", "pages": None, "page_texts": [], "chars": 0,
                "sha256": None, "limits": [], "empty_pages": []}
    if len(extracts) == 1:
        return extracts[0]
    base = copy.deepcopy(extracts[0])
    pages_all = []
    limits_all = []
    sources_list = []
    for ex in extracts:
        pages_all.extend(ex.get("page_texts") or [])
        limits_all.extend(ex.get("limits") or [])
        sources_list.append(ex.get("path"))
    base["path"] = " + ".join(str(x) for x in sources_list)
    base["page_texts"] = pages_all
    base["pages"] = len(pages_all) if base.get("pages") is not None else None
    base["chars"] = sum(len(p) for p in pages_all)
    base["sha256"] = T.sha256_bytes("\n".join(pages_all).encode("utf-8"))
    base["limits"] = limits_all + [f"combined {len(extracts)} explicitly supplied manuscript files"]
    return base


def _resolve_manuscript(case, case_path, task_text, args, input_dirs, out_dir, work_dir):
    limits = []
    sources_extra = []
    exclude_dirs = [out_dir, work_dir]
    explicit = list(args.manuscript or [])
    explicit_ex = []
    if explicit:
        for p in explicit:
            ex = T.extract_file(p, "manuscript")
            limits.extend(ex.get("limits") or [])
            if sum(len(T.norm_ws(pt)) for pt in ex.get("page_texts") or []) >= 30:
                explicit_ex.append(ex)
            else:
                limits.append(f"explicit --manuscript {p} had too little extractable text; skipped as main text")
        if explicit_ex:
            main_ex = _combine_extracts(explicit_ex)
            other_paths = []
            other_refs = list(args.reference or [])
            return main_ex, explicit_ex, other_paths, other_refs, limits, sources_extra

    candidates = T.discover_manuscript_candidates(case, case_path, task_text, explicit_paths=None,
                                                 input_dirs=input_dirs, exclude_dirs=exclude_dirs)
    chosen_ex = None
    remaining_paths = []
    for p in candidates[:25]:
        if chosen_ex is None:
            ex = T.extract_file(p, "manuscript")
            nonspace = sum(len(T.norm_ws(pt)) for pt in ex.get("page_texts") or [])
            limits.extend(ex.get("limits") or [])
            if nonspace >= 60:
                chosen_ex = ex
                continue
            limits.append(f"candidate manuscript {p} had <60 non-space characters; tried next candidate")
        if len(remaining_paths) < 25:
            remaining_paths.append(p)

    if chosen_ex is None and case_path and str(case_path).endswith(".json"):
        inline = case.get("manuscript_text") or case.get("full_text") or case.get("paper_text")
        if isinstance(inline, str) and len(inline.strip()) >= 60:
            chosen_ex = {"path": "case.json:inline_manuscript", "role": "manuscript", "method": "inline_json",
                         "pages": None, "page_texts": inline.splitlines(), "chars": len(inline),
                         "sha256": T.sha256_bytes(inline.encode("utf-8")), "limits": [], "empty_pages": []}

    if chosen_ex is None:
        main_ex = {"path": str(candidates[0]) if candidates else None, "role": "manuscript", "method": "none",
                   "pages": None, "page_texts": [], "chars": 0, "sha256": None,
                   "limits": ["no readable manuscript file with usable text layer was found"], "empty_pages": []}
        limits.extend(main_ex["limits"])
    else:
        main_ex = chosen_ex

    # Auto-discovered other candidate documents can be cited reference papers or supplementary data
    other_paths = []
    chosen_rp = Path(str(main_ex["path"])).resolve() if main_ex.get("path") and Path(str(main_ex["path"])).exists() else None
    for p in remaining_paths:
        rp = Path(p).resolve() if Path(p).exists() else None
        if rp is None or rp == chosen_rp:
            continue
        if p.name.lower() in NON_PAPER_NAMES or T._bad_name_score(p.name) <= -100:
            continue
        if p.suffix.lower() in (".csv", ".xlsx", ".json"):
            sources_extra.append({"path": str(p), "role": "supplementary_data_file", "method": "inventoried_not_parsed_as_prose",
                                  "pages": None, "characters": None, "sha256": None})
            continue
        if rp not in other_paths and len(other_paths) < 12:
            other_paths.append(rp)
    other_refs = list(args.reference or [])
    return main_ex, explicit_ex, other_paths, other_refs, limits, sources_extra


def run_audit(args, started: float) -> tuple[dict, dict | None, dict]:
    limits = []
    change_records = []
    case_path = Path(args.case) if args.case else (Path("/input/case.json") if Path("/input/case.json").exists() else None)
    case, case_err = _read_json_safe(case_path) if case_path else ({}, "no case.json path supplied")
    if case_err:
        limits.append(case_err)
    case_id = _case_id_of(case, case_path)
    case_for_contract = dict(case)
    if case_id is not None:
        case_for_contract["case_id"] = case_id
        case.setdefault("case_id", case_id)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = _work_dir(args.work, out_dir)

    # 1) Save honest partial deliverable IMMEDIATELY before manuscript parsing/checks.
    partial = _partial_result(case_for_contract, case_id,
                              "已读取输入契约并先行保存部分交付；全文审查正在执行，未完成项不作凭空判断。", limits)
    partial["summary"]["case_id"] = case_id
    partial["result_status"]["status_reason"] = "初始部分交付已落盘，完整审查随后覆盖本文件。"
    _write_deliverables(out_dir, partial, None)
    change_records.append({"step": 1, "action": "partial_deliverable_written_first", "detail": "result.json 与 review_report.md 已在解析稿件前落盘"})

    task_text, task_src = _read_task_text(case_path, args.task)
    inline_task_parts = []
    for k in ("task", "instruction", "instructions", "prompt", "task_description"):
        v = case.get(k)
        if isinstance(v, str) and v.strip() and v not in inline_task_parts:
            inline_task_parts.append(v)
    if inline_task_parts:
        task_text = (task_text + "\n\n" + "\n\n".join(inline_task_parts)).strip()

    # Notes & field overrides (parsed before context inference so overrides apply)
    notes_list, field_overrides, note_limits = E.parse_notes_files(args.notes)
    limits.extend(note_limits)
    if isinstance(case.get("overrides"), dict):
        for k, v in case["overrides"].items():
            field_overrides.setdefault(k, v)

    # 2) Discover and extract manuscript & supplementary/cited-source documents
    input_dirs = []
    for d in (args.input_dir or []):
        if Path(d).is_dir():
            input_dirs.append(Path(d))
    main_ex, explicit_ex, other_paths, other_refs, load_limits, sources_extra = _resolve_manuscript(
        case, case_path, task_text, args, input_dirs, out_dir, work_dir)
    limits.extend(load_limits)
    idx = T.DocIndex(main_ex)
    limits.extend(main_ex.get("limits") or [])

    # Also load explicit reference files plus discovered other scientific documents
    other_indices = []
    seen_other_paths = set()
    other_ex_records = []
    for rp in list(other_refs) + [str(p) for p in other_paths]:
        p = Path(rp)
        if not p.exists() or str(p.resolve()) in seen_other_paths:
            continue
        seen_other_paths.add(str(p.resolve()))
        ex = T.extract_file(p, "reference_or_supplementary")
        nonspace = sum(len(T.norm_ws(pt)) for pt in ex.get("page_texts") or [])
        if nonspace < 200:
            # still inventory in sources if explicitly passed as reference
            if p.suffix.lower() == ".pdf":
                limits.append(f"reference/supplementary file {p.name} had little extractable text (<200 chars); not used for claim comparison")
            continue
        # Exclude instruction-like markdown files discovered automatically
        if p not in [Path(x) for x in (args.reference or [])] and p.suffix.lower() in (".md", ".txt") and T._bad_name_score(p.name) < -20:
            continue
        oidx = T.DocIndex(ex)
        other_indices.append(oidx)
        other_ex_records.append((ex, nonspace))

    # Write clean reading text & partial-stage progress note into work dir (never into output dir)
    try:
        _atomic_write_text(work_dir / "manuscript_text.txt", idx.doc_text + "\n")
        # Page-indexed version for exact PDF page verification
        if main_ex.get("page_texts"):
            ptxt = []
            for i, pg in enumerate(main_ex["page_texts"], 1):
                ptxt.append(f"===== PAGE {i} =====\n{pg.strip()}\n")
            _atomic_write_text(work_dir / "manuscript_by_page.txt", "\n".join(ptxt))
    except OSError as exc:
        limits.append(f"could not write work manuscript_text.txt: {exc}")

    # 3) Context inference + deterministic checks with per-stage fault isolation
    ctx = C.infer_context(idx, case, field_overrides)
    positive, recomputations, pending, citation_checks = [], [], [], []
    det_findings = []
    stages_ok, stages_failed = [], []

    def stage(name, fn):
        try:
            res = fn()
            stages_ok.append(name)
            return res or []
        except Exception as exc:
            stages_failed.append({"stage": name, "error": str(exc)[:300]})
            limits.append(f"确定性检查阶段 '{name}' 遇到异常并已隔离跳过（不影响其他阶段交付）：{exc}")
            return []

    det_findings.extend(stage("statistics_p_ci_significance", lambda: C.check_statistics(idx, ctx, recomputations, positive)))
    det_findings.extend(stage("sample_and_percent_accounting", lambda: C.check_abstract_and_samples(idx, ctx, recomputations, positive)))
    det_findings.extend(stage("abstract_body_numeric_consistency", lambda: C.check_abstract_body_consistency(idx, ctx, recomputations, positive)))
    det_findings.extend(stage("citations_and_support", lambda: C.check_citations(
        idx, ctx, case, other_indices, recomputations, positive, pending, citation_checks)))
    det_findings.extend(stage("methods_and_argument_chain", lambda: C.check_methods_and_argument(idx, ctx, recomputations, positive)))
    det_findings.extend(stage("academic_norms_and_structure", lambda: C.check_norms_and_structure(idx, ctx, positive)))

    # Extraction boundary limits from input files
    for info in main_ex.get("limits", []):
        if info not in limits:
            limits.append(str(info))
    for ex, _ in other_ex_records:
        for lim in ex.get("limits", []):
            msg = f"{Path(ex['path']).name}: {lim}"
            if msg not in limits:
                limits.append(msg)

    if stages_failed:
        limits.append(f"部分检查阶段未完整执行（{len(stages_failed)} 个阶段），已执行 {len(stages_ok)} 个阶段；覆盖矩阵未执行部分如实标为待复核/未检查，详见 checked.stages_failed。")

    sources = [{
        "path": main_ex.get("path"), "role": "manuscript", "method": main_ex.get("method"),
        "pages": main_ex.get("pages"), "characters": len(idx.doc_text), "sha256": main_ex.get("sha256"),
        "empty_or_low_text_pages": main_ex.get("empty_pages"),
    }] + sources_extra
    for ex, _ in other_ex_records:
        sources.append({"path": ex.get("path"), "role": "reference_or_supplementary_text", "method": ex.get("method"),
                        "pages": ex.get("pages"), "characters": len(ex.get("page_texts") or []), "sha256": ex.get("sha256")})
    if task_src:
        sources.append({"path": task_src, "role": "task_instructions", "method": "text_read", "pages": None})

    # 4) Merge reviewer notes (verbatim verification, auto-alignment, dismiss audit trail)
    merged_det, new_pending, dismissed, notes_stats = E.merge_reviewer_findings(
        idx, other_indices, det_findings, notes_list, limits, change_records)
    change_records.extend([
        {"step": 2, "action": "deterministic_checks_done", "detail": f"完成阶段 {len(stages_ok)} 个，产出确定性发现 {len(det_findings)} 条"},
        {"step": 3, "action": "evidence_quotes_and_contract_validated", "detail": "所有确认发现引文通过逐字回查，output_contract 字段逐项填充"},
    ])

    result = E.build_result_package(
        case_for_contract, str(case_path) if case_path else None, idx, ctx, positive, recomputations,
        pending, citation_checks, merged_det, new_pending, dismissed, limits, sources, notes_stats,
        notes_list, task_text)

    result["checked"]["stages_completed"] = stages_ok
    result["checked"]["stages_failed"] = stages_failed
    result["change_records"] = change_records + result.get("change_records", [])[1:]
    # Keep first step record meaningful and ordered
    result["change_records"].insert(1, {"step": 2, "action": "reviewer_notes_incorporated", "detail": notes_stats})
    # Ensure case_id exact from input case.json
    result["case_id"] = case_id
    result["summary"]["case_id"] = case_id
    result["review_receipt"]["case_id"] = case_id

    # Contract fields filled last so all contract names exist and nothing null in core sections
    E.apply_output_contract(case_for_contract, result)
    result["case_id"] = case_id  # guard against any contract alias override

    # Work digest to help a reviewer LLM add targeted notes without reading big scripts or rewriting JSON
    sections_list = []
    seen_h = set()
    for l in idx.lines:
        if l.get("heading") and not l.get("subsection"):
            key = (l["text"], l.get("start"))
            if key in seen_h:
                continue
            seen_h.add(key)
            sections_list.append({"section": l.get("sec"), "heading": l.get("text"), "page": l.get("page")})
    digest = {
        "case_id": case_id,
        "manuscript_source": main_ex.get("path"),
        "manuscript_version": result.get("manuscript_version"),
        "manuscript_sha256": result.get("manuscript_sha256"),
        "design": {"code": ctx["design_code"], "label": ctx["design_label"], "source": ctx["design_source"]},
        "source_scope": ctx["source_scope"],
        "status": result["status"], "summary_conclusion": result["summary"]["conclusion"],
        "sections": sections_list[:60],
        "abstract": ctx.get("abstract_text", "")[:3000],
        "conclusion_excerpt": " ".join(s["quote"] for s in ctx.get("conc_sents", []))[:2500],
        "references": [{"ref_id": r["ref_id"], "number": r.get("explicit_number") or r.get("number"),
                        "surname": r.get("surname"), "year": r.get("year"), "title": r.get("title"),
                        "doi": r.get("doi"), "locator": r.get("locator")} for r in idx.refs[:80]],
        "coverage_matrix_compact": [{"check_id": r["check_id"], "name": r["name"], "category": r["category"], "status": r["status"]}
                                    for r in result["facet_matrix"]],
        "deterministic_findings_for_review": [{"id": f["id"], "rule": f["rule"], "severity": f["severity"],
                                               "finding_type": f["finding_type_zh"], "finding": f["finding"],
                                               "locator": f["locator"], "quote": f.get("quote")}
                                              for f in result["audit_report"][:60]],
        "pending_items_compact": [{"id": p["id"], "item": p.get("item"), "reason": p.get("reason")} for p in result["pending_review"][:30]],
        "how_to_add_semantic_review_notes": {
            "file": str(work_dir / "review_notes.json"),
            "format": "JSON 数组，元素为下列对象之一（所有 quote 须为原稿逐字句，引擎会自动定位/对齐未逐字一致者）",
            "examples": [
                {"kind": "finding", "check_id": "<coverage_matrix_compact 中的 check_id，可省略>", "finding_type": "factual_error|insufficient_evidence|norm_issue|suggestion", "severity": "high|medium|low", "quote": "<原稿逐字原句>", "finding": "<具体问题一句话>", "basis": "<为什么这是问题>", "suggestion": "<可执行且不编造数据的修改建议>"},
                {"kind": "facet", "id": "<check_id 或检查项名称>", "status": "pass|pending_review|not_applicable", "rationale": "<具体核查理由（not_applicable 必填）>"},
                {"kind": "dismiss", "id": "<要排除的确定性候选编号 F00x>", "reason": "<回原文核实后认为不构成缺陷的具体理由>"},
            ],
            "note": "写好后重跑同一条 audit_case.py 命令并加 --notes " + str(work_dir / "review_notes.json") + "；切勿手工编辑 /app/output/result.json。",
        },
    }
    try:
        _atomic_write_text(work_dir / "review_digest.json", json.dumps(digest, ensure_ascii=False, indent=2) + "\n")
    except OSError:
        pass

    _write_deliverables(out_dir, result, ctx)
    # rewrite digest path in note hint only in stdout (no environment paths inside result.json)
    stdout_summary = {
        "status": result["status"], "case_id": result["case_id"],
        "confirmed_findings": len(result["audit_report"]),
        "severity_counts": result["severity_counts"],
        "coverage": result["summary"]["coverage_counts"],
        "pending_items": len(result["pending_review"]), "suggestions": len(result["suggestions"]),
        "wrote_result": str(out_dir / "result.json"), "wrote_report": str(out_dir / "review_report.md"),
        "digest": str(work_dir / "review_digest.json"),
        "elapsed_seconds": round(time.time() - started, 3),
    }
    return result, ctx, stdout_summary


def main(argv=None) -> int:
    started = time.time()
    parser = argparse.ArgumentParser(description="Source-bound full-manuscript paper quality audit (one command).")
    parser.add_argument("--case", default=None)
    parser.add_argument("--spec", default=None)
    parser.add_argument("--task", default=None)
    parser.add_argument("--manuscript", action="append", default=[])
    parser.add_argument("--reference", action="append", default=[])
    parser.add_argument("--input-dir", action="append", default=[])
    parser.add_argument("--notes", action="append", default=[])
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    try:
        args, unknown = parser.parse_known_args(argv)
    except SystemExit:
        args, unknown = None, ["argparse rejected invocation"]
    if args is None:
        class _A:
            pass
        args = _A()
        args.case, args.spec, args.task = None, None, None
        args.manuscript, args.reference, args.input_dir, args.notes = [], [], [], []
        args.out, args.work = "/app/output", "/app/work"
    if args.spec and not args.case:
        args.case = args.spec
    out_dir = Path(args.out)
    case_for_fallback = {}
    try:
        if args.case and Path(args.case).exists():
            case_for_fallback, _ = _read_json_safe(args.case)
    except Exception:
        pass
    cid = _case_id_of(case_for_fallback, args.case)
    try:
        result, ctx, summary = run_audit(args, started)
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Last-resort degraded delivery: still write structured result.json + report and exit 0.
        limits = [f"主审查流程发生意外异常并已降级处理：{type(exc).__name__}: {exc}"]
        case_fb = dict(case_for_fallback or {})
        if cid is not None:
            case_fb["case_id"] = cid
        res = _partial_result(case_fb, cid, "审查流程在运行中降级，已保存含契约字段的诚实部分结果；未完成的检查不作结论。", limits)
        try:
            _write_deliverables(out_dir, res, None)
            print(json.dumps({"status": "undetermined", "partial": True, "case_id": cid,
                              "wrote_result": str(out_dir / "result.json"),
                              "elapsed_seconds": round(time.time() - started, 3)}, ensure_ascii=False))
        except Exception as write_exc:
            print(json.dumps({"status": "undetermined", "write_error": str(write_exc)}, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
