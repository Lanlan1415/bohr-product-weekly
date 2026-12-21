"""EXAMPLE ONLY: continuation-cell ownership and layout-boundary regression.

All PDFs are generated here from synthetic text/geometry. No official answer or
score is included. Run with a Python environment containing PyMuPDF >= 1.23.
"""
from __future__ import annotations
import json
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "pdfparse.py"
try:
    import pymupdf as fitz
except ImportError:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            import fitz
    except ImportError:
        fitz = None


def table(page, y, caption, values, header=("Arm", "Value")):
    if caption:
        page.insert_text((60, y - 8), caption, fontsize=9)
    height = 28 * (len(values) + 1)
    for yy in (y + 28 * i for i in range(len(values) + 2)):
        page.draw_line((60, yy), (550, yy), width=.7)
    for x in (60, 300, 550):
        page.draw_line((x, y), (x, y + height), width=.7)
    for x, text in zip((70, 310), header):
        page.insert_text((x, y + 18), text, fontsize=9)
    for row, pair in enumerate(values):
        for x, text in zip((70, 310), pair):
            page.insert_text((x, y + 46 + 28 * row), text, fontsize=9)


def run(root, case):
    (root / "case.json").write_text(json.dumps(case), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-I", "-B", str(CLI), "parse", "--case", str(root / "case.json"),
                           "--out", str(root / "out")], capture_output=True, text=True, timeout=120)
    result = json.loads((root / "out" / "result.json").read_text(encoding="utf-8"))
    return proc, result


def base_case():
    return {"case_id": "example-only", "section": "pdf_parse", "pdf_path": "paper.pdf",
            "output_contract": ["case_id", "status", "reading_result", "evidence_and_boundaries"]}


def continuation_case(root, second_caption):
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    table(p1, 100, "Table 1. Outcomes", [("A", "1.0"), ("B", "2.0")])
    p2 = doc.new_page(width=612, height=792)
    table(p2, 100, second_caption, [("C", "3.0")])
    doc.save(root / "paper.pdf")
    doc.close()
    return run(root, base_case())


def check_explicit_repeated_header(root):
    proc, result = continuation_case(root, "Table 1. Outcomes (continued)")
    assert proc.returncode == 3, proc.stdout
    assert len(result["tables"]) == 1
    t = result["tables"][0]
    assert t["row_count"] == 4 and len(t["cells"]) == 8
    assert t["rows"][-1][0] == "C" and sum(row == ["Arm", "Value"] for row in t["rows"]) == 1
    added = [c for c in t["cells"] if c.get("source_table_id")]
    assert len(added) == 2 and all(c["row"] == 3 and c["source_row"] == 1 for c in added)
    assert all(c["source_locator"]["page"] == 2 and c["bbox"] for c in added)
    assert all(c["text"] != "Arm" for c in added)
    assert len(t["continuation_cells"]) == 4 and t["continuation"][0]["header_rows_skipped"] == 1


def check_caption_without_repeated_header(root):
    # A different repeated header tests caption-only continuation: the explicit
    # caption permits merging, but is not evidence for skipping a new header.
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    table(p1, 100, "Table 1. Outcomes", [("A", "one")], header=("Arm", "Baseline"))
    p2 = doc.new_page(width=612, height=792)
    table(p2, 100, "Table 1. Outcomes (continued)", [("X", "nine"), ("Y", "eight")], header=("Arm", "Follow-up"))
    doc.save(root / "paper.pdf")
    doc.close()
    proc, result = run(root, base_case())
    t = result["tables"][0]
    assert proc.returncode == 3 and t["rows"][-3:] == [["Arm", "Follow-up"], ["X", "nine"], ["Y", "eight"]]
    assert len(t["cells"]) == 10 and all(c.get("source_row") == c["row"] - 2 for c in t["cells"] if c.get("source_table_id"))


def check_multicolumn_and_scan_boundary(root):
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((40, 60), "1 Left", fontsize=13)
    p1.insert_textbox(fitz.Rect(40, 75, 285, 210), "Left alpha text remains in the left column. " * 4, fontsize=10)
    p1.insert_text((320, 60), "2 Right", fontsize=13)
    p1.insert_textbox(fitz.Rect(320, 75, 570, 210), "Right beta text follows the entire left column. " * 4, fontsize=10)
    p2 = doc.new_page(width=612, height=792)
    # No text on page 2: image-only scan must stay an unverified OCR gap.
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 2, 2), False)
    pix.clear_with(255)
    p2.insert_image(p2.rect, pixmap=pix)
    doc.save(root / "paper.pdf")
    doc.close()
    proc, result = run(root, base_case())
    assert proc.returncode == 3 and result["pages"][0]["columns"] == 2
    left = next(b for b in result["blocks"] if b.get("text", "").startswith("Left alpha"))
    right = next(b for b in result["blocks"] if b.get("text", "").startswith("Right beta"))
    assert left["locator"]["order"] < right["locator"]["order"]
    assert result["reading_result"]["scanned_pages"] == [2]
    gap = next(b for b in result["blocks"] if b.get("kind") == "scanned_page")
    assert gap["text"] == "" and gap["locator"]["page"] == 2 and gap["bbox"]
    assert any(x["page"] == 2 for x in result["evidence_and_boundaries"]["unverified"])


def check_reference_component_locators(root):
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((40, 60), "References", fontsize=13)
    page.insert_text((40, 85), "[1] Example A. First source. Journal of Synthetic Parsing 2025.", fontsize=9)
    page.insert_text((40, 130), "[2] Example B. Second source. doi:10.1000/example.two", fontsize=9)
    doc.save(root / "paper.pdf")
    doc.close()
    proc, result = run(root, base_case())
    assert proc.returncode == 0 and len(result["references"]) == 2
    first = result["references"][0]
    assert len(first["component_blocks"]) == 1
    assert [c["locator"]["page"] for c in first["component_blocks"]] == [1]


def main():
    if fitz is None:
        print("SKIP: PyMuPDF unavailable; no layout claim was tested")
        return 0
    checks = [check_explicit_repeated_header, check_caption_without_repeated_header,
              check_multicolumn_and_scan_boundary, check_reference_component_locators]
    rows = []
    with tempfile.TemporaryDirectory(prefix="p02-opt-example-") as td:
        for i, fn in enumerate(checks):
            work = Path(td) / str(i)
            work.mkdir()
            try:
                fn(work)
                rows.append({"scenario": fn.__name__, "pass": True})
            except Exception as exc:
                rows.append({"scenario": fn.__name__, "pass": False, "error": f"{type(exc).__name__}: {exc}"})
            print(("PASS" if rows[-1]["pass"] else "FAIL") + "  " + fn.__name__ + "  " + rows[-1].get("error", ""))
    report = {"schema_version": "pdf-parse-opt-bench/v1", "fixture_notice": "EXAMPLE ONLY synthetic PDFs; not official answers or scores",
              "scenarios": rows, "totals": {"passed": sum(x["pass"] for x in rows), "of": len(rows)}}
    (HERE / "report_pdf_opt_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if all(x["pass"] for x in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
