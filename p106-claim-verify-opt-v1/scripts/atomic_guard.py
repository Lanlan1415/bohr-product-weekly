"""Deterministic atomic-decomposition and seven-dimension lexical guardrails.

These rules only reject unsupported upgrades.  They never create evidence, infer
an entailment verdict, or weaken the historical supported requirements.  Surface
markers are deliberately conservative; absence of a marker is not evidence of
alignment.  Syntactic/semantic adjudication still belongs to the calling agent.
"""
from __future__ import annotations

import re
from typing import Any

DIMENSIONS = ("polarity", "comparator", "modality", "significance", "scope", "causality", "endpoint")
KINDS = {"fact", "comparison", "causal", "scope"}

# The historical COMPOUND pattern is imported unchanged by the caller.  These
# additional patterns expose omitted conjunctions without splitting a comparison
# at "than" or inventing a second assertion from a causal connective.
COMPOUND_EXTRA = re.compile(
    r"\s(?:and|but|because|while|whereas|however|although|though|yet|plus)\s"
    r"|(?:以及|并且|但是|然而|因为|同时|而且|此外|尽管|虽然|且|并|但)"
    r"|\bnot only\b|\bboth\b|\bas well as\b|\bexcept\b|\bunless\b",
    re.I,
)

NEGATION = re.compile(
    r"\b(?:no effect|no significant|not significant|did not|does not|do not|"
    r"was not|were not|is not|are not|cannot|can't|failed to|never|no difference|"
    r"not observed|without|absent|neither|nor|lack(?:s|ed)?|unaffected)\b"
    r"|没有显著|无显著|未观察到|未能|没有|并无|不能|并未|未见|无变化|无差异|"
    r"不显著|未发现|未显示|不支持|未增加|未降低|未经|缺乏|不含",
    re.I,
)

HEDGE = re.compile(
    r"\b(?:may|might|could|suggest(?:s|ed)?|possibly|approximately|appears?|seems?|likely)\b"
    r"|可能|或许|大约|提示|似乎",
    re.I,
)

CAUSAL = re.compile(
    r"\b(?:caus(?:e|es|ed|al)|driv(?:e|es|en)|leading to|result(?:s|ed)? in|"
    r"therefore|thus|hence|because of|due to)\b|导致|引起|使得|所以|因此",
    re.I,
)
ASSOCIATION = re.compile(
    r"\b(?:associated|correlat(?:ed|ion)|relationship|linked)\b|相关|关联",
    re.I,
)
COMPARATIVE = re.compile(
    r"\b(?:more|less|higher|lower|greater|than|compared|versus|vs\.?|improved|increased|decreased)\b"
    r"|相比|高于|低于|多于|少于|优于|增加|降低",
    re.I,
)
SIGNIFICANCE = re.compile(
    r"\b(?:significant(?:ly)?|non[- ]?significant|not significant|no significant|"
    r"p\s*[<=>]\s*0?\.\d+)\b|显著|不显著|无显著|没有显著",
    re.I,
)
SCOPE = re.compile(
    r"\b(?:in|among|for|from|across|under|only)\s+(?:[A-Za-z][A-Za-z0-9-]*\s+){0,3}"
    r"(?:mice|mouse|rats?|humans?|patients?|adults?|children|elderly|aged|cohort|"
    r"trial|participants?|subjects?|cells?|samples?|men|women)\b"
    r"|\b(?:mice|mouse|rats?|humans?|patients?|adults?|children|elderly|aged)\b"
    r"|(?:小鼠|大鼠|人群|患者|成人|儿童|老年|样本|队列|细胞|仅|只限|在.{0,8}(?:中|内))",
    re.I,
)
ENDPOINT = re.compile(
    r"\b(?:uptake|survival|memory|inflammation|fibrosis|yield|quality|response|"
    r"progression|recurrence|mortality|remission|toxicity|adverse events?)\b"
    r"|摄取|存活|记忆|炎症|纤维化|产量|质量|反应|进展|复发|死亡|缓解|毒性|不良事件",
    re.I,
)

# Surface comparator operands: the right side of than/vs/compared with/versus.
# This is not a general parser; it only catches clearly preserved local operands.
COMPARATOR_PATTERNS = (
    re.compile(r"\bthan\s+([^,;:.!?。；：！？()]+)", re.I),
    re.compile(r"\b(?:compared\s+(?:with|to)|versus|vs\.?)\s+([^,;:.!?。；：！？()]+)", re.I),
    re.compile(r"(相比|高于|低于|优于)\s*([^,;:.!?。；：！？()]+)"),
)


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").lower()).strip()


def _sentences(text: str) -> list[str]:
    # Keep decimal numbers intact: a period only terminates when followed by
    # whitespace/end or CJK punctuation, not when between digits.
    parts = re.split(r"(?<=[.!?。！？])(?:\s+|(?=[^\d]))|[\n\r]+", text)
    return [x.strip() for x in parts if x.strip()]


def _tokens(text: str) -> set[str]:
    words = set(re.findall(r"[a-z][a-z0-9_-]+", text.lower()))
    cjk = re.findall(r"[\u3400-\u9fff]", text)
    # Unigrams plus adjacent bigrams make missing CJK content visible without
    # requiring a language model.  Stop words/conjunctions are excluded.
    stop = {"a", "an", "the", "and", "but", "because", "while", "whereas", "however",
            "in", "on", "at", "of", "to", "for", "with", "by", "as", "is", "are",
            "was", "were", "be", "been", "that", "this", "these", "those"}
    return {w for w in words if w not in stop} | (set(cjk) if cjk else set())


def _grammatical_tokens() -> set[str]:
    # Only function words are ignored.  Intervention names, outcomes and
    # population words remain content and must survive decomposition.
    return {"and", "but", "because", "while", "whereas", "however", "although", "though",
            "yet", "plus", "not", "only", "both", "as", "well", "except", "unless",
            "did", "does", "do", "was", "were", "is", "are", "been", "be", "given",
            "并且", "但是", "然而", "因为", "同时", "而且", "此外", "尽管", "虽然",
            "并", "但", "且"}


def _comparator_operands(text: str) -> list[str]:
    operands: list[str] = []
    for pattern in COMPARATOR_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(1).strip(" ,;:.!?。；：！？()")
            if value:
                operands.append(_norm(value))
    return operands


def _marker_values(text: str, pattern: re.Pattern[str]) -> set[str]:
    return {_norm(m.group(0)) for m in pattern.finditer(text)}


def _analysis_consistency(statement: str, evidence_text: str, analysis: dict, kind: str) -> list[dict]:
    """Return rule/message pairs for direct marker contradictions.

    Every rule is bidirectional only when the marker is explicit.  An absent
    marker yields unknown, never an invented alignment.  Rules are fail-closed:
    they can add findings but cannot remove any old finding or grant support.
    """
    out: list[dict] = []

    def bad(rule: str, message: str) -> None:
        out.append({"rule": rule, "message": message})

    claim_neg = bool(NEGATION.search(statement))
    evidence_neg = bool(NEGATION.search(evidence_text))
    if claim_neg != evidence_neg and analysis.get("polarity") == "same":
        bad("verify.atomic_polarity_mismatch", "polarity=same conflicts with explicit negation in only one side")

    claim_hedge = bool(HEDGE.search(statement))
    evidence_hedge = bool(HEDGE.search(evidence_text))
    if evidence_hedge and not claim_hedge and analysis.get("modality") == "same":
        bad("verify.atomic_modality_overstated", "modality=same drops an explicit source hedge")
    if claim_hedge and not evidence_hedge and analysis.get("modality") == "same":
        bad("verify.atomic_modality_mismatch", "modality=same despite a hedge present on only one side")

    claim_comp = bool(COMPARATIVE.search(statement))
    evidence_comp = bool(COMPARATIVE.search(evidence_text))
    if claim_comp and not evidence_comp and analysis.get("comparator") == "aligned":
        bad("verify.atomic_comparator_missing", "comparator=aligned but comparison is absent from evidence")
    if claim_comp and evidence_comp and analysis.get("comparator") == "aligned":
        claim_operands = set(_comparator_operands(statement))
        evidence_operands = set(_comparator_operands(evidence_text))
        # Require literal/whitespace-normalized operand preservation, allowing
        # either side to carry an additional trailing scope/time qualifier.
        for operand in claim_operands:
            if not any(operand == other or operand in other or other in operand for other in evidence_operands):
                bad("verify.atomic_comparator_mismatch", f"comparison operand '{operand}' is not preserved in evidence")
                break
    if claim_comp and analysis.get("comparator") == "not_applicable":
        bad("verify.atomic_comparator_not_applicable", "an explicit comparison cannot have comparator=not_applicable")

    claim_sig = bool(SIGNIFICANCE.search(statement))
    evidence_sig = bool(SIGNIFICANCE.search(evidence_text))
    if claim_sig and not evidence_sig and analysis.get("significance") == "aligned":
        bad("verify.atomic_significance_missing", "significance=aligned but evidence has no significance statement")
    if claim_sig and evidence_sig:
        claim_not_sig = bool(re.search(r"\b(?:non[- ]?significant|not significant|no significant)\b|不显著|无显著|没有显著", statement, re.I))
        evidence_not_sig = bool(re.search(r"\b(?:non[- ]?significant|not significant|no significant)\b|不显著|无显著|没有显著", evidence_text, re.I))
        if claim_not_sig != evidence_not_sig and analysis.get("significance") == "aligned":
            bad("verify.atomic_significance_mismatch", "significance=aligned despite explicit significant/non-significant mismatch")

    claim_causal = bool(CAUSAL.search(statement)) or kind == "causal"
    evidence_causal = bool(CAUSAL.search(evidence_text))
    evidence_assoc = bool(ASSOCIATION.search(evidence_text))
    if claim_causal and evidence_assoc and not evidence_causal and analysis.get("causality") == "causal":
        bad("verify.atomic_association_not_causal", "causality=causal upgrades an association-only source")
    if not claim_causal and evidence_causal and analysis.get("causality") == "associational":
        bad("verify.atomic_causality_mismatch", "causality=associational despite explicit causal source wording")

    claim_scope = bool(SCOPE.search(statement))
    evidence_scope = bool(SCOPE.search(evidence_text))
    if claim_scope and not evidence_scope and analysis.get("scope") == "aligned":
        bad("verify.atomic_scope_missing", "scope=aligned but evidence lacks the stated population/setting marker")
    elif claim_scope and evidence_scope and analysis.get("scope") == "aligned":
        claim_scopes = _marker_values(statement, SCOPE)
        evidence_scopes = _marker_values(evidence_text, SCOPE)
        if claim_scopes != evidence_scopes:
            bad("verify.atomic_scope_mismatch", "scope=aligned despite different explicit population/setting markers")

    claim_endpoint = bool(ENDPOINT.search(statement))
    evidence_endpoint = bool(ENDPOINT.search(evidence_text))
    if claim_endpoint and not evidence_endpoint and analysis.get("endpoint") == "exact":
        bad("verify.atomic_endpoint_missing", "endpoint=exact but evidence lacks the stated endpoint marker")
    elif claim_endpoint and evidence_endpoint and analysis.get("endpoint") == "exact":
        claim_endpoints = _marker_values(statement, ENDPOINT)
        evidence_endpoints = _marker_values(evidence_text, ENDPOINT)
        if not claim_endpoints.issubset(evidence_endpoints):
            bad("verify.atomic_endpoint_mismatch", "endpoint=exact despite different explicit endpoint markers")

    return out


def audit_decomposition(text: str, subclaims: list[Any]) -> dict:
    """Audit coverage of a compound claim without manufacturing subclaims.

    The historical len(subs)<2 rule remains in force.  This adds a deterministic
    coverage check for every content token in the original compound sentence.
    One atomic comparison still may have only one subclaim: "than" is not a
    conjunction.  If any original content token is absent from every statement,
    a high finding requires the agent to split or explain the omission.
    """
    result: dict[str, Any] = {"compound": False, "required": False, "missing_tokens": []}
    if not COMPOUND_EXTRA.search(text):
        return result
    result["compound"] = True
    # A lone comparison or causal connector is not a coordinated compound.
    # "A because B" carries two propositions and must be independently checked.
    has_coordination = bool(re.search(
        r"\s(?:and|but|while|whereas|however|although|though|yet|plus)\s|"
        r"(?:以及|并且|但是|然而|同时|而且|此外|尽管|虽然|且|并|但)|\bnot only\b|\bboth\b|\bas well as\b",
        text, re.I,
    ))
    has_because = bool(re.search(r"\bbecause\b|因为", text, re.I))
    if not has_coordination and not has_because:
        return result
    result["required"] = True
    statements = " ".join(str(s.get("statement") or s.get("claim") or "")
                          for s in subclaims if isinstance(s, dict))
    # Coverage ignores only grammatical glue and negation/polarity markers,
    # which are independently audited per atomic statement.  Propositional
    # content (objects, endpoints, populations, outcomes) must remain.
    missing = sorted(_tokens(text) - _tokens(statements) - _grammatical_tokens())
    # "A because B" contains two propositions even if the subordinate clause is
    # repeated verbatim.  Flag a repeated full compound as non-atomic rather
    # than pretending token coverage proves decomposition.
    normalized_text = _norm(text)
    if has_because and any(_norm(s.get("statement") or s.get("claim") or "") == normalized_text
                           for s in subclaims if isinstance(s, dict)):
        missing = sorted(set(missing) | {"atomic_split_required"})
    result["missing_tokens"] = missing
    return result


def audit_subclaim(sub: dict, evidence: list[dict], owner: str) -> list[dict]:
    """Public adapter used by verify_workorder after anchors are resolved."""
    statement = str(sub.get("statement") or sub.get("claim") or "")
    analysis = sub.get("support_analysis") if isinstance(sub.get("support_analysis"), dict) else {}
    kind = str(sub.get("kind") or "")
    evidence_text = " ".join(str(e.get("context") or e.get("verbatim") or "")
                             for e in evidence if isinstance(e, dict) and e.get("found"))
    findings = []
    # Supported is the only verdict that can be newly rejected here.  This
    # preserves all historical verdicts and never turns unknown into supported.
    if sub.get("verdict") == "supported" and evidence_text:
        for row in _analysis_consistency(statement, evidence_text, analysis, kind):
            findings.append({"rule": row["rule"], "severity": "high",
                             "message": f"{owner}: {row['message']}", "item": owner,
                             "fix": "Preserve the exact polarity/comparator/significance/scope/endpoint, "
                                    "or downgrade with an explicit narrowed/missing dimension."})
    return findings
