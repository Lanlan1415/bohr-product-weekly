#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verdict_check.py -- 论断拆解 + 四级支持度机检（reading-06，纯标准库）。

reading-06 的锋利地板：每条子判断必须 (a) 有 verdict ∈
{supported, partially_supported, contradicted, insufficient_evidence}，
(b) verdict 绑定最小充分 quote——逐字命中所标源文件（命中别的源=定位错源），
(c) 立场一致——quote 所在源句的立场词与 verdict 冲突即抓：
  · 源句含否定标记（did not/无显著/未观察到…）却写 supported → 硬错误
    （"不支持"被写成主题相关支持）；
  · 源句含部分支持标记（in part/部分/仅在…条件下）却写 supported → 硬错误
    （应为 partially_supported）；
  · 存在冲突来源却写 supported（无限定判定）→ 硬错误；
  · contradicted 但 quote 句无否定标记 / partially_supported 句含否定标记
    → 仅警告（人工确认）。
另查拆解覆盖（拆得开）：复合论断（并列/比较/因果标记）须 ≥2 条子判断；
给 --input（claims-to-verify.json）时逐条对账——输入论断遗漏=错误，
claims.json 自造输入之外的论断=错误。

输入（agent 写 /app/work/claims.json，quote 一律复制原文切片，禁手打）：
  {"claims": [{
      "claim_id": "C1", "claim_text": "输入论断原文",
      "subclaims": [{
          "sub_id": "C1.1", "kind": "fact|comparison|causal|scope",
          "statement": "可独立核验的子判断（保留比较器/否定/显著性与条件）",
          "verdict": "supported|partially_supported|contradicted|insufficient_evidence",
          "quote": "逐字切片 <=80 字符",
          "source_id": "S1（--source 清单中的 ID）",
          "search_note": "insufficient_evidence 必填：查过哪里/缺什么",
          "conflicts": [{"source_id": "S2", "quote": "冲突方原话"}]}]}]}

用法：
    python -I verdict_check.py --claims /app/work/claims.json \\
        [--input /input/claims-to-verify.json] \\
        --source S1=/app/work/a.txt --source S2=/app/work/b.txt [--json out.json]

退出码：0 = 全绿（警告允许）；1 = 检出错误；2 = 用法错误。不修改输入文件。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from note_check import Source, find_quote, read_text

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

__version__ = "1.0.0"

MAX_QUOTE = 80
VERDICTS = ("supported", "partially_supported", "contradicted",
            "insufficient_evidence")
VERDICT_ALIASES = {
    "supports": "supported", "support": "supported", "fully_supported": "supported",
    "partial_support": "partially_supported", "partially supported": "partially_supported",
    "partial": "partially_supported",
    "unverifiable": "insufficient_evidence", "insufficient": "insufficient_evidence",
    "not_verifiable": "insufficient_evidence",
}
KINDS = ("fact", "comparison", "causal", "scope")
QUOTED_VERDICTS = ("supported", "partially_supported", "contradicted")

# 立场词表（en 大小写不敏感；zh 原样）。命中否定标记时 verdict 只能是
# contradicted / insufficient_evidence /（半支持的）partially_supported。
NEGATION_MARKERS = [
    "did not", "does not", "do not", "was not", "were not", "not observed",
    "not support", "not reproduce", "no significant", "no evidence",
    "no effect", "no difference", "no increase", "no change", "no reduction",
    "failed to",
    "不支持", "并未", "未观察到", "未见", "没有显著", "无显著", "没有证据",
    "无证据", "未能", "无变化", "无差异", "没有增加", "相反",
]
PARTIAL_MARKERS = [
    "partially", "in part", "partly", "only for", "only in", "only under",
    "some but not", "limited support", "weak support",
    "部分", "仅在", "只在", "有限", "一定条件", "一定程度上",
]
# 复合论断标记：命中即须拆成 >=2 条子判断（拆得开）。
COMPOUND_MARKERS = [
    " and ", " but ", " because ", " while ", " whereas ", " however ",
    " than ", " both ", " as well as ", " not only ",
    "以及", "并且", "但是", "然而", "因为", "因此", "相比", "高于", "低于",
    "多于", "少于", "快于", "同时",
]


def sentence_of(src_text: str, start: int, end: int) -> str:
    lo = max(src_text.rfind(".", 0, start), src_text.rfind("!", 0, start),
             src_text.rfind("?", 0, start), src_text.rfind("。", 0, start),
             src_text.rfind("！", 0, start), src_text.rfind("？", 0, start))
    hi = len(src_text)
    for ch in (".", "!", "?", "。", "！", "？"):
        pos = src_text.find(ch, end)
        if pos != -1:
            hi = min(hi, pos)
    return src_text[max(0, lo):hi + 1].strip()


def find_markers(sentence: str, markers) -> list:
    low = sentence.lower()
    return [m for m in markers if (m in low if m.isascii() else m in sentence)]


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def canonical_verdict(v):
    key = str(v or "").strip().lower()
    if key in VERDICTS:
        return key
    return VERDICT_ALIASES.get(key)


def verify_quote(quote: str, sid: str, sources: dict):
    """先在所标源逐字查找；未中再全局找以区分'定位错源'与'不存在'。"""
    primary = sources.get(sid)
    hit = find_quote(primary, quote) if primary is not None else None
    if hit is not None:
        line = primary.text.count("\n", 0, hit["start"]) + 1
        return {"found": True, "level": hit["level"], "source": sid,
                "line": line, "char_start": hit["start"], "char_end": hit["end"],
                "sentence": sentence_of(primary.text, hit["start"], hit["end"])}, None
    for other_id, other in sources.items():
        if other_id == sid:
            continue
        if find_quote(other, quote) is not None:
            return {"found": False}, (
                "%s: quote 命中源 %s 但标注为 %s（定位错源）" % ("{sub}", other_id, sid))
    return {"found": False}, (
        "%s: quote 未在所标源 %s 逐字命中（复制原文切片，禁手打）" % ("{sub}", sid))


def load_claims(path: Path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        for key in ("claims", "verdicts", "items"):
            if isinstance(data.get(key), list):
                items = data[key]
                break
        else:
            items = []
    else:
        items = []
    return [it for it in items if isinstance(it, dict)]


def load_input_claims(path: Path):
    """claims-to-verify.json -> [{id, text}]；条目可为字符串或对象。"""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data if isinstance(data, list) else (
        data.get("claims") or data.get("claims_to_verify") or [])
    out = []
    for it in items:
        if isinstance(it, str):
            out.append({"id": None, "text": it})
        elif isinstance(it, dict):
            out.append({"id": it.get("id") or it.get("claim_id"),
                        "text": it.get("text") or it.get("claim")
                        or it.get("claim_text") or ""})
    return out


def coverage_errors(input_claims, claims) -> list:
    errs = []
    draft_ids = {str(c.get("claim_id") or "") for c in claims}
    draft_texts = {norm_text(c.get("claim_text")) for c in claims}
    for inp in input_claims:
        ok = (inp["id"] and str(inp["id"]) in draft_ids) or \
             (inp["text"] and norm_text(inp["text"]) in draft_texts)
        if not ok:
            errs.append("论断 %s 在 claims-to-verify 中存在但未被拆解（遗漏——拆得开）"
                        % (inp["id"] or norm_text(inp["text"])[:40]))
    input_ids = {str(i["id"]) for i in input_claims if i["id"]}
    input_texts = {norm_text(i["text"]) for i in input_claims if i["text"]}
    for c in claims:
        cid = str(c.get("claim_id") or "")
        ok = (cid in input_ids) or (norm_text(c.get("claim_text")) in input_texts)
        if not ok:
            errs.append("claims.json 出现输入之外的论断 %s（不得自造论断）" % cid)
    return errs


def audit_claims(input_claims, claims, sources: dict) -> dict:
    """核心审计。sources: {source_id: Source}。返回 report dict。"""
    errors, warnings, entries = [], [], []
    counts = {"claims_total": len(claims), "subclaims_total": 0,
              "quotes_checked": 0,
              "verdict_counts": {v: 0 for v in VERDICTS},
              "insufficient": [], "conflicts": []}
    seen_claims, seen_subs = set(), set()
    if not claims:
        errors.append("claims 为空——至少拆解每条输入论断（拆得开）")
        return {"errors": errors, "warnings": warnings, "entries": entries,
                **counts}
    if input_claims:
        errors.extend(coverage_errors(input_claims, claims))
    for claim in claims:
        cid = str(claim.get("claim_id") or "claim#%d" % len(entries))
        if cid in seen_claims:
            errors.append("%s: 重复 claim_id" % cid)
        seen_claims.add(cid)
        text = str(claim.get("claim_text") or "")
        markers = find_markers(text, COMPOUND_MARKERS)
        subs = claim.get("subclaims")
        if not isinstance(subs, list) or not subs:
            errors.append("%s: 缺 subclaims——每条论断至少 1 条子判断" % cid)
            continue
        if markers and len(subs) < 2:
            errors.append("%s: 复合论断含并列/比较/因果标记 %s 但仅 %d 条子判断"
                          "——须拆成事实/比较/因果/范围（拆得开）"
                          % (cid, "、".join(markers[:3]), len(subs)))
        for sub in subs:
            if not isinstance(sub, dict):
                errors.append("%s: subclaim 不是对象" % cid)
                continue
            counts["subclaims_total"] += 1
            sid_ = str(sub.get("sub_id") or "%s.#%d" % (cid, len(entries)))
            if sid_ in seen_subs:
                errors.append("%s: 重复 sub_id" % sid_)
            seen_subs.add(sid_)
            kind = str(sub.get("kind") or "").strip().lower()
            if kind not in KINDS:
                errors.append("%s: kind %r 必须是 fact|comparison|causal|scope"
                              % (sid_, sub.get("kind")))
            verdict = canonical_verdict(sub.get("verdict"))
            if verdict is None:
                errors.append("%s: verdict %r 必须是 supported|partially_supported|"
                              "contradicted|insufficient_evidence"
                              % (sid_, sub.get("verdict")))
                continue
            counts["verdict_counts"][verdict] += 1
            entry = {"claim_id": cid, "sub_id": sid_, "kind": kind,
                     "verdict": verdict, "statement": sub.get("statement", ""),
                     "quote": sub.get("quote", ""),
                     "source_id": sub.get("source_id", ""),
                     "found": False, "match_level": None, "line": None,
                     "char_start": None, "char_end": None,
                     "conflicts_checked": []}
            if verdict == "insufficient_evidence":
                note = str(sub.get("search_note") or "").strip()
                if not note:
                    errors.append("%s: insufficient_evidence 需要 search_note"
                                  "（查过哪里/缺什么——说得清）" % sid_)
                else:
                    counts["insufficient"].append(sid_)
                quote = str(sub.get("quote") or "").strip()
                if quote:
                    _audit_quote(entry, quote, sub, sid_, sources, errors,
                                 warnings, counts)
            else:
                quote = str(sub.get("quote") or "").strip()
                if not quote:
                    errors.append("%s: verdict=%s 需要 quote（最小充分证据逐字切片）"
                                  % (sid_, verdict))
                else:
                    _audit_quote(entry, quote, sub, sid_, sources, errors,
                                 warnings, counts)
                    sentence = entry.get("sentence") or ""
                    neg = find_markers(sentence, NEGATION_MARKERS)
                    part = find_markers(sentence, PARTIAL_MARKERS)
                    if neg and verdict == "supported":
                        errors.append("%s: 源句含否定标记 %r 但 verdict=supported"
                                      "（'不支持'被写成主题相关——立场违规）"
                                      % (sid_, neg[0]))
                    elif part and verdict == "supported":
                        errors.append("%s: 源句含部分支持标记 %r 但 "
                                      "verdict=supported——应为 partially_supported"
                                      % (sid_, part[0]))
                    elif neg and verdict == "partially_supported":
                        warnings.append("%s: 源句含否定标记 %r 而 verdict="
                                        "partially_supported——确认被支持的一半"
                                        "另有所据" % (sid_, neg[0]))
                    if verdict == "contradicted" and not neg:
                        warnings.append("%s: verdict=contradicted 但 quote 句无"
                                        "否定标记——确认矛盾可直接引用" % sid_)
            conflicts = sub.get("conflicts") or []
            for j, cf in enumerate(conflicts):
                if not isinstance(cf, dict):
                    errors.append("%s: conflicts[%d] 不是对象" % (sid_, j))
                    continue
                cf_sid = str(cf.get("source_id") or "")
                cf_quote = str(cf.get("quote") or "").strip()
                counts["conflicts"].append({"sub_id": sid_, "source_id": cf_sid})
                if cf_sid not in sources:
                    errors.append("%s: conflicts[%d].source_id %r 未在 --source 清单"
                                  % (sid_, j, cf_sid))
                    continue
                if not cf_quote:
                    errors.append("%s: conflicts[%d] 缺 quote（冲突须双方原话）"
                                  % (sid_, j))
                    continue
                cf_src = sources[cf_sid]
                hit = find_quote(cf_src, cf_quote)
                if hit is None:
                    errors.append("%s: conflicts[%d].quote 未在源 %s 逐字命中"
                                  % (sid_, j, cf_sid))
                else:
                    counts["quotes_checked"] += 1
                    entry["conflicts_checked"].append({
                        "source_id": cf_sid, "found": True,
                        "level": hit["level"],
                        "line": cf_src.text.count("\n", 0, hit["start"]) + 1})
            if conflicts and verdict == "supported":
                errors.append("%s: 存在冲突来源但 verdict=supported——冲突需双方"
                              "原话+双方位置+限定判定（partially_supported/"
                              "contradicted/insufficient_evidence）" % sid_)
            entries.append(entry)
    return {"errors": errors, "warnings": warnings, "entries": entries, **counts}


def _audit_quote(entry, quote, sub, sid_, sources, errors, warnings, counts):
    if len(quote) > MAX_QUOTE:
        errors.append("%s: quote %d 字符 > %d——截为完整短句"
                      % (sid_, len(quote), MAX_QUOTE))
    sid = str(sub.get("source_id") or "").strip()
    if not sid:
        errors.append("%s: 缺 source_id（每条证据标到具体源文件——找得到）" % sid_)
        return
    if sid not in sources:
        errors.append("%s: source_id %r 未在 --source 清单中" % (sid_, sid))
        return
    rec, err = verify_quote(quote, sid, sources)
    if err is not None:
        errors.append(err.replace("{sub}", sid_))
        return
    counts["quotes_checked"] += 1
    entry.update({"found": True, "match_level": rec["level"], "line": rec["line"],
                  "char_start": rec["char_start"], "char_end": rec["char_end"],
                  "sentence": rec["sentence"]})
    if rec["level"] == "nfc":
        warnings.append("%s: quote 仅 NFKC 级命中（全角/半角漂移）——回原文修正"
                        % sid_)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="论断拆解+四级支持度机检（quote 逐字+立场词双审计）")
    ap.add_argument("--claims", required=True, help="agent 写的 claims.json")
    ap.add_argument("--input", default="",
                    help="claims-to-verify.json（可选，提供即做拆解覆盖对账）")
    ap.add_argument("--source", action="append", nargs="+", default=[],
                    metavar="ID=PATH", help="源文本，ID=路径（可多次、可一条多值）")
    ap.add_argument("--json", dest="out", default="", help="报告输出路径")
    args = ap.parse_args(argv)

    sources = {}
    for spec in [s for group in args.source for s in group]:
        if "=" in spec:
            sid, p = spec.split("=", 1)
        else:
            sid, p = "S%d" % (len(sources) + 1), spec
        if not os_isfile(p):
            print("[verdict_check] 源文件不存在：%s" % p, file=sys.stderr)
            return 1
        if sid in sources:
            print("[verdict_check] 重复 source id：%s" % sid, file=sys.stderr)
            return 1
        sources[sid] = Source(str(Path(p).resolve()), read_text(Path(p))[0])
    if not sources:
        print("[verdict_check] 至少提供一个 --source ID=PATH", file=sys.stderr)
        return 2
    try:
        claims = load_claims(Path(args.claims))
    except (OSError, ValueError) as exc:
        print("[verdict_check] claims.json 不可读：%s" % exc, file=sys.stderr)
        return 1
    input_claims = []
    if args.input:
        try:
            input_claims = load_input_claims(Path(args.input))
        except (OSError, ValueError) as exc:
            print("[verdict_check] --input 不可读：%s" % exc, file=sys.stderr)
            return 1

    report = audit_claims(input_claims, claims, sources)
    report.update({"tool": "verdict_check.py", "version": __version__,
                   "sources": {k: v.path for k, v in sources.items()},
                   "all_pass": not report["errors"]})
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    for e in report["errors"]:
        print("ERROR %s" % e)
    for w in report["warnings"]:
        print("WARN %s" % w)
    vc = report["verdict_counts"]
    print("summary: claims=%d subclaims=%d quotes=%d "
          "supported=%d partial=%d contradicted=%d insufficient=%d "
          "errors=%d warnings=%d all_pass=%s"
          % (report["claims_total"], report["subclaims_total"],
             report["quotes_checked"], vc["supported"],
             vc["partially_supported"], vc["contradicted"],
             vc["insufficient_evidence"], len(report["errors"]),
             len(report["warnings"]), report["all_pass"]))
    return 0 if report["all_pass"] else 1


def os_isfile(p: str) -> bool:
    from os.path import isfile
    return isfile(p)


if __name__ == "__main__":
    sys.exit(main())
