"""Test fixture enrichment for complete long-document synthetic baselines."""
from __future__ import annotations


def complete_longdoc(spec):
    """Mutate and return a tiny complete synthetic spec; not an official answer."""
    paragraphs = [
        "The introduction bounds one research question and connects the coating literature to the measured uptake claim without repeating later experimental results.",
        "The methods chapter defines sample preparation, measurement controls, calculation of the reported rate and reproducible processing of the six paired observations.",
        "The results chapter reports the observed coated and control uptake rate values with the declared figure, table and equation before interpreting their limitations elsewhere.",
        "The discussion chapter interprets the measured increase using the cited coating literature while separating observed effects from the proposed mechanism.",
        "The final chapter limits the study to one material, one thickness and the declared measurement window rather than generalizing beyond these observations.",
    ]
    chapters = spec.get("chapters", [])
    outline_by_id = {str(x.get("id")): x for x in spec.get("outline", [])}
    for index, chapter in enumerate(chapters):
        number = chapter.get("number", index + 1)
        try:
            numeric = int(number)
        except (TypeError, ValueError):
            numeric = index + 1
        title = str(chapter.get("title", "chapter"))
        section_id = "S%d" % numeric
        section = {"id": section_id, "title": title + " details", "number": "%d.1" % numeric,
                   "level": 2, "text": paragraphs[min(index, len(paragraphs) - 1)] + " Section detail is deliberately unique."}
        chapter.setdefault("sections", [section])
        chapter.setdefault("text", paragraphs[min(index, len(paragraphs) - 1)])
        if index > 0:
            chapter.setdefault("links_from_previous", "uses the definition and evidence established in chapter %d" % index)
        if str(chapter.get("argument_element")) == "method":
            chapter.setdefault("symbols_used", ["r"])
        if str(chapter.get("argument_element")) == "result":
            chapter.setdefault("equation_refs", [1])
            chapter.setdefault("table_refs", [1])
        outline = outline_by_id.get(str(chapter.get("outline_id")))
        if outline is not None:
            outline.setdefault("sections", [{"id": section_id, "title": section["title"], "level": 2}])
    front = spec.setdefault("front_matter", {})
    toc = front.setdefault("toc", [])
    for chapter in chapters:
        for section in chapter.get("sections", []):
            if section.get("title") not in toc:
                toc.append(section.get("title"))
    front.setdefault("table_list", ["Table 1"])
    front.setdefault("equation_list", ["Equation 1"])
    spec.setdefault("tables", [{"number": 1, "caption": "paired coated and control uptake measurements"}])
    spec.setdefault("equations", [{"number": 1, "caption": "uptake rate per area", "latex": "r=U/A"}])
    spec.setdefault("research_questions", [{"id": "Q1", "text": "whether the declared coating raises the measured uptake rate"}])
    spec.setdefault("argument_threads", [{"question_id": "Q1", "method_chapter": 2, "result_chapter": 3,
                                           "discussion_chapter": 4, "limitation_chapter": 5}])
    spec.setdefault("abstract", {
        "text": "The study asks one coating-uptake question, applies paired controls and reports the measured result.",
        "result": "the coated samples show the measured increase reported in chapter 3",
        "conclusion": "the evidence supports the stated increase within one material and thickness",
        "question_ids": ["Q1"], "method_chapters": [2], "result_chapters": [3], "conclusion_chapters": [4],
    })
    spec.setdefault("conclusion", {
        "text": "The coating raises the measured uptake rate within the declared scope.",
        "answers": [{"question_id": "Q1", "text": "the measured direction is an increase",
                      "evidence": "chapter 3 paired measurements and Fig 1", "chapters": [3, 4]}],
        "limitations": "one material, one coating thickness and one measurement window",
        "future_work": "repeat the same measurement over other thicknesses and material systems",
    })
    return spec
