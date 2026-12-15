#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy GA, plus negatives.

Positive path: ga_build really renders a single-page SVG (editable source)
+ PNG(300dpi) + PDF into a temp dir from examples/minimal/ga_workorder.json
(EXAMPLE ONLY, not an official case) -> assemble re-runs ga_check and embeds
the audit -> validate passes -> rendered bytes sanity-checked (PNG/PDF magic,
SVG keeps real <text>, panels carry data-panel-id provenance).

Negative tests (all must be CAUGHT -- the audit reads the shipped SVG bytes,
never the builder's intentions):
  1. panel out of bounds   -- a panel rect widened past the canvas -> A5
  2. hallucinated quote    -- workorder quote invented, page rebuilt from it
                              -> A2 still fires
  3. ghost entity          -- an entity chip absent from the ledger -> A3
  4. legend/color mismatch -- a legend swatch recolored -> A4
  5. reading order broken  -- data-order swapped on two panels -> A1/A1b
  6. missing export        -- manifest claims a nonexistent PNG -> A6
  7. honest degradation    -- export_unavailable assembles to status=partial

Usage:  python3 run_example.py
Exit 0 only when every check is green.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EX = PKG / "examples" / "minimal"
PY = sys.executable or "python3"


def run(args: list[str], iso: bool = True) -> tuple[int, str]:
    cmd = [PY] + (["-I"] if iso else []) + args
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def mpl_flags() -> list[str] | None:
    for extra in (["-I"], []):
        proc = subprocess.run([PY] + extra + ["-c", "import matplotlib"],
                              capture_output=True)
        if proc.returncode == 0:
            return extra
    return None


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flags = mpl_flags()
        print("[render] matplotlib probe:",
              "unavailable" if flags is None else
              ("-I (system site)" if flags else "plain python (user site)"))

        base = work / "fig"
        wo = EX / "ga_workorder.json"
        source = EX / "source.txt"
        if flags is not None:
            code, out = run([str(HERE / "ga_build.py"), "--workorder", str(wo),
                             "--source", str(source), "--out", str(base)],
                            iso=bool(flags))
            print("[ga_build]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
            if code != 0:
                failures.append("ga_build exit %d: %s" % (code, out[-400:]))
            svg = base.with_suffix(".svg").read_bytes()
            png = base.with_suffix(".png").read_bytes()
            pdf = base.with_suffix(".pdf").read_bytes()
            if b"<svg" not in svg[:512] or b"<text" not in svg:
                failures.append("SVG is not a text-layered editable source")
            if not png.startswith(b"\x89PNG"):
                failures.append("rendered PNG lacks PNG magic bytes")
            if not pdf.startswith(b"%PDF"):
                failures.append("rendered PDF lacks %PDF magic bytes")
            if len(png) < 5000:
                failures.append("rendered PNG suspiciously small (%d B)" % len(png))
            if 'data-panel-id="A"' not in svg.decode("utf-8", "replace"):
                failures.append("SVG panels lack data-panel-id provenance")
            print("[render] PNG=%dB PDF=%dB SVG=%dB magic+text+provenance OK" %
                  (len(png), len(pdf), len(svg)))
        manifest_path = Path(str(base) + "_mapping.json")
        manifest = load(manifest_path) if manifest_path.is_file() else None
        if manifest is None:
            code, out = run([str(HERE / "ga_build.py"), "--workorder", str(wo),
                             "--source", str(source), "--out", str(base)])
            if code != 1:
                failures.append("ga_build without matplotlib must exit 1 "
                                "(honest export_unavailable), got %d" % code)
            manifest = load(manifest_path)

        # ---- positive chain: assemble + validate -> success
        result = work / "result.json"
        code, out = run([str(HERE / "assemble_result.py"),
                         "--case", str(EX / "case.json"),
                         "--input-root", str(EX),
                         "--workorder", str(wo), "--source", str(source),
                         "--svg", str(base) + ".svg",
                         "--mapping", str(manifest_path),
                         "--work", str(work / "w"), "--output", str(result)])
        print("[assemble]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("assemble exit %d" % code)
        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)
        expected = "partial" if manifest.get("export_unavailable") else "success"
        payload = load(result)
        if payload.get("status") != expected:
            failures.append("toy should be %s, got %s (%s)" % (
                expected, payload.get("status"), payload.get("status_reason")))

        svg_text = (base.with_suffix(".svg")).read_text(encoding="utf-8")
        wo_dict = load(wo)
        px, py, pw, ph = wo_dict["panels"][0]["pos"]

        def audit_tampered(svg_path: Path, wo_path=wo, mapping_path=manifest_path):
            return run([str(HERE / "ga_check.py"), "--workorder", str(wo_path),
                        "--source", str(source), "--svg", str(svg_path),
                        "--mapping", str(mapping_path)])

        # ---- negative 1: panel out of canvas bounds
        bad_svg = svg_text.replace(
            'x="%g" y="%g" width="%g" height="%g"' % (px, py, pw, ph),
            'x="%g" y="%g" width="1600" height="%g"' % (px, py, ph), 1)
        if 'width="1600"' not in bad_svg:
            failures.append("bounds tamper replace failed")
        oob = work / "oob.svg"
        oob.write_text(bad_svg, encoding="utf-8")
        code, out = audit_tampered(oob)
        caught = code == 1 and "A5" in out
        print("[negative] panel out of bounds", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("out-of-bounds panel not caught: %s" % out[-300:])

        # ---- negative 2: hallucinated quote, page rebuilt from it
        tampered_wo = work / "wo_halluc.json"
        tampered_wo.write_text(
            wo.read_text(encoding="utf-8").replace(
                "肿瘤细胞对游离多柔比星（Dox）的摄取率低，心毒性限制给药剂量",
                "肿瘤细胞对游离多柔比星摄取率低（转述）"), encoding="utf-8")
        base2 = work / "fig2"
        run([str(HERE / "ga_build.py"), "--workorder", str(tampered_wo),
             "--source", str(source), "--out", str(base2)], iso=bool(flags))
        code, out = run([str(HERE / "ga_check.py"),
                         "--workorder", str(tampered_wo), "--source", str(source),
                         "--svg", str(base2) + ".svg",
                         "--mapping", str(base2) + "_mapping.json"])
        caught = code == 1 and "A2" in out
        print("[negative] hallucinated quote (rebuilt page)", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("hallucinated quote not caught")

        # ---- negative 3: ghost entity chip
        ghost = ('<g id="el-901" data-kind="node" data-layer="entities" '
                 'data-label="Ghost Receptor" data-entity-id="EX" data-in="A" '
                 'data-source="fabricated">'
                 '<rect x="60" y="300" width="120" height="28" fill="#eaf2f8" stroke="#555"/>'
                 '<text x="120" y="319" font-size="11" text-anchor="middle">Ghost Receptor</text>'
                 '</g></svg>')
        gh = work / "ghost.svg"
        gh.write_text(svg_text.replace("</svg>", ghost), encoding="utf-8")
        code, out = audit_tampered(gh)
        caught = code == 1 and "A3" in out
        print("[negative] ghost entity", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("ghost entity not caught")

        # ---- negative 4: legend swatch recolored (legend vs encoding mismatch)
        m = re.search(r'<g id="el-\d+"[^>]*data-kind="legend"[^>]*>.*?</g>',
                      svg_text, re.S)
        if not m:
            failures.append("legend group not found for tamper")
            legend_block = ""
        else:
            legend_block = m.group(0)
        tampered_legend = legend_block.replace('fill="#c0392b"', 'fill="#000000"', 1)
        bad_svg = svg_text.replace(legend_block, tampered_legend, 1)
        lg = work / "legend.svg"
        lg.write_text(bad_svg, encoding="utf-8")
        code, out = audit_tampered(lg)
        caught = code == 1 and "A4" in out
        print("[negative] legend/color mismatch", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("legend mismatch not caught")

        # ---- negative 5: reading order broken (data-order swapped 2<->3)
        bad_svg = svg_text.replace('data-order="2"', 'data-order="_T"') \
                          .replace('data-order="3"', 'data-order="2"') \
                          .replace('data-order="_T"', 'data-order="3"')
        st = work / "order.svg"
        st.write_text(bad_svg, encoding="utf-8")
        code, out = audit_tampered(st)
        caught = code == 1 and "A1" in out
        print("[negative] reading order broken", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("reading order tamper not caught")

        # ---- negative 6: manifest claims an export that is not on disk
        dirty = json.loads(json.dumps(manifest))
        dirty["exports"] = list(dirty.get("exports", [])) + [str(work / "nope.png")]
        mfile = work / "manifest_export.json"
        mfile.write_text(json.dumps(dirty, ensure_ascii=False), encoding="utf-8")
        code, out = audit_tampered(base.with_suffix(".svg"), mapping_path=mfile)
        caught = code == 1 and "A6" in out
        print("[negative] missing export", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("missing export not caught")

        # ---- honest degradation: export_unavailable must assemble to partial
        deg = json.loads(json.dumps(manifest))
        deg["exports"] = [p for p in deg.get("exports", []) if str(p).endswith(".svg")]
        deg["export_unavailable"] = "matplotlib missing; SVG + workorder + manifest only"
        mfile = work / "manifest_deg.json"
        mfile.write_text(json.dumps(deg, ensure_ascii=False), encoding="utf-8")
        code, out = run([str(HERE / "assemble_result.py"),
                         "--case", str(EX / "case.json"), "--input-root", str(EX),
                         "--workorder", str(wo), "--source", str(source),
                         "--svg", str(base) + ".svg", "--mapping", str(mfile),
                         "--work", str(work / "w2"), "--output", str(work / "r_deg.json")])
        d = load(work / "r_deg.json") if (work / "r_deg.json").is_file() else {}
        ok = (d.get("status") == "partial"
              and "export_unavailable" in (d.get("status_reason") or ""))
        print("[degrade] export_unavailable -> partial", "OK" if ok else "BROKEN")
        if not ok:
            failures.append("honest degradation did not yield partial")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
