#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- 组装 reading-03 对照矩阵 result.json（纯标准库）。

Code-over-inference：Agent 只写 /app/work/matrix.json（对照矩阵草稿）；本脚本
  1. 解析 documents[].source_file → 各 doc 源文本；
  2. 运行 matrix_check.audit_matrix（网格覆盖/逐字回锚/口径随值/冲突归因）；
  3. 把每条 quote 定位到行/字符坐标（evidence_ledger）；
  4. 镜像 case output_contract 全部字段；
  5. 写诚实信封 result.json。

status 语义：
  refused   语料源文本全部缺失
  partial   审计错误未清（坏 quote/网格缺口/缺归因/缺口径）
  success   全部格子逐字回锚且冲突全归因；not_reported 与 comparable=false
            是完整发现，随 uncertainty 交付，不降级 status

用法：
  python3 -I assemble_result.py --case /input/case.json --input-root /input \
    --workorder /input/comparison-workorder.json --sources /input \
    --matrix /app/work/matrix.json --work /app/work --output /app/output/result.json
  （--workorder / --sources 可省略：默认在 input-root 下找 comparison-workorder.json
   并以 input-root 为语料搜索根）
退出码：0 = result.json 已写出；2 = case/args 不可读。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from matrix_check import audit_matrix, resolve_sources
from note_check import Source, read_text

LIST_FIELDS = {"documents", "field_defs", "cells", "conflicts", "limitations",
               "sources", "uncertainty", "change_records", "evidence_ledger"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def case_id_of(case: dict[str, Any], workorder: dict[str, Any]) -> str:
    for src in (workorder, case):
        if isinstance(src, dict):
            for key in ("case_id", "workorder_id", "id", "caseId"):
                if src.get(key):
                    return str(src[key])
    return "unknown"


def base_result(case_id: str, status: str, reason: str) -> dict[str, Any]:
    return {
        "case_id": case_id, "status": status, "status_reason": reason,
        "sources": [], "uncertainty": [], "change_records": [], "limits": [],
    }


def default_for(spec: Any) -> Any:
    if isinstance(spec, str):
        low = spec.lower()
        if "list" in low or "array" in low:
            return []
        if "object" in low or "dict" in low or "map" in low:
            return {}
        if "number" in low or "int" in low or "float" in low:
            return None
        if "bool" in low:
            return False
        return ""
    if isinstance(spec, dict):
        return {}
    if isinstance(spec, list):
        return []
    return ""


def mirror_contract(result: dict[str, Any], case: dict[str, Any],
                    workorder: dict[str, Any]) -> list[str]:
    mirrored: list[str] = []

    def ensure(payload: dict[str, Any], spec: Any, top: bool) -> None:
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str):
                    if item not in payload:
                        payload[item] = [] if item in LIST_FIELDS else default_for("string")
                        if top:
                            mirrored.append(item)
                else:
                    ensure(payload, item, top)
            return
        if not isinstance(spec, dict):
            return
        for key, sub in spec.items():
            if key in ("required", "fields", "lists", "optional", "notes"):
                ensure(payload, sub, top)
                continue
            if isinstance(sub, dict):
                existed = key in payload
                child = payload.setdefault(key, {})
                if isinstance(child, dict):
                    ensure(child, sub, False)
                if top and not existed:
                    mirrored.append(key)
            elif key not in payload:
                payload[key] = [] if key in LIST_FIELDS else \
                    (default_for(sub) if sub is not None else "")
                if top:
                    mirrored.append(key)

    for holder in (workorder, case):
        raw = holder.get("output_contract") if isinstance(holder, dict) else None
        if raw is not None:
            ensure(result, raw, True)
    return mirrored


def build(case: dict[str, Any], case_path: Path, input_root: str,
          workorder: dict[str, Any], search_paths: list[str],
          matrix_path: Path) -> tuple[dict[str, Any], str]:
    case_id = case_id_of(case, workorder)
    try:
        matrix = load_json(matrix_path)
        if isinstance(matrix, dict) and isinstance(matrix.get("matrix"), dict):
            matrix = matrix["matrix"]
    except (OSError, json.JSONDecodeError):
        matrix = {}
    documents = matrix.get("documents") if isinstance(matrix.get("documents"), list) else []
    if not isinstance(documents, list) or not documents:
        result = base_result(case_id, "refused",
                             "matrix.json missing/unreadable or has no documents")
        result["limits"] = ["对照矩阵缺失或没有 documents——无法构成多文档比较"]
        return result, "refused"

    resolved, missing = resolve_sources(matrix, search_paths)
    sources: dict[str, str] = {}
    for doc_id, path in resolved.items():
        text, _enc = read_text(path)
        sources[doc_id] = text
    hard: list[str] = ["doc %s 的源文本缺失（source_file 未命中 --sources）" % d
                       for d in missing]
    report = audit_matrix(matrix, sources)

    # evidence_ledger：每条 quote 的行/字符坐标（含缺源 doc 的占位）
    src_obj = {doc_id: Source(doc_id, text) for doc_id, text in sources.items()}
    ledger: list[dict[str, Any]] = []
    for cell in matrix.get("cells") or []:
        if not isinstance(cell, dict):
            continue
        cid, doc_id = str(cell.get("cell_id")), str(cell.get("doc_id") or "")
        row: dict[str, Any] = {"cell_id": cid, "doc_id": doc_id,
                               "field_id": cell.get("field_id"), "anchors": []}
        quote = str(cell.get("value_quote") or "")
        if quote:
            row["anchors"].append({"kind": "value", "quote": quote,
                                   **_locate(src_obj.get(doc_id), quote)})
        for j, cond in enumerate(cell.get("conditions") or []):
            cquote = str((cond or {}).get("quote") or "")
            if cquote:
                row["anchors"].append({"kind": "condition", "quote": cquote,
                                       "text": (cond or {}).get("text", ""),
                                       **_locate(src_obj.get(doc_id), cquote)})
        ledger.append(row)

    hard = hard + list(report["errors"])
    not_reported = [c for c in matrix.get("cells") or []
                    if isinstance(c, dict) and c.get("status") == "not_reported"]
    noncomparable = [c for c in matrix.get("cells") or []
                     if isinstance(c, dict) and c.get("comparable") is False]
    unknown_attr = [c for c in matrix.get("conflicts") or []
                    if isinstance(c, dict) and c.get("attribution") == "unknown"]

    if not sources:
        status, reason = "refused", "no corpus source text resolved from --sources"
    elif not matrix.get("cells"):
        status, reason = "partial", "matrix has no cells"
    elif hard:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(hard), "; ".join(hard[:3]))
    else:
        status = "success"
        reason = ("all cells quote-verified with units recorded; %d conflict "
                  "attribution(s) bound" % len(matrix.get("conflicts") or []))

    result = base_result(case_id, status, reason)
    result.update({
        "documents": matrix.get("documents") or [],
        "field_defs": matrix.get("field_defs") or [],
        "cells": matrix.get("cells") or [],
        "conflicts": matrix.get("conflicts") or [],
        "evidence_ledger": ledger,
        "matrix_audit": {
            "cells": report["summary"]["cells"],
            "quotes_checked": report["summary"]["quotes_checked"],
            "quotes_pass": report["summary"]["quotes_pass"],
            "errors": report["errors"],
            "warnings": report["warnings"],
        },
        "limitations": [],
    })
    result["sources"] = [
        {"doc_id": d, "path": str(resolved[d]), "locator": "paragraph_id + "
         "line/char via evidence_ledger", "quote": ""}
        for d in sorted(resolved)
    ] + [{"doc_id": d, "path": "", "locator": "missing", "quote": ""}
         for d in missing]
    for problem in report["errors"]:
        result["uncertainty"].append({"item": "matrix-audit", "reason": problem,
                                      "needs_human": True})
    for problem in report["warnings"]:
        result["uncertainty"].append({"item": "matrix-audit", "reason": problem,
                                      "needs_human": False})
    for cell in not_reported:
        result["uncertainty"].append({
            "item": str(cell.get("cell_id")),
            "reason": "not_reported: " + str(cell.get("search_note") or ""),
            "needs_human": False})
    for cell in noncomparable:
        result["uncertainty"].append({
            "item": str(cell.get("cell_id")),
            "reason": "not comparable: " + str(cell.get("comparability_note") or ""),
            "needs_human": False})
    for conf in unknown_attr:
        result["uncertainty"].append({
            "item": str(conf.get("conflict_id")),
            "reason": "conflict unattributed: " + str(conf.get("explanation") or ""),
            "needs_human": True})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "r03-1", "action": "trace",
        "before": "matrix draft",
        "after": "%d cells, %d quotes verified, %d conflicts, %d audit errors"
                 % (report["summary"]["cells"], report["summary"]["quotes_pass"],
                    report["summary"]["conflicts"], len(report["errors"])),
        "reason": "a cell without a verbatim anchor or a divergent field without "
                  "attribution is a fabricated comparison",
    })
    return result, status


def _locate(src: Source | None, quote: str) -> dict[str, Any]:
    if src is None:
        return {"found": False}
    from note_check import find_quote
    hit = find_quote(src, quote)
    if not hit:
        return {"found": False}
    line = src.text.count("\n", 0, hit["start"]) + 1
    return {"found": True, "level": hit["level"], "line": line,
            "char_start": hit["start"], "char_end": hit["end"]}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the reading-03 comparison matrix.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--workorder", default="",
                        help="comparison-workorder.json（缺省在 input-root 找，或用 case 兼任）")
    parser.add_argument("--sources", nargs="*", default=None,
                        help="语料源文本搜索路径（文件或目录）")
    parser.add_argument("--matrix", default="/app/work/matrix.json")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    case_path = Path(args.case)
    if not case_path.exists():
        sys.stderr.write("[assemble_result] case not found: %s\n" % case_path)
        return 2
    try:
        case = load_json(case_path)
    except (json.JSONDecodeError, OSError) as e:
        sys.stderr.write("[assemble_result] case unreadable: %s\n" % e)
        return 2

    workorder: dict[str, Any] = {}
    wo_path: Path | None = None
    if args.workorder:
        wo_path = Path(args.workorder)
    else:
        cand = Path(args.input_root) / "comparison-workorder.json"
        wo_path = cand if cand.exists() else None
    if wo_path is not None and wo_path.exists():
        try:
            workorder = load_json(wo_path)
        except (json.JSONDecodeError, OSError):
            workorder = {}

    search_paths = list(args.sources) if args.sources else \
        [case_path.parent, args.input_root, "/input"]
    result, status = build(case, case_path, args.input_root, workorder,
                           search_paths, Path(args.matrix))
    mirrored = mirror_contract(result, case, workorder)
    if mirrored:
        result["change_records"].append({
            "id": "r03-2", "action": "mirror",
            "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s cells=%d conflicts=%d quotes_pass=%d errors=%d mirrored=%d"
          % (status, len(result["cells"]), len(result["conflicts"]),
             result["matrix_audit"]["quotes_pass"],
             len(result["matrix_audit"]["errors"]), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
