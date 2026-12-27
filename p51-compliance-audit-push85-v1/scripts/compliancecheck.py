"""Source-bound academic norms and compliance audit with an explicit coverage matrix.

  python compliancecheck.py --case /input/case.json --out /app/output
  python compliancecheck.py --case /input/case.json --material /app/work/paper.txt \
      --manual /app/work/manual_findings.json --task-md /input/task.md --out /app/output

A missing statement is a reporting gap, not an accusation of misconduct.  Text
reuse, redundant publication and image/data integrity findings require supplied
comparison evidence.  Journal checks are run only against supplied requirements.
Every declared check item receives one of four states: pass / problem / pending /
not_checked, and every finding carries one of four types: fact_error /
insufficient_evidence / norm_problem / suggestion.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_common as C  # noqa: E402
import compliance_extra as X  # noqa: E402

ALIASES = {"审查报告": "audit_report", "依据与边界": "evidence_bounds", "结果状态": "result_state",
           "review_report": "audit_report", "evidence_and_boundaries": "evidence_bounds",
           "result_status": "result_state", "compliance_results": "compliance_matrix",
           "issues": "audit_report", "coverage_matrix": "coverage", "checklist": "coverage",
           "evidence": "evidence_bounds"}
DECLARATION_PATTERNS = X.DECLARATION_PATTERNS
FACETS = ("text_reuse", "data_image_integrity", "authorship", "conflicts_of_interest",
          "ethics_approval", "informed_consent", "data_availability", "code_availability",
          "duplicate_publication", "ai_use_disclosure", "citation_integrity", "privacy",
          "copyright_license", "journal_requirements") + X.EXTRA_FACETS
REFERENCE_SECTION_RX = r"references?|bibliography|literature\s+cited|works\s+cited|reference\s+list|参考文献"
GUIDELINE_RX = re.compile(r"guideline|guide|instruction|author[_\s-]*(?:guide|guidelines|instruction|instructions)|期刊|指南|投稿|须知|template|requirements?|call\s+for", re.I)
COMPARISON_RX = re.compile(r"prior|previous|published|preprint|thesis|related|comparison|conference|earlier|overlap|corpus|前作|对比|已发表", re.I)
MANUSCRIPT_RX = re.compile(r"manuscript|paper|article|draft|full[ _-]?text|main|稿|论文|全文", re.I)
HUMAN_METHODS_RX = re.compile(r"\b(?:we\s+(?:recruited|enrolled|interviewed|surveyed)|participants?|patients?|human\s+subjects?|volunteers?|respondents?|clinical\s+trial|admissions?|discharges?|electronic\s+health\s+records?|\bEHR\b|medical\s+records?|hospitali[sz]ed|outpatients?|inpatients?|questionnaire|interviewees|infants?|children)\b|我们(?:招募|纳入|调查)|受试者|患者|志愿者|人体试验|住院|门诊|研究对象|纳入", re.I)
ANIMAL_METHODS_RX = re.compile(X.ANIMAL_RX, re.I)
HUMAN_FALLBACK_RX = re.compile(X.HUMAN_SELF_REPORT_RX, re.I)
ORIGINAL_DATA_RX = re.compile(r"\bwe\s+(?:collected|measured|generated|recruited|enrolled|performed|conducted|analy[sz]ed|assessed|recorded|sampled|sequenced|imaged|observed|tested|compared|produced|acquired)\b|\bour\s+(?:dataset|data|samples?|measurements?|experiments?|cohort|records?|images?|survey)\b|\bdata\s+were\s+(?:collected|gathered|obtained|acquired|generated|recorded)\b|\bsamples?\s+were\s+(?:collected|obtained|prepared)\b|\b(?:experiments?|measurements?|sequencing|imaging|assays?)\s+were\s+(?:performed|conducted|made|done|carried\s+out)\b|\bquestionnaires?\b|我们(?:采集|测量|生成|开展|实验|分析|调查)|本研究(?:数据|样本|分析)|采用.{0,6}(?:问卷|访谈)", re.I)
CODE_USED_RX = re.compile(r"\bwe\s+(?:implemented|developed|wrote|created|built|coded|programmed)\b.{0,80}\b(?:code|software|algorithm|pipeline|scripts?|toolbox|package|framework)\b|\bour\s+(?:code|software|scripts?|pipeline|implementation|toolbox)\b|\b(?:custom|analysis|processing)\s+(?:scripts?|code|software|pipeline)\b|\bscripts?\s+were\s+written\b|我们(?:编写|开发|实现).{0,40}(?:代码|软件|算法|流程|工具)|自研.{0,10}(?:软件|程序|脚本)", re.I)
AI_USED_RX = re.compile(X.AI_USE_RX, re.I)
AI_SUBJECT_RX = re.compile(X.AI_SUBJECT_RX, re.I)
TRIAL_SELF_RX = re.compile(X.TRIAL_SELF_RX, re.I)
TRIAL_STRONG_RX = re.compile(r"this\s+(?:randomi[sz]ed\s+)?trial|present\s+trial|current\s+trial|our\s+trial|the\s+trial\s+was|we\s+conducted\s+a|本试验", re.I)
TRIAL_SECTION_RX = re.compile(r"abstract|摘要|method|方法|experimental|实验|design|procedure|front matter", re.I)
ETHICS_ID_RX = re.compile(r"(?:protocol|approval|ethics|IRB|IACUC|reference|ref\.?)[^.]{0,60}?(?:no\.?|number|num\.?|#|\bID\b|code|批件|编号|号)|(?:no\.?|number|#)\s*[:.]?\s*[A-Z]?\d[\w./-]*\d|\b[A-Z]{2,}[- ]?\d{2,}\b|\b[A-Z]{2,6}[-/ ]?\d{2,6}\b|\(\s*[A-Z]?\d{2,6}[-/]\d+|\b\d{3,6}/\d{2,4}\b|〔\d{4}〕第?\s*\d+\s*号|\d{4}第?\s*\d+\s*号|第\s*[A-Z]*\d+\s*号|(?:批件|批准|伦理|审批|审查)[^。；;]{0,20}?[：:]?\s*[A-Z]*\d[\d\-–/]*|\(\s*\d{4}\s*[-/]\s*\d{1,6}\s*\)", re.I)
MANIFEST_FILENAMES = {"case.json", "task.md", "task.txt"}
# Name-only skip list: filenames that essentially never hold a manuscript or a journal
# guideline in a task input directory.  Files such as author_instructions.txt are
# judged by their CONTENT, so real journal instructions under that name still work.
INSTRUCTION_NAME_RX = re.compile(
    r"^(?:readme|task|tasks|prompt|prompts|rubric|rubrics|grading|harness)(?:$|[\s_\-])|"
    r"^(?:skill|environment|system_prompt|agent_prompt|agent_instructions)$|"
    r"任务|说明(?:文档|文件)?$|使用说明|操作说明|评分标准|评审说明", re.I)
INSTRUCTION_CONTENT_RX = re.compile(
    r"\byou\s+(?:are|must|should|will|need\s+to)\b|\byour\s+task\b|\bas\s+an?\s+(?:ai|agent|assistant)\b|"
    r"/app/|/skills/|output_contract|save\s+honest\s+partial|model\s+requests\b|\bdo\s+not\s+submit\b|"
    r"你应该|你需要|请你(?:按|逐|阅读|审查|检查|根据)|请按照|任务说明|任务要求|输出格式|交付要求|"
    r"评分维度|评分点|模型请求|不得编造|不要编造|给满分", re.I)


def instruction_by_name(name: str) -> bool:
    return bool(INSTRUCTION_NAME_RX.search(Path(name).stem)) or Path(name).name.lower().startswith("readme")


def looks_like_instruction(name: str, text: str = "") -> bool:
    """True for agent/task/harness instruction documents, never for scientific prose."""
    if instruction_by_name(name):
        return True
    if not text:
        return False
    head = text[:20000]
    if INSTRUCTION_CONTENT_RX.search(text[:6000]):
        return True
    lower = head.lower()
    return ("case.json" in lower and ("result.json" in lower or "task.md" in lower or "output_contract" in lower))


def checkable_guideline_items(doc: C.Document) -> list[dict]:
    return [item for item in X.parse_guideline_items(doc) if item.get("kind") != "not_checkable_from_text"]


def spans_matching(doc: C.Document, pattern: str, include_references: bool = False) -> list[dict]:
    rx = re.compile(pattern, re.I | re.S)
    return [s for s in doc.spans if s["kind"] != "heading" and rx.search(s["text"])
            and (include_references or not re.search(REFERENCE_SECTION_RX, s["section"], re.I))]


def declaration(doc: C.Document, name: str) -> dict:
    # Declarations commonly appear after the bibliography; do not mistake that
    # end-matter position for a reference title and silently drop the statement.
    spans = spans_matching(doc, DECLARATION_PATTERNS[name], include_references=True)
    pattern = re.compile(DECLARATION_PATTERNS[name], re.I | re.S)
    heading_notes: list[str] = []
    # A statement laid out under its own heading ("Author contributions" followed by
    # the roles) is present too: the heading names it and the next sentence is its body.
    for index, span in enumerate(doc.spans[:-1]):
        if span["kind"] == "heading" and pattern.search(span["text"]):
            following = doc.spans[index + 1]
            if following["kind"] != "heading" and following["section"] == C.normalise_space(span["text"]).strip("#:：") and following["text"].strip():
                spans = spans + [following]
                heading_notes.append(f"statement located under the heading '{C.normalise_space(span['text'])}'")
    return {"reported": bool(spans), "evidence": [doc.evidence(s) for s in spans[:3]],
            "all_quotes": [s["text"] for s in spans[:40]], "heading_evidence": heading_notes,
            "search_scope": {"manuscript_sha256": doc.sha256, "sentences": len(doc.spans),
                             "pattern": DECLARATION_PATTERNS[name]}}


def full_manuscript_heuristic(doc: C.Document) -> tuple[bool, str | None]:
    headings = [s for s in doc.spans if s["kind"] == "heading"]
    methods_heading = any(re.search(r"method|方法|experimental|实验|material|材料|procedure|study\s+design|设计", s["text"], re.I) for s in headings)
    chars = len(doc.text)
    if chars < 800:
        return False, "fewer than 800 characters of text were supplied"
    if methods_heading or len(headings) >= 2 or chars >= 2500:
        return True, None
    return False, "no Methods heading and fewer than two headings in a short text"


def _methods_spans(doc: C.Document) -> list[dict]:
    return [s for s in doc.spans if re.search(r"method|方法|experimental|experiment|实验|procedure|procedures|material|材料|study\s+design|study\s+population|设计|设备|试剂", s["section"], re.I)
            and s["kind"] != "heading"]


def _subject_mode(case: dict, doc: C.Document) -> tuple[str, list[dict]]:
    structured = case.get("subjects") or case.get("study_subjects")
    if isinstance(structured, str) and structured.strip():
        return structured.lower(), spans_matching(doc, r"human|participant|patient|animal|mice|mouse|rat|受试|患者|动物|小鼠|大鼠")[:2]
    methods = _methods_spans(doc)
    human = [s for s in methods if HUMAN_METHODS_RX.search(s["text"])]
    animal = [s for s in methods if ANIMAL_METHODS_RX.search(s["text"])]
    if human:
        return "human", human[:2]
    if animal:
        return "animal", animal[:2]
    # No Methods-like section was recognised (or it names no subject): fall back to
    # self-report phrases anywhere outside the bibliography.
    body = [s for s in doc.spans if s["kind"] != "heading" and not re.search(REFERENCE_SECTION_RX, s["section"], re.I)]
    human = [s for s in body if HUMAN_FALLBACK_RX.search(s["text"])]
    if human:
        return "human", human[:2]
    animal = [s for s in body if ANIMAL_METHODS_RX.search(s["text"])]
    if animal:
        return "animal", animal[:2]
    return "none_detected", []


def _original_data(doc: C.Document) -> tuple[bool, list[dict]]:
    spans = spans_matching(doc, ORIGINAL_DATA_RX.pattern)
    return bool(spans), spans[:2]


def _code_used(doc: C.Document) -> tuple[bool, list[dict]]:
    spans = spans_matching(doc, CODE_USED_RX.pattern)
    return bool(spans), spans[:2]


def _ai_used(doc: C.Document) -> tuple[bool, list[dict]]:
    spans = [s for s in spans_matching(doc, AI_USED_RX.pattern, include_references=True) if not AI_SUBJECT_RX.search(s["text"])]
    return bool(spans), spans[:2]


def _trial_self_report(doc: C.Document) -> tuple[bool, list[dict]]:
    spans = []
    for span in doc.spans:
        if span["kind"] == "heading" or re.search(REFERENCE_SECTION_RX, span["section"], re.I):
            continue
        if TRIAL_SELF_RX.search(span["text"]) and (TRIAL_SECTION_RX.search(span["section"]) or TRIAL_STRONG_RX.search(span["text"])):
            spans.append(span)
    return bool(spans), spans[:2]


def absence_finding(rule: str, category: str, severity: str, doc: C.Document,
                    triggers: list[dict], basis: str, fix: str, facet: str,
                    guideline: dict | None = None) -> dict:
    nearest = triggers[0] if triggers else next((s for s in reversed(doc.spans)
                                                if s["kind"] != "heading" and not re.search(REFERENCE_SECTION_RX, s["section"], re.I)),
                                               doc.spans[0] if doc.spans else None)
    evidence = doc.evidence(nearest) if nearest else None
    finding = {"rule": rule, "category": category, "severity": severity, "facet": facet,
               "kind": "reporting_gap", "verdict": "not_reported_not_misconduct",
               "location": (f"whole supplied manuscript sha256:{doc.sha256[:12]}; nearest: {doc.locator(nearest)}" if nearest else None),
               "excerpt": nearest["text"] if nearest else None, "trigger_evidence": [doc.evidence(s) for s in triggers],
               "search_scope": {"manuscript_sha256": doc.sha256, "sentences": len(doc.spans), "references_excluded": True},
               "evidence_at_nearest_location": evidence, "basis": basis, "fix": fix}
    if guideline:
        finding["guideline"] = guideline
    return finding


def _author_name(value: Any) -> str:
    if isinstance(value, str):
        return C.normalise_space(value).casefold()
    if isinstance(value, dict):
        name = value.get("name") or " ".join(str(value.get(k) or "") for k in ("given", "family"))
        return C.normalise_space(name).casefold()
    return ""


def authorship_checks(case: dict, doc: C.Document, declarations: dict) -> list[dict]:
    findings = []
    authors = case.get("authors") or case.get("author_list") or []
    contributions = case.get("author_contributions") or case.get("contributions") or {}
    names = {_author_name(a) for a in authors if _author_name(a)} if isinstance(authors, list) else set()
    contributed = set()
    if isinstance(contributions, dict):
        contributed = {_author_name(k) for k in contributions if _author_name(k)}
    elif isinstance(contributions, list):
        contributed = {_author_name(x.get("author") or x.get("name")) for x in contributions
                       if isinstance(x, dict) and _author_name(x.get("author") or x.get("name"))}
    if names and contributed:
        for name in sorted(names - contributed):
            findings.append(absence_finding("compliance.author_contribution_not_mapped", "署名与贡献", "medium", doc, [],
                                            f"Structured author '{name}' has no corresponding contribution record; this is a mapping gap, not a guest-authorship verdict.",
                                            "Add that author's actual CRediT roles or correct the author/contributor identifier.", "authorship"))
        for name in sorted(contributed - names):
            findings.append(absence_finding("compliance.contributor_not_in_author_list", "署名与贡献", "medium", doc, [],
                                            f"Contributor '{name}' is absent from the supplied author list; identity needs reconciliation.",
                                            "Reconcile the contributor identifier with the author list; do not infer gift or ghost authorship automatically.", "authorship"))
    return findings


def _comparison_documents(case: dict, extra_records: list[dict] | None = None) -> list[dict]:
    records = []
    for key in ("comparison_corpus", "related_publications", "prior_publications", "published_versions"):
        value = case.get(key)
        entries = value.values() if isinstance(value, dict) else value
        if isinstance(entries, (list, tuple)):
            for pos, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    continue
                text = next((entry.get(k) for k in ("text", "full_text", "abstract", "content")
                             if isinstance(entry.get(k), str) and entry.get(k).strip()), None)
                if text:
                    records.append({**entry, "name": str(entry.get("name") or entry.get("title") or f"comparison-{pos+1}"),
                                    "text": text, "sha256": C.sha256_text(text)})
    for record in extra_records or []:
        if isinstance(record, dict) and isinstance(record.get("text"), str) and record["text"].strip():
            records.append({"name": str(record.get("name") or "comparison-material"), "title": record.get("name"),
                            "text": record["text"], "sha256": C.sha256_text(record["text"]), "source": record.get("path")})
    return records


def word_shingles(text: str, size: int = 12) -> dict[tuple[str, ...], int]:
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)?", text)]
    return {tuple(words[i:i+size]): i for i in range(max(0, len(words)-size+1))}


def reuse_checks(case: dict, doc: C.Document, extra_records: list[dict] | None = None) -> tuple[list[dict], list[dict], list[str]]:
    comparisons = _comparison_documents(case, extra_records)
    findings, checks, passed = [], [], []
    for source in comparisons:
        other = C.Document(source["text"], source["name"])
        for span in doc.spans:
            if span["kind"] == "heading" or re.search(REFERENCE_SECTION_RX, span["section"], re.I):
                continue
            shingles = word_shingles(span["text"])
            if not shingles:
                continue
            best = None
            common = []
            for candidate in other.spans:
                shared = list(set(shingles) & set(word_shingles(candidate["text"])))
                if len(shared) > len(common):
                    best, common = candidate, shared
            if not best or not common:
                continue
            following = doc.text[span["end"]:span["end"] + 24]
            attributed = bool(re.search(r"\[[0-9,; \-–]+\]|\([^)]*(?:19|20)\d{2}[^)]*\)|[\"“”]", span["text"])
                              or re.match(r"\s*(?:\[[0-9,; \-–]+\]|\([^)]*(?:19|20)\d{2}[^)]*\))", following))
            check = {"source": source["name"], "manuscript_quote": span["text"], "manuscript_locator": doc.locator(span),
                     "comparison_quote": best["text"], "comparison_locator": other.locator(best),
                     "shared_12word_shingles": len(common), "attributed_or_quoted": attributed,
                     "verdict": "attributed_overlap" if attributed else "possible_unattributed_text_reuse"}
            checks.append(check)
            if attributed:
                passed.append("attributed_text_overlap:" + span["id"])
            else:
                findings.append({"rule": "integrity.possible_unattributed_text_reuse", "category": "学术诚信/文本复用",
                                 "severity": "medium", "facet": "text_reuse", "kind": "integrity_signal",
                                 "verdict": "possible_reuse_not_plagiarism_verdict", "location": doc.locator(span),
                                 "excerpt": span["text"], "evidence_quote": best["text"],
                                 "evidence_locator": source["name"] + ": " + other.locator(best),
                                 "basis": f"At least one exact 12-word sequence is shared with the supplied comparison document ({len(common)} shingles); quotation/attribution was not detected in the manuscript sentence.",
                                 "fix": "Check the comparison source. Quote and cite legitimate reuse, rewrite in original wording with attribution, or document why the overlap is standard wording; do not label intent automatically."})
    return findings, checks, passed


def duplicate_publication_checks(case: dict, doc: C.Document, extra_records: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    findings, checks = [], []
    title = str(case.get("title") or case.get("manuscript_title") or "")
    if not title:
        title = next((line.strip() for line in doc.text.splitlines() if line.strip()), "")
        if len(title) > 240:
            title = next((s["text"] for s in doc.spans if s["kind"] == "heading"), "")
    disclosed = bool(case.get("related_publication_disclosed") or case.get("duplicate_publication_disclosed"))
    for source in _comparison_documents(case, extra_records):
        other_title = str(source.get("title") or source.get("name") or "")
        title_score = C.f1(title, other_title) if title and other_title else 0.0
        manuscript_abstract = " ".join(s["text"] for s in doc.section_spans(r"abstract|摘要"))
        other_abstract = str(source.get("abstract") or source.get("text") or "")
        text_score = C.f1(manuscript_abstract, other_abstract) if manuscript_abstract and other_abstract else 0.0
        check = {"comparison": source["name"], "title_similarity": round(title_score, 4),
                 "abstract_similarity": round(text_score, 4), "disclosed": disclosed,
                 "status": "undetermined"}
        if (title_score >= 0.78 or text_score >= 0.68) and not disclosed:
            check["status"] = "possible_redundant_publication"
            findings.append({"rule": "integrity.possible_redundant_publication", "category": "重复发表", "severity": "high",
                             "facet": "duplicate_publication", "kind": "integrity_signal",
                             "verdict": "possible_overlap_not_redundancy_verdict", "location": "title/abstract",
                             "excerpt": manuscript_abstract[:600] or title, "evidence_quote": other_abstract[:600] or other_title,
                             "evidence_locator": source["name"],
                             "basis": f"High title/abstract overlap with supplied prior publication (title={title_score:.2f}, abstract={text_score:.2f}) and no disclosure flag.",
                             "fix": "Compare hypotheses, datasets and results across both versions; disclose and cite related publications and explain the distinct contribution before determining redundancy."})
        elif disclosed:
            check["status"] = "disclosed_for_human_review"
    return findings, checks


def image_integrity_checks(case: dict, doc: C.Document) -> list[dict]:
    images = case.get("images") or case.get("figures") or []
    if not isinstance(images, list):
        return []
    by_hash: dict[str, list[dict]] = {}
    for pos, image in enumerate(images):
        if not isinstance(image, dict):
            continue
        digest = str(image.get("sha256") or image.get("hash") or "").lower()
        if digest:
            by_hash.setdefault(digest, []).append({**image, "_pos": pos})
    findings = []
    for digest, entries in sorted(by_hash.items()):
        if len(entries) < 2:
            continue
        undeclared = [x for x in entries if not (x.get("reuse_declared") or x.get("declared_reuse") or x.get("same_image_disclosed"))]
        if len(undeclared) < 2:
            continue
        ids = [str(x.get("id") or x.get("name") or x["_pos"] + 1) for x in undeclared]
        findings.append({"rule": "integrity.identical_image_reuse_undeclared", "category": "图像与数据诚信", "severity": "high",
                         "facet": "data_image_integrity", "kind": "integrity_signal", "verdict": "requires_investigation_not_falsification_verdict",
                         "location": ", ".join(ids), "excerpt": f"identical supplied image hash {digest}",
                         "basis": "Distinct supplied figure records have byte-identical hashes and no reuse disclosure. Legitimate reuse remains possible.",
                         "fix": "Inspect the original images and captions; disclose legitimate reuse or replace incorrect panels. Do not infer manipulation from the hash alone."})
    return findings


def structured_citation_checks(case: dict) -> tuple[list[dict], list[str]]:
    """Retraction flags carried by structured reference records supplied with the case."""
    findings, passed = [], []
    refs = case.get("references")
    if isinstance(refs, list):
        for pos, ref in enumerate(refs):
            if isinstance(ref, dict) and ref.get("retracted"):
                findings.append({"rule": "compliance.retracted_source_used", "category": "引用规范", "severity": "high",
                                 "facet": "citation_integrity", "kind": "verified_metadata_signal", "verdict": "retracted_source_recorded",
                                 "location": str(ref.get("locator") or ref.get("key") or pos + 1),
                                 "excerpt": str(ref.get("raw") or ref.get("title") or ref.get("key") or "reference entry"),
                                 "evidence_quote": str(ref.get("retraction_notice") or "supplied reference record marks this source retracted"),
                                 "evidence_locator": str(ref.get("source") or "case.references"),
                                 "basis": str(ref.get("retraction_notice") or "The supplied reference record explicitly marks this source retracted."),
                                 "fix": "Read the retraction notice, remove reliance on the retracted claim or explicitly discuss why it is cited as retracted."})
            elif isinstance(ref, dict):
                passed.append("reference_screened:" + str(ref.get("key") or pos + 1))
    return findings, passed


def privacy_checks(doc: C.Document) -> list[dict]:
    findings = []
    sensitive = spans_matching(doc, r"\b(?:MRN|medical\s+record\s+number|patient\s+ID|social\s+security\s+number|passport\s+number)\s*[:=#-]?\s*[A-Z0-9-]{4,}\b|(?:身份证号|病历号|住院号|电话号码)\s*[:：]?\s*[0-9Xx-]{5,}", include_references=True)
    for span in sensitive:
        if re.search(r"author|correspondence|affiliation", span["section"], re.I):
            continue
        findings.append({"rule": "privacy.direct_identifier_exposed", "category": "隐私与数据合规", "severity": "high",
                         "facet": "privacy", "kind": "verified_text_signal", "verdict": "identifier_pattern_present",
                         "location": doc.locator(span), "excerpt": span["text"],
                         "basis": "A direct-identifier label and value occur in the supplied scientific text.",
                         "fix": "Remove or pseudonymise the identifier, verify that re-identification risk is controlled, and document the applicable authorisation/ethics basis."})
    return findings


def copyright_checks(doc: C.Document) -> list[dict]:
    findings = []
    third_party = spans_matching(doc, r"\b(?:reproduced|adapted|republished|taken)\s+from\b|转载自|改编自|复制自", include_references=True)
    permission = spans_matching(doc, r"\b(?:with\s+permission|permission\s+(?:was\s+)?obtained|licensed\s+under|CC\s*BY|Creative\s+Commons|copyright\s+permission)\b|已获得授权|许可协议|知识共享|版权许可", include_references=True)
    for span in third_party:
        # PDF sentence splitting often separates 'et al.' from the licence sentence;
        # same-paragraph or immediately following permission text belongs to the item.
        if any(p["start"] == span["start"] or (p["paragraph"] == span["paragraph"] and abs(p["start"] - span["end"]) < 400) for p in permission):
            continue
        nearby = doc.text[span["start"]:min(len(doc.text), span["end"] + 400)]
        if re.search(r"with\s+permission|permission\s+(?:was\s+)?obtained|licensed\s+under|CC\s*BY|已获得授权|许可协议", nearby, re.I):
            continue
        if permission and any(re.search(r"all\s+(?:figures|tables)|所有(?:图|表)|throughout", p["text"], re.I) for p in permission):
            continue
        findings.append({"rule": "copyright.reuse_permission_not_reported", "category": "版权与许可", "severity": "medium",
                         "facet": "copyright_license", "kind": "reporting_gap", "verdict": "permission_not_reported_not_infringement_verdict",
                         "location": doc.locator(span), "excerpt": span["text"],
                         "basis": "Third-party reuse is stated, but no item-specific permission/licence statement was located in the supplied text.",
                         "fix": "Add the source, licence/permission identifier and required attribution, or replace the material; verify licence compatibility rather than assuming infringement."})
    return findings


def guideline_requirements(case: dict) -> tuple[list[dict], dict]:
    value = case.get("journal_requirements") or case.get("author_guidelines") or case.get("target_guidelines")
    if isinstance(value, dict):
        return [value], {"version": value.get("version") or value.get("date"),
                         "locator": value.get("url") or value.get("locator") or value.get("source")}
    if isinstance(value, list):
        records = [x for x in value if isinstance(x, dict)]
        return records, {"version": next((x.get("version") or x.get("date") for x in records if x.get("version") or x.get("date")), None),
                         "locator": next((x.get("url") or x.get("locator") or x.get("source") for x in records if x.get("url") or x.get("locator") or x.get("source")), None)}
    return [], {}


def guideline_checks(case: dict, doc: C.Document, declarations: dict) -> tuple[list[dict], list[dict], list[str]]:
    records, provenance = guideline_requirements(case)
    findings, checks, pending = [], [], []
    if records and not provenance.get("version"):
        pending.append("Supplied journal guideline has no version/date; requirement conclusions apply only to the supplied text snapshot.")
    for record in records:
        required_sections = record.get("required_sections") or record.get("sections") or []
        if isinstance(required_sections, list):
            for section in required_sections:
                name = str(section)
                found = any(name.casefold() in str(s["section"]).casefold() for s in doc.spans if s["kind"] == "heading")
                checks.append({"requirement": "section", "name": name, "status": "present" if found else "missing",
                               "guideline": provenance})
                if not found:
                    findings.append(absence_finding("journal.required_section_missing", "投稿要求", "medium", doc, [],
                                                    f"Required section '{name}' was not located among supplied headings; requirement={provenance}.",
                                                    f"Add a clearly labelled '{name}' section or document an applicable guideline exception.", "journal_requirements", provenance))
        required_declarations = record.get("required_declarations") or []
        if isinstance(required_declarations, list):
            for req in required_declarations:
                key = str(req)
                canonical = {"coi": "conflicts_of_interest", "competing_interests": "conflicts_of_interest",
                             "ethics": "ethics_approval", "consent": "informed_consent",
                             "data": "data_availability", "code": "code_availability",
                             "author_contributions": "authorship", "ai": "ai_use_disclosure",
                             "funding": "funding", "trial_registration": "trial_registration"}.get(key, key)
                reported = declarations.get(canonical, {}).get("reported", False)
                checks.append({"requirement": "declaration", "name": key, "status": "present" if reported else "missing",
                               "guideline": provenance})
                if not reported:
                    findings.append(absence_finding("journal.required_declaration_missing", "投稿要求", "medium", doc, [],
                                                    f"The supplied guideline explicitly requires '{key}', but its declaration was not located; requirement={provenance}.",
                                                    f"Add an honest '{key}' declaration, including not-applicable reasoning where permitted.", "journal_requirements", provenance))
        try:
            limit = int(record.get("word_limit")) if record.get("word_limit") is not None else None
        except (TypeError, ValueError):
            limit = None
            pending.append("Journal word_limit was not a readable integer and was not enforced.")
        if limit is not None:
            body = " ".join(s["text"] for s in doc.spans if not re.search(REFERENCE_SECTION_RX, s["section"], re.I))
            words = len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)?|[\u3400-\u9fff]", body))
            checks.append({"requirement": "word_limit", "limit": limit, "observed": words,
                           "status": "exceeded" if words > limit else "within_limit", "guideline": provenance})
            if words > limit:
                nearest = doc.spans[0] if doc.spans else None
                findings.append({"rule": "journal.word_limit_exceeded", "category": "投稿要求", "severity": "medium",
                                 "facet": "journal_requirements", "kind": "guideline_mismatch", "verdict": "verified_requirement_mismatch",
                                 "location": doc.locator(nearest) if nearest else "whole manuscript", "excerpt": f"observed {words} words/CJK characters; supplied limit {limit}",
                                 "basis": f"Deterministic count exceeds supplied guideline limit; guideline={provenance}.",
                                 "fix": "Reduce the counted manuscript text to the guideline limit or document an applicable exception.", "guideline": provenance})
    return findings, checks, pending


def _sibling_paths(base: Path) -> list[Path]:
    """Only files directly next to case.json (subdirectories belong to case.json paths)."""
    return [p for p in sorted(base.iterdir(), key=lambda p: p.name) if p.is_file()]


def _discover_materials(case_path: str | Path, records: list[dict], errors: list[str],
                        notes: list[str] | None = None) -> tuple[list[dict], str | None]:
    """Use text/PDF files that sit next to case.json conservatively.

    - case.json / task.md and instruction/readme/task-note documents are never manuscripts
      or journal guidelines; they are recorded only as notes (never as pending errors);
    - an auto-discovered guideline must yield >=2 concrete checkable requirements;
    - when case.json names no manuscript, only non-guideline/non-comparison files compete
      for the manuscript role; when it does name materials, only guidelines and
      comparison corpora are added on top.
    """
    base = Path(case_path).resolve().parent
    sink = notes if notes is not None else []
    if not base.is_dir():
        return records, None
    known = {str(Path(r["path"]).resolve()) for r in records if r.get("path")}
    seen_hashes = {r.get("sha256") for r in records if r.get("sha256")}
    found: list[dict] = []
    for path in _sibling_paths(base):
        label = str(path.relative_to(base)).replace("\\", "/")
        if not path.is_file() or path.name.lower() in MANIFEST_FILENAMES:
            continue
        if path.suffix.lower() not in {".pdf", ".txt", ".md", ".markdown"} or str(path.resolve()) in known:
            continue
        if instruction_by_name(path.name):
            sink.append(f"skipped non-manuscript instruction file '{label}' (filename)")
            continue
        text, error = C.read_text_file(path)
        if error or not (isinstance(text, str) and text.strip()):
            if MANUSCRIPT_RX.search(path.name) or GUIDELINE_RX.search(path.name):
                errors.append(error or f"{path} contains no extractable text")
            else:
                sink.append(f"skipped unreadable sibling file '{label}': {error or 'no extractable text'}")
            continue
        if looks_like_instruction(path.name, text):
            sink.append(f"skipped non-manuscript instruction file '{label}' (content)")
            continue
        if C.sha256_text(text) in seen_hashes:
            continue
        role = "manuscript_candidate"
        origin = None
        if GUIDELINE_RX.search(path.name):
            guideline_doc = C.Document(text, path.name)
            if len(checkable_guideline_items(guideline_doc)) >= 2:
                role, origin = "guideline", "name_inferred"
        elif COMPARISON_RX.search(path.name) and not MANUSCRIPT_RX.search(path.name):
            role = "comparison_corpus"
        record = {"name": path.name, "role": role, "path": str(path), "text": text,
                  "sha256": C.sha256_text(text), "chars": len(text), "discovered": True}
        if origin:
            record["guideline_origin"] = origin
        found.append(record)
    note = None
    if not records:
        candidates = [r for r in found if r["role"] == "manuscript_candidate"]
        if candidates:
            manuscripts = [r for r in candidates if MANUSCRIPT_RX.search(r["name"])]
            primary = (manuscripts or sorted(candidates, key=lambda r: -r["chars"]))[0]
            primary["role"] = "manuscript"
            rest = []
            for r in found:
                if r is primary:
                    continue
                if r["role"] == "manuscript_candidate":
                    r["role"] = "supplied_material"
                rest.append(r)
            records = [primary] + rest
            note = "case.json referenced no material; text/PDF files found next to it were used (see sources[].path)."
        elif found:
            sink.append("auto-discovery found guideline/comparison files only and no manuscript; none was promoted to manuscript")
    else:
        extra = [r for r in found if r["role"] in {"guideline", "comparison_corpus"}]
        records = records + extra
    return records, note


def _is_guideline_role(record: dict) -> bool:
    role = str(record.get("role") or "").lower()
    return role == "guideline" or "guideline" in role or role in {"author_guidelines", "target_guidelines", "journal_requirements"}


def _ensure_primary_manuscript(records: list[dict]) -> bool:
    """Make a non-guideline, non-comparison record first with role 'manuscript'.

    Handles case.json materials lists that put the guideline before the manuscript or
    use roles such as 'author_guidelines' and 'main_text'.  Returns False when no
    manuscript candidate exists at all.
    """
    pool = [r for r in records if not _is_guideline_role(r) and str(r.get("role") or "").lower() != "comparison_corpus"]
    if not pool:
        return False

    def score(item: tuple[int, dict]) -> tuple[int, int]:
        pos, record = item
        role = str(record.get("role") or "").lower()
        explicit = role in {"manuscript", "paper", "article", "main", "main_text", "full_text", "primary"}
        return (3 if explicit else (2 if MANUSCRIPT_RX.search(str(record.get("name") or "")) else 1), -pos)

    primary = max(enumerate(pool), key=score)[1]
    primary["role"] = "manuscript"
    records.remove(primary)
    records.insert(0, primary)
    return True


def _assign_roles(records: list[dict]) -> list[dict]:
    """Give role-less secondary materials roles from their roles/names so they can be used."""
    for record in records[1:]:
        role = str(record.get("role") or "")
        name = f"{record.get('name') or ''} {role} {record.get('kind') or ''}"
        if role.lower() == "manuscript":
            continue
        if _is_guideline_role(record):
            record["role"] = "guideline"
            record.setdefault("guideline_origin", "explicit_role")
            continue
        if role.lower() in {"comparison_corpus", "comparison", "related_publication", "prior_publication"}:
            record["role"] = "comparison_corpus"
            continue
        if record.get("discovered"):
            continue
        if GUIDELINE_RX.search(name):
            record["role"] = "guideline"
            record["guideline_origin"] = "name_inferred"
        elif COMPARISON_RX.search(name):
            record["role"] = "comparison_corpus"
    return records


def audit(case: dict, materials: list[dict], material_errors: list[str], options: dict | None = None) -> dict:
    """Run every applicable rule on the supplied manuscript and assemble the result."""
    options = options or {}
    primary = materials[0]
    doc = C.Document(primary["text"], primary["name"])
    secondary = materials[1:]
    declarations = {name: declaration(doc, name) for name in DECLARATION_PATTERNS}
    findings: list[dict] = []
    passed: list[str] = []
    pending: list[str] = list(material_errors)
    full_manuscript, why_not_full = full_manuscript_heuristic(doc)
    subject_mode, subject_spans = _subject_mode(case, doc)
    data_used, data_spans = _original_data(doc)
    code_used, code_spans = _code_used(doc)
    ai_used, ai_spans = _ai_used(doc)
    trial_self, trial_spans = _trial_self_report(doc)
    registration_reported = declarations["trial_registration"]["reported"]
    ethics_reported = declarations["ethics_approval"]["reported"]
    # The sentence splitter cuts at abbreviations such as "No." / "et al.", so the
    # approval identifier often lands in the next span; search a small window after
    # each ethics statement instead of the isolated sentence.
    ethics_spans = spans_matching(doc, DECLARATION_PATTERNS["ethics_approval"], include_references=True)
    ethics_text = " ".join(doc.text[s["start"]:s["end"] + 80] for s in ethics_spans[:20])

    if full_manuscript and not declarations["conflicts_of_interest"]["reported"]:
        findings.append(absence_finding("compliance.coi_not_reported", "利益冲突", "medium", doc, [],
                                        "No conflict/competing-interest declaration was located in the complete supplied manuscript. This does not establish an undisclosed conflict.",
                                        "Add an explicit conflict-of-interest declaration (including 'none declared' when true), following the target guideline.", "conflicts_of_interest"))
    if subject_mode not in {"none_detected", "none", "not_applicable", "n/a", "无"}:
        if not ethics_reported:
            findings.append(absence_finding("compliance.ethics_approval_not_reported", "伦理审查", "high", doc, subject_spans,
                                            f"The methods indicate {subject_mode} subjects, but no ethics approval/review statement was located. Approval status remains undetermined.",
                                            "Supply the committee, approval/waiver status and protocol identifier, or mark the facet not applicable with a sourced justification.", "ethics_approval"))
        elif not ETHICS_ID_RX.search(ethics_text):
            first = declarations["ethics_approval"]["evidence"][0]
            findings.append({"rule": "compliance.ethics_identifier_not_reported", "category": "伦理审查", "severity": "medium",
                             "facet": "ethics_approval", "kind": "reporting_gap", "verdict": "identifier_not_reported",
                             "location": first["locator"], "excerpt": first["quote"],
                             "basis": "An ethics statement exists but no protocol/approval identifier was detected; validity is not denied.",
                             "fix": "Add the protocol/approval or waiver identifier and committee scope, or explain why no identifier was issued."})
        if subject_mode == "human" and not declarations["informed_consent"]["reported"]:
            findings.append(absence_finding("compliance.informed_consent_not_reported", "伦理审查/知情同意", "high", doc, subject_spans,
                                            "Human-subject methods were found but no informed-consent or consent-waiver statement was located.",
                                            "Report consent acquisition or the ethics-approved waiver and its scope; do not infer that consent was absent.", "informed_consent"))
    if data_used and not declarations["data_availability"]["reported"]:
        findings.append(absence_finding("compliance.data_availability_not_reported", "数据可用性", "medium", doc, data_spans,
                                        "Original data generation/collection is described but no data-availability statement was located.",
                                        "Add a repository/accession or a specific lawful/ethical access restriction and contact route; do not invent a URL.", "data_availability"))
    if code_used and not declarations["code_availability"]["reported"]:
        findings.append(absence_finding("compliance.code_availability_not_reported", "代码可用性", "medium", doc, code_spans,
                                        "Study code/software development is described but no code-availability statement was located.",
                                        "Provide the exact repository/version or an honest availability restriction; cite a versioned archive when possible.", "code_availability"))
    if ai_used and not declarations["ai_use_disclosure"]["reported"]:
        findings.append(absence_finding("compliance.ai_use_disclosure_not_reported", "AI 使用披露", "medium", doc, ai_spans,
                                        "AI-assisted manuscript/analysis work is stated, but no disclosure naming the tool, the task and the authors' review/responsibility was located. This is a reporting gap, not proof of undisclosed use.",
                                        "Name the tool/version, task, extent and human verification in an AI-use statement, following the supplied target policy.", "ai_use_disclosure"))
    if full_manuscript and not declarations["funding"]["reported"]:
        advisory = absence_finding("compliance.funding_not_reported", "基金与资助", "low", doc, [],
                                   "No funding/financial-support statement was located in the supplied manuscript. Many journals require one even when no specific grant was received; this is advisory, not a violation.",
                                   "Add a funding statement naming the grant numbers, or state explicitly that no specific funding was received.", "funding")
        advisory["kind"], advisory["verdict"] = "suggestion", "funding_statement_not_located_advisory"
        findings.append(advisory)
    if trial_self and not registration_reported:
        registration = absence_finding("compliance.trial_registration_not_reported", "试验注册", "medium", doc, trial_spans,
                                       "The manuscript describes a clinical/randomised trial, but no trial registration number or registry statement was located. Ethics approval does not substitute for prospective registration.",
                                       "Add the registry name and registration number (commonly at the end of the abstract and in the Methods), or explain the exception.", "trial_registration")
        registration["verdict"] = "registration_not_reported"
        findings.append(registration)

    findings.extend(authorship_checks(case, doc, declarations))
    findings.extend(image_integrity_checks(case, doc))
    findings.extend(privacy_checks(doc))
    findings.extend(copyright_checks(doc))
    citation_findings, citation_passed = structured_citation_checks(case)
    findings.extend(citation_findings)
    passed.extend(citation_passed)
    comparison_records = [m for m in secondary if str(m.get("role")) == "comparison_corpus"]
    reuse_findings, reuse_results, reuse_passed = reuse_checks(case, doc, comparison_records)
    findings.extend(reuse_findings)
    passed.extend(reuse_passed)
    duplicate_findings, duplicate_results = duplicate_publication_checks(case, doc, comparison_records)
    findings.extend(duplicate_findings)
    guideline_findings, guideline_results, guideline_pending = guideline_checks(case, doc, declarations)
    findings.extend(guideline_findings)
    pending.extend(guideline_pending)

    # --- citation/reference reconciliation (conservative) ----------------------
    registry = options.get("registry") if options.get("registry") is not None else (
        case.get("doi_registry") or case.get("metadata_registry") or case.get("reference_metadata"))
    run_notes = list(options.get("run_notes") or [])
    reconciliation = X.reconcile_references(doc, _registry_list(registry))
    findings.extend(reconciliation["findings"])
    pending.extend(reconciliation["pending"])
    entry_count = reconciliation["reference_list"]["entries"] or None

    # --- guideline text supplied as a material ----------------------------------
    # Auto-discovered or name-inferred guidelines must not look like task/agent
    # instructions and must parse into >=2 concrete checkable requirement items.
    # Guidelines explicitly labelled role=guideline in case.json keep their role.
    discovered_docs = []
    for material in secondary:
        if str(material.get("role")) != "guideline":
            continue
        if Path(str(material.get("name") or "")).name.lower() in MANIFEST_FILENAMES:
            material["role"] = "discovered_material"
            continue
        candidate = C.Document(material["text"], str(material["name"]))
        if material.get("guideline_origin") != "explicit_role":
            if looks_like_instruction(str(material.get("name") or ""), material["text"]) or len(checkable_guideline_items(candidate)) < 2:
                material["role"] = "discovered_material"
                continue
        discovered_docs.append(candidate)
    guideline_docs = list(options.get("guideline_docs") or []) + discovered_docs
    text_checks: list[dict] = []
    for gdoc in guideline_docs:
        provenance = X.guideline_provenance(case, gdoc)
        if not provenance.get("version"):
            pending.append(f"Supplied guideline '{gdoc.name}' carries no version/date; requirement conclusions apply only to the supplied text snapshot.")
        items = X.parse_guideline_items(gdoc)
        g_findings, g_checks, g_pending = X.check_guideline_items(items, doc, declarations, registration_reported, provenance, entry_count,
                                                                   trial_described=trial_self, style_markers=reconciliation.get("style_markers"))
        findings.extend(g_findings)
        pending.extend(g_pending)
        text_checks.extend(dict(check, guideline_document=gdoc.name) for check in g_checks)

    # A declaration that the supplied guideline explicitly requires is reported once, with
    # the guideline quote as its basis; the general absence finding gives way to it.
    required_facets = {f.get("required_facet") for f in findings if f["rule"] == "journal.required_declaration_missing"} - {None}
    if required_facets:
        general = {"conflicts_of_interest": "compliance.coi_not_reported", "ethics_approval": "compliance.ethics_approval_not_reported",
                   "informed_consent": "compliance.informed_consent_not_reported", "data_availability": "compliance.data_availability_not_reported",
                   "code_availability": "compliance.code_availability_not_reported", "ai_use_disclosure": "compliance.ai_use_disclosure_not_reported",
                   "funding": "compliance.funding_not_reported", "trial_registration": "compliance.trial_registration_not_reported"}
        superseded = [f for f in findings if general.get(f.get("facet")) == f["rule"] and f.get("facet") in required_facets]
        if superseded:
            findings = [f for f in findings if f not in superseded]
            for f in findings:
                if f["rule"] == "journal.required_declaration_missing" and f.get("required_facet") in {x["facet"] for x in superseded}:
                    f["supersedes"] = sorted({x["rule"] for x in superseded})
                    f["also_facets"] = sorted({x["facet"] for x in superseded})

    # --- abstract figure consistency: pending only ------------------------------
    consistency = X.abstract_figure_consistency(doc)
    for miss in consistency["missing"]:
        pending.append(f"Abstract figure '{miss['figure']}' ({miss['abstract_locator']}) was not found elsewhere in the manuscript; confirm that abstract and body report the same value.")

    # --- coverage matrix --------------------------------------------------------
    comparisons = bool(_comparison_documents(case, comparison_records))
    coverage: dict[str, dict] = {facet: {"status": "problem" if any(facet in _facets_of(f) for f in findings) else "checked",
                                         "finding_ids": [], "evidence": []} for facet in FACETS}
    coverage["text_reuse"].update({"status": "problem" if reuse_findings else ("checked" if comparisons else "not_checked"),
                                   "reason": None if comparisons else "no supplied comparison corpus; plagiarism cannot be determined"})
    coverage["duplicate_publication"].update({"status": "problem" if duplicate_findings else ("checked" if comparisons else "not_checked"),
                                              "reason": None if comparisons else "no supplied prior-publication corpus"})
    if not (case.get("images") or case.get("figures") or case.get("data_integrity")):
        coverage["data_image_integrity"].update({"status": "not_checked", "reason": "no original image/data integrity evidence supplied; fabrication/falsification cannot be inferred from prose"})
    if subject_mode in {"none_detected", "none", "not_applicable", "n/a", "无"}:
        coverage["ethics_approval"].update({"status": "not_applicable", "reason": "not applicable: no human/animal subject methods detected in supplied text"})
        coverage["informed_consent"].update({"status": "not_applicable", "reason": "not applicable: no human-subject methods detected"})
    if not data_used:
        coverage["data_availability"].update({"status": "not_applicable", "reason": "not applicable: no original data generation detected"})
    if not code_used:
        coverage["code_availability"].update({"status": "not_applicable", "reason": "not applicable: no study code development detected"})
    if not ai_used:
        coverage["ai_use_disclosure"].update({"status": "not_applicable_unless_policy_requires", "reason": "not applicable unless the target policy requires it: no AI-assisted manuscript/analysis use detected; AI as research subject alone is not use"})
    if not full_manuscript:
        for facet in ("conflicts_of_interest", "funding"):
            coverage[facet].update({"status": "not_checked", "reason": f"full-manuscript check not run: {why_not_full}"})
    elif not declarations["funding"]["reported"]:
        coverage["funding"].update({"status": "checked", "reason": "no funding statement located; reported as a suggestion, not a problem"})
    if coverage["authorship"]["status"] != "problem" and not declarations["authorship"]["reported"] and not (case.get("authors") or case.get("author_contributions")):
        coverage["authorship"].update({"status": "pending", "reason": "no author-contribution statement located and no structured author/contribution data supplied"})
    coverage["trial_registration"].update(
        {"status": "checked", "reason": None} if registration_reported else
        ({"status": "problem", "reason": "trial described but no registration statement located"} if trial_self else
         {"status": "not_applicable", "reason": "not applicable: the manuscript does not describe itself as a clinical/randomised trial"}))
    recon_status = reconciliation["status"]
    if recon_status == "mismatch" or any(f.get("facet") == "citation_integrity" and f["kind"] != "suggestion" for f in findings):
        coverage["citation_integrity"].update({"status": "problem"})
    elif recon_status in {"reconciled", "author_year_checked"}:
        coverage["citation_integrity"].update({"status": "checked"})
    elif reconciliation["reference_list"]["found"] or recon_status == "author_year_unmatched":
        coverage["citation_integrity"].update({"status": "pending", "reason": "citation-reference reconciliation could not be completed from the supplied text (see pending_review)"})
    else:
        coverage["citation_integrity"].update({"status": "not_checked", "reason": "no reference list or in-text citations found in the supplied text"})
    if not guideline_requirements(case)[0] and not guideline_docs:
        coverage["journal_requirements"].update({"status": "not_checked", "reason": "no target guideline supplied; no requirements were invented"})
    elif guideline_docs and not text_checks and not guideline_results:
        coverage["journal_requirements"].update({"status": "pending", "reason": "guideline text was supplied but no checkable requirement could be parsed from it"})
    elif text_checks and all(c["status"] in {"pending_review", "not_checked"} for c in text_checks) and not guideline_results:
        coverage["journal_requirements"].update({"status": "pending", "reason": "guideline requirements were parsed but none could be verified from the extracted text"})

    # --- declared check items (case.json + optional task.md) + manual findings --
    declared = _dedupe_items(X.discover_declared_items(case) + list(options.get("extra_items") or []))
    manual = X.validate_manual(options.get("manual"), doc, options.get("extra_docs") or {})
    findings.extend(manual["findings"])
    not_checked_notes = list(manual["not_checked"])
    for finding in findings:
        finding.setdefault("severity", X.RULE_SEVERITY.get(str(finding.get("rule")), "medium"))
    findings = C.finalise_findings(findings)
    for finding in findings:
        finding["finding_type"] = X.finding_type(finding)
        finding["finding_type_label"] = X.FINDING_TYPE_LABELS[finding["finding_type"]]
        finding["suggestion"] = finding.get("fix")
        facet = str(finding.get("facet"))
        finding["facet_label"] = X.FACET_LABELS.get(facet, X.AGENT_FACETS.get(facet, finding.get("facet")))
        if "basis_source" not in finding:
            if finding.get("guideline"):
                guideline = finding["guideline"] or {}
                finding["basis_source"] = {"category": "journal_requirements",
                                           "documents": [{"document": "Structured journal requirements supplied with the case",
                                                          "version": guideline.get("version"), "locator": guideline.get("locator")}],
                                           "status": "quoted from supplied requirements; no external clause was invented"}
            else:
                finding["basis_source"] = X.norm_source(X.RULE_CATEGORY.get(str(finding.get("rule"))))
        if finding.get("excerpt"):
            located = doc.locate_fuzzy(finding["excerpt"])[0] is not None
            finding["quote_verified"] = True if located else (False if finding.get("source") == "agent" else None)
        else:
            finding["quote_verified"] = None
    for finding in findings:
        for facet in _facets_of(finding):
            if facet not in coverage:
                coverage[facet] = {"status": "problem", "finding_ids": [], "evidence": []}
            coverage[facet]["finding_ids"].append(finding["id"])
            if finding.get("excerpt"):
                coverage[facet]["evidence"].append({"quote": finding["excerpt"][:400], "locator": finding.get("location")})
    for facet, record in coverage.items():
        related = [f for f in findings if facet in _facets_of(f)]
        if any(f["finding_type"] in {"fact_error", "norm_problem"} for f in related):
            verdict = "problem"
        elif any(f["finding_type"] == "insufficient_evidence" for f in related) or record["status"] == "pending":
            verdict = "pending"
        elif record["status"] in {"checked", "problem"}:
            verdict = "pass"
        else:
            verdict = "not_checked"
        record["verdict"] = verdict
        record["applicable"] = not str(record["status"]).startswith("not_applicable")
        record["label"] = X.FACET_LABELS.get(facet, X.AGENT_FACETS.get(facet, facet))
        record["advisories"] = [f["id"] for f in related if f["finding_type"] == "suggestion"]
        if verdict == "pass":
            passed.append(facet)
        elif verdict == "pending" and not related and record.get("reason"):
            # a facet the material could not settle, without a finding to carry it, still
            # has to be visible in the pending list (e.g. no author-contribution statement)
            pending.append(f"Facet '{facet}' pending: {record['reason']}")
    checklist = X.resolve_declared_items(declared, coverage, manual["overrides"], engine_facets=set(FACETS))
    for facet, record in coverage.items():
        record["declared_item_ids"] = [c["item_id"] for c in checklist if facet in (c.get("mapped_facets") or [])]

    counts = C.severity_counts(findings)
    type_counts: dict[str, int] = {}
    for finding in findings:
        type_counts[finding["finding_type"]] = type_counts.get(finding["finding_type"], 0) + 1
    type_counts = {key: type_counts[key] for key in X.FINDING_TYPES if key in type_counts}
    not_checked = [f"{facet}: {record.get('reason') or 'not checked'}" for facet, record in coverage.items() if record["verdict"] == "not_checked"] + not_checked_notes
    not_applicable = [facet for facet, record in coverage.items() if not record["applicable"]]
    limits = list(manual["limits"]) + [note for note in run_notes if "ignored" in note or "empty" in note] + [
        "Absence findings mean 'not reported in the supplied version', not proof of misconduct or absence of approval.",
        "Plagiarism, fabrication, falsification and redundant publication require external/original evidence; overlap and identical hashes are investigation signals only.",
        "Authorship roles, funding truth, licence validity and ethics approval authenticity require human/source-document verification.",
        "No journal clause or AI policy is assumed when a target guideline is absent.",
        "Basis sources are category-level norm references (see references/norm-sources.md); clause text is not fetched at run time.",
    ]
    status = "blocked" if counts.get("high") else ("review" if findings or pending else "clean")
    if not full_manuscript:
        pending.append(f"Supplied text does not meet the full-manuscript heuristic ({why_not_full}); only rules that do not depend on a complete manuscript were applied.")
        status = "blocked" if counts.get("high") else "review"
    status_reason = _status_reason(status, counts, type_counts, pending, not_checked)
    problem_ids = {f["id"] for f in findings if f["finding_type"] in {"fact_error", "norm_problem"}}
    advisory_ids = {f["id"] for f in findings if f["finding_type"] == "suggestion"}
    signal_ids = {f["id"] for f in findings if f["finding_type"] == "insufficient_evidence"}
    evidence_bounds = {"manuscript_quotes": [{"finding_id": f["id"], "quote": f.get("excerpt"), "locator": f.get("location")}
                                             for f in findings if f.get("excerpt")],
                       "declarations": declarations, "comparison_evidence": reuse_results + duplicate_results,
                       "pending_review": pending, "coverage_matrix": coverage,
                       "citation_reconciliation": {k: v for k, v in reconciliation.items() if k not in {"findings", "pending"}}}
    result_state = {"passed": sorted(set(passed)), "pass": sorted(set(passed)),
                    "problems": [{"id": f["id"], "rule": f["rule"], "finding_type": f["finding_type"], "severity": f["severity"], "location": f.get("location")} for f in findings if f["id"] in problem_ids],
                    "advisories": [{"id": f["id"], "rule": f["rule"], "suggestion": f.get("fix")} for f in findings if f["id"] in advisory_ids],
                    "pending_review": pending + [{"finding_id": f["id"], "rule": f["rule"], "summary": str(f.get("excerpt") or "")[:240]} for f in findings if f["id"] in signal_ids],
                    "not_checked": not_checked, "not_applicable": not_applicable,
                    "checklist": {"pass": [c["item_id"] for c in checklist if c["status"] == "pass"],
                                  "problem": [c["item_id"] for c in checklist if c["status"] == "problem"],
                                  "pending": [c["item_id"] for c in checklist if c["status"] == "pending"],
                                  "not_checked": [c["item_id"] for c in checklist if c["status"] == "not_checked"]},
                    "status": status, "status_reason": status_reason,
                    "severity_counts": counts, "finding_type_counts": type_counts}
    coverage_counts = {verdict: sum(1 for record in coverage.values() if record["verdict"] == verdict)
                       for verdict in ("pass", "problem", "pending", "not_checked")}
    item_counts = {state: sum(1 for c in checklist if c["status"] == state)
                   for state in ("pass", "problem", "pending", "not_checked")}
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    severe_first = sorted(findings, key=lambda f: (sev_rank.get(str(f.get("severity")), 3), str(f.get("id"))))[:5]
    summary = {
        "case_id": case.get("case_id"), "status": status,
        "status_label": {"clean": "通过", "review": "待处理与待复核", "blocked": "存在问题（含高严重度）", "undetermined": "未确定"}.get(status, status),
        "status_reason": status_reason,
        "facets_total": len(coverage), "facets_checked": coverage_counts["pass"] + coverage_counts["problem"],
        "facet_counts": coverage_counts,
        "declared_items_total": len(checklist), "declared_items_checked": item_counts["pass"] + item_counts["problem"],
        "declared_item_counts": item_counts,
        "findings_total": len(findings), "severity_counts": counts, "finding_type_counts": type_counts,
        "most_severe_findings": [{"id": f.get("id"), "rule": f.get("rule"), "severity": f.get("severity"),
                                  "finding_type": f.get("finding_type"), "location": f.get("location"),
                                  "basis": str(f.get("basis") or "")[:300], "suggestion": f.get("suggestion")}
                                 for f in severe_first],
    }
    result = {"schema_version": C.SCHEMA_VERSION, "case_id": case.get("case_id"), "status": status, "ok": True,
              "status_reason": status_reason, "summary": summary,
              "审查报告": findings, "依据与边界": evidence_bounds, "结果状态": result_state,
              "audit_report": findings, "findings": findings, "compliance_matrix": coverage,
              "coverage": {"facets": coverage, "declared_items": checklist},
              "checklist_coverage": checklist, "coverage_counts": coverage_counts,
              "declarations": declarations, "text_reuse_checks": reuse_results,
              "duplicate_publication_checks": duplicate_results, "guideline_checks": guideline_results + text_checks,
              "citation_reconciliation": reconciliation, "abstract_figure_consistency": consistency,
              "trial_registration": {"trial_described": trial_self, "registration_reported": registration_reported,
                                     "evidence": [doc.evidence(s) for s in trial_spans]},
              "evidence_bounds": evidence_bounds, "uncertainty": pending,
              "result_state": result_state, "finding_type_counts": type_counts, "severity_counts": counts,
              "sources": [{k: v for k, v in m.items() if k != "text"} for m in materials],
              "checked": {"manuscript_sha256": doc.sha256, "manuscript_chars": len(doc.text),
                          "sentences": len(doc.spans), "full_manuscript": full_manuscript,
                          "full_manuscript_note": why_not_full, "subject_mode": subject_mode,
                          "original_data_detected": data_used, "study_code_detected": code_used,
                          "ai_assistance_detected": ai_used, "trial_described": trial_self, "facets": coverage},
              "validation": manual["report"], "notes": run_notes, "limits": sorted(set(limits)),
              "change_records": [{"stage": "declarations", "action": "locate explicit declaration evidence and search scope"},
                                 {"stage": "risk_rules", "action": "bind each finding to quote, locator, severity, type and coverage facet"},
                                 {"stage": "citation_reconciliation", "action": "parse the reference list and reconcile numbered citations; unverifiable items go to pending"},
                                 {"stage": "guideline_text", "action": "parse supplied guideline text into quoted requirements and map them to the manuscript"},
                                 {"stage": "checklist", "action": "give every declared check item one of pass/problem/pending/not_checked"},
                                 {"stage": "manual_merge", "action": "validate agent-authored findings against the supplied text", "result": manual["report"]["status"]},
                                 {"stage": "coverage", "action": "separate checked/problem/not_applicable/not_checked", "values_fabricated": False}]}
    result = C.complete_contract(_pre_fill_contract(result, case), case, ALIASES)
    return result


def _registry_list(registry: Any) -> list[dict] | None:
    if registry is None:
        return None
    if isinstance(registry, dict):
        entries = []
        for key, value in registry.items():
            if isinstance(value, dict):
                entries.append({"doi": value.get("doi") or key, **value})
            elif isinstance(value, str):
                entries.append({"doi": key, "title": value})
        return entries
    if isinstance(registry, list):
        return [e for e in registry if isinstance(e, dict)]
    return None


def _dedupe_items(items: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = str(item.get("text") or "").strip().casefold()
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _facets_of(finding: dict) -> set[str]:
    """The facets a finding belongs to: its own plus any it supersedes (see also_facets)."""
    return {str(finding.get("facet"))} | {str(x) for x in (finding.get("also_facets") or [])}


def _status_reason(status: str, counts: dict, type_counts: dict, pending: list, not_checked: list) -> str:
    parts = []
    if status == "blocked":
        parts.append(f"{counts.get('high', 0)} high-severity finding(s) must be resolved before submission")
    if counts:
        parts.append(f"{sum(counts.values())} finding(s): {type_counts.get('norm_problem', 0)} norm problem(s), {type_counts.get('fact_error', 0)} factual error(s), {type_counts.get('insufficient_evidence', 0)} evidence gap(s), {type_counts.get('suggestion', 0)} suggestion(s)")
    if pending:
        parts.append(f"{len(pending)} item(s) pending review")
    if not_checked:
        parts.append(f"{len(not_checked)} facet(s)/item(s) not checked")
    return "; ".join(parts) or "all applicable rules ran without findings"


def _pre_fill_contract(result: dict, case: dict) -> dict:
    """Fill unknown output_contract names: engine value > alias > case value > heuristic."""
    fields, _warnings = C.field_names(case.get("output_contract") if isinstance(case, dict) else None)
    values = X.heuristic_contract_values(result)
    filled: dict[str, str] = {}
    for field in fields:
        if field in result and result[field] is not None:
            continue
        alias = ALIASES.get(field)
        if alias and result.get(alias) is not None:
            continue
        if isinstance(case, dict) and field in case and case.get(field) is not None and field not in C.BULKY_KEYS:
            # explicit case-carried value is copied by complete_contract right after
            continue
        token, value = X.pick_heuristic(field, values)
        if value is not None:
            result[field] = value
            filled[field] = f"derived from '{token}' by field-name heuristic"
    if filled:
        result["contract_fill"] = filled
    return result


REPORT_LIMITS = 60


def write_report_markdown(out_dir: str | Path, result: dict) -> None:
    """Human-readable report: summary, checklist, facets, findings by type, pending, limits.

    Written to both review_report.md (primary human deliverable) and audit_report.md
    (kept for compatibility with earlier versions and benches).
    """
    summary = result.get("summary") or {}
    lines = ["# Academic compliance review report (学术规范与合规审查报告)", "",
             f"Case: {result.get('case_id')}",
             f"Status: {result.get('status')} ({summary.get('status_label') or ''}) - {result.get('status_reason')}",
             f"Severity: {json.dumps(result.get('severity_counts') or {}, ensure_ascii=False)}; "
             f"Type: {json.dumps(result.get('finding_type_counts') or {}, ensure_ascii=False)}; "
             f"Facet verdicts: {json.dumps(result.get('coverage_counts') or {}, ensure_ascii=False)}",
             f"Declared items: {json.dumps((summary.get('declared_item_counts') or {}), ensure_ascii=False)} "
             f"(total {summary.get('declared_items_total', len(result.get('checklist_coverage') or []))})"]
    for note in result.get("notes") or []:
        lines.append(f"Note: {_md(str(note))}")
    lines.append("")
    findings = result.get("audit_report") or []
    by_type: dict[str, list[str]] = {key: [] for key in X.FINDING_TYPES}
    for finding in findings:
        by_type.setdefault(str(finding.get("finding_type") or "insufficient_evidence"), []).append(str(finding.get("id")))
    lines += ["## Findings by type (事实错误 / 证据不足 / 规范问题 / 建议性意见)", ""]
    for ftype in X.FINDING_TYPES:
        ids = by_type.get(ftype) or []
        lines.append(f"- {X.FINDING_TYPE_LABELS[ftype]} ({ftype}): {len(ids)} item(s){(' — ' + ', '.join(ids)) if ids else ''}")
    lines.append("")
    checklist = result.get("checklist_coverage") or []
    if checklist:
        lines += ["## Declared check items (pass / problem / pending / not_checked)", "",
                  "| item | status | check item | mapped facets | finding ids | reason |", "|-|-|-|-|-|-|"]
        for item in checklist[:REPORT_LIMITS]:
            text = _md(str(item.get("text") or "")[:160])
            reason = _md(str(item.get("reason") or "")[:200])
            lines.append(f"| {item.get('item_id')} | {item.get('status')} | {text} | {', '.join(item.get('mapped_facets') or []) or '-'} | {', '.join(item.get('finding_ids') or []) or '-'} | {reason} |")
        if len(checklist) > REPORT_LIMITS:
            lines.append(f"| ... | ... | ({len(checklist) - REPORT_LIMITS} more items in result.json checklist_coverage) | - | - | - |")
        lines.append("")
    lines += ["## Facet coverage", "", "| facet | verdict | finding ids | reason |", "|-|-|-|-|"]
    for facet, record in (result.get("compliance_matrix") or {}).items():
        lines.append(f"| {facet} | {record.get('verdict')} | {', '.join(record.get('finding_ids') or []) or '-'} | {_md(str(record.get('reason') or ''))[:160]} |")
    lines.append("")
    lines += [f"## Findings ({len(findings)})", ""]
    if not findings:
        lines += ["No findings were produced by the checks that ran on the supplied text.", ""]
    for finding in findings[:REPORT_LIMITS]:
        source = finding.get("basis_source") or {}
        documents = "; ".join(f"{d.get('document')} - {d.get('anchor')}" for d in (source.get("documents") or [])[:2])
        lines += [f"### {finding.get('id')} {finding.get('rule')} [{finding.get('finding_type_label')} ({finding.get('finding_type')}) / {finding.get('severity')}]",
                  f"- Facet: {finding.get('facet')} ({finding.get('facet_label')})", f"- Location: {finding.get('location')}",
                  f"- Quote: {_md(str(finding.get('excerpt') or ''))[:600]}",
                  f"- Basis: {_md(str(finding.get('basis') or ''))}",
                  f"- Basis source: {_md(documents or 'agent judgment')}",
                  f"- Suggestion: {_md(str(finding.get('suggestion') or ''))}", ""]
    if len(findings) > REPORT_LIMITS:
        lines += [f"(Showing first {REPORT_LIMITS} of {len(findings)} findings; full list in result.json audit_report.)", ""]
    state = result.get("result_state") or {}
    lines += ["## Passed", ""] + [f"- {x}" for x in (state.get("passed") or [])] + [""]
    lines += ["## Pending review", ""]
    for entry in (state.get("pending_review") or [])[:REPORT_LIMITS]:
        if isinstance(entry, dict):
            text = f"{entry.get('finding_id') or entry.get('id') or ''} ({entry.get('rule') or ''}): {entry.get('summary') or entry.get('basis') or ''}".strip()
        else:
            text = str(entry)
        lines.append(f"- {_md(text[:400])}")
    lines.append("")
    lines += ["## Not checked", ""] + [f"- {_md(str(x)[:300])}" for x in (state.get("not_checked") or [])] + [""]
    if result.get("limits"):
        lines += ["## Limits", ""] + [f"- {_md(str(x))}" for x in result["limits"]]
    payload = "\n".join(lines) + "\n"
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "review_report.md").write_text(payload, encoding="utf-8")
    (out / "audit_report.md").write_text(payload, encoding="utf-8")


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _read_optional_text(path: str | None) -> tuple[str | None, str | None]:
    if not path:
        return None, None
    try:
        return Path(path).read_text(encoding="utf-8-sig"), None
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"{path} could not be read: {type(exc).__name__}: {exc}"


def _default_task_md(case_path: str | Path) -> str | None:
    base = Path(case_path).resolve().parent
    exact = base / "task.md"
    if exact.is_file():
        return str(exact)
    try:
        for p in sorted(base.iterdir(), key=lambda p: p.name):
            if p.is_file() and p.name.lower() == "task.md":
                return str(p)
    except OSError:
        pass
    return None


def run(case_path: str | Path, out_dir: str | Path, materials: list[str] | None = None, **options: Any) -> dict:
    case, error = C.read_json(case_path)
    if error:
        return C.refused({}, out_dir, "compliance.case_unreadable", error, ALIASES)
    if not isinstance(case, dict):
        return C.refused({}, out_dir, "compliance.case_not_object", "case.json must be a JSON object", ALIASES)
    records, errors = C.material_records(case, case_path, materials)
    notes: list[str] = []
    records, discovery_note = _discover_materials(case_path, records, errors, notes)
    if discovery_note:
        notes.insert(0, discovery_note)
    if not records or not _ensure_primary_manuscript(records):
        detail = "no readable manuscript/full text was supplied" + (("; " + "; ".join(errors)) if errors else "")
        if notes:
            detail += " (" + "; ".join(notes[:6]) + ")"
        return C.refused(case, out_dir, "compliance.no_manuscript", detail, ALIASES)
    records = _assign_roles(records)
    given_guidelines = {str(Path(p).resolve()) for p in (options.get("guideline_paths") or [])}
    for record in records[1:]:
        # a guideline file passed with --guideline is parsed once, from the flag
        if record.get("path") and str(Path(record["path"]).resolve()) in given_guidelines:
            record["role"] = "guideline_via_flag"
    manual, manual_error = C.read_json(options["manual_path"]) if options.get("manual_path") else (None, None)
    if manual_error:
        notes.append(f"manual findings file ignored: {manual_error}")
        manual = None
    registry, registry_error = C.read_json(options["registry_path"]) if options.get("registry_path") else (options.get("registry"), None)
    if registry_error:
        notes.append(f"registry file ignored: {registry_error}")
        registry = None
    if registry is not None and _registry_list(registry) is None:
        notes.append("registry file ignored: not a JSON list or object")
        registry = None
    task_md_path = options.get("task_md_path")
    auto_task = task_md_path is None
    if auto_task:
        task_md_path = _default_task_md(case_path)
    task_text, task_error = _read_optional_text(task_md_path)
    if task_error:
        notes.append(f"task.md ignored: {task_error}")
    extra_items = X.extract_task_items(task_text) if task_text else []
    if task_text and auto_task and extra_items:
        notes.append(f"task.md auto-loaded from {Path(task_md_path).name}: {len(extra_items)} candidate check items")
    guideline_docs = []
    for path in options.get("guideline_paths") or []:
        text, gerror = _read_optional_text(path)
        if text and text.strip():
            guideline_docs.append(C.Document(text, Path(path).name))
        else:
            notes.append(f"guideline file ignored: {gerror or 'empty file'}")
    audit_options = {"manual": manual, "registry": registry, "guideline_docs": guideline_docs,
                     "extra_items": extra_items, "run_notes": notes,
                     "extra_docs": {str(m["name"]): C.Document(m["text"], str(m["name"])) for m in records[1:]}}
    try:
        result = audit(case, records, errors, audit_options)
        C.write_artifacts(out_dir, result)
        write_report_markdown(out_dir, result)
        return result
    except Exception as exc:
        return C.refused(case, out_dir, "compliance.internal_error",
                         f"compliance audit could not complete: {type(exc).__name__}: {exc}", ALIASES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="compliancecheck", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case", required=True, help="case.json (or any JSON carrying the manuscript and the output contract)")
    parser.add_argument("--material", action="append", default=[], help="manuscript text first, then any extra material (text/PDF); may repeat")
    parser.add_argument("--manual", dest="manual_path", help="agent-authored findings (JSON) merged after quote verification")
    parser.add_argument("--task-md", dest="task_md_path", help="task.md whose bulleted/numbered lines become candidate check items (default: task.md next to case.json when present)")
    parser.add_argument("--registry", dest="registry_path", help="DOI metadata registry (JSON list or {doi: {...}}) for offline verification")
    parser.add_argument("--guideline", action="append", dest="guideline_paths", help="target author guideline text file; may repeat")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        result = run(args.case, args.out, args.material, manual_path=args.manual_path, task_md_path=args.task_md_path,
                     registry_path=args.registry_path, guideline_paths=args.guideline_paths)
    except Exception as exc:
        result = C.refused({}, args.out, "compliance.runner_error", f"runner refused: {type(exc).__name__}: {exc}", ALIASES)
    print(C.summary_for_stdout(result))
    return C.EXIT_CODES.get(result.get("status"), 5)


if __name__ == "__main__":
    raise SystemExit(main())
