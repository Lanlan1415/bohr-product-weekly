"""Chapter/section and whole-book closure checks, independent of shared engines."""
from __future__ import annotations

import re
import unicodedata

ROLES = ("question", "method", "result", "discussion", "limitation")


def _text(x):
    return str(x if x is not None else "").strip()


def _term_key(value):
    return re.sub(r"[\s_\-]+", "", _text(value).casefold()).replace("µ", "u").replace("μ", "u")


def _objects(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _ids(value):
    if isinstance(value, (str, int, float)):
        return [str(value)]
    return [str(x) for x in value] if isinstance(value, (list, tuple)) else []


def _para_key(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", _text(value))).strip().casefold()


def _numbers(records):
    out = []
    for r in records:
        try:
            out.append(int(r.get("number")))
        except (TypeError, ValueError):
            return None
    return sorted(out)


def audit_extended(spec, findings, add):
    chapters, outline = _objects(spec.get("chapters")), _objects(spec.get("outline"))
    front = spec.get("front_matter") if isinstance(spec.get("front_matter"), dict) else {}
    toc_parts = _ids(front.get("toc"))
    toc = " ".join(toc_parts).casefold()
    if not toc_parts:
        add(findings, "long.toc_missing", "medium", "no table of contents closes abstract/chapters/sections/back matter")

    # --- chapter -> section hierarchy, both against the outline and the TOC ---
    outline_sections = {}
    for o in outline:
        for section in _objects(o.get("sections")):
            sid = _text(section.get("id"))
            if sid:
                outline_sections[sid] = (o, section)
    actual_sections = {}
    for chapter in chapters:
        num = str(chapter.get("number"))
        section_ids = [_text(s.get("id")) for s in _objects(chapter.get("sections")) if _text(s.get("id"))]
        actual_sections[num] = {_text(s.get("id")): s for s in _objects(chapter.get("sections")) if _text(s.get("id"))}
        numbers = section_ids and [_text(s.get("number")) for s in _objects(chapter.get("sections"))]
        if numbers and len(set(numbers)) != len(numbers):
            add(findings, "long.section_number_duplicate", "high",
                "two sections in one chapter share a printed section number", chapter=num)
        for sid in section_ids:
            if sid not in outline_sections:
                add(findings, "long.section_not_in_outline", "medium",
                    "a written section is not declared under any outline chapter", chapter=num, section=sid)
        for section in _objects(chapter.get("sections")):
            sid, level = _text(section.get("id")), section.get("level")
            try:
                level = int(level)
            except (TypeError, ValueError):
                level = 0
            parent = _text(section.get("parent"))
            if (not parent and level != 2) or level < 2:
                add(findings, "long.section_level_invalid", "medium",
                    "a top chapter section must be level 2; nested sections must increment by one from their parent",
                    chapter=num, section=sid, level=section.get("level"))
            if parent:
                if parent not in actual_sections[num]:
                    add(findings, "long.section_parent_unknown", "high",
                        "a section points at a parent outside the same chapter", chapter=num, section=sid, parent=parent)
                else:
                    try:
                        expected = int(actual_sections[num][parent].get("level")) + 1
                        if level != expected:
                            add(findings, "long.section_level_invalid", "medium",
                                "a section level does not increment by one from its parent",
                                chapter=num, section=sid, expected=expected, found=level)
                    except (TypeError, ValueError):
                        pass
            title = _text(section.get("title")).casefold()
            if title and toc and title not in toc:
                add(findings, "long.section_toc_missing", "medium",
                    "a written subsection is absent from the table of contents", chapter=num, section=sid)
    for oid, (outline_item, section) in outline_sections.items():
        owner_number = next((c.get("number") for c in chapters
                             if str(c.get("outline_id")) == str(outline_item.get("id"))), "")
        if oid not in actual_sections.get(str(owner_number), {}):
            add(findings, "long.section_unwritten", "high",
                "an outline subsection has no corresponding written section", outline_id=outline_item.get("id"), section=oid)
    if chapters and not any(_objects(c.get("sections")) for c in chapters):
        add(findings, "long.sections_missing", "high",
            "only chapter blobs are present; no chapter/section hierarchy can be checked")

    # --- global argument order and explicit opt-in argument traces ----------
    positions = {role: [] for role in ROLES}
    for chapter in chapters:
        role = _text(chapter.get("argument_element")).casefold()
        if role in positions:
            positions[role].append(chapter.get("number"))
        try:
            chapter_number = int(chapter.get("number"))
        except (TypeError, ValueError):
            chapter_number = 0
        if chapter_number > 1 and not _text(chapter.get("links_from_previous")):
            add(findings, "long.chapter_transition_missing", "medium",
                "a later chapter declares no join to the previous chapter's evidence/definition/result",
                chapter=chapter_number)
    for prev, current in zip(ROLES, ROLES[1:]):
        if positions[prev] and positions[current]:
            try:
                if positions[current][0] <= positions[prev][-1]:
                    add(findings, "long.argument_order_break", "high",
                        "the research argument is out of order across chapter boundaries",
                        earlier=prev, later=current, chapters=[positions[prev][-1], positions[current][0]])
            except TypeError:
                pass
    if spec.get("track_consistency") is True:
        threads = _objects(spec.get("argument_threads"))
        if not threads:
            add(findings, "long.argument_trace_missing", "high",
                "track_consistency requires at least one explicit question-method-result-discussion-limit trace")
        known_chapters = {str(c.get("number")) for c in chapters}
        question_ids = {_text(q.get("id")) for q in _objects(spec.get("research_questions"))}
        for i, thread in enumerate(threads):
            for field in ROLES:
                value = thread.get(field if field == "question" else field + "_chapter")
                if value is None:
                    value = thread.get("question_id") if field == "question" else None
                if field == "question":
                    if _text(value) not in question_ids:
                        add(findings, "long.argument_link_unknown", "high",
                            "an argument trace points at an unknown research question", thread=i, question=value)
                elif str(value) not in known_chapters:
                    add(findings, "long.argument_link_unknown", "high",
                        "an argument trace points at a missing chapter", thread=i, field=field, chapter=value)

    # --- symbol identity and actual usage ----------------------------------
    definitions, meanings = {}, {}
    symbol_aliases = set()
    for item in _objects(spec.get("symbols")):
        symbol, meaning = _text(item.get("symbol")), _term_key(item.get("meaning"))
        for alias in _ids(item.get("aliases")):
            symbol_aliases.add(alias)
        if symbol and meaning:
            if symbol in definitions and definitions[symbol] != meaning:
                add(findings, "long.symbol_redefined", "medium",
                    "one symbol has two different meanings across the global symbol table", symbol=symbol)
            definitions[symbol] = meaning
            if meaning in meanings and meanings[meaning] != symbol and symbol not in symbol_aliases:
                add(findings, "long.meaning_multiple_symbols", "medium",
                    "one meaning is assigned distinct symbols without declaring them aliases",
                    first=meanings[meaning], second=symbol)
            meanings.setdefault(meaning, symbol)
    for chapter in chapters:
        for used in _ids(chapter.get("symbols_used")):
            if used not in definitions and used not in symbol_aliases:
                add(findings, "long.symbol_undefined", "medium",
                    "a chapter uses a symbol absent from the global symbol table or declared aliases",
                    chapter=chapter.get("number"), symbol=used)

    # --- figure/table/formula indexes and formula reference closure ---------
    equations = _objects(spec.get("equations"))
    tables = _objects(spec.get("tables"))
    if tables and not front.get("table_list"):
        add(findings, "long.table_list_missing", "medium", "tables exist without a front-matter list of tables")
    if equations and not front.get("equation_list"):
        add(findings, "long.equation_list_missing", "medium", "equations exist without a front-matter list of equations")
    if equations:
        numbers = _numbers(equations)
        if numbers is None:
            add(findings, "long.formula_numbering_unreadable", "medium", "an equation number is not an integer")
        elif numbers != list(range(1, len(numbers) + 1)):
            add(findings, "long.formula_numbering_gap", "medium",
                "equation numbers are not a unique 1..n sequence", found=numbers)
        known = {_text(x.get("number")) for x in equations}
        for chapter in chapters:
            for ref in _ids(chapter.get("equation_refs") or chapter.get("formula_refs")):
                if ref not in known:
                    add(findings, "long.formula_ref_unknown", "high",
                        "an equation cross-reference does not resolve to any declared formula",
                        chapter=chapter.get("number"), equation=ref)

    # --- exact long-paragraph duplication, not terms or normal restatement ---
    allowed = {_para_key(x) for x in spec.get("allowed_repeated_paragraphs", [])}
    seen_paragraphs = {}
    for chapter in chapters:
        blocks = [("chapter", chapter.get("text"))]
        blocks += [("section:%s" % _text(s.get("id")), s.get("text")) for s in _objects(chapter.get("sections"))]
        for kind, value in blocks:
            for paragraph in re.split(r"\n\s*\n", _text(value)):
                key = _para_key(paragraph)
                if len(key) < 60 or len(re.findall(r"\w+|[\u4e00-\u9fff]", key)) < 12 or key in allowed:
                    continue
                loc = "chapter %s %s" % (chapter.get("number"), kind)
                if key in seen_paragraphs:
                    add(findings, "long.duplicate_paragraph", "medium",
                        "the same long paragraph is repeated in different chapters/sections without a declared reason",
                        first=seen_paragraphs[key], duplicate=loc, excerpt=key[:100])
                else:
                    seen_paragraphs[key] = loc

    # --- abstract - research questions - conclusion closure -----------------
    abstract = spec.get("abstract")
    if not abstract:
        add(findings, "long.abstract_missing", "high", "no abstract closes the question-method-result-conclusion loop")
        abstract = {}
    conclusion = spec.get("conclusion")
    if not conclusion:
        add(findings, "long.conclusion_missing", "high", "no final conclusion answers the declared research questions")
        conclusion = {}
    abstract_obj = abstract if isinstance(abstract, dict) else {}
    conclusion_obj = conclusion if isinstance(conclusion, dict) else {}
    missing_abstract = [key for key in ("text", "result", "conclusion", "question_ids",
                                        "method_chapters", "result_chapters", "conclusion_chapters")
                        if not abstract_obj.get(key)]
    if abstract and missing_abstract:
        add(findings, "long.abstract_incomplete", "medium",
            "the abstract does not record its text, result/conclusion and question/chapter links",
            missing=missing_abstract)
    questions = _objects(spec.get("research_questions"))
    if not questions:
        add(findings, "long.research_questions_missing", "high", "no explicit research-question ids make the whole-book argument traceable")
    question_ids = {_text(q.get("id")) for q in questions}
    known_chapters = {str(c.get("number")) for c in chapters}
    for field in ("method_chapters", "result_chapters", "conclusion_chapters"):
        for chapter in _ids(abstract_obj.get(field)):
            if chapter not in known_chapters:
                add(findings, "long.abstract_link_unknown", "high",
                    "the abstract points at a chapter that does not exist", field=field, chapter=chapter)
    for question in _ids(abstract_obj.get("question_ids")):
        if question not in question_ids:
            add(findings, "long.abstract_link_unknown", "high",
                "the abstract points at an undeclared research question", question=question)
    answers = _objects(conclusion_obj.get("answers"))
    mapped = set()
    for i, answer in enumerate(answers):
        qid = _text(answer.get("question_id"))
        mapped.add(qid)
        if qid not in question_ids:
            add(findings, "long.conclusion_answer_unknown", "high",
                "the conclusion answers an undeclared question", question=qid)
        if not _text(answer.get("evidence")):
            add(findings, "long.conclusion_evidence_missing", "high",
                "a conclusion answer does not point at supporting evidence", question=qid)
        refs = _ids(answer.get("chapters"))
        if not refs:
            add(findings, "long.conclusion_evidence_missing", "high",
                "a conclusion answer does not point at its supporting chapter", question=qid)
        for chapter in refs:
            if chapter not in known_chapters:
                add(findings, "long.conclusion_link_unknown", "high",
                    "a conclusion answer points at a missing chapter", question=qid, chapter=chapter)
    for qid in sorted(question_ids - mapped):
        add(findings, "long.question_unanswered", "high",
            "the final conclusion does not answer a declared research question", question=qid)
    if conclusion and (not _text(conclusion_obj.get("text")) or not _text(conclusion_obj.get("limitations"))
                       or not _text(conclusion_obj.get("future_work"))):
        add(findings, "long.conclusion_incomplete", "medium",
            "the final conclusion must state its conclusion text, scope limitations and future work")

    # A revision that claims sentence-level before/after editing must preserve the original.
    for chapter in chapters:
        for entry in _objects(chapter.get("changelog")):
            if (entry.get("new") is not None or entry.get("revised") is not None) and not _text(entry.get("original")):
                add(findings, "long.change_original_missing", "medium",
                    "a sentence-level revision records new/revised text without preserving the original sentence",
                    chapter=chapter.get("number"), change=entry.get("what"))
