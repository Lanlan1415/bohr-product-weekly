"""EXAMPLE ONLY: synthetic DOCX/TeX template and conversion conservation smoke.

No official/hidden case is read.  Fixtures are made in a fresh temporary
directory and removed on exit; no benchmark score or official result is claimed.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
if str(PACKAGE / "scripts") not in sys.path:
    sys.path.insert(0, str(PACKAGE / "scripts"))
import formatfit as F  # noqa: E402
import template_probe as P  # noqa: E402

_spec = importlib.util.spec_from_file_location("formatfit_example", PACKAGE / "examples" / "run_minimal.py")
EX = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(EX)

NAMESPACES = ("xmlns:w", "xmlns:m", "xmlns:r")
PARAGRAPHS = [
    ("Introduction", "Heading1"),
    ("EXAMPLE ONLY. We study 3 mM and preserve equations, figures, tables and footnotes.", None),
    ("Methods", "Heading1"),
    ("Use the supplied template; do not infer hidden content.", None),
]
TEX = r"""% EXAMPLE ONLY: synthetic TeX template
\documentclass[11pt]{article}
\usepackage[margin=25mm]{geometry}
\usepackage{fontspec}
\setmainfont{Liberation Serif}
\setstretch{1.5}
\setcounter{secnumdepth}{2}
\pagestyle{plain}
\bibliographystyle{plain}
\begin{document}
\tableofcontents
\section{Introduction}
EXAMPLE ONLY. Synthetic template body.
\end{document}
"""


def write_synthetic_docx(path: Path, *, damaged: bool = False,
                         margin_mm: int = 25, font: str = "Liberation Serif") -> None:
    """Generate real OOXML relationships and nine content-unit identities."""
    EX.write_demo_docx(path, margin_mm=margin_mm, font=font, size_pt=11,
                       paragraphs=PARAGRAPHS, figure=False, toc=True, page_number=True)
    with __import__("zipfile").ZipFile(path) as zf:
        blobs = {info.filename: zf.read(info.filename) for info in zf.infolist()}
    doc = blobs["word/document.xml"].decode("utf-8")
    doc = doc.replace(f' xmlns:m="{F.M}"', "", 1)
    doc = doc.replace("<w:document ", f'<w:document xmlns:m="{F.M}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" ', 1)
    # Keep the helper's styled paragraphs and append the additional units.
    body_start = doc.index("<w:body>") + len("<w:body>")
    extras = []
    if not damaged:
        extras.extend([
            '<w:p><w:r><w:t xml:space="preserve">Figure 1 Demo</w:t></w:r></w:p>',
            '<w:p><w:r><w:drawing><wp:inline><wp:extent cx="9525" cy="9525"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:nvPicPr><pic:cNvPr id="101" name="example.png"/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="rIdExampleImage"/></pic:blipFill>'
            '<pic:spPr/></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>',
            '<w:p><w:r><w:t xml:space="preserve">Table 1 Demo</w:t></w:r></w:p>',
            '<w:tbl><w:tblPr/><w:tr><w:tc><w:p><w:r><w:t>EXAMPLE table alpha</w:t></w:r></w:p></w:tc></w:tr></w:tbl>',
            '<w:p><w:r><w:footnoteReference w:id="2"/></w:r></w:p>',
            '<w:p><w:r><w:commentReference w:id="0"/></w:r></w:p>',
            '<w:p><w:ins><w:r><w:t>EXAMPLE insertion</w:t></w:r></w:ins></w:p>',
            '<w:p><w:r><w:del><w:r><w:delText>EXAMPLE deletion</w:delText></w:r></w:del></w:r></w:p>',
            '<w:p><w:r><w:fldSimple w:instr="EXAMPLEFIELD"/></w:r></w:p>',
            '<w:p><w:r><w:object><w:pict><w:txbxContent/></w:pict></w:object></w:r></w:p>',
            '<m:oMathPara><m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath></m:oMathPara>',
        ])
    if damaged:
        # Count-preserving identity swap: two tables remain two tables, but one
        # table's content is replaced.  This is the old count-only blind spot.
        extras.extend([
            '<w:p><w:r><w:t>Figure 1 Demo</w:t></w:r></w:p>',
            '<w:p><w:r><w:t>Table 1 Demo</w:t></w:r></w:p>',
            '<w:tbl><w:tblPr/><w:tr><w:tc><w:p><w:r><w:t>EXAMPLE table beta</w:t></w:r></w:p></w:tc></w:tr></w:tbl>',
        ])
    insert = body_start
    doc = doc[:insert] + "".join(extras) + doc[insert:]
    blobs["word/document.xml"] = doc.encode("utf-8")
    if not damaged:
        foot = (f'<?xml version="1.0" encoding="UTF-8"?><w:footnotes xmlns:w="{F.W}">'
                '<w:footnote w:id="1"><w:p><w:r><w:t>separator</w:t></w:r></w:p></w:footnote>'
                '<w:footnote w:id="2"><w:p><w:r><w:t>EXAMPLE footnote alpha</w:t></w:r></w:p></w:footnote>'
                '</w:footnotes>')
        comments = (f'<?xml version="1.0" encoding="UTF-8"?><w:comments xmlns:w="{F.W}">'
                    '<w:comment w:id="0"><w:p><w:r><w:t>EXAMPLE comment alpha</w:t></w:r></w:p></w:comment></w:comments>')
        blobs["word/footnotes.xml"] = foot.encode("utf-8")
        blobs["word/comments.xml"] = comments.encode("utf-8")
        types = blobs["[Content_Types].xml"].decode("utf-8")
        types = types.replace("</Types>",
            '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
            '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/></Types>')
        blobs["[Content_Types].xml"] = types.encode("utf-8")
        rels = blobs["word/_rels/document.xml.rels"].decode("utf-8")
        rels = rels.replace("</Relationships>",
            '<Relationship Id="rIdFoot" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>'
            '<Relationship Id="rIdComments" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/></Relationships>')
        blobs["word/_rels/document.xml.rels"] = rels.encode("utf-8")
        blobs["word/media/example.png"] = b"EXAMPLE ONLY synthetic image bytes"
        types = blobs["[Content_Types].xml"].decode("utf-8").replace("</Types>",
            '<Default Extension="png" ContentType="image/png"/></Types>')
        blobs["[Content_Types].xml"] = types.encode("utf-8")
        rels = blobs["word/_rels/document.xml.rels"].decode("utf-8").replace("</Relationships>",
            '<Relationship Id="rIdExampleImage" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/example.png"/></Relationships>')
        blobs["word/_rels/document.xml.rels"] = rels.encode("utf-8")
    with __import__("zipfile").ZipFile(path, "w", __import__("zipfile").ZIP_DEFLATED) as zf:
        for name, blob in blobs.items():
            zf.writestr(name, blob)


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory(prefix="format-template-EXAMPLE-ONLY-") as td:
        root = Path(td)
        source = root / "source.docx"
        template = root / "template.docx"
        tex = root / "template.tex"
        output = root / "adapted.docx"
        write_synthetic_docx(source)
        write_synthetic_docx(template, margin_mm=30)
        tex.write_text(TEX, encoding="utf-8")

        def check(name: str, ok: bool, **details: object) -> None:
            rows.append({"scenario": name, "pass": bool(ok), **details})

        measured = P.measure_template(template)
        check("real_docx_six_items_measured",
              len(measured["items"]) == 6
              and abs(measured["items"]["margins"]["observed"]["top"] - 30) < 0.01
              and measured["items"]["font"]["observed"] == "Liberation Serif"
              and measured["items"]["heading_styles"]["status"] == "pass"
              and measured["items"]["toc"]["observed"] is True
              and measured["items"]["page_numbers"]["observed"] is True
              and measured["items"]["export_format"]["observed"] == "docx")
        tex_measured = P.measure_template(tex)
        check("real_tex_source_six_items_measured",
              len(tex_measured["items"]) == 6
              and tex_measured["items"]["margins"]["observed"] == 25
              and tex_measured["items"]["font"]["observed"] == "Liberation Serif"
              and tex_measured["items"]["heading_styles"]["observed"]["secnumdepth"] == 2
              and tex_measured["items"]["toc"]["observed"] is True
              and tex_measured["items"]["page_numbers"]["observed"] is True
              and tex_measured["items"]["export_format"]["status"] == "unverified")

        spec = {
            "case_id": "EXAMPLE-ONLY-synthetic-template", "apply": True,
            "source_file": str(source), "template_file": str(template),
            "template": {"spec": {"export_format": "docx"}},
            "output_contract": {"case_id": "id", "revised_manuscript": "engine",
                                "compliance": "engine", "export_record": "engine"},
        }
        result = F.build(spec, root / "out")
        output = Path(result["deliverable"]["path"])
        check("legacy_apply_still_clean_and_contract_unchanged",
              result["status"] == "clean"
              and result["content_preservation"]["all_units_preserved"]
              and set(result["output_contract_fields"]) == set(spec["output_contract"]))
        # A synthetic format-only export must preserve both bodies and all nine
        # unit families; the probe also checks the requested margin was applied.
        kept = P.conservation(source, output)
        expected_geometry = P.measure_template(template)["measured_properties"]["margin_mm"]
        check("conversion_body_and_nine_identity_families_conserved",
              kept["text_identical"] and kept["all_units_preserved"]
              and P.measure_template(output)["measured_properties"]["margin_mm"] == expected_geometry
              and all(row["before_identity_count"] == row["after_identity_count"] for row in kept["units"]))

        damaged = root / "count_preserving_damage.docx"
        write_synthetic_docx(damaged, damaged=True)
        before_info, after_info = F.inspect_docx(source), F.inspect_docx(damaged)
        caught = P.conservation(source, damaged)
        table_row = next(row for row in caught["units"] if row["kind"] == "tables")
        check("count_equal_but_table_identity_replaced_is_caught",
              not caught["all_units_preserved"]
              and before_info["units"]["tables"] == after_info["units"]["tables"] == 1
              and bool(table_row["missing_identities"]) and bool(table_row["added_identities"]))

        text_damage = root / "text_damage.docx"
        with __import__("zipfile").ZipFile(source) as zin, __import__("zipfile").ZipFile(
                text_damage, "w", __import__("zipfile").ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                blob = zin.read(info.filename)
                if info.filename == "word/document.xml":
                    blob = blob.replace(b"We study 3 mM", b"We study 9 mM")
                zout.writestr(info, blob)
        check("text_quantity_damage_is_caught", not P.conservation(source, text_damage)["text_identical"])

        evidence = root / "probe.json"
        proc = subprocess.run([sys.executable, "-I", str(PACKAGE / "scripts" / "template_probe.py"),
                               "--template", str(template), "--before", str(source),
                               "--after", str(output), "--out", str(evidence)],
                              capture_output=True, text=True, timeout=60)
        first = evidence.read_bytes()
        proc2 = subprocess.run([sys.executable, "-I", str(PACKAGE / "scripts" / "template_probe.py"),
                                "--template", str(template), "--before", str(source),
                                "--after", str(output), "--out", str(evidence)],
                               capture_output=True, text=True, timeout=60)
        check("probe_cli_deterministic",
              proc.returncode == proc2.returncode == 0 and first == evidence.read_bytes())

        # Directly verify an absent TOC/PAGE field is reported, not invented.
        for name, removed in (("missing_toc.docx", b" TOC "), ("missing_page.docx", b" PAGE ")):
            target = root / name
            with __import__("zipfile").ZipFile(source) as zin, __import__("zipfile").ZipFile(
                    target, "w", __import__("zipfile").ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    blob = zin.read(info.filename)
                    if info.filename == "word/document.xml" or info.filename == "word/footer1.xml":
                        blob = blob.replace(removed, b" ")
                    zout.writestr(info, blob)
            item = P.measure_template(target)["items"]["toc" if "toc" in name else "page_numbers"]
            check(f"{name[:-5]}_reported_absent", item["observed"] is False and item["status"] == "fail")

    for row in rows:
        print(("PASS" if row["pass"] else "FAIL") + "  " + row["scenario"])
    passed = sum(row["pass"] for row in rows)
    print(f"\n{passed}/{len(rows)} pass (EXAMPLE ONLY)")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
