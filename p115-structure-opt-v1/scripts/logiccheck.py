"""Source-bound claim/evidence/reasoning audit for an original paper case.

  python logiccheck.py --case /input/case.json --out /app/output
  python logiccheck.py --case /input/case.json --material /app/work/paper.txt \
      --out /app/output

The engine builds an argument map before reporting defects.  Attributed claims,
explicit hypotheses, deliberate controls and hedged interpretations are excluded
from overclaim rules.  Every finding carries an executable revision action.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_common as C  # noqa: E402

ALIASES = {"审查报告": "audit_report", "依据与边界": "evidence_bounds", "结果状态": "result_state",
           "review_report": "audit_report", "evidence_and_boundaries": "evidence_bounds",
           "result_status": "result_state", "logic_results": "argument_map",
           "reasoning_results": "reasoning_gaps", "research_chains": "research_chains",
           "editorial_plan": "editorial_plan", "finding_actions": "finding_actions",
           "front_back_consistency": "front_back_consistency", "论证闭环": "research_chains",
           "结构优化方案": "editorial_plan", "发现修改动作": "finding_actions",
           "前后一致性检查": "front_back_consistency"}
CAUSAL_RX = re.compile(r"\b(?:caus(?:e|es|ed|ing)|leads?\s+to|drives?|results?\s+in|improv(?:e|es|ed)|reduc(?:e|es|ed)|increas(?:e|es|ed)|decreas(?:e|es|ed)|effect\s+of)\b|导致|引起|改善|降低|提高|增加|减少", re.I)
STRONG_RX = re.compile(r"\b(?:prove[sd]?|demonstrat(?:e|es|ed)|establish(?:es|ed)|confirm(?:s|ed)|guarantee[sd]?|universally|always|all\s+\w+)\b|证明|证实|所有|普遍|必然", re.I)
HEDGE_RX = re.compile(r"\b(?:may|might|could|suggest(?:s|ed)?|consistent\s+with|associated\s+with|association|correlat(?:ed|ion)|appears?|seems?|possibly|potentially|limited\s+to)\b|可能|提示|相关|一致于|限于", re.I)
ATTRIBUTION_RX = re.compile(r"\baccording\s+to\b|\b\w+\s+et\s+al\.?(?:\s*\(\d{4}\))?\s+(?:argue|report|show|suggest|demonstrate|find|conclude|establish)(?:s|ed)?|\bprevious\s+(?:studies|work|research)\b|已有研究|据报道|\[[0-9,; \-–]+\]\s*(?:argue|report|show|demonstrate)", re.I)
HYPOTHESIS_RX = re.compile(r"\bwe\s+(?:hypothesi[sz]e|ask|aim|sought)\b|\bthis\s+study\s+(?:aims|sought)\b|\bwhether\b|\bhypothesis\b|假设|旨在|拟探讨", re.I)
NONSIGNIFICANT_RX = re.compile(r"\b(?:not|non[- ]?)\s*significant\b|\bno\s+significant\s+(?:effect|difference|association|increase|decrease|reduction|improvement|change)\b|\bp\s*[>=]\s*0?\.0?5\b|不显著|无显著|未达到显著", re.I)
LIMITATION_RX = re.compile(r"\blimitations?\b|\blimited\s+to\b|\bcaution\b|\bconfound(?:ing|ers?)?\b|\breverse\s+causation\b|\balternative\s+explanations?\b|局限|限制|混杂|反向因果|替代解释", re.I)
# Explicit source completeness markers outrank inferred status.  A truncated PDF
# or excerpt is a partial review even if its remaining text is internally clean.
TRUNCATION_RX = re.compile(
    r"\[(?:text\s+)?truncated(?:\s+at\s+\d+\s*(?:characters|chars|tokens))?\]|"
    r"\[(?:内容|文本|正文)(?:已)?(?:截断|缺失)\]|"
    r"\b(?:source|manuscript|text|document)\s+(?:is\s+)?truncated\b|"
    r"\btruncated\s+(?:excerpt|manuscript|text|document)\b|"
    r"\.\.\.\s*(?:\[?(?:continued|truncated|omitted)|(?:内容|下文)(?:略|缺失))|"
    r"\b(?:remaining|rest\s+of)\s+(?:the\s+)?(?:text|paper|manuscript)\s+"
    r"(?:is\s+)?(?:not\s+provided|unavailable|omitted)\b", re.I)


def design_info(case: dict, doc: C.Document) -> tuple[str, list[dict]]:
    declared = str(case.get("design") or case.get("study_design") or "").lower()
    methods = [s for s in doc.spans if re.search(r"method|方法|design|设计|procedure", s["section"], re.I) and s["kind"] != "heading"]
    observational = [s for s in methods if re.search(r"\b(?:observational|cross[- ]sectional|cohort|case[- ]control|correlational|survey|retrospective|prospective\s+observational)\b|观察性|横断面|队列|病例对照|相关性研究|回顾性", s["text"], re.I)]
    experimental = [s for s in methods if re.search(r"\brandomi[sz]ed\b|\bRCT\b|\bexperimental\s+(?:design|trial)\b|\bcontrolled\s+trial\b|随机对照|随机分组|实验设计", s["text"], re.I)]
    declared_experimental = bool(re.search(r"\b(?:experiment\w*|randomi[sz]ed|rct|trial)\b|随机|实验", declared))
    declared_observational = bool(re.search(r"\b(?:observ\w*|cross[- ]?sectional|cohort|correl\w*|survey|case[- ]?control)\b|观察|横断面|队列|病例对照|相关", declared))
    if experimental and declared_experimental:
        return "experimental", experimental[:2]
    if declared_experimental and declared_observational:
        return "conflicting", methods[:2]
    if observational:
        return "observational", observational[:2]
    if experimental:
        return "experimental", experimental[:2]
    if declared_observational:
        return "observational", methods[:1]
    if declared_experimental:
        return "experimental", methods[:1]
    return "undetermined", methods[:1]


def is_attributed(span: dict) -> bool:
    return bool(ATTRIBUTION_RX.search(span["text"]))


def is_hypothesis(span: dict) -> bool:
    return bool(HYPOTHESIS_RX.search(span["text"]))


def is_hedged(text: str) -> bool:
    return bool(HEDGE_RX.search(text))


def conclusion_like(span: dict) -> bool:
    return bool(re.search(r"abstract|摘要|discussion|讨论|conclusion|结论", span["section"], re.I))


def claim_strength(span: dict, design: str) -> int:
    text = span["text"]
    if is_attributed(span) or is_hypothesis(span):
        return 0
    if is_hedged(text):
        return 1
    if STRONG_RX.search(text) or (conclusion_like(span) and CAUSAL_RX.search(text)):
        return 3
    if conclusion_like(span) and re.search(r"\b(?:we found|we show|our findings|this study shows|the programme|the treatment|the coating|the model)\b|本研究|我们发现|表明", text, re.I):
        return 2
    return 1


def scope(text: str) -> set[str]:
    found = set()
    for name, rx in (("human", r"\b(?:humans?|patients?|people|adults?|children|participants?)\b|人类|患者|人群|受试者"),
                     ("mouse", r"\b(?:mice|mouse|murine)\b|小鼠"), ("rat", r"\b(?:rats?)\b|大鼠"),
                     ("in_vitro", r"\b(?:in\s+vitro|cell\s+lines?|cells?)\b|体外|细胞系")):
        if re.search(rx, text, re.I):
            found.add(name)
    return found


def directions(text: str) -> set[str]:
    out = set()
    if re.search(r"\b(?:increase[sd]?|improve[sd]?|higher|greater|rise[sd]?|rose|up[- ]?regulat\w*)\b|提高|增加|改善|升高", text, re.I):
        out.add("increase")
    if re.search(r"\b(?:decrease[sd]?|reduce[sd]?|reduced|lower|decline[sd]?|down[- ]?regulat\w*)\b|降低|减少|下降", text, re.I):
        out.add("decrease")
    return out


def significant_effect(text: str) -> bool:
    """Distinguish 'no significant increase' from a non-significant result.

    A negation scoped to the effect/direction phrase is not a reported effect.
    Plain 'not significant' remains non-significant for legacy compatibility.
    """
    for match in re.finditer(r"\b(?:increase[sd]?|decrease[sd]?|reduction|improvement|effect|difference|association|change)\b|增加|减少|降低|提高|改善|效应|差异|关联", text, re.I):
        prefix = text[max(0, match.start() - 45):match.start()]
        if re.search(r"\b(?:no|not|non)\s+(?:statistically\s+|significantly\s+){0,2}significant\s*$|\bnon[- ]significant\s*$|无显著|不显著|未达到显著", prefix, re.I):
            return False
    return True


def numeric_values(text: str) -> set[str]:
    scrubbed = re.sub(r"\[\s*\d+(?:\s*[-–,;]\s*\d+)*\s*\]", " ", text)
    values = set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])", scrubbed))
    for word, number in {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                         "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}.items():
        if re.search(r"\b" + word + r"\b", scrubbed, re.I):
            values.add(number)
    return values


def claim_records(doc: C.Document, design: str) -> list[dict]:
    records = []
    for span in doc.spans:
        if span["kind"] == "heading" or not conclusion_like(span) or re.search(r"references|参考文献", span["section"], re.I):
            continue
        strength = claim_strength(span, design)
        if strength == 0:
            continue
        # Hedged/limited claims still belong in the map: their qualifiers are part
        # of the reasoning evidence, even though they do not trigger overclaim rules.
        records.append({"span": span, "strength": strength, "attributed": is_attributed(span),
                        "hypothesis": is_hypothesis(span), "hedged": is_hedged(span["text"])})
    return records


def build_map(doc: C.Document, case: dict, design: str) -> tuple[list[dict], list[dict]]:
    results = [s for s in doc.spans if s["kind"] != "heading"
               and (C.Document._section_kind(s["section"]) == "results"
                    or re.search(r"results?|结果|analysis|分析", s["section"], re.I))]
    records = claim_records(doc, design)
    argument_map = []
    cross_checks = []
    for pos, record in enumerate(records, 1):
        span = record["span"]
        scored = sorted(((C.overlap(span["text"], candidate["text"]), candidate) for candidate in results),
                        key=lambda pair: pair[0], reverse=True)
        evidence = []
        for score, candidate in scored[:3]:
            if score < 0.12:
                continue
            evidence.append({"quote": candidate["text"], "locator": doc.locator(candidate),
                             "relation": "result_support_candidate", "claim_coverage": round(score, 4),
                             "non_significant": bool(NONSIGNIFICANT_RX.search(candidate["text"])),
                             "directions": sorted(directions(candidate["text"]))})
        pointers = re.findall(r"\b(?:Fig(?:ure)?\.?|Table)\s*\d+[A-Za-z]?|\[[0-9,; \-–]+\]", span["text"], re.I)
        qualifiers = []
        if record["hedged"]:
            qualifiers.append("modal/associational qualifier present")
        if LIMITATION_RX.search(span["text"]):
            qualifiers.append("explicit scope limitation in claim")
        missing_warrant = record["strength"] >= 2 and not evidence and not pointers
        argument_map.append({"claim_id": f"A{pos:03d}", "text": span["text"], "locator": doc.locator(span),
                             "section": span["section"], "claim_strength": record["strength"],
                             "design": design, "attributed_to_others": record["attributed"],
                             "hypothesis": record["hypothesis"], "qualifiers": qualifiers,
                             "evidence": evidence, "result_pointers": pointers,
                             "warrant": {"status": "missing" if missing_warrant else "linked_for_human_review",
                                         "note": "Lexical evidence links are candidates; entailment still requires scientific review."},
                             "alternative_explanations": {"required_for_strong_observational_claim": design == "observational" and record["strength"] >= 2,
                                                          "discussion_terms_present": bool(LIMITATION_RX.search(doc.text))}})
        if pointers or evidence:
            cross_checks.append({"claim_id": f"A{pos:03d}", "evidence_links": len(evidence) + len(pointers), "status": "linked"})
    return argument_map, cross_checks


QUESTION_RX = re.compile(
    r"\b(?:we\s+(?:aim|ask|sought|investigate|compare|evaluate)|this\s+study\s+(?:aims|sought)|"
    r"research\s+question|whether|unknown|unresolved|knowledge\s+gap|remains\s+unclear)\b|"
    r"旨在|拟探讨|是否|未知|缺口|尚未|待解决", re.I)
SECTION_ROLE_PATTERNS = (
    ("problem", r"introduction|引言|前言"),
    ("method", r"methods?|methodology|方法|材料与方法"),
    ("result", r"results?|analysis|结果|分析"),
    ("conclusion", r"discussion|conclusions?|讨论|结论"),
)
SECTION_ORDER = {"abstract": 0, "introduction": 1, "methods": 2, "results": 3,
                 "discussion": 4, "conclusion": 5, "references": 6}


def _role_spans(doc: C.Document, pattern: str) -> list[dict]:
    canonical = {
        SECTION_ROLE_PATTERNS[0][1]: "introduction",
        SECTION_ROLE_PATTERNS[1][1]: "methods",
        SECTION_ROLE_PATTERNS[2][1]: "results",
        SECTION_ROLE_PATTERNS[3][1]: "conclusion",
    }.get(pattern)
    return [span for span in doc.spans if span["kind"] != "heading"
            and ((canonical and C.Document._section_kind(span["section"]) == canonical)
                 or (not canonical and re.search(pattern, span["section"], re.I)))]


def _chain_link(question: dict, candidates: list[dict], doc: C.Document) -> dict:
    """Expose a lexical candidate and its score; never turn it into entailment."""
    if not candidates:
        return {"status": "missing_section", "quote": None, "locator": None,
                "claim_coverage": 0.0}
    ranked = sorted(((C.overlap(question["text"], candidate["text"]), -candidate["start"], candidate)
                     for candidate in candidates), key=lambda row: (row[0], row[1]), reverse=True)
    score, _, best = ranked[0]
    link = doc.evidence(best)
    link.update({"status": "linked_candidate" if score >= 0.08 else "weak_or_missing_candidate",
                 "claim_coverage": round(score, 4), "relation": "lexical_alignment_not_entailment"})
    return link


def build_research_chains(doc: C.Document) -> list[dict]:
    """Build a question -> method -> result -> conclusion trace for each aim/gap.

    The chain is intentionally non-authoritative: every link carries both quotes and
    a coverage score, so the author can accept or reject it without a hidden rewrite.
    """
    introduction = _role_spans(doc, SECTION_ROLE_PATTERNS[0][1])
    questions = [span for span in introduction if QUESTION_RX.search(span["text"])][:4]
    if not questions and introduction:
        questions = introduction[:1]
    role_spans = {role: _role_spans(doc, pattern) for role, pattern in SECTION_ROLE_PATTERNS}
    chains = []
    for pos, question in enumerate(questions, 1):
        steps = {"problem": doc.evidence(question)}
        steps["problem"].update({"status": "declared_question_or_gap",
                                 "relation": "source_declared_problem"})
        for role in ("method", "result", "conclusion"):
            steps[role] = _chain_link(question, role_spans[role], doc)
        missing = [role for role in ("method", "result", "conclusion")
                   if steps[role]["status"] != "linked_candidate"]
        repairs = []
        actions = {"method": "Add the exact design, material, comparison and analysis that answer this question in Methods; if already present elsewhere, move that paragraph next to the first method step that addresses the question.",
                   "result": "Add a named result with source value, effect estimate and uncertainty answering this question, or narrow the question to the analyses actually reported.",
                   "conclusion": "Move or rewrite the conclusion sentence so it answers only this question, cites the corresponding result locator, and keeps the measured population/time-window boundary."}
        for role in missing:
            repairs.append({"action": actions[role], "role": role,
                            "after": steps["problem"]["locator"] if role == "method" else
                                     steps["method" if role == "result" else "result"].get("locator"),
                            "basis": f"No {role} link reached the lexical candidate threshold; this is a review item, not proof of absence."})
        chains.append({"chain_id": f"RQ{pos:02d}", "steps": steps,
                       "missing_or_weak_roles": missing, "status": "complete_candidate" if not missing else "incomplete_candidate",
                       "repair_actions": repairs,
                       "interpretation_limit": "Lexical links expose possible cross-section correspondence, never proof of scientific entailment."})
    return chains


def _paragraph_function(span: dict) -> str:
    section = span["section"]
    text = span["text"]
    if re.search(r"introduction|引言|前言", section, re.I):
        if HYPOTHESIS_RX.search(text) or QUESTION_RX.search(text):
            return "question_or_objective"
        if re.search(r"gap|unknown|unresolved|limitation|缺口|未知|局限", text, re.I):
            return "gap"
        return "context"
    if re.search(r"methods?|methodology|方法", section, re.I):
        return "design_or_procedure"
    if re.search(r"results?|结果", section, re.I):
        return "observation_or_estimate"
    if re.search(r"discussion|讨论", section, re.I):
        if LIMITATION_RX.search(text):
            return "limitation_or_boundary"
        return "interpretation_or_comparison"
    if re.search(r"conclusions?|结论", section, re.I):
        return "answer_and_scope"
    if re.search(r"abstract|摘要", section, re.I):
        return "paper_summary"
    return "supporting_detail"


def _section_rank(section: str) -> int | None:
    plain = re.sub(r"^\d+(?:\.\d+)*\s*", "", section).strip().lower()
    for name, rank in SECTION_ORDER.items():
        if plain == name or plain.startswith(name + " "):
            return rank
    canonical = C.Document._section_kind(section)
    if canonical in SECTION_ORDER:
        return SECTION_ORDER[canonical]
    zh = (("摘要", 0), ("引言", 1), ("前言", 1), ("方法", 2), ("结果", 3),
          ("讨论", 4), ("结论", 5), ("参考文献", 6))
    for name, rank in zh:
        if plain.startswith(name):
            return rank
    return None


def build_editorial_plan(doc: C.Document, chains: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return paragraph functions plus source-located, executable edit candidates."""
    groups = []
    for span in doc.spans:
        if span["kind"] == "heading" or re.search(r"references|参考文献", span["section"], re.I):
            continue
        current = next((group for group in groups if group["paragraph"] == span["paragraph"]), None)
        if current is None:
            current = {"paragraph": span["paragraph"], "section": span["section"], "spans": []}
            groups.append(current)
        current["spans"].append(span)
    paragraphs = []
    for group in groups:
        first, last = group["spans"][0], group["spans"][-1]
        text = " ".join(span["text"] for span in group["spans"])
        paragraphs.append({"paragraph_id": f"P{group['paragraph']:03d}",
                           "paragraph": group["paragraph"], "section": group["section"],
                           "function": _paragraph_function(first), "quote": text,
                           "locator": doc.locator(first), "end_locator": doc.locator(last),
                           "start": first["start"], "end": last["end"],
                           "locator_start": first["start"], "locator_end": last["end"],
                           "proposed_function_is_heuristic": True})
    edits = []
    duplicate_pairs = set()
    for left, right in zip(paragraphs, paragraphs[1:]):
        left_rank, right_rank = _section_rank(left["section"]), _section_rank(right["section"])
        if left_rank is not None and right_rank is not None and right_rank < left_rank:
            edits.append({"action": "Move section block earlier", "edit_type": "reorder",
                          "source_paragraphs": [right["paragraph_id"]], "source_quote": right["quote"],
                          "source_locator": right["locator"], "target": f"before {left['paragraph_id']} ({left['locator']})",
                          "rationale": f"A later {left['section']} block precedes {right['section']}. Move the whole block, not isolated sentences.",
                          "requires_author_review": True})
        similarity = C.f1(left["quote"], right["quote"])
        token_count = len(set(C.tokenize(left["quote"])))
        if token_count >= 6 and similarity >= 0.78:
            duplicate_pairs.add((left["paragraph_id"], right["paragraph_id"]))
            edits.append({"action": "Merge duplicate paragraphs", "edit_type": "duplicate",
                          "source_paragraphs": [left["paragraph_id"], right["paragraph_id"]],
                          "source_quotes": [left["quote"], right["quote"]],
                          "source_locators": [left["locator"], right["locator"]],
                          "target": f"merge into {left['paragraph_id']}, then delete the repeated wording from {right['paragraph_id']}",
                          "rationale": f"Adjacent paragraphs are near-duplicate candidates (content F1={similarity:.3f}); preserve any unique evidence before merging.",
                          "requires_author_review": True})
        elif left["section"] == right["section"] and token_count >= 6 and similarity < 0.025:
            edits.append({"action": "Add a bridge or split the section", "edit_type": "logic_jump",
                          "source_paragraphs": [left["paragraph_id"], right["paragraph_id"]],
                          "source_quotes": [left["quote"], right["quote"]],
                          "source_locators": [left["locator"], right["locator"]],
                          "target": f"after {left['paragraph_id']} and before {right['paragraph_id']}",
                          "rationale": "Adjacent same-section paragraphs have no detectable shared content; add only a source-grounded transition or split at the actual sub-question, not an invented causal bridge.",
                          "requires_author_review": True})
    # Cross-chapter redundancy is usually non-adjacent; inspect all remaining pairs.
    for index, left in enumerate(paragraphs):
        for right in paragraphs[index + 1:]:
            pair = (left["paragraph_id"], right["paragraph_id"])
            if pair in duplicate_pairs or right["paragraph"] == left["paragraph"] + 1:
                continue
            similarity = C.f1(left["quote"], right["quote"])
            if len(set(C.tokenize(left["quote"]))) >= 6 and similarity >= 0.82:
                edits.append({"action": "Merge repeated cross-section content", "edit_type": "duplicate",
                              "source_paragraphs": list(pair), "source_quotes": [left["quote"], right["quote"]],
                              "source_locators": [left["locator"], right["locator"]],
                              "target": f"keep the evidence-bearing version in {left['paragraph_id']} and remove/merge {right['paragraph_id']} after preserving unique limitations or results",
                              "rationale": f"Non-adjacent sections repeat the same content candidate (F1={similarity:.3f}); do not delete a distinct result or limitation merely to lower similarity.",
                              "requires_author_review": True})
    for chain in chains:
        for repair in chain["repair_actions"]:
            edits.append({"action": "Close the question-method-result-conclusion chain",
                          "edit_type": "cross_section_gap", "chain_id": chain["chain_id"],
                          **repair, "requires_author_review": True})
    return paragraphs, edits


def executable_fix(claim: str, kind: str) -> tuple[str, str | None]:
    if kind == "causal":
        replacement = CAUSAL_RX.sub("is associated with", claim)
        return ("Replace the causal verb with associational wording, keep the observational population/time window in the sentence, and add a causal design only if one actually exists.", replacement)
    if kind == "extrapolation":
        return ("Rewrite the conclusion for the measured species, cohort, site and follow-up window; add external/multi-site/human validation before making the broader claim.", None)
    if kind == "evidence":
        return ("Add the specific result/table/figure that entails this claim, including effect size and uncertainty, or delete/narrow the sentence to the available evidence.", None)
    if kind == "contradiction":
        return ("Check both quoted locations against the underlying result, correct the inconsistent value/direction/significance wording, and record the correction.", None)
    if kind == "alternative":
        return ("Add a named alternative-explanation paragraph addressing confounding, reverse causation and measurement bias, and state what analysis can/cannot exclude each one.", None)
    return ("Narrow the sentence to the measured scope and add the missing support or limitation.", None)


def finding(rule: str, severity: str, doc: C.Document, claim: dict, basis: str,
            kind: str, category: str = "论证链", evidence: dict | None = None) -> dict:
    fix, replacement = executable_fix(claim["text"], kind)
    return {"rule": rule, "category": category, "severity": severity, "facet": kind,
            "kind": "reasoning_defect" if severity == "high" else "reasoning_gap",
            "verdict": "logic_problem" if severity == "high" else "evidence_gap",
            "claim_id": claim["claim_id"], "location": claim["locator"], "excerpt": claim["text"],
            "evidence_quote": (evidence or {}).get("quote"), "evidence_locator": (evidence or {}).get("locator"),
            "basis": basis, "severity_basis": "affects the main claim" if severity == "high" else "limits inference precision or completeness",
            "fix": fix, "replacement_text": replacement}


def citation_or_result_pointer(value: Any) -> bool:
    """Recognise opaque citation/table pointers without treating stale prose as evidence."""
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if re.search(r"\[[0-9,;\s\-–]+\]", text) or re.search(r"\b(?:doi|https?://|arxiv)\b", text, re.I):
        return True
    if re.fullmatch(r"(?:(?:fig(?:ure)?|table|tbl|eq(?:uation)?|supp(?:lementary)?)\s*[-:]?\s*[A-Za-z]?\d+(?:[A-Za-z]?(?:\s*[-,;]\s*|\s+and\s+)?[A-Za-z]?\d+)*|S\d+(?:[.,]\d+)*)[.、]?", text, re.I):
        return True
    if re.fullmatch(r"(?:[A-Za-z][A-Za-z&.'\-]*\s+et\s+al\.?(?:\s*,?\s*\(?\d{4}\)?)?(?:\s*[.!?]|\s+.*)?)", text, re.I):
        return True
    if re.fullmatch(r"[A-Za-z][A-Za-z&.'\-]*\s*\(?\d{4}\)?\s*[^.!?]*", text, re.I):
        return True
    return False


def structured_claim_records(case: dict, doc: C.Document, design: str) -> tuple[list[dict], list[str]]:
    """Validate case-carried claims/paragraphs without trusting their assertions.

    Supplied text is evidence only when it occurs verbatim in the manuscript.
    Missing text goes to pending review; an invented quote is never promoted to a
    verified claim.  Known citation/result pointers may be retained as unverified
    metadata, but never count as an actually linked evidence span.
    """
    records: list[dict] = []
    warnings: list[str] = []
    seen: set[tuple] = set()
    entries: list[tuple[str, dict]] = []
    claims = case.get("claims")
    if isinstance(claims, dict):
        claims = list(claims.values())
    if isinstance(claims, list):
        entries.extend(("claim", x) for x in claims if isinstance(x, dict))
    paragraphs = case.get("paragraphs")
    if isinstance(paragraphs, dict):
        paragraphs = list(paragraphs.values())
    if isinstance(paragraphs, list):
        for pos, paragraph in enumerate(paragraphs):
            if not isinstance(paragraph, dict):
                warnings.append(f"paragraphs[{pos}] has unsupported type; it was not audited")
                continue
            pclaims = paragraph.get("claims")
            if isinstance(pclaims, dict):
                pclaims = list(pclaims.values())
            if isinstance(pclaims, list):
                for claim in pclaims:
                    if isinstance(claim, dict):
                        entries.append(("paragraph", claim))
                    else:
                        warnings.append(f"paragraphs[{pos}].claims contains a non-object entry; it was skipped")
    for pos, (origin, item) in enumerate(entries, 1):
        raw_text = next((item.get(k) for k in ("claim", "text", "statement", "quote")
                         if isinstance(item.get(k), str) and item[k].strip()), "")
        if not raw_text:
            warnings.append(f"{origin} claim {pos} has no non-empty text; it was not audited")
            continue
        span, match = doc.find_quote(raw_text)
        if span is None:
            warnings.append(f"{origin} claim {pos} could not be located verbatim in the manuscript; it remains pending, not a verified claim")
            continue
        claim_id = f"C{pos:03d}"
        marker = (span["start"], span["end"], origin)
        if marker in seen:
            continue
        seen.add(marker)
        evidence = []
        pointer_fields = {}
        support = item.get("support")
        for key in ("citation", "reference", "ref", "source", "support_pointer", "figure", "table"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                pointer_fields[key] = value.strip()
            elif isinstance(value, list):
                vals = [str(x).strip() for x in value if isinstance(x, str) and x.strip()]
                if vals:
                    pointer_fields[key] = vals[0] if len(vals) == 1 else vals
        if support and not isinstance(support, (str, list)):
            warnings.append(f"{claim_id} support has unsupported type; only its textual pointer can be retained")
        # A textual support that is itself a manuscript sentence is evidence,
        # not merely an opaque citation/pointer.
        if isinstance(support, str) and support.strip():
            located_support, support_match = (None, "pointer") if citation_or_result_pointer(support) else doc.find_quote(support.strip())
            if located_support is not None:
                evidence.append({"quote": located_support["text"], "locator": doc.locator(located_support),
                                 "source": doc.name, "relation": "case_declared_evidence_verified_verbatim",
                                 "claim_coverage": round(C.overlap(raw_text, located_support["text"]), 4),
                                 "non_significant": bool(NONSIGNIFICANT_RX.search(located_support["text"])) and not significant_effect(located_support["text"]),
                                 "directions": sorted(directions(located_support["text"])),
                                 "declared_locator": None, "locator_match": support_match == "exact",
                                 "entailment": "not_checked"})
            elif not citation_or_result_pointer(support):
                warnings.append(f"{claim_id} support text is absent from the manuscript and is not a recognised citation/result pointer; it was not linked")
        for key in ("evidence", "support_evidence", "evidence_quote"):
            values = item.get(key)
            if values is None:
                continue
            values = values if isinstance(values, list) else [values]
            for value in values:
                if isinstance(value, str):
                    quote = value
                    value = {"quote": value}
                if not isinstance(value, dict):
                    warnings.append(f"{claim_id} evidence contains a non-object/non-string entry; it was skipped")
                    continue
                quote = next((value.get(k) for k in ("quote", "text", "verbatim")
                              if isinstance(value.get(k), str)), "")
                located, evidence_match = doc.find_quote(quote)
                if located is None:
                    warnings.append(f"{claim_id} evidence quote is absent from the manuscript; it was not linked")
                    continue
                locator = value.get("locator")
                evidence.append({"quote": located["text"], "locator": doc.locator(located),
                                 "source": doc.name, "relation": "case_declared_evidence_verified_verbatim",
                                 "claim_coverage": round(C.overlap(raw_text, located["text"]), 4),
                                 "non_significant": bool(NONSIGNIFICANT_RX.search(located["text"])) and not significant_effect(located["text"]),
                                 "directions": sorted(directions(located["text"])),
                                 "declared_locator": locator,
                                 "locator_match": evidence_match == "exact",
                                 "entailment": "not_checked"})
        strength = claim_strength(span, design)
        # An explicit weak/strong declaration is useful triage metadata, not a
        # substitute for checking the actual quoted sentence.
        declared_strength = str(item.get("strength") or item.get("claim_strength") or "").lower()
        if declared_strength in {"weak", "moderate", "strong", "low", "medium", "high"}:
            strength = max(strength, {"weak": 1, "low": 1, "moderate": 2, "medium": 2, "strong": 3, "high": 3}[declared_strength])
        support_strength = str(item.get("support_strength") or "").lower()
        if isinstance(support, str) and support.strip():
            if citation_or_result_pointer(support):
                pointer_fields.setdefault("support", support.strip())
        elif isinstance(support, list):
            vals = [str(x).strip() for x in support if isinstance(x, str) and x.strip()]
            if vals:
                pointer_fields.setdefault("support", vals[0] if len(vals) == 1 else vals)
        warrant_missing = bool(support) is False and not evidence and not pointer_fields
        record = {"claim_id": claim_id, "text": span["text"], "locator": doc.locator(span),
                  "section": span["section"], "claim_strength": strength, "design": design,
                  "attributed_to_others": is_attributed(span), "hypothesis": is_hypothesis(span),
                  "hedged": is_hedged(span["text"]), "qualifiers": [],
                  "evidence": evidence, "result_pointers": pointer_fields,
                  "source_origin": origin, "declared_support_strength": support_strength,
                  "claim_text_verified": True,
                  "warrant": {"status": "missing" if warrant_missing else "linked_for_human_review",
                              "note": "Case pointers are metadata until independently checked; lexical/verbatim links are not entailment."},
                  "alternative_explanations": {"required_for_strong_observational_claim": design == "observational" and strength >= 2,
                                               "discussion_terms_present": bool(LIMITATION_RX.search(doc.text))}}
        records.append(record)
    # Paragraphs that explicitly declare no claims still need an orphan review;
    # the rule reports a review gap, never an invented scientific defect.
    return records, warnings


ACTION_TYPES = {
    "causal": ("rewrite", ["Rewrite"]),
    "extrapolation": ("rewrite", ["Rewrite"]),
    "evidence": ("rewrite", ["Add", "Rewrite"]),
    "contradiction": ("rewrite", ["Rewrite"]),
    "alternative": ("bridge", ["Add", "Rewrite"]),
    "cross_section": ("bridge", ["Add", "Rewrite"]),
    "support_strength": ("rewrite", ["Narrow", "Rewrite"]),
    "paragraph_relation": ("move", ["Move", "Merge", "Identify", "Rewrite"]),
    "reorder": ("move", ["Move"]),
    "duplicate": ("merge", ["Merge"]),
    "logic_jump": ("bridge", ["Add", "Split", "Rewrite"]),
    "cross_section_gap": ("bridge", ["Add", "Move", "Rewrite"]),
    "default": ("rewrite", ["Rewrite"]),
}


def finding_actions(findings: list[dict], doc: C.Document,
                    paragraph_functions: list[dict]) -> tuple[dict, dict]:
    """Bind every finding to a verbatim-checked, executable revision action.

    A missing/paraphrased source quote blocks action generation for that finding;
    it can never be repaired by inventing a replacement sentence.  The resulting
    action remains a plan, not an automatic manuscript edit.
    """
    actions, receipts = [], []
    paragraph_by_locator = {p["locator"]: p for p in paragraph_functions}
    for item in findings:
        finding_id, quote = item.get("id"), item.get("excerpt")
        located, match = doc.find_quote(quote)
        if located is None or match != "exact":
            receipts.append({"finding_id": finding_id, "action_status": "blocked_no_verbatim_evidence",
                             "reason": "The finding excerpt is not an exact substring of the supplied manuscript."})
            continue
        evidence_quote = item.get("evidence_quote")
        evidence_verified = True
        if evidence_quote is not None:
            _, evidence_match = doc.find_quote(evidence_quote)
            evidence_verified = evidence_match == "exact"
            if not evidence_verified:
                receipts.append({"finding_id": finding_id, "action_status": "blocked_no_verbatim_evidence",
                                 "reason": "The finding's evidence quote is not an exact substring of the supplied manuscript."})
                continue
        edit_type, verbs = ACTION_TYPES.get(str(item.get("facet") or ""), ACTION_TYPES["default"])
        paragraph = paragraph_by_locator.get(item.get("location"))
        action_text = str(item.get("fix") or "").strip()
        if not action_text:
            receipts.append({"finding_id": finding_id, "action_status": "blocked_missing_fix",
                             "reason": "The finding has no revision instruction to instantiate."})
            continue
        paragraph_id = paragraph["paragraph_id"] if paragraph else None
        action_id = f"FA{len(actions) + 1:03d}"
        actions.append({"action_id": action_id, "finding_id": finding_id,
                        "rule": item.get("rule"), "edit_type": edit_type,
                        "action": action_text, "source_quote": quote,
                        "source_locator": item.get("location"), "source_paragraph": paragraph_id,
                        "target": f"the cited sentence in {paragraph_id}" if paragraph_id else item.get("location"),
                        "evidence_quote": evidence_quote,
                        "evidence_locator": item.get("evidence_locator"),
                        "evidence_verified": evidence_verified,
                        "replacement_text": item.get("replacement_text"),
                        "allowed_edit_verbs": verbs, "auto_applied": False,
                        "requires_author_review": True})
        receipts.append({"finding_id": finding_id, "action_id": action_id,
                         "action_status": "ready_for_author_review", "verbatim_match": True})
    blocked = [r["finding_id"] for r in receipts if r["action_status"].startswith("blocked")]
    plan = {"schema_version": "finding-actions/v1", "actions": actions, "receipts": receipts,
            "findings_total": len(findings), "actions_total": len(actions),
            "blocked_total": len(blocked), "blocked_finding_ids": blocked,
            "all_findings_have_action": bool(findings) and len(actions) == len(findings),
            "auto_applied": False}
    return plan, plan


def front_back_consistency(doc: C.Document, case: dict) -> dict:
    """Public deterministic receipt for abstract/conclusion consistency."""
    return _front_back_receipt(doc, case)


def _front_back_receipt(doc: C.Document, case: dict) -> dict:
    """Deterministic abstract/conclusion direction and scope-token receipt.

    This is a reproducible narrow check, not a semantic consistency judgement.
    Opposite explicit directions or disjoint measurement scopes are review items;
    missing text is reported as unavailable, never passed.
    """
    abstract = [s for s in doc.spans if re.search(r"abstract|摘要", s["section"], re.I)
                and s["kind"] != "heading"]
    conclusion = [s for s in doc.spans if re.search(r"conclusions?|结论|总结", s["section"], re.I)
                  and s["kind"] != "heading"]
    # Case-only fields are useful input but do not substitute for manuscript quotes.
    checks = []
    if not abstract:
        checks.append({"check": "abstract_conclusion", "status": "unavailable",
                       "reason": "No abstract sentence was located in the manuscript."})
    if not conclusion:
        checks.append({"check": "abstract_conclusion", "status": "unavailable",
                       "reason": "No conclusion sentence was located in the manuscript."})
    for a in abstract:
        for b in conclusion:
            a_direction, b_direction = directions(a["text"]), directions(b["text"])
            a_scope, b_scope = scope(a["text"]), scope(b["text"])
            direction_conflict = bool(a_direction and b_direction and a_direction.isdisjoint(b_direction))
            scope_conflict = bool(a_scope and b_scope and a_scope.isdisjoint(b_scope))
            reasons = []
            if direction_conflict:
                reasons.append("opposite_effect_direction")
            if scope_conflict:
                reasons.append("disjoint_population_or_species_scope")
            checks.append({"check": "abstract_conclusion", "status": "review" if reasons else "consistent_narrow_check",
                           "abstract_quote": a["text"], "abstract_locator": doc.locator(a),
                           "conclusion_quote": b["text"], "conclusion_locator": doc.locator(b),
                           "abstract_directions": sorted(a_direction), "conclusion_directions": sorted(b_direction),
                           "abstract_scope": sorted(a_scope), "conclusion_scope": sorted(b_scope),
                           "reasons": reasons,
                           "method": "exact quoted spans; explicit direction and population/species token sets",
                           "entailment_checked": False})
    status = ("unavailable" if any(c["status"] == "unavailable" for c in checks) else
              "review" if any(c["status"] == "review" for c in checks) else
              "consistent_narrow_check" if checks else "unavailable")
    return {"schema_version": "front-back-consistency/v1", "status": status,
            "case_design": case.get("design"), "checks": checks,
            "review_items": sum(c["status"] == "review" for c in checks),
            "limitations": ["Only explicit direction and population/species tokens are compared.",
                            "Consistent narrow checks do not establish semantic agreement or entailment."]}


def promise_checks(doc: C.Document) -> tuple[list[dict], list[dict]]:
    promises = [s for s in doc.spans if C.Document._section_kind(s["section"]) == "introduction"
                and re.search(r"\bwe\s+(?:aim\s+to|sought\s+to|compare|evaluate|investigate|analy[sz]e)\b|\bthis\s+study\s+(?:aims|sought)\b|本研究旨在|我们旨在", s["text"], re.I)]
    delivery = [s for s in doc.spans if s["kind"] != "heading"
                and C.Document._section_kind(s["section"]) in {"methods", "results", "discussion", "conclusion"}]
    findings, checks = [], []
    for pos, promise in enumerate(promises, 1):
        best_score = max((C.overlap(promise["text"], s["text"]) for s in delivery), default=0.0)
        checks.append({"promise_id": f"P{pos:03d}", "promise": promise["text"], "locator": doc.locator(promise),
                       "best_delivery_coverage": round(best_score, 4), "status": "delivered" if best_score >= 0.12 else "not_delivered"})
        if best_score < 0.12:
            findings.append({"rule": "logic.promise_not_delivered", "category": "章节衔接", "severity": "high", "facet": "cross_section",
                             "kind": "reasoning_defect", "verdict": "promise_without_delivery", "location": doc.locator(promise),
                             "excerpt": promise["text"], "basis": f"No method/result/discussion sentence reaches the declared content-overlap floor (best={best_score:.3f}).",
                             "severity_basis": "a stated research objective has no identifiable delivery",
                             "fix": "Add the promised comparison/analysis with a named result and locator, or remove the unsupported aim sentence and revise the abstract/conclusion consistently."})
    return findings, checks


def contradiction_checks(doc: C.Document, argument_map: list[dict]) -> tuple[list[dict], list[dict]]:
    findings, checks = [], []
    abstract = [s for s in doc.spans if re.search(r"abstract|摘要", s["section"], re.I) and s["kind"] != "heading"]
    body = [s for s in doc.spans if s["kind"] != "heading"
            and C.Document._section_kind(s["section"]) in {"results", "discussion", "conclusion"}]
    for a in abstract:
        a_nums = numeric_values(a["text"])
        a_plain = re.sub(r"\d+(?:\.\d+)?", " ", a["text"])
        for b in body:
            b_nums = numeric_values(b["text"])
            b_plain = re.sub(r"\d+(?:\.\d+)?", " ", b["text"])
            similarity = C.f1(a_plain, b_plain)
            if similarity < 0.56:
                continue
            check = {"abstract_quote": a["text"], "abstract_locator": doc.locator(a),
                     "body_quote": b["text"], "body_locator": doc.locator(b),
                     "similarity": round(similarity, 4), "abstract_values": sorted(a_nums),
                     "body_values": sorted(b_nums), "status": "consistent"}
            # Shared controls such as 7,900 may coexist with a changed effect value;
            # both sides having a distinct value is the contradiction signal.
            conflict = bool(a_nums and b_nums and a_nums != b_nums and (a_nums - b_nums) and (b_nums - a_nums))
            direction_conflict = bool(directions(a["text"]) and directions(b["text"])
                                      and directions(a["text"]).isdisjoint(directions(b["text"])))
            significance_conflict = bool(CAUSAL_RX.search(a["text"]) and NONSIGNIFICANT_RX.search(b["text"])
                                         and not significant_effect(b["text"]))
            # A scoped negation such as "no significant increase" says there
            # was no demonstrated effect; it is not a positive effect result.
            if not significant_effect(b["text"]) and NONSIGNIFICANT_RX.search(b["text"]):
                significance_conflict = True
            if conflict or direction_conflict or significance_conflict:
                check["status"] = "contradiction"
                reason = "disjoint numeric values" if conflict else ("opposite directions" if direction_conflict else "effect wording versus non-significant result")
                findings.append({"rule": "logic.cross_section_contradiction", "category": "前后一致性", "severity": "high",
                                 "facet": "contradiction", "kind": "reasoning_defect", "verdict": "source_internal_contradiction",
                                 "location": doc.locator(a), "excerpt": a["text"], "evidence_quote": b["text"],
                                 "evidence_locator": doc.locator(b), "basis": f"Aligned statements show {reason} (text similarity={similarity:.2f}).",
                                 "severity_basis": "the abstract and substantive conclusion cannot both be correct as written",
                                 "fix": executable_fix(a["text"], "contradiction")[0]})
            checks.append(check)
    return findings, checks


def audit(case: dict, materials: list[dict], material_errors: list[str]) -> dict:
    primary = materials[0]
    doc = C.Document(primary["text"], primary["name"])
    design, design_spans = design_info(case, doc)
    argument_map, cross_checks = build_map(doc, case, design)
    structured_claims, structured_warnings = structured_claim_records(case, doc, design)
    if structured_claims:
        known = {c["locator"] for c in argument_map}
        additions = []
        for candidate in structured_claims:
            existing = next((c for c in argument_map if c["locator"] == candidate["locator"]), None)
            if existing is None:
                additions.append(candidate)
            else:
                existing["evidence"].extend(candidate["evidence"])
                if isinstance(existing["result_pointers"], list) and isinstance(candidate["result_pointers"], dict):
                    existing["result_pointers"] = candidate["result_pointers"]
                else:
                    existing["result_pointers"].update(candidate["result_pointers"])
                existing["source_origin"] = candidate["source_origin"]
                existing["claim_text_verified"] = True
        argument_map.extend(additions)
        argument_map.sort(key=lambda c: (c["locator"], c["claim_id"]))
    research_chains = build_research_chains(doc)
    paragraph_functions, editorial_plan = build_editorial_plan(doc, research_chains)
    cross_checks.extend({"chain_id": chain["chain_id"], "kind": "problem_method_result_conclusion",
                         "status": chain["status"], "missing_or_weak_roles": chain["missing_or_weak_roles"]}
                        for chain in research_chains)
    findings: list[dict] = []
    limitations_present = bool(LIMITATION_RX.search(doc.text))
    paragraphs = case.get("paragraphs")
    if isinstance(paragraphs, dict):
        paragraphs = list(paragraphs.values())
    if isinstance(paragraphs, list):
        for pos, paragraph in enumerate(paragraphs):
            if not isinstance(paragraph, dict):
                continue
            text = next((paragraph.get(k) for k in ("text", "quote", "content")
                         if isinstance(paragraph.get(k), str) and paragraph[k].strip()), "")
            located, _ = doc.find_quote(text) if text else (None, "empty")
            if located is not None and paragraph.get("claims") == []:
                claim_id = f"ORPHAN{pos + 1:03d}"
                findings.append({"rule": "logic.orphan_paragraph", "category": "段落关系", "severity": "medium",
                                 "facet": "paragraph_relation", "kind": "reasoning_gap", "verdict": "evidence_gap",
                                 "claim_id": claim_id, "location": doc.locator(located), "excerpt": located["text"],
                                 "basis": "The supplied paragraph explicitly declares no claim/function; its argumentative role needs review. Missing claims metadata alone is not a defect.",
                                 "severity_basis": "the paragraph explicitly declares an unspecified contribution to the argument",
                                 "fix": "Identify this paragraph's claim and evidence role, or move/merge/cut it if it does not advance the research question.",
                                 "requires_author_review": True})
            ranks = {"weak": 1, "low": 1, "moderate": 2, "medium": 2, "strong": 3, "high": 3}
            pclaims = paragraph.get("claims")
            pclaims = list(pclaims.values()) if isinstance(pclaims, dict) else pclaims
            if not isinstance(pclaims, list):
                continue
            for pclaim in pclaims:
                if not isinstance(pclaim, dict):
                    continue
                strength = str(pclaim.get("strength") or "").lower()
                support_strength = str(pclaim.get("support_strength") or "").lower()
                if strength in ranks and support_strength in ranks and ranks[support_strength] < ranks[strength]:
                    quote = next((pclaim.get(k) for k in ("claim", "text", "quote")
                                  if isinstance(pclaim.get(k), str)), "")
                    located, _ = doc.find_quote(quote)
                    if located is None:
                        continue
                    claim_id = next((c["claim_id"] for c in structured_claims if c["locator"] == doc.locator(located)), f"WEAK{pos + 1:03d}")
                    evidence_quote = pclaim.get("support") if isinstance(pclaim.get("support"), str) else None
                    pointer_pending = citation_or_result_pointer(evidence_quote)
                    located_support, support_match = (None, "pointer") if pointer_pending else (doc.find_quote(evidence_quote) if evidence_quote else (None, "empty"))
                    if located_support is not None:
                        evidence_locator = doc.locator(located_support)
                        evidence_quote = located_support["text"]
                        pointer_pending = False
                    else:
                        evidence_locator = None
                        pointer_pending = citation_or_result_pointer(evidence_quote)
                    severity = "high" if not pointer_pending else "medium"
                    verdict = "declared_strength_mismatch_pending_verification" if pointer_pending else "logic_problem"
                    findings.append({"rule": "logic.support_weaker_than_claim", "category": "论证链", "severity": severity,
                                     "facet": "support_strength", "kind": "reasoning_defect", "verdict": verdict,
                                     "claim_id": claim_id, "location": doc.locator(located), "excerpt": located["text"],
                                     "evidence_quote": evidence_quote, "evidence_locator": evidence_locator,
                                     "basis": f"The supplied claim strength ({strength}) exceeds its declared support strength ({support_strength}); " + ("the support text could not be located verbatim in the manuscript" if not located_support else "the support text was located verbatim but its entailment is not checked") + ".",
                                     "severity_basis": "the declared evidence cannot carry the declared strength of the main claim; pointer-only support remains pending verification",
                                     "fix": "Narrow the claim to what the cited support establishes, or add direct evidence at the claimed strength; verify the support pointer before accepting it.",
                                     "requires_author_review": True})
    for claim in argument_map:
        if claim["claim_strength"] < 2 or claim["attributed_to_others"] or claim["hypothesis"]:
            continue
        text = claim["text"]
        hedged = bool(is_hedged(text))
        causal = bool(CAUSAL_RX.search(text)) and not hedged
        related_non_significant = next((e for e in claim["evidence"] if e.get("non_significant")
                                         and (e.get("claim_coverage", 0) >= 0.08
                                              or e.get("relation") == "case_declared_evidence_verified_verbatim")), None)
        if related_non_significant and CAUSAL_RX.search(text):
            findings.append(finding("logic.non_significant_result_claimed_as_effect", "high", doc, claim,
                                    "The abstract/discussion states an effect while the linked results sentence explicitly reports non-significance.", "contradiction", "统计口径与结论", related_non_significant))
        elif design == "observational" and causal:
            findings.append(finding("logic.causal_overreach", "high", doc, claim,
                                    "The design evidence is observational/correlational, but this unhedged claim uses causal wording. A deliberate control or cited third-party claim is not being flagged.", "causal"))
        claim_scope = scope(text)
        evidence_scope = set().union(*(scope(e["quote"]) for e in claim["evidence"])) if claim["evidence"] else set()
        method_spans = [s for s in doc.spans if C.Document._section_kind(s["section"]) == "methods"
                        and s["kind"] != "heading"]
        method_scope = set().union(*(scope(s["text"]) for s in method_spans)) if method_spans else set()
        if "human" in claim_scope and not hedged and ((method_scope - {"human"}) or (evidence_scope and "human" not in evidence_scope)):
            findings.append(finding("logic.species_or_population_extrapolation", "high", doc, claim,
                                    f"The conclusion targets humans while design/evidence scope is {sorted(method_scope or evidence_scope)}; no direct human support is linked.", "extrapolation", "样本与外推"))
        if re.search(r"\b(?:all|universally|generalizable\s+to\s+all|widely\s+applicable|always)\b|所有|普遍适用|广泛适用", text, re.I) and not hedged:
            limited_sample = bool(re.search(r"\bsingle[- ](?:site|centre|center|institution|country|cell\s+line)\b|单中心|单一位点|一个细胞系", doc.text, re.I))
            if limited_sample or claim_scope:
                findings.append(finding("logic.sample_scope_extrapolation", "medium", doc, claim,
                                        "A universal/generalisable conclusion exceeds the declared or measured sample scope.", "extrapolation", "样本与外推"))
        if not claim["evidence"] and not claim["result_pointers"] and (claim["claim_strength"] >= 3 or causal):
            findings.append(finding("logic.evidence_link_missing", "high" if claim["claim_strength"] >= 3 else "medium", doc, claim,
                                    "No results sentence, figure/table pointer or citation is linked to this strong claim; this is an evidence-chain gap, not proof the claim is false.", "evidence"))
        if design == "observational" and causal and re.search(r"\b(?:through|via|mediated\s+by|because|mechanism)\b|通过|介导|机制", text, re.I) and not limitations_present:
            findings.append(finding("logic.alternative_explanations_not_addressed", "medium", doc, claim,
                                    "A mechanism/causal chain is asserted without a detectable limitation or alternative-explanation discussion.", "alternative", "替代解释"))
        if claim["claim_strength"] >= 3 and not limitations_present:
            findings.append(finding("logic.boundary_conditions_missing", "medium", doc, claim,
                                    "An absolute/strong conclusion is present but no limitation, scope condition or alternative explanation was located in the supplied text.", "evidence", "结论边界"))

    promise_findings, promise_results = promise_checks(doc)
    contradiction_findings, contradiction_results = contradiction_checks(doc, argument_map)
    findings.extend(promise_findings)
    findings.extend(contradiction_findings)
    findings = C.finalise_findings(findings)
    finding_action_plan, finding_action_receipt = finding_actions(findings, doc, paragraph_functions)
    front_back = _front_back_receipt(doc, case)
    counts = C.severity_counts(findings)
    pending = list(material_errors)
    pending.extend(structured_warnings)
    completeness_flags = {str(x).strip().lower() for x in (case.get("completeness") or [])} if isinstance(case.get("completeness"), list) else {str(case.get("completeness") or "").strip().lower()}
    explicit_truncation = any(x in completeness_flags for x in {"truncated", "partial", "incomplete", "excerpt", "text_truncated"})
    source_truncation = next((s["text"] for s in doc.spans if TRUNCATION_RX.search(s["text"])), None)
    truncated = explicit_truncation or source_truncation is not None
    if truncated:
        detail = "The supplied source is explicitly truncated/partial; this is not a full-paper review."
        if source_truncation:
            detail += f" Source marker: {source_truncation}"
        pending.append(detail)
    if design == "undetermined":
        pending.append("Study design could not be determined from structured fields/methods; causal-design verdicts were not inferred.")
    elif design == "conflicting":
        pending.append("Case design metadata contains both experimental and observational labels; design-dependent verdicts were not inferred.")
    if not any(C.Document._section_kind(s["section"]) == "results" for s in doc.spans):
        pending.append("No results section was parsed; claim-evidence and cross-section checks remain partial.")
    if not any(C.Document._section_kind(s["section"]) in {"discussion", "conclusion"} for s in doc.spans):
        pending.append("No discussion/conclusion section was parsed; full-paper argument coverage cannot be claimed.")
    if len(doc.text) < 400:
        pending.append("The supplied manuscript is short; this may be an excerpt rather than a complete paper.")
    not_checked = ["statistical recomputation", "original-data verification", "truth of cited third-party claims",
                   "semantic entailment beyond explicit source links"]
    limits = ["Attributed claims, explicit hypotheses and hedged sentences are not treated as author overclaims.",
              "Structured claim/paragraph fields are consumed only when their text can be located verbatim in the manuscript; unverifiable entries remain pending.",
              "Result links are lexical support candidates, not proof of entailment; every evidence quote and locator is exposed for human adjudication.",
              "No design mismatch is inferred when the design is undetermined.",
              "Contradiction rules require aligned source statements and report both sides rather than choosing a winner."]
    status = "blocked" if counts.get("high") else ("review" if findings or pending else "clean")
    reasoning_gaps = [f for f in findings if f.get("category") in {"论证链", "替代解释", "结论边界", "样本与外推", "前后一致性", "段落关系"}]
    evidence_bounds = {"manuscript_quotes": [{"claim_id": c["claim_id"], "quote": c["text"], "locator": c["locator"],
                                              "evidence": c["evidence"]} for c in argument_map],
                       "design_evidence": [doc.evidence(s) for s in design_spans], "pending_review": pending,
                       "limitations_present": limitations_present}
    result = {"schema_version": C.SCHEMA_VERSION, "status": status, "ok": True,
              "audit_report": findings, "findings": findings, "argument_map": argument_map,
              "reasoning_gaps": reasoning_gaps, "cross_section_checks": cross_checks + promise_results + contradiction_results,
              "promise_checks": promise_results, "contradiction_checks": contradiction_results,
              "evidence_bounds": evidence_bounds, "uncertainty": pending,
              "input_validation": {"structured_claims_verified": len(structured_claims),
                                   "structured_claim_warnings": structured_warnings,
                                   "explicit_or_detected_truncation": truncated},
              "research_chains": research_chains, "paragraph_functions": paragraph_functions,
              "editorial_plan": editorial_plan,
              "finding_actions": finding_action_plan, "finding_action_receipt": finding_action_receipt,
              "front_back_consistency": front_back,
              "structure_coverage": {"research_questions": len(research_chains),
                                     "complete_chain_candidates": sum(c["status"] == "complete_candidate" for c in research_chains),
                                     "paragraphs": len(paragraph_functions),
                                     "executable_edit_candidates": len(editorial_plan),
                                     "finding_actions": finding_action_receipt["actions_total"],
                                     "actions_blocked_no_verbatim_evidence": finding_action_receipt["blocked_total"]},
              "result_state": C.result_state(findings,
                                             [c["claim_id"] for c in argument_map if c["evidence"] and not any(f.get("claim_id") == c["claim_id"] for f in findings)],
                                             pending, not_checked),
              "severity_counts": counts,
              "sources": [{k: v for k, v in m.items() if k != "text"} for m in materials],
              "checked": {"manuscript_sha256": doc.sha256, "manuscript_chars": len(doc.text),
                          "sentences": len(doc.spans), "claims": len(argument_map), "design": design,
                          "source_complete": not truncated,
                          "facets": {"claim_extraction": "checked", "evidence_links": "checked",
                                     "structured_claims_and_paragraphs": "verbatim_verified_with_pending_warnings",
                                     "causal_vs_correlation": "checked_when_design_determined",
                                     "sample_extrapolation": "checked", "alternative_explanations": "checked",
                                     "cross_section_contradictions": "checked", "conclusion_scope": "checked",
                                     "problem_method_result_conclusion": "lexical_candidates_with_quotes",
                                     "finding_action_binding": "exact_excerpt_required_per_action",
                                     "abstract_conclusion_consistency": "direction_and_scope_token_receipt",
                                     "paragraph_function_and_order": "heuristic_candidates_not_defect_verdicts"}},
              "limits": limits + ["Research chains and paragraph edit candidates are lexical/heuristic proposals with both source sides exposed; they require author review and never count as defects merely because alignment is weak.",
                                  "Every finding action is blocked unless its finding excerpt is an exact manuscript substring; actions are plans only and are never auto-applied.",
                                  "The front-back check compares explicit direction and population/species tokens only; a consistent narrow check is not semantic validation."],
              "change_records": [{"stage": "claims", "action": "separate author claims from attribution, hypotheses and hedges",
                                  "claim_count": len(argument_map)},
                                 {"stage": "argument_map", "action": "link result evidence, qualifiers, warrant and alternative explanations"},
                                 {"stage": "cross_section_chain", "action": "map each research question to method, result and conclusion candidates",
                                  "chain_count": len(research_chains)},
                                 {"stage": "editorial_plan", "action": "propose source-located paragraph reorder, merge, bridge and gap-closing actions",
                                  "candidate_actions": len(editorial_plan)},
                                 {"stage": "finding_actions", "action": "bind each finding to an exact-quote checked move/merge/bridge/rewrite plan",
                                  "candidate_actions": len(finding_action_plan),
                                  "blocked_without_verbatim_evidence": finding_action_receipt["blocked_total"]},
                                 {"stage": "front_back_consistency", "action": "compare abstract and conclusion direction/scope token receipts",
                                  "status": front_back["status"], "semantic_entailment_checked": False},
                                 {"stage": "review", "action": "emit source-located findings with executable revisions",
                                  "values_fabricated": False}]}
    return result


def run(case_path: str | Path, out_dir: str | Path, materials: list[str] | None = None) -> dict:
    case, error = C.read_json(case_path)
    if error:
        return C.refused({}, out_dir, "logic.case_unreadable", error, ALIASES)
    if not isinstance(case, dict):
        return C.refused({}, out_dir, "logic.case_not_object", "case.json must be a JSON object", ALIASES)
    records, errors = C.material_records(case, case_path, materials)
    if not records:
        detail = "no readable manuscript/full text was supplied" + (("; " + "; ".join(errors)) if errors else "")
        return C.refused(case, out_dir, "logic.no_manuscript", detail, ALIASES)
    try:
        result = C.complete_contract(audit(case, records, errors), case, ALIASES)
        C.write_artifacts(out_dir, result)
        return result
    except Exception as exc:
        return C.refused(case, out_dir, "logic.internal_error",
                         f"logic audit could not complete: {type(exc).__name__}: {exc}", ALIASES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="logiccheck", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", required=True)
    parser.add_argument("--material", action="append", default=[])
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.case, args.out, args.material)
    except Exception as exc:
        result = C.refused({}, args.out, "logic.runner_error", f"runner refused: {type(exc).__name__}: {exc}", ALIASES)
    print(C.summary_for_stdout(result))
    return C.EXIT_CODES.get(result.get("status"), 5)


if __name__ == "__main__":
    raise SystemExit(main())
