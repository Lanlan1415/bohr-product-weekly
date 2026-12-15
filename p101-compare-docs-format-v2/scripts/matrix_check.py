#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""matrix_check.py -- 统一 schema 对照矩阵审计（reading-03 锋利检查器，纯标准库）。

reading-03 的事实地板（四问）：
  对得齐  documents/field_defs 必须注册；每格绑定 doc_id×field_id，网格全覆盖
          （field_defs × documents 缺格 = 错误，补 not_reported 格并写检索说明）。
  填得准  每格 value_quote 逐字命中该 doc 的 source（exact/ws 通过；nfc 弱通过
          须返工）；数值格必须口径随值（unit 非空）；comparable=false 须写明差异。
  说得清  同一 field_id 出现不同归一值 = 冲突，必须有一条 conflicts 条目覆盖
          （direction=conflict|partial + attribution + explanation + 两侧 quote）；
          direction=consistent 却覆盖不同值 = 错误。
  查得回  paragraph_id 非空；全部 quote 进入 evidence_ledger 带行/字符坐标；
          单篇总结（<2 doc 有格子）= 错误。

matrix.json schema（Agent 只写这个文件）：
  {"documents": [{"doc_id","title","source_file"}],
   "field_defs": [{"field_id","definition","value_rule"}],
   "cells": [{"cell_id","doc_id","field_id",
              "status": "reported|not_reported",
              "value","value_quote"(<=80 逐字),"paragraph_id",
              "unit","metric","dataset_ref",
              "conditions":[{"text","quote"}],
              "comparable": bool,"comparability_note","search_note"}],
   "conflicts": [{"conflict_id","field_id","cell_ids":[...],"doc_ids":[...],
                  "direction": "consistent|partial|conflict",
                  "attribution": "sample|method|condition|metric|dataset|unknown",
                  "attribution_quotes":[{"doc_id","quote"}],
                  "explanation"}]}

用法：
    python -I matrix_check.py --matrix /app/work/matrix.json \
        --sources /input [/more/dirs file.txt ...] [--json OUT]
退出码：0 = 全绿；1 = 检出错误；2 = 用法/输入不可读。不修改任何输入文件。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from note_check import Source, find_quote, read_text  # 血统：p3r05 note_check

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

__version__ = "1.0.0"

MAX_QUOTE = 80
STATUSES = ("reported", "not_reported")
DIRECTIONS = ("consistent", "partial", "conflict")
ATTRIBUTIONS = ("sample", "method", "condition", "metric", "dataset", "unknown")
NUM_RE = re.compile(r"\d")


def dump_json(obj, path):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ---------------------------------------------------------------- source 定位

def iter_candidates(search_paths):
    for p in search_paths:
        if os.path.isfile(p):
            yield p
        elif os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for name in sorted(files):
                    yield os.path.join(root, name)


def resolve_sources(matrix, search_paths):
    """把 documents[].source_file（缺省 <doc_id>.txt）解析为路径。"""
    index = {os.path.basename(p).lower(): p for p in iter_candidates(search_paths)}
    resolved, missing = {}, []
    for doc in matrix.get("documents") or []:
        if not isinstance(doc, dict):
            continue
        doc_id = str(doc.get("doc_id") or "")
        name = str(doc.get("source_file") or (doc_id + ".txt" if doc_id else ""))
        hit = index.get(name.lower()) or index.get(os.path.basename(name).lower())
        if hit and doc_id:
            resolved[doc_id] = hit
        elif doc_id:
            missing.append(doc_id)
    return resolved, missing


# ---------------------------------------------------------------- 值归一

def norm_value(value):
    """归一取值：纯数字按数值比较，否则折叠空白小写比较。"""
    s = re.sub(r"\s+", " ", str(value if value is not None else "").strip())
    try:
        return ("num", round(float(s.replace(",", "")), 9))
    except ValueError:
        return ("txt", s.lower())


# ---------------------------------------------------------------- 审计

def audit_matrix(matrix, sources):
    """sources: {doc_id: text}。返回 report dict（errors/warnings/entries/summary）。"""
    errors, warnings = [], []
    entries = []  # evidence ledger：每条 quote 的命中情况
    src_obj = {doc_id: Source(doc_id, text) for doc_id, text in sources.items()}
    docs = matrix.get("documents") if isinstance(matrix.get("documents"), list) else []
    fields = matrix.get("field_defs") if isinstance(matrix.get("field_defs"), list) else []
    cells = matrix.get("cells") if isinstance(matrix.get("cells"), list) else []
    conflicts = matrix.get("conflicts") if isinstance(matrix.get("conflicts"), list) else []

    def locate(doc_id, quote):
        src = src_obj.get(doc_id)
        if src is None:
            return {"found": False, "reason": "no_source_text"}
        hit = find_quote(src, quote)
        if not hit:
            return {"found": False, "reason": "not_found"}
        line = src.text.count("\n", 0, hit["start"]) + 1
        return {"found": True, "level": hit["level"], "line": line,
                "char_start": hit["start"], "char_end": hit["end"]}

    def check_quote(owner, doc_id, quote):
        rec = {"owner": owner, "doc_id": doc_id, "quote": quote[:80], **locate(doc_id, quote)}
        entries.append(rec)
        if rec["found"]:
            if rec["level"] == "nfc":
                warnings.append("%s 的 quote 仅 NFKC 级命中（全角/半角差异），须回原文修正"
                                % owner)
        else:
            errors.append("%s 的 quote 未在 %s 的源文本逐字命中（%s）——回原文复制切片，"
                          "绝不手打" % (owner, doc_id, rec["reason"]))
        return rec

    # ---- 0. 骨架
    if not docs:
        errors.append("documents 为空——至少登记 2 个 doc_id（单篇总结不构成多文档比较）")
    if not fields:
        errors.append("field_defs 为空——先定义统一字段字典再填格")
    doc_ids = [str(d.get("doc_id")) for d in docs if isinstance(d, dict) and d.get("doc_id")]
    field_ids = [str(f.get("field_id")) for f in fields if isinstance(f, dict) and f.get("field_id")]
    doc_set, field_set = set(doc_ids), set(field_ids)
    for f in fields:
        if isinstance(f, dict) and not str(f.get("definition") or "").strip():
            warnings.append("字段 %s 缺 definition——逐格对照前先把定义写死"
                            % f.get("field_id"))
    if len(set(doc_ids)) != len(doc_ids):
        errors.append("documents 中 doc_id 重复")
    if len(set(field_ids)) != len(field_ids):
        errors.append("field_defs 中 field_id 重复")

    # ---- 1. 对得齐：网格覆盖 + 唯一性
    seen_cell_ids, seen_pairs = set(), set()
    grid = {}  # field_id -> {norm_value -> [cell]}
    for i, cell in enumerate(cells):
        if not isinstance(cell, dict):
            errors.append("cells[%d] 不是对象" % i)
            continue
        cid = str(cell.get("cell_id") or "cells[%d]" % i)
        if cell.get("cell_id") and cid in seen_cell_ids:
            errors.append("%s: cell_id 重复" % cid)
        seen_cell_ids.add(cid)
        doc_id, fid = str(cell.get("doc_id") or ""), str(cell.get("field_id") or "")
        if doc_id not in doc_set:
            errors.append("%s: doc_id=%r 未在 documents 注册" % (cid, doc_id))
        if fid not in field_set:
            errors.append("%s: field_id=%r 未在 field_defs 注册" % (cid, fid))
        pair = (doc_id, fid)
        if pair in seen_pairs:
            errors.append("%s: (doc_id, field_id)=%s 重复——同一论文同一字段只允许一格"
                          % (cid, pair))
        seen_pairs.add(pair)
        status = cell.get("status")
        if status not in STATUSES:
            errors.append("%s: status=%r 必须是 reported|not_reported" % (cid, status))
            continue
        if status == "not_reported":
            if not str(cell.get("search_note") or "").strip():
                errors.append("%s: not_reported 须写 search_note（去哪些段落找过、"
                              "确实没写）" % cid)
            continue
        value = cell.get("value")
        if not str(value if value is not None else "").strip():
            errors.append("%s: reported 但 value 为空（没写就标 not_reported）" % cid)
        quote = str(cell.get("value_quote") or "").strip()
        if not quote:
            errors.append("%s: reported 但 value_quote 缺失——每格取值必须逐字回锚" % cid)
        elif len(quote) > MAX_QUOTE:
            errors.append("%s: value_quote 长 %d > %d 字符（截成完整短句）"
                          % (cid, len(quote), MAX_QUOTE))
        else:
            check_quote(cid, doc_id, quote)
        if not str(cell.get("paragraph_id") or "").strip():
            errors.append("%s: paragraph_id 缺失——查得回要求精确到段落" % cid)
        if NUM_RE.search(str(value or "")) and not str(cell.get("unit") or "").strip():
            errors.append("%s: 数值格口径缺失——unit 必须随值记录（无量纲填 count/ratio）"
                          % cid)
        if cell.get("comparable") is False and \
                not str(cell.get("comparability_note") or "").strip():
            errors.append("%s: comparable=false 须写 comparability_note（哪个口径不同）"
                          % cid)
        for j, cond in enumerate(cell.get("conditions") or []):
            cquote = str((cond or {}).get("quote") or "").strip()
            if not cquote:
                errors.append("%s: conditions[%d] 缺 quote" % (cid, j))
            elif len(cquote) > MAX_QUOTE:
                errors.append("%s: conditions[%d].quote > %d 字符" % (cid, j, MAX_QUOTE))
            else:
                check_quote("%s.cond[%d]" % (cid, j), doc_id, cquote)
        grid.setdefault(fid, {}).setdefault(norm_value(value), []).append(cid)

    # 单篇总结拦截
    docs_with_cells = {c.get("doc_id") for c in cells
                       if isinstance(c, dict) and c.get("status") == "reported"}
    if len(docs_with_cells) < 2:
        errors.append("只有 %d 篇论文有 reported 格——单篇总结不满足多文档比较"
                      % len(docs_with_cells))
    # 网格缺口
    covered = {pair for pair in seen_pairs}
    for fid in field_ids:
        for doc_id in doc_ids:
            if (doc_id, fid) not in covered:
                errors.append("网格缺口：%s × %s 无格子——补 not_reported 格并写 "
                              "search_note（保留未报告条件，不许留空）" % (doc_id, fid))

    # ---- 2. conflicts：同号不同值=冲突，必须带归因条目
    seen_conf = set()
    for i, conf in enumerate(conflicts):
        if not isinstance(conf, dict):
            errors.append("conflicts[%d] 不是对象" % i)
            continue
        xid = str(conf.get("conflict_id") or "conflicts[%d]" % i)
        if conf.get("conflict_id") and xid in seen_conf:
            errors.append("%s: conflict_id 重复" % xid)
        seen_conf.add(xid)
        fid = str(conf.get("field_id") or "")
        if fid not in field_set:
            errors.append("%s: field_id=%r 未在 field_defs 注册" % (xid, fid))
        cell_ids = [str(c) for c in (conf.get("cell_ids") or [])]
        doc_ids_c = [str(d) for d in (conf.get("doc_ids") or [])]
        for c in cell_ids:
            if c not in seen_cell_ids:
                errors.append("%s: cell_ids 引用了不存在的 %s" % (xid, c))
        for d in doc_ids_c:
            if d not in doc_set:
                errors.append("%s: doc_ids 引用了未注册的 %s" % (xid, d))
        direction = conf.get("direction")
        if direction not in DIRECTIONS:
            errors.append("%s: direction=%r 必须是 consistent|partial|conflict"
                          % (xid, direction))
            direction = None
        attribution = str(conf.get("attribution") or "").strip()
        if direction in ("conflict", "partial"):
            if attribution not in ATTRIBUTIONS:
                errors.append("%s: direction=%s 须给 attribution ∈ %s（无法归因就写 "
                              "unknown 并在 explanation 说明为什么）"
                              % (xid, direction, "/".join(ATTRIBUTIONS)))
            if not str(conf.get("explanation") or "").strip():
                errors.append("%s: conflict/partial 须给 explanation（差异来自样本/方法/"
                              "条件/指标的哪一处）" % xid)
        # 两侧 quote 都要回锚
        quotes = conf.get("attribution_quotes") or []
        if direction in ("conflict", "partial") and len(quotes) < 2:
            warnings.append("%s: 归因 quote 少于 2 条——两侧论文各引一条差异出处更可复核"
                            % xid)
        for j, aq in enumerate(quotes):
            if not isinstance(aq, dict):
                continue
            q = str(aq.get("quote") or "").strip()
            d = str(aq.get("doc_id") or "")
            if not q:
                errors.append("%s: attribution_quotes[%d] 缺 quote" % (xid, j))
            elif len(q) > MAX_QUOTE:
                errors.append("%s: attribution_quotes[%d].quote > %d 字符"
                              % (xid, j, MAX_QUOTE))
            else:
                check_quote("%s.attr[%d]" % (xid, j), d, q)
        # direction=consistent 却覆盖不同值
        vals = {v for cid in cell_ids for v in grid.get(fid, {}) if cid in grid.get(fid, {}).get(v, [])}
        if direction == "consistent" and len(vals) > 1:
            errors.append("%s: direction=consistent 但覆盖的格子取值不同（%s）——要么改 "
                          "direction 要么补归因" % (xid, " vs ".join(str(v) for v in vals)))

    # 分歧组是否有覆盖条目
    def cell_value_group(fid, cid):
        for v, members in grid.get(fid, {}).items():
            if cid in members:
                return v
        return None

    for fid, groups in grid.items():
        if len(groups) < 2:
            continue  # 全场一致，无需归因
        divergent_cells = {cid for members in groups.values() for cid in members}
        covered_cells = set()
        attributed = False
        for conf in conflicts:
            if not isinstance(conf, dict) or str(conf.get("field_id")) != fid:
                continue
            if conf.get("direction") not in ("conflict", "partial"):
                continue
            cids = {str(c) for c in (conf.get("cell_ids") or [])} & divergent_cells
            touched_groups = {cell_value_group(fid, c) for c in cids}
            if len(touched_groups) >= 2:
                covered_cells |= cids
                if str(conf.get("attribution") or "").strip():
                    attributed = True
        if not attributed:
            errors.append("字段 %s 存在不同取值（%s）但 conflicts 无归因条目——同号不同值"
                          "=冲突，必须给 direction=conflict|partial 的条目并归因"
                          % (fid, " / ".join(str(v) for v in groups)))
        else:
            uncovered = divergent_cells - covered_cells
            if uncovered:
                warnings.append("字段 %s 的分歧格 %s 未被任何归因条目覆盖（可复核性弱）"
                                % (fid, ",".join(sorted(uncovered))))

    counts = {"exact": 0, "ws": 0, "nfc": 0, "not_found": 0}
    for e in entries:
        if e.get("found"):
            counts[e["level"]] = counts.get(e["level"], 0) + 1
        else:
            counts["not_found"] += 1
    all_ok = not errors
    return {
        "tool": "matrix_check.py", "version": __version__,
        "summary": {
            "documents": len(docs), "field_defs": len(fields),
            "cells": len(cells), "reported": sum(1 for c in cells if isinstance(c, dict) and c.get("status") == "reported"),
            "not_reported": sum(1 for c in cells if isinstance(c, dict) and c.get("status") == "not_reported"),
            "conflicts": len(conflicts),
            "quotes_checked": len(entries), "quotes_pass": counts["exact"] + counts["ws"],
            "nfc_only": counts["nfc"], "not_found": counts["not_found"],
            "errors": len(errors), "warnings": len(warnings),
        },
        "errors": errors, "warnings": warnings,
        "evidence_entries": entries,
        "all_pass": all_ok,
        "policy": "网格全覆盖 + reported 格逐字回锚 + 数值格口径随值 + 同字段不同值"
                  "必有归因条目才出厂；not_reported/comparable=false 是完整发现随 "
                  "uncertainty 交付，不降级 status",
    }


def load_matrix(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict) and isinstance(data.get("matrix"), dict):
        return data["matrix"]
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="统一 schema 对照矩阵审计（网格覆盖/逐字回锚/口径随值/冲突归因）")
    ap.add_argument("--matrix", required=True, help="matrix.json 路径")
    ap.add_argument("--sources", nargs="+", required=True,
                    help="语料源文本文件/目录（按 documents[].source_file 解析）")
    ap.add_argument("--json", dest="out", default="", help="审计报告输出路径")
    args = ap.parse_args(argv)
    try:
        matrix = load_matrix(args.matrix)
    except (OSError, ValueError) as exc:
        print("[matrix_check] 输入不可读：%s（%s）" % (args.matrix, exc), file=sys.stderr)
        return 2
    resolved, missing = resolve_sources(matrix, args.sources)
    for doc_id in missing:
        print("[matrix_check] 检出错误：doc %s 的源文本未找到（source_file 缺失或不在 "
              "--sources 下）" % doc_id, file=sys.stderr)
    sources = {}
    for doc_id, path in resolved.items():
        text, _enc = read_text(path)
        sources[doc_id] = text
    report = audit_matrix(matrix, sources)
    if missing:
        report["errors"] = ["doc %s 的源文本缺失——无法核验其格子" % d
                            for d in missing] + report["errors"]
        report["summary"]["errors"] = len(report["errors"])
        report["all_pass"] = False
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        dump_json(report, args.out)
        print("[matrix_check] 报告已写入 %s | %s" % (
            args.out, json.dumps(report["summary"], ensure_ascii=False)))
    else:
        print(payload)
    for er in report["errors"]:
        print("FAIL %s" % er)
    print("summary: %s" % json.dumps(report["summary"], ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
