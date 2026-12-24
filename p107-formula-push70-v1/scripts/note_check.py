#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""note_check.py —— 五维笔记卡完整性 + 逐字证据回查（工作流 P3，纯标准库）。

对五维卡片（贡献 contributions / 方法 method / 数据 data / 结论 conclusions /
局限 limitations）逐维检查，并对每条锚点 quote 在源文本中做逐字命中检查：

1. 五维完整性：五个维度键必须齐全（缺键 = 检出错误）；每维 status ∈
   {reported, not_reported}；reported 的 value 非空且 anchors ≥1。
2. quote 逐字回查：每条 anchor 的 quote 必须 (a) 非空 (b) 长度 ≤50 字符
   (c) 在源文本逐字命中。命中层级：
     exact —— 原文精确子串（通过）；
     ws    —— 折叠连续空白后精确子串（通过，排版换行）；
     nfc   —— 再叠加 NFKC 规范化后命中（弱通过：与原文并非逐字相同，
               全角/半角差异，报告警告，按工作流须返工）。
   未命中时输出最近似位置建议（低频词锚点 + 滑窗相似度），供替换为原文
   切片后重跑——绝不手打 quote。
3. 章节笔记集（可选）：输入含 notes 数组时，每条笔记的 anchors 同样回查。

输入形态（--cards）：裸五维 dict / {"cards": {...}} / {"note_card": {...}} /
{"notes": [...]} 或含以上键的信封对象。裸数组按 [五维dict, notes数组] 不适用。

用法：
    python -I note_check.py --source source.txt [--source more.txt] \\
        --cards cards.json [--out report.json]

退出码：0 = 五维齐备且全部 quote exact/ws 命中；1 = 检出错误（五维缺键、
reported 空 value/无锚点、quote 未命中或超 50 字、输入缺失不可解析）；
2 = 命令行用法错误。不修改任何输入文件。
"""

import argparse
import difflib
import json
import os
import re
import sys
import unicodedata
from collections import Counter

sys.dont_write_bytecode = True

__version__ = "1.4.0"

MAX_QUOTE = 50  # 逐字证据硬上限（字符数）
DIMS = ("contributions", "method", "data", "conclusions", "limitations")
DIM_ALIASES = {
    "contributions": ("contributions", "contribution", "贡献", "贡献点"),
    "method": ("method", "methods", "approach", "方法"),
    "data": ("data", "dataset", "datasets", "experiment", "数据", "数据与实验"),
    "conclusions": ("conclusions", "conclusion", "findings", "results",
                    "结论", "主要发现", "发现"),
    "limitations": ("limitations", "limitation", "局限", "不足", "局限性"),
}
STATUS_OK = ("reported", "not_reported")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-']*")


def utf8_stdout():
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except Exception:
        pass


def read_text(path):
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8(replace)"


def dump_json(obj, path, indent=2):
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")


# ---------------------------------------------------------------- 规范化检索

def build_norm(text, nfkc=False):
    """规范化：可选逐字符 NFKC + 连续空白折叠为单个空格 + 去首尾空白。
    返回 (规范化串, idx)：idx[k] 是规范化串第 k 个字符在原串中的下标。"""
    chars, idx = [], []
    prev_space = True
    for i, ch in enumerate(text):
        if nfkc:
            ch = unicodedata.normalize("NFKC", ch)
        for c in ch:
            if c.isspace():
                if not prev_space:
                    chars.append(" ")
                    idx.append(i)
                prev_space = True
            else:
                chars.append(c)
                idx.append(i)
                prev_space = False
    while chars and chars[-1] == " ":
        chars.pop()
        idx.pop()
    return "".join(chars), idx


def tokenize(s):
    """词元 = 小写拉丁词 + 相邻汉字二元组；返回 [(token, start)]。"""
    toks = [(m.group(0).lower(), m.start()) for m in LATIN_RE.finditer(s)]
    chars = [(m.group(0), m.start()) for m in CJK_RE.finditer(s)]
    for k in range(len(chars) - 1):
        if chars[k + 1][1] == chars[k][1] + 1:
            toks.append((chars[k][0] + chars[k + 1][0], chars[k][1]))
    return toks


def make_context(text, s, e, pad=40):
    a = max(0, s - pad)
    b = min(len(text), e + pad)
    mid = text[s:e]
    if len(mid) > 160:
        mid = mid[:80] + "…" + mid[-80:]
    out = ("…" if a > 0 else "") + text[a:s] + "【" + mid + "】" + text[e:b]
    if b < len(text):
        out += "…"
    return out


class Source(object):
    def __init__(self, path, text):
        self.path = path
        self.text = text
        self.s_ws, self.idx_ws = build_norm(text, nfkc=False)
        self._nfc = None
        self.tok_positions = {}
        for t, p in tokenize(self.s_ws):
            self.tok_positions.setdefault(t, []).append(p)
        self.df = Counter({t: len(v) for t, v in self.tok_positions.items()})

    def nfc(self):
        if self._nfc is None:
            self._nfc = build_norm(self.text, nfkc=True)
        return self._nfc


def find_quote(src, quote):
    """返回 {"level","start","end"} 或 None。start/end 为原串坐标（含首不含尾）。"""
    pos = src.text.find(quote)
    if pos >= 0:
        return {"level": "exact", "start": pos, "end": pos + len(quote)}
    q_ws, _ = build_norm(quote)
    if q_ws:
        pos = src.s_ws.find(q_ws)
        if pos >= 0:
            return {"level": "ws",
                    "start": src.idx_ws[pos],
                    "end": src.idx_ws[pos + len(q_ws) - 1] + 1}
    s_nfc, idx_nfc = src.nfc()
    q_nfc, _ = build_norm(quote, nfkc=True)
    if q_nfc:
        pos = s_nfc.find(q_nfc)
        if pos >= 0:
            return {"level": "nfc",
                    "start": idx_nfc[pos],
                    "end": idx_nfc[pos + len(q_nfc) - 1] + 1}
    return None


def suggest(src, quote, max_candidates=400):
    """未命中时给出最近似位置建议（低频词锚点 + 滑窗相似度）。"""
    q_ws, _ = build_norm(quote)
    if not q_ws:
        return None
    qtoks = tokenize(q_ws)
    if not qtoks:
        return None
    qset, seen = [], set()
    for t, _ in qtoks:
        if t not in seen:
            seen.add(t)
            qset.append((t, src.df.get(t, 0)))
    qset.sort(key=lambda kv: (kv[1], kv[0]))
    centers = []
    for t, df in qset:
        if df == 0:
            continue
        centers.extend(src.tok_positions.get(t, []))
        if len(centers) >= max_candidates:
            break
    if not centers:
        return None
    centers.sort()
    dedup, last = [], -(10 ** 9)
    gap = max(len(q_ws) // 2, 30)
    for c in centers:
        if c - last > gap:
            dedup.append(c)
            last = c
    qlen = len(q_ws)
    winlen = min(len(src.s_ws), int(qlen * 1.3) + 24)
    best = None
    for c in dedup[:max_candidates]:
        start = max(0, min(c - qlen // 2, len(src.s_ws) - winlen))
        win = src.s_ws[start:start + winlen]
        ratio = difflib.SequenceMatcher(None, q_ws, win).ratio()
        if best is None or ratio > best[0]:
            best = (ratio, start, start + len(win))
    if best is None:
        return None
    ratio, ns, ne = best
    s = src.idx_ws[ns]
    e = src.idx_ws[min(ne, len(src.idx_ws)) - 1] + 1
    return {
        "similarity": round(ratio, 3),
        "char_start": s,
        "char_end": e,
        "suggested_quote": src.text[s:e][:300],
        "context": make_context(src.text, s, e),
    }


# ---------------------------------------------------------------- 卡片装载

def canonical_dim(key):
    k = str(key).strip().lower()
    for canon, aliases in DIM_ALIASES.items():
        if k in aliases:
            return canon
    return None


def locate_cards(data):
    """从输入 JSON 中定位五维卡片 dict；返回 (cards_dict, notes_list)。"""
    cards, notes = None, None
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                if cards is None and locate_cards(item)[0] is not None:
                    cards = locate_cards(item)[0]
                elif isinstance(item.get("notes"), list):
                    notes = item["notes"]
        return cards, notes
    if not isinstance(data, dict):
        return None, None
    for key in ("cards", "note_card", "card", "五维卡片", "卡片"):
        v = data.get(key)
        if isinstance(v, dict) and any(canonical_dim(k) for k in v):
            cards = v
            break
    if cards is None:
        if any(canonical_dim(k) for k in data if k not in ("notes",)):
            cards = data
    if isinstance(data.get("notes"), list):
        notes = data["notes"]
    if cards is None:
        res = data.get("result")
        if isinstance(res, dict):
            c2, n2 = locate_cards(res)
            if c2 is not None:
                cards = c2
            if n2 is not None and notes is None:
                notes = n2
    return cards, notes


def iter_anchors(dim_value):
    """产出 (anchor_obj, 所在标签)；兼容 anchors 列表与直接嵌套的 quote 键。"""
    if not isinstance(dim_value, dict):
        return
    anchors = dim_value.get("anchors")
    if isinstance(anchors, list):
        for a in anchors:
            if isinstance(a, dict):
                yield a, "anchors[]"
    ev = dim_value.get("evidence")
    if isinstance(ev, list):
        for a in ev:
            if isinstance(a, dict):
                yield a, "evidence[]"


# ---------------------------------------------------------------- 主流程

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="五维笔记卡完整性 + 逐字证据回查（五维缺键/空 value/quote "
                    "未命中或超 50 字 → exit 1）")
    ap.add_argument("--source", nargs="+", required=True, metavar="PATH",
                    help="源文本文件（可多个，按顺序检索）")
    ap.add_argument("--cards", required=True, metavar="PATH",
                    help="五维卡片 JSON（裸 dict / {cards:...} / {note_card:...} / 信封）")
    ap.add_argument("--out", metavar="PATH", default=None, help="报告 JSON 输出路径")
    ap.add_argument("--min-ratio", type=float, default=0.5,
                    help="建议位置的最低相似度（默认 0.5）")
    args = ap.parse_args(argv)

    utf8_stdout()
    sources = []
    for p in args.source:
        if not os.path.isfile(p):
            print("[note_check] 检出错误：源文件不存在：%s" % p, file=sys.stderr)
            return 1
        text, _enc = read_text(p)
        if not text.strip():
            print("[note_check] 检出错误：源文件为空：%s" % p, file=sys.stderr)
            return 1
        sources.append(Source(os.path.abspath(p), text))

    try:
        with open(args.cards, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        print("[note_check] 检出错误：卡片 JSON 不可读：%s（%s）"
              % (args.cards, exc), file=sys.stderr)
        return 1
    cards, notes = locate_cards(data)
    if cards is None:
        print("[note_check] 检出错误：输入中找不到五维卡片 dict（接受裸五维 dict / "
              "{cards:...} / {note_card:...} / 含 notes 的信封）", file=sys.stderr)
        return 1

    errors, warnings, uncertainty = [], [], []
    counts = Counter()

    # ---- 1. 五维完整性
    canon_map = {}
    for k, v in cards.items():
        c = canonical_dim(k)
        if c:
            canon_map[c] = (k, v)
    missing = [d for d in DIMS if d not in canon_map]
    if missing:
        errors.append({"dim": None, "code": "dims_missing",
                       "detail": "五维缺键：%s（要求 %s）" % (
                           "、".join(missing), "/".join(DIMS))})
    for dim in DIMS:
        if dim not in canon_map:
            continue
        _k, val = canon_map[dim]
        if not isinstance(val, dict):
            errors.append({"dim": dim, "code": "dim_shape",
                           "detail": "维度 %s 应为对象 {value,status,anchors}" % dim})
            continue
        status = str(val.get("status") or "").strip().lower()
        if status not in STATUS_OK:
            errors.append({"dim": dim, "code": "status_invalid",
                           "detail": "维度 %s status=%r 不在 %s" % (
                               dim, val.get("status"), list(STATUS_OK))})
            continue
        if status == "reported":
            value = val.get("value")
            anchors = val.get("anchors")
            if not (isinstance(value, str) and value.strip()):
                errors.append({"dim": dim, "code": "value_empty",
                               "detail": "维度 %s status=reported 但 value 为空"
                                         "（没写就标 not_reported，不要占位）" % dim})
            if not isinstance(anchors, list) or not anchors:
                errors.append({"dim": dim, "code": "anchors_empty",
                               "detail": "维度 %s status=reported 但 anchors 为空"
                                         "（每条结论至少 1 条逐字证据）" % dim})

    # ---- 2. quote 逐字回查（卡片全部 anchors + evidence）
    def check_anchor(kind, owner_id, anchor):
        quote = anchor.get("quote") if isinstance(anchor, dict) else None
        rec = {"kind": kind, "owner": owner_id,
               "quote": (quote[:60] + "…") if isinstance(quote, str) and len(quote) > 60 else quote,
               "found": False, "match_level": None, "char_start": None,
               "char_end": None, "reason": None, "suggestion": None}
        if not isinstance(quote, str) or not quote.strip():
            rec["reason"] = "quote_missing"
            errors.append({"dim": kind, "code": "quote_missing",
                           "detail": "%s 的 quote 缺失或为空（未通过逐字核验）" % owner_id})
            counts["not_found"] += 1
            return rec
        if len(quote) > MAX_QUOTE:
            errors.append({"dim": kind, "code": "quote_too_long",
                           "detail": "%s 的 quote 长度 %d > %d 字符（截为完整短句重跑）"
                                     % (owner_id, len(quote), MAX_QUOTE)})
            counts["too_long"] += 1
        hit, hit_src = None, None
        for src in sources:
            hit = find_quote(src, quote)
            if hit:
                hit_src = src
                break
        if hit:
            rec["found"] = True
            rec["match_level"] = hit["level"]
            rec["char_start"] = hit["start"]
            rec["char_end"] = hit["end"]
            if hit["level"] == "nfc":
                rec["reason"] = "nfc_only"
                counts["nfc_only"] += 1
                warnings.append("%s 的 quote 仅 NFKC 级命中（全角/半角差异），"
                                "须回原文修正" % owner_id)
                uncertainty.append("note_check：%s quote 非逐字原文，须返工" % owner_id)
            else:
                counts[hit["level"]] += 1
        else:
            rec["reason"] = "not_found"
            counts["not_found"] += 1
            best = None
            for src in sources:
                sug = suggest(src, quote)
                if sug and (best is None or sug["similarity"] > best["similarity"]):
                    sug = dict(sug)
                    sug["source_file"] = src.path
                    best = sug
            if best:
                best["below_threshold"] = bool(best["similarity"] < args.min_ratio)
                rec["suggestion"] = best
                errors.append({"dim": kind, "code": "quote_not_found",
                               "detail": "%s 的 quote 未在源文本逐字命中（最近似相似度 "
                                         "%.2f，按建议替换为原文切片后重跑）"
                                         % (owner_id, best["similarity"])})
            else:
                errors.append({"dim": kind, "code": "quote_not_found",
                               "detail": "%s 的 quote 未在源文本逐字命中，且无近似位置" % owner_id})
        return rec

    entries = []
    for dim in DIMS:
        if dim not in canon_map:
            continue
        _k, val = canon_map[dim]
        for i, (anchor, label) in enumerate(iter_anchors(val)):
            entries.append(check_anchor(dim, "%s.%s[%d]" % (dim, label, i), anchor))
    n_notes_checked = 0
    if isinstance(notes, list):
        for i, note in enumerate(notes):
            if not isinstance(note, dict):
                continue
            n_notes_checked += 1
            anchors = note.get("anchors")
            nid = str(note.get("id") or note.get("chapter") or "notes[%d]" % i)
            if isinstance(anchors, list):
                for j, a in enumerate(anchors):
                    if isinstance(a, dict):
                        entries.append(check_anchor("notes", "%s.anchors[%d]" % (nid, j), a))

    n_quotes = sum(1 for e in entries if e["quote"] is not None or e["reason"])
    all_ok = not errors and not [w for w in warnings if "NFKC" in w]
    report = {
        "tool": "note_check.py", "version": __version__,
        "sources": [s.path for s in sources],
        "summary": {
            "dims_present": len(canon_map), "dims_total": len(DIMS),
            "notes_checked": n_notes_checked,
            "anchors_total": len(entries),
            "pass": counts["exact"] + counts["ws"],
            "exact": counts["exact"], "ws": counts["ws"],
            "nfc_only": counts["nfc_only"], "not_found": counts["not_found"],
            "too_long": counts["too_long"], "quote_missing": counts.get("quote_missing", 0),
        },
        "errors": errors,
        "warnings": warnings,
        "entries": entries,
        "uncertainty": uncertainty,
        "all_pass": all_ok,
        "policy": "五维齐备 + reported 有 value 与锚点 + quote 逐字（exact/ws）且 ≤50 字"
                  "才出厂；nfc 须返工；not_found 二次失败删条或转 human_review_items，"
                  "绝不手打 quote；论文没写的维度标 not_reported，不替作者补写",
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        dump_json(report, args.out)
        print("[note_check] 报告已写入 %s | %s" % (
            args.out, json.dumps(report["summary"], ensure_ascii=False)))
    else:
        print(payload)
    for er in errors:
        print("FAIL %s: %s" % (er["code"], er["detail"]))
    print("summary: dims=%d/%d anchors=%d pass=%d nfc=%d not_found=%d too_long=%d all_pass=%s" % (
        report["summary"]["dims_present"], report["summary"]["dims_total"],
        report["summary"]["anchors_total"], report["summary"]["pass"],
        report["summary"]["nfc_only"], report["summary"]["not_found"],
        report["summary"]["too_long"], all_ok))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
