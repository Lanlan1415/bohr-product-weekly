"""Measure an actual DOCX/TeX template without changing the audit verdict.

This is a standalone evidence probe for formatfit.py, not a second format engine.
It reuses formatfit.inspect_docx/template_requirements and adds six per-template
observations plus content-unit identities.  It never applies a template, never
writes inside the supplied input directory, and never claims visual inspection.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import formatfit as F  # noqa: E402

Q, NS = F.Q, F.NS
FIELDS = ("margins", "font", "heading_styles", "toc", "page_numbers", "export_format")
TEXT = "not applicable: TeX source template"
UNVERIFIED = "unverified: no measured file evidence"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _row(field: str, status: str, required: Any, observed: Any, evidence: str) -> dict[str, Any]:
    return {"field": field, "required": required, "observed": observed,
            "status": status, "evidence": evidence}


def _style_names(info: dict[str, Any]) -> list[dict[str, Any]]:
    names = {row["style"] for row in info["headings"] if row.get("style")}
    return [{"style_id": sid, "name": sid.replace("Heading", "heading ")}
            for sid in sorted(names)]


def measure_template(path: Path) -> dict[str, Any]:
    """Return itemized, real-file evidence; do not infer unseen template fields."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        info = F.inspect_docx(path)
        observed = info["observed"]
        extracted, source = F.template_requirements(path)
        # Reuse the extractor so margins/font recognition stays aligned with
        # the primary engine; this probe adds evidence, not a second engine.
        margins = copy.deepcopy(extracted.get("margin_mm"))
        font = extracted.get("font")
        headings = _style_names(info)
        toc = any(re.search(r"\bTOC\b", instruction, re.I)
                  for instruction in info["instructions"])
        page = any(re.search(r"\bPAGE\b", instruction, re.I)
                   for instruction in info["instructions"])
        return {
            "template_path": str(path.resolve()), "sha256": _sha(path),
            "format": "docx", "measurement_method": source["kind"],
            "items": {
                "margins": _row("margins", "pass" if margins is not None else "unverified",
                                None, margins, "sectPr/pgMar in the actual template"),
                "font": _row("font", "pass" if font else "unverified", None, font,
                             "docDefaults/Normal rFonts in styles.xml; not font embedding"),
                "heading_styles": _row("heading_styles", "pass" if headings else "unverified",
                                       None, headings, "paragraph pStyle plus named Heading styles"),
                "toc": _row("toc", "pass" if toc else "fail", None, toc,
                            "TOC field instruction; cached page numbers were not refreshed"),
                "page_numbers": _row("page_numbers", "pass" if page else "fail", None, page,
                                     "PAGE field instruction; visual pagination not inspected"),
                "export_format": _row("export_format", "pass", None, "docx",
                                      "actual input suffix; no export was performed by this probe"),
            },
            "source_paragraphs": len(info["paragraphs"]),
            "measured_properties": copy.deepcopy(observed),
            "limits": ["OOXML/source evidence only; no rendering or visual inspection",
                       "an absent TOC/PAGE field is a measured absence, not proof of a template violation"],
        }
    if suffix in {".tex", ".sty", ".cls", ".txt"}:
        extracted, source = F.template_requirements(path)
        text = path.read_text(encoding="utf-8-sig")
        lines = text.splitlines()

        def line(pattern: str) -> str:
            return next((line.strip() for line in lines if re.search(pattern, line)), "")

        # A TeX template can declare heading depth without defining HeadingN styles.
        sec = re.search(r"\\setcounter\{secnumdepth\}\{(\d+)\}", text)
        heading = {"secnumdepth": int(sec.group(1)) if sec else None,
                   "declaration": line(r"\\setcounter\{secnumdepth\}") or None}
        toc = bool(re.search(r"\\tableofcontents\b", text))
        page = bool(re.search(r"\\(?:pagestyle|pagenumbering)\b", text))
        return {
            "template_path": str(path.resolve()), "sha256": _sha(path),
            "format": "tex_source", "measurement_method": source["kind"],
            "items": {
                "margins": _row("margins", "pass" if extracted.get("margin_mm") is not None else "unverified",
                                None, extracted.get("margin_mm"), "geometry declaration in template source"),
                "font": _row("font", "pass" if extracted.get("font") else "unverified",
                             None, extracted.get("font"), "setmainfont declaration; availability/embedding not checked"),
                "heading_styles": _row("heading_styles", "pass" if sec else "unverified",
                                       None, heading, "secnumdepth source declaration; no DOCX style binding inferred"),
                "toc": _row("toc", "pass" if toc else "fail", None, toc,
                            "tableofcontents command presence; not a compiled TOC"),
                "page_numbers": _row("page_numbers", "pass" if page else "fail", None, page,
                                     "pagestyle/pagenumbering presence; no rendered page number inspected"),
                "export_format": _row("export_format", "unverified", None, None,
                                      "TeX source does not declare or prove the final export format"),
            },
            "source_paragraphs": len(lines),
            "measured_properties": copy.deepcopy(extracted),
            "limits": ["TeX source recognition only; no compilation, rendering or visual inspection",
                       "TOC/page-number command presence is not proof that the compiled PDF is usable"],
        }
    raise ValueError(f"unsupported template format: {suffix or '(none)'}")


def _unit_identities(info: dict[str, Any], path: Path) -> dict[str, list[dict[str, Any]]]:
    """Measure structural identities, not just counts, from the actual DOCX."""
    with zipfile.ZipFile(path) as zf:
        document = ET.fromstring(zf.read("word/document.xml"))
        names = set(zf.namelist())

        def drawing_key(el: ET.Element) -> str:
            for node in el.iter():
                for attr, value in node.attrib.items():
                    if attr.rsplit("}", 1)[-1] in {"embed", "id"} and value:
                        return value
            return ET.tostring(el, encoding="unicode")

        drawings = document.findall(".//w:drawing", NS) + document.findall(".//w:pict", NS)
        figures = sorted(drawing_key(el) for el in drawings)
        tables = sorted(" | ".join(F._text_of(el).split())
                        for el in document.findall(".//w:tbl", NS))
        equations = sorted(re.sub(r"\s+", "", "".join(
            (node.text or "") for node in el.iter() if node.tag.rsplit("}", 1)[-1] == "t")).strip()
            for el in document.findall(".//m:oMath", NS))
        revisions = sorted(f"{el.tag.rsplit('}', 1)[-1]}:{F._text_of(el)}"
                           for el in document.iter()
                           if el.tag in {Q("ins"), Q("del")})
        field_instructions = [re.sub(r"\s+", " ", node.text or "").strip()
                              for node in document.iter() if node.tag == Q("instrText")]
        field_instructions.extend(re.sub(r"\s+", " ", node.get(Q("instr")) or "").strip()
                                  for node in document.findall(".//w:fldSimple", NS))
        fields = sorted(instruction for instruction in field_instructions if instruction)
        embedded = sorted(" | ".join(F._text_of(el).split())
                          for el in document.findall(".//w:object", NS))
        footnotes = []
        if "word/footnotes.xml" in names:
            foot = ET.fromstring(zf.read("word/footnotes.xml"))
            footnotes = sorted(f"{el.get(Q('id'))}:{' '.join(F._text_of(el).split())}"
                               for el in foot.findall("w:footnote", NS)
                               if F._float(el.get(Q("id"))) is None or F._float(el.get(Q("id"))) > 0)
        comments = []
        if "word/comments.xml" in names:
            comments = sorted(f"{el.get(Q('id'))}:{' '.join(F._text_of(el).split())}"
                              for el in ET.fromstring(zf.read("word/comments.xml")).findall("w:comment", NS))
        # Section identity is structural (type/references), not page geometry:
        # changing margins is the intended operation and is measured separately.
        sections = []
        for sect in document.findall(".//w:sectPr", NS):
            stable = copy.deepcopy(sect)
            for child in list(stable):
                if child.tag in {Q("pgMar"), Q("pgSz"), Q("cols")}:
                    stable.remove(child)
            sections.append(ET.tostring(stable, encoding="unicode"))
        sections.sort()
    return {"figures": figures, "tables": tables, "equations": equations,
            "footnotes": footnotes, "comments": comments, "revisions": revisions,
            "fields": fields, "section_breaks": sections, "embedded": embedded}


def conservation(before_path: Path, after_path: Path) -> dict[str, Any]:
    before, after = F.inspect_docx(before_path), F.inspect_docx(after_path)
    left, right = _unit_identities(before, before_path), _unit_identities(after, after_path)
    rows = []
    for kind in F.UNIT_KINDS:
        a, b = Counter(left[kind]), Counter(right[kind])
        rows.append({"kind": kind,
                     "before_count": before["units"].get(kind, 0),
                     "after_count": after["units"].get(kind, 0),
                     "before_identity_count": sum(a.values()),
                     "after_identity_count": sum(b.values()),
                     "missing_identities": sorted((a - b).elements()),
                     "added_identities": sorted((b - a).elements()),
                     "identity_preserved": a == b})
    return {
        "text_identical": before["text"] == after["text"],
        "text_before_sha256": hashlib.sha256(before["text"].encode("utf-8")).hexdigest(),
        "text_after_sha256": hashlib.sha256(after["text"].encode("utf-8")).hexdigest(),
        "all_units_preserved": all(row["identity_preserved"] for row in rows),
        "units": rows,
        "identity_method": "OOXML relationship ids/content/field instructions/section structure; page geometry measured separately",
        "limits": ["identity preservation is necessary, not sufficient: semantics and visual fidelity are not proven",
                   "an added TOC/PAGE field may be intentional but is still reported as an identity delta"],
    }


def compare(source: Path, output: Path) -> dict[str, Any]:
    result = conservation(source, output)
    result["sources"] = [{"kind": "before", "path": str(source.resolve()), "sha256": _sha(source)},
                         {"kind": "after", "path": str(output.resolve()), "sha256": _sha(output)}]
    result["ok"] = result["text_identical"] and result["all_units_preserved"]
    return result


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", required=True, help="actual .docx/.tex/.sty/.cls template")
    parser.add_argument("--before", help="original DOCX for a conversion conservation check")
    parser.add_argument("--after", help="converted DOCX; requires --before")
    parser.add_argument("--out", required=True, help="new evidence JSON path; must not be an input")
    args = parser.parse_args(argv)
    out = Path(args.out).resolve()
    template = Path(args.template).resolve()
    before = Path(args.before).resolve() if args.before else None
    after = Path(args.after).resolve() if args.after else None
    if bool(before) != bool(after):
        parser.error("--before and --after must be supplied together")
    inputs = [template] + [p for p in (before, after) if p is not None]
    if out in inputs:
        parser.error("--out must not overwrite a template or manuscript input")
    for path in inputs:
        if not path.is_file():
            parser.error(f"input is not a readable file: {path}")
    payload = measure_template(template)
    payload["conversion_conservation"] = compare(before, after) if before and after else None
    payload["ok"] = payload["conversion_conservation"] is None or payload["conversion_conservation"]["ok"]
    _write(out, payload)
    print(json.dumps({"ok": payload["ok"], "template": str(template), "evidence": str(out),
                      "measured_fields": list(payload["items"]),
                      "conservation": None if payload["conversion_conservation"] is None else {
                          "text_identical": payload["conversion_conservation"]["text_identical"],
                          "all_units_preserved": payload["conversion_conservation"]["all_units_preserved"]}},
                     ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
