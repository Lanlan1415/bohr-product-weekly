#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic, reference-free conservation audit for sentence-aligned translations.

Input uses the existing sentence_anchor.py format, one pair per line:
  [P001-S01] [p.1] The value was 3.37 eV. || 该值为 3.37 eV。

This is deliberately NOT a learned COMET score.  It borrows the useful QE shape
(src+mt per segment, reviewable error spans, segment/system summaries) and the
word-alignment idea of reporting unmatched conserved items.  Checks cover exact
numbers/protected literals, measurement units, citations, equations, negation,
limits/hedges and causal/concessive/correlational relations.  Semantic findings
are candidates for bilingual review; the script never rewrites a conclusion.

Exit 0 = no FAIL findings (WARN/INFO allowed); 1 = findings or structured input
refusal.  A JSON/Markdown report is still written whenever possible.  Standard
library only, deterministic, no network and no CWD dependence.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter

PAIR_RE = re.compile(
    r"^\s*\[P(\d{3,})-S(\d{1,3})\]\s*\[p\.(\d+)\]\s*(.*?)\s*\|\|\s*(.*?)\s*$")
PARA_RE = re.compile(r"\[P(\d{3,})\]")
NOT_TRANSLATED_RE = re.compile(r"^\s*\[NOT_TRANSLATED(?::[^\]]*)?\]", re.I)
UNSURE_RE = re.compile(r"\[(?:UNSURE|AMBIGUOUS)(?::[^\]]*)?\]", re.I)
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?(?![A-Za-z0-9_.])")
CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
EQUATION_LABEL_RE = re.compile(r"(?:\bEq(?:uation)?s?\.?|式|方程)\s*\(?\s*(\d+)\s*\)?", re.I)
DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s,;，；]+", re.I)
URL_RE = re.compile(r"https?://[^\s\]\[<>（）()]+", re.I)
MATH_RE = re.compile(r"\$[^$\n]+\$|\\\([^\n]+?\\\)|\\\[[^\n]+?\\\]")
INLINE_MATH_RE = re.compile(
    r"(?<![\w=])(?:[A-Za-zΑ-Ωα-ω][A-Za-z0-9Α-Ωα-ω_{}^\d]*\s*)"
    r"(?:=|≈|≠|≤|≥|∝)\s*[^,;，；。\n]+")

EN_NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
CN_NUM = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3,
          "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
NUM_CONTEXT_RE = re.compile(
    r"(?:%|％|倍|fold|percent|‰|[numkKMμµmcmgthls°A-Za-z]*\b)", re.I)

# Unit concepts are deliberately small and explicit.  The canonical marker means
# "the unit concept still needs review", not approval of numerical conversion.
UNIT_ALIASES = {
    "energy_ev": ("ev", "电子伏", "电子伏特"),
    "length_nm": ("nm", "纳米"),
    "length_mm": ("mm", "毫米"),
    "length_cm": ("cm", "厘米"),
    "time_h": ("h", "hr", "hrs", "hour", "hours", "小时"),
    "time_min": ("min", "mins", "minute", "minutes", "分钟"),
    "temp_c": ("c", "°c", "℃", "摄氏度", "摄氏"),
    "pressure_mpa": ("mpa", "兆帕"),
    "percent": ("%", "％", "percent", "百分比"),
}
UNIT_AFTER_NUM_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(°C|℃|C|eV|nm|mm|cm|MPa|h|hrs?|hours?|min|mins|minutes?|%|％|percent|"
    r"电子伏特?|纳米|毫米|厘米|小时|分钟|兆帕|百分比)", re.I)

GROUPS = {
    "negation": (
        re.compile(r"\b(?:no(?!\s+(?:more|less)\s+than)|"
                   r"not(?!\s+(?:more|less)\s+than|\s+exceed)|never|neither|nor|without|"
                   r"lack(?:s|ed|ing)?|cannot|can't|fail(?:s|ed)?|absent|absence)\b|"
                   r"不(?!超过|少于|低于|高于|大于|小于|多于)|未(?!超过|高于)|无|没有|非(?!常)|不能|无法|缺乏|未含", re.I),
        "negative polarity must survive"),
    "exclusive_limit": (
        re.compile(r"\b(?:only|solely|exclusively|merely|just)\b|仅|只|唯一|单独|仅限", re.I),
        "exclusive scope must survive"),
    "upper_limit": (
        re.compile(r"\b(?:at most|no more than|not more than|up to|not exceed(?:ing)?)\b|≤|"
                   r"不超过|至多|最多|不高于|未超过|未高于|低于或等于", re.I),
        "upper bound must survive"),
    "lower_limit": (
        re.compile(r"\b(?:at least|no less than|not less than)\b|≥|至少|不少于|不低于", re.I),
        "lower bound must survive"),
    "approximation": (
        re.compile(r"\b(?:approximately|about|roughly|nearly|around|circa)\b|[~约]|"
                   r"大约|近似|接近|约莫", re.I),
        "approximation must survive"),
    "hedge": (
        re.compile(r"\b(?:may|might|could|possibly|potentially|suggest(?:s|ed)?|"
                   r"appear(?:s|ed)?|seem(?:s|ed)?|likely)\b|可能|或许|也许|提示|表明|推测|似乎", re.I),
        "uncertainty or author hedging must survive"),
    "condition": (
        re.compile(r"\b(?:if|unless|provided that|given that|under|when)\b|如果|若|除非|"
                   r"在.{0,12}(?:条件|情况下)|当.{0,12}时|当.{0,12}下", re.I),
        "condition and scope must survive"),
    "causation": (
        re.compile(r"\b(?:because|due to|therefore|thus|hence|consequently|caus(?:e|es|ed|ing|al)|"
                   r"lead(?:s|ing)? to|led to|result(?:s|ed)? in|driv(?:e|es|ing))\b|因为|由于|因此|所以|"
                   r"导致|引起|造成|使得|驱动|因果", re.I),
        "causal relation must survive"),
    "concession": (
        re.compile(r"\b(?:although|though|however|nevertheless|nonetheless|despite|whereas|"
                   r"even though|but)\b|虽然|尽管|然而|但是|不过|即使|反之|相反", re.I),
        "contrast or concession must survive"),
    "correlation": (
        re.compile(r"\b(?:correlat(?:e|es|ed|ion|ional|ing)|associat(?:e|es|ed|ion)|linked with)\b|"
                   r"相关|关联|相联系", re.I),
        "correlation must not silently become causation"),
}
STRENGTH_RE = re.compile(r"\b(?:prove(?:s|d)?|demonstrat(?:e|es|ed)|establish(?:es|ed)?|"
                         r"confirm(?:s|ed)?)\b|证明|证实|确证|确立了", re.I)


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def compact(text: str) -> str:
    return re.sub(r"\s+", " ", norm(text)).strip()


def stripped_count(regex: re.Pattern, text: str) -> int:
    return len(list(regex.finditer(norm(text))))


def normalize_number(raw: str) -> str:
    raw = norm(raw).replace("−", "-").replace("–", "-")
    raw = raw.replace(",", "").lstrip("+")
    try:
        value = float(raw)
        return str(int(value)) if value.is_integer() else ("%.12g" % value)
    except ValueError:
        return raw


def numeric_inventory(text: str) -> Counter:
    text = norm(text)
    out = Counter(normalize_number(m.group(0)) for m in NUMBER_RE.finditer(text))
    # English word numbers count only in measurement/comparison context; ordinary
    # "one of the methods" is not forced into the target as a spurious digit.
    context = r"(?:fold|percent|%|\b(?:eV|nm|mm|cm|MPa|h|hrs?|hours?|min|minutes?|samples?|groups?)\b)"
    for m in re.finditer(r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|"
                         r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
                         r"eighteen|nineteen|twenty)\b\s*(?:-|‑)?\s*" + context,
                         text, re.I):
        out[str(EN_NUM[m.group(1).lower()])] += 1
    for m in re.finditer(r"([零〇一二两三四五六七八九十]{1,3})\s*(?:倍|％|%|个|组|例|"
                         r"小时|分钟|纳米|毫米|厘米|电子伏)", text):
        token = m.group(1)
        if token in CN_NUM:
            value = CN_NUM[token]
        elif token.startswith("十") and len(token) == 2:
            value = 10 + CN_NUM.get(token[1], 0)
        elif token.endswith("十") and len(token) == 2:
            value = CN_NUM.get(token[0], 0) * 10
        elif len(token) == 2 and token[1] == "十":
            value = CN_NUM.get(token[0], 0) * 10
        else:
            continue
        out[str(value)] += 1
    return out


def unit_inventory(text: str) -> Counter:
    text = norm(text)
    out = Counter()
    for m in UNIT_AFTER_NUM_RE.finditer(text):
        unit = m.group(1).lower().replace(" ", "")
        for concept, aliases in UNIT_ALIASES.items():
            if unit in aliases or any(unit.startswith(a) for a in aliases if len(a) > 1):
                out[concept] += 1
                break
    return out


def citations(text: str) -> Counter:
    text = norm(text)
    return Counter(re.sub(r"\s+", "", m.group(0)).replace("–", "-").replace("—", "-")
                   for m in CITATION_RE.finditer(text))


def protected_literals(text: str) -> Counter:
    text = norm(text)
    chunks = [m.group(0) for rx in (DOI_RE, URL_RE, MATH_RE) for m in rx.finditer(text)]
    # $...$ / \\(...\\) / \\[...\\] are already protected as whole formulas;
    # do not also compare a second inline-math substring with different trailing
    # punctuation in the two languages.
    math_spans = [m.span() for m in MATH_RE.finditer(text)]
    chunks += [m.group(0) for m in INLINE_MATH_RE.finditer(text)
               if not any(start <= m.start() < end for start, end in math_spans)]
    return Counter(re.sub(r"\s+", "", s) for s in chunks)


def missing_counter(src: Counter, tgt: Counter) -> list[str]:
    return sorted((src - tgt).elements())


def added_counter(src: Counter, tgt: Counter) -> list[str]:
    return sorted((tgt - src).elements())


def span_pair(src: str, tgt: str, needles: list[str]) -> dict:
    source_span = ""
    target_span = ""
    for needle in needles:
        m = re.search(re.escape(needle), norm(src), re.I)
        if m:
            source_span = src[max(0, m.start() - 32):m.end() + 32]
            break
    for needle in needles:
        m = re.search(re.escape(needle), norm(tgt), re.I)
        if m:
            target_span = tgt[max(0, m.start() - 32):m.end() + 32]
            break
    if not source_span:
        source_span = src[:120]
    if not target_span:
        target_span = tgt[:120]
    return {"source_span": source_span, "target_span": target_span}


def source_paragraphs(text: str | None) -> dict[int, str]:
    if not text:
        return {}
    chunks: dict[int, list[str]] = {}
    current = None
    for line in text.splitlines():
        tags = PARA_RE.findall(line)
        if tags:
            current = int(tags[-1])
        if current is not None:
            chunks.setdefault(current, []).append(line)
    return {p: compact("\n".join(lines)) for p, lines in chunks.items()}


def audit(anchors_text: str, source_text: str | None = None) -> dict:
    findings: list[dict] = []
    segments: list[dict] = []
    paragraphs = source_paragraphs(source_text)
    seen: set[tuple[int, int]] = set()
    parsed = 0
    for lineno, raw in enumerate(anchors_text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = PAIR_RE.match(line)
        if not match:
            if "||" in line or line.startswith("[P"):
                findings.append({"code": "invalid_pair", "severity": "critical",
                                 "level": "FAIL", "line": lineno, **span_pair(raw, "", [])})
            continue
        parsed += 1
        pnum, snum, page, src, tgt = match.groups()
        pnum, snum = int(pnum), int(snum)
        sid = "P%03d-S%02d" % (pnum, snum)
        start = len(findings)

        def add(code: str, detail: str, severity: str = "major", level: str = "FAIL",
                needles: list[str] | None = None):
            findings.append({"code": code, "severity": severity, "level": level,
                             "segment_id": sid, "line": lineno, "detail": detail,
                             **span_pair(src, tgt, needles or [])})

        if (pnum, snum) in seen:
            add("duplicate_segment", "segment ID occurs more than once", "critical")
        seen.add((pnum, snum))
        if not src.strip() or not tgt.strip():
            add("empty_side", "source and target must both be non-empty", "critical")
        if pnum in paragraphs and src.strip() and compact(src) not in paragraphs[pnum]:
            add("source_quote_mismatch", "quoted source sentence is not in its source paragraph",
                "critical", needles=[src[:30]])

        untranslated = bool(NOT_TRANSLATED_RE.match(tgt))
        if UNSURE_RE.search(tgt):
            add("ambiguity_declared", "UNSURE/AMBIGUOUS needs a candidate translation and human decision",
                "minor", "INFO")
        if untranslated:
            add("untranslated_declared", "explicit NOT_TRANSLATED segment needs reason and review",
                "minor", "INFO")
        else:
            src_nums, tgt_nums = numeric_inventory(src), numeric_inventory(tgt)
            missing, added = missing_counter(src_nums, tgt_nums), added_counter(src_nums, tgt_nums)
            if missing:
                add("number_missing", "source numbers absent from target: " + ", ".join(missing),
                    "critical", needles=missing)
            if added:
                add("number_added", "target introduces numbers not in source: " + ", ".join(added),
                    "critical", needles=added)

            src_units, tgt_units = unit_inventory(src), unit_inventory(tgt)
            missing_units = missing_counter(src_units, tgt_units)
            added_units = added_counter(src_units, tgt_units)
            if missing_units:
                add("unit_concept_missing", "measurement unit concept not found in target: " +
                    ", ".join(missing_units), "major", needles=missing_units)
            if added_units:
                add("unit_concept_added", "target adds a measurement unit concept: " +
                    ", ".join(added_units), "major", needles=added_units)

            src_cites, tgt_cites = citations(src), citations(tgt)
            if src_cites != tgt_cites:
                add("citation_mismatch", "bracket citation inventory differs (source %s; target %s)" %
                    (dict(src_cites), dict(tgt_cites)), "critical")
            src_eq = Counter(EQUATION_LABEL_RE.findall(norm(src)))
            tgt_eq = Counter(EQUATION_LABEL_RE.findall(norm(tgt)))
            if src_eq != tgt_eq:
                add("equation_label_mismatch", "equation number inventory differs", "critical")

            src_protected, tgt_protected = protected_literals(src), protected_literals(tgt)
            lost = missing_counter(src_protected, tgt_protected)
            extra = added_counter(src_protected, tgt_protected)
            if lost:
                add("protected_literal_missing", "formula/DOI/URL literal absent: " + ", ".join(lost),
                    "critical", needles=lost)
            if extra:
                add("protected_literal_added", "target adds formula/DOI/URL literal: " + ", ".join(extra),
                    "critical", needles=extra)

            for group, (regex, description) in GROUPS.items():
                s_count, t_count = stripped_count(regex, src), stripped_count(regex, tgt)
                if s_count > t_count:
                    add(group + "_lost", "%s (source=%d, target=%d)" % (description, s_count, t_count),
                        "major", "WARN")
                elif t_count > s_count and group in ("negation", "causation", "concession"):
                    add(group + "_added", "%s (source=%d, target=%d)" % (description, s_count, t_count),
                        "major" if group != "negation" else "critical", "WARN")

            # Explicit conclusion-strength guards; hedges alone are not enough to
            # accuse a fluent target, so these require an actual strengthening cue.
            if not stripped_count(GROUPS["causation"][0], src) and stripped_count(GROUPS["causation"][0], tgt):
                add("causation_strengthened", "target adds causal language not licensed by source",
                    "critical", "WARN")
            if stripped_count(GROUPS["hedge"][0], src) and not stripped_count(GROUPS["hedge"][0], tgt) \
                    and stripped_count(STRENGTH_RE, tgt):
                add("certainty_strengthened", "hedged source is rendered as proof/confirmation",
                    "critical", "WARN")

        segments.append({"segment_id": sid, "paragraph_id": "P%03d" % pnum,
                         "sentence_id": "S%02d" % snum, "page": page,
                         "status": "review" if any(f.get("segment_id") == sid and f["level"] == "FAIL"
                                                   for f in findings[start:]) else "checked",
                         "manual_review": untranslated or bool(UNSURE_RE.search(tgt))})
    if not parsed:
        findings.append({"code": "no_aligned_pairs", "severity": "critical", "level": "FAIL",
                         "detail": "no sentence pairs matched the required schema",
                         "source_span": "", "target_span": ""})
    counts = {level: sum(1 for f in findings if f["level"] == level)
              for level in ("FAIL", "WARN", "INFO")}
    return {"schema_version": "translation-conservation/v1",
            "method": "deterministic source+target conservation audit; not a learned quality score",
            "status": "review" if counts["FAIL"] else "clean",
            "segments": segments,
            "summary": {"sentence_pairs": parsed, "findings": len(findings), **counts},
            "error_spans": findings,
            "limitations": ["Conservation checks are candidates for review, not semantic entailment.",
                            "Relation word lists are intentionally finite; inspect negation scope and logic manually.",
                            "A clean result never proves translation adequacy or scientific correctness."]}


def render_markdown(report: dict) -> str:
    lines = ["# 译文守恒与 QE 审查", "", "确定性审计，不是 COMET/COMETKiwi 分数。", "",
             "状态：`%s`；句对：%d；FAIL：%d；WARN：%d；INFO：%d。" %
             (report["status"], report["summary"]["sentence_pairs"], report["summary"]["FAIL"],
              report["summary"]["WARN"], report["summary"]["INFO"]), "",
             "| 级别 | 严重度 | 句号 | 规则 | 说明 |", "|---|---|---|---|---|"]
    for f in report["error_spans"]:
        lines.append("| %s | %s | %s | %s | %s |" %
                     (f["level"], f["severity"], f.get("segment_id", "input"), f["code"],
                      f.get("detail", "").replace("|", "\\|")))
    if not report["error_spans"]:
        lines.append("| PASS | - | - | - | 未发现守恒候选问题 |")
    lines += ["", "## 使用边界", ""]
    lines += ["- " + item for item in report["limitations"]]
    lines += ["", "先修复 FAIL；WARN 必须双语复核。UNSURE/NOT_TRANSLATED 必须保留候选译法、原因与人工接管位置。", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--anchors", required=True)
    ap.add_argument("--source", help="optional source_paras.md for quote-in-paragraph verification")
    ap.add_argument("--json", required=True, dest="json_out")
    ap.add_argument("--report", help="optional Markdown review report")
    args = ap.parse_args(argv)
    report = None
    try:
        with open(args.anchors, "r", encoding="utf-8-sig") as fh:
            anchors = fh.read()
        source = None
        if args.source:
            with open(args.source, "r", encoding="utf-8-sig") as fh:
                source = fh.read()
        report = audit(anchors, source)
    except (OSError, UnicodeError, ValueError) as exc:
        report = {"schema_version": "translation-conservation/v1", "status": "undetermined",
                  "segments": [], "summary": {"sentence_pairs": 0, "findings": 1,
                                               "FAIL": 1, "WARN": 0, "INFO": 0},
                  "error_spans": [{"code": "input_error", "severity": "critical", "level": "FAIL",
                                    "detail": str(exc), "source_span": "", "target_span": ""}],
                  "limitations": ["input could not be audited"]}
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
    with open(args.json_out, "w", encoding="utf-8") as fh:
        fh.write(payload)
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(report))
    print(json.dumps({"status": report["status"], **report["summary"],
                      "json": os.path.abspath(args.json_out)}, ensure_ascii=False, sort_keys=True))
    return 1 if report["summary"]["FAIL"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
