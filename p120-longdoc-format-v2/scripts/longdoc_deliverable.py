#!/usr/bin/env python3
"""Write the supplied thesis structure and prose as real editable deliverables."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def _text(value, empty="[not supplied]"):
    if value is None or value == "" or value == [] or value == {}:
        return empty
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "; ".join(_text(x, "") for x in value) or empty
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _records(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def write_longdoc(spec, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    front = spec.get("front_matter") if isinstance(spec.get("front_matter"), dict) else {}
    abstract = spec.get("abstract") if isinstance(spec.get("abstract"), dict) else {"text": _text(spec.get("abstract"), "")}
    conclusion = spec.get("conclusion") if isinstance(spec.get("conclusion"), dict) else {"text": _text(spec.get("conclusion"), "")}
    chapters, outline = _records(spec.get("chapters")), _records(spec.get("outline"))
    L = ["# " + _text(spec.get("title"), "Thesis / Long Document Working Manuscript"), "",
         "- case_id: `" + _text(spec.get("case_id")) + "`",
         "- provenance: actual case-supplied chapters and edits; missing prose is marked, not invented", "",
         "# Abstract / 摘要", "", _text(abstract.get("text")), "",
         "**Result in abstract:** " + _text(abstract.get("result")), "",
         "**Conclusion in abstract:** " + _text(abstract.get("conclusion")), "",
         "# Table of Contents / 目录", ""]
    for item in front.get("toc", []) if isinstance(front.get("toc"), list) else []:
        L += ["- " + _text(item)]
    L += ["", "# Research Questions / 研究问题", ""]
    for q in _records(spec.get("research_questions")):
        L += ["- `%s`: %s" % (_text(q.get("id")), _text(q.get("text")))]
    L += [""]
    revision_rows = []
    for c in sorted(chapters, key=lambda x: (str(x.get("number")).zfill(4), _text(x.get("title"), ""))):
        num, title = _text(c.get("number")), _text(c.get("title"))
        outline_id = _text(c.get("outline_id"))
        outline_item = next((o for o in outline if _text(o.get("id")) == outline_id), {})
        L += ["# Chapter %s %s" % (num, title), "",
              "<!-- outline_id: %s | argument_element: %s | word_count: %s | word_budget: %s -->" %
              (outline_id, _text(c.get("argument_element")), _text(c.get("word_count")), _text(outline_item.get("word_budget"))),
              "", "**Join from previous chapter:** " + _text(c.get("links_from_previous")), "",
              _text(c.get("text"), "[No chapter body was supplied in the structured case.]"), ""]
        for section in _records(c.get("sections")):
            raw_level = section.get("level")
            level = raw_level if isinstance(raw_level, int) and raw_level >= 2 else 2
            L += ["#" * level + " " + _text(section.get("number")) + " " + _text(section.get("title")), "",
                  "<!-- section_id: %s | parent: %s -->" % (_text(section.get("id")), _text(section.get("parent"), "")),
                  "", _text(section.get("text"), "[No section body was supplied in the structured case.]"), ""]
        for claim in _records(c.get("claims")):
            L += ["- **Claim:** %s — source `%s`%s" % (_text(claim.get("text")), _text(claim.get("reference")),
                  ("; locator: " + _text(claim.get("locator"))) if claim.get("locator") else "")]
        for con in _records(c.get("conclusions")):
            L += ["- **Chapter conclusion (%s):** %s" % (_text(con.get("direction")), _text(con.get("statement")))]
        if c.get("figure_refs") or c.get("table_refs") or c.get("equation_refs"):
            L += ["", "**Cross-references:** figures %s; tables %s; equations %s" %
                  (_text(c.get("figure_refs"), "none"), _text(c.get("table_refs"), "none"),
                   _text(c.get("equation_refs"), "none")), ""]
        for entry in c.get("changelog", []) if isinstance(c.get("changelog"), list) else []:
            if isinstance(entry, dict):
                revision_rows.append([num, _text(entry.get("what"), ""), _text(entry.get("why"), ""),
                                      _text(entry.get("term"), ""), _text(entry.get("impact"), ""),
                                      _text(entry.get("original"), ""), _text(entry.get("new", entry.get("revised")), "")])
                L += ["", "**Revision:** %s — %s" % (_text(entry.get("what")), _text(entry.get("why")))]
                if entry.get("original") is not None:
                    L += ["", "<details><summary>Preserved original / revised</summary>", "",
                          "**Original:** " + _text(entry.get("original")), "",
                          "**Revised:** " + _text(entry.get("new", entry.get("revised"))), "", "</details>"]
            else:
                revision_rows.append([num, _text(entry, ""), "", "", "", "", ""])
        L += [""]

    for heading, key in (("# Figures / 图目录", "figures"), ("# Tables / 表目录", "tables"),
                         ("# Equations / 公式目录", "equations")):
        L += [heading, ""]
        for item in _records(spec.get(key)):
            L += ["- **%s %s.** %s" % ("Equation" if key == "equations" else key[:-1].title(),
                                      _text(item.get("number")), _text(item.get("caption", item.get("latex"))))]
        L += [""]
    L += ["# Terminology and Symbols / 术语与符号", ""]
    for item in _records(spec.get("terminology")):
        L += ["- **%s** (chapter %s); variants: %s" % (_text(item.get("preferred")), _text(item.get("chapter")),
                                                        _text(item.get("variants"), "none"))]
    for item in _records(spec.get("symbols")):
        L += ["- `%s`: %s; aliases: %s" % (_text(item.get("symbol")), _text(item.get("meaning")),
                                            _text(item.get("aliases"), "none"))]
    L += ["", "# Conclusion / 结论", "", _text(conclusion.get("text")), ""]
    for answer in _records(conclusion.get("answers")):
        L += ["- **%s:** %s Evidence: %s (chapters: %s)" %
              (_text(answer.get("question_id")), _text(answer.get("text")), _text(answer.get("evidence")),
               _text(answer.get("chapters")))]
    L += ["", "**Limitations:** " + _text(conclusion.get("limitations")), "",
          "**Future work:** " + _text(conclusion.get("future_work")), "",
          "# References / 参考文献", ""]
    for ref in _records(spec.get("references")):
        L += ["- `%s`: %s (%s). %s" % (_text(ref.get("key")), _text(ref.get("title")),
                                        _text(ref.get("year")), _text(ref.get("DOI", ref.get("doi")), ""))]
    L += ["", "# Appendix / 附录", "", _text(front.get("appendix")), ""]
    manuscript = "\n".join(L) + "\n"
    (out / "working_manuscript.md").write_text(manuscript, encoding="utf-8")

    trace = {"schema_version": "longdoc-traceability/v1", "case_id": spec.get("case_id"),
             "outline_chapters": [{"outline_id": _text(o.get("id")), "title": o.get("title"),
                                    "argument_element": o.get("argument_element"),
                                    "chapters": [c.get("number") for c in chapters
                                                 if _text(c.get("outline_id")) == _text(o.get("id"))],
                                    "sections": _records(o.get("sections"))} for o in outline],
             "argument_threads": _records(spec.get("argument_threads")),
             "research_questions": _records(spec.get("research_questions")),
             "abstract_links": {k: abstract.get(k) for k in
                                ("question_ids", "method_chapters", "result_chapters", "conclusion_chapters")},
             "conclusion_answers": _records(conclusion.get("answers")),
             "counts": {"chapters": len(chapters), "outline_sections": sum(len(_records(o.get("sections"))) for o in outline),
                        "written_sections": sum(len(_records(c.get("sections"))) for c in chapters),
                        "figures": len(_records(spec.get("figures"))), "tables": len(_records(spec.get("tables"))),
                        "equations": len(_records(spec.get("equations")))}}
    (out / "traceability.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (out / "consistency_matrix.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["record_type", "source_id", "target_kind", "target_id", "chapter", "status"])
        for c in chapters:
            writer.writerow(["chapter", c.get("outline_id"), "chapter", c.get("number"), c.get("number"), "written"])
            for section in _records(c.get("sections")):
                writer.writerow(["section", section.get("id"), "parent_section", section.get("parent"), c.get("number"), "written"])
            for key, target in (("figure_refs", "figure"), ("table_refs", "table"), ("equation_refs", "equation")):
                for ref in c.get(key, []) if isinstance(c.get(key), list) else []:
                    writer.writerow(["cross_reference", key, target, ref, c.get("number"), "declared_for_audit"])
        for q in _records(spec.get("research_questions")):
            for answer in _records(conclusion.get("answers")):
                if _text(answer.get("question_id")) == _text(q.get("id")):
                    writer.writerow(["research_question", q.get("id"), "conclusion_chapters", answer.get("chapters"), "", "answered"])
    with (out / "revision_ledger.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["chapter", "what", "why", "term", "impact", "original", "revised"])
        writer.writerows(revision_rows)
    return {"working_manuscript.md": {"kind": "editable_chapter_section_manuscript", "bytes": len(manuscript.encode("utf-8"))},
            "traceability.json": {"kind": "outline_argument_question_closure"},
            "consistency_matrix.csv": {"kind": "cross_reference_hierarchy_matrix"},
            "revision_ledger.csv": {"kind": "original_preserving_change_ledger", "changes": len(revision_rows)}}
