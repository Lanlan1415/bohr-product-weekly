#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy apparatus, plus negatives.

Positive path: figure_build really renders SVG (editable source) + PNG(300dpi)
+ PDF into a temp dir from examples/minimal/ledger.json (EXAMPLE ONLY, not an
official case) -> assemble re-runs apparatus_check and embeds the audit ->
validate passes -> rendered bytes sanity-checked (PNG/PDF magic, SVG keeps
real <text>, edges/boxes carry data-source provenance).

Negative tests (all must be CAUGHT -- the audit reads the shipped SVG bytes,
never the builder's intentions):
  1. flow arrow reversed    -- data-from/data-to swapped on a drawn edge
                               -> A3 (attributes) + A3b (geometry) fire
  2. ghost part             -- a drawn node absent from the ledger -> A1
  3. ledger part not drawn  -- a part group removed from the SVG -> A2
  4. dangling flow          -- a ledger flow edge removed from the SVG -> A4
  5. step number tampered   -- data-step="3" rewritten to "9" -> A5b
  6. missing export         -- mapping claims a nonexistent PNG -> A7
  7. hallucinated quote     -- ledger quote invented, figure rebuilt from the
                               tampered ledger -> A6 still fires
  8. honest degradation     -- export_unavailable mapping assembles to
                               status=partial, never success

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
    """matplotlib may live in user site (invisible under -I) or system site."""
    for extra in (["-I"], []):
        proc = subprocess.run([PY] + extra + ["-c", "import matplotlib"],
                              capture_output=True)
        if proc.returncode == 0:
            return extra
    return None


def audit_out(result_path: Path) -> dict:
    return json.loads(result_path.read_text(encoding="utf-8"))


def uncertainty_has(payload: dict, needle: str) -> bool:
    return any(needle in (u.get("reason") or "")
               for u in payload.get("uncertainty", []))


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flags = mpl_flags()
        mode = ("unavailable" if flags is None else
                ("-I (system site)" if flags else "plain python (user site)"))
        print("[render] matplotlib probe:", mode)

        base = work / "fig"
        ledger = EX / "ledger.json"
        source = EX / "source.txt"
        if flags is not None:
            code, out = run([str(HERE / "figure_build.py"), "--ledger", str(ledger),
                             "--source", str(source), "--out", str(base)],
                            iso=bool(flags))
            print("[figure_build]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
            if code != 0:
                failures.append("figure_build exit %d: %s" % (code, out[-400:]))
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
            if 'data-from="P1"' not in svg.decode("utf-8", "replace"):
                failures.append("SVG flows lack data-from provenance")
            print("[render] PNG=%dB PDF=%dB SVG=%dB magic+text+provenance OK" %
                  (len(png), len(pdf), len(svg)))
        mapping_path = Path(str(base) + "_mapping.json")
        mapping = json.loads(mapping_path.read_text(encoding="utf-8")) \
            if mapping_path.is_file() else None
        if mapping is None:
            # No renderer anywhere: build the SVG-only deliverable (stdlib
            # path) and prove honest degradation below.
            code, out = run([str(HERE / "figure_build.py"), "--ledger", str(ledger),
                             "--source", str(source), "--out", str(base)])
            if code != 1:
                failures.append("figure_build without matplotlib must exit 1 "
                                "(honest export_unavailable), got %d" % code)
            mapping = json.loads(mapping_path.read_text(encoding="utf-8"))

        # ---- positive chain: assemble + validate -> success
        result = work / "result.json"
        code, out = run([str(HERE / "assemble_result.py"),
                         "--case", str(EX / "case.json"),
                         "--input-root", str(EX),
                         "--ledger", str(ledger), "--source", str(source),
                         "--svg", str(base) + ".svg",
                         "--mapping", str(mapping_path),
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
        expected = "partial" if mapping.get("export_unavailable") else "success"
        payload = audit_out(result)
        if payload.get("status") != expected:
            failures.append("toy should be %s, got %s (%s)" % (
                expected, payload.get("status"), payload.get("status_reason")))

        svg_text = (base.with_suffix(".svg")).read_text(encoding="utf-8")

        # ---- negative 1: flow arrow reversed (hand-edited SVG)
        bad_svg = svg_text.replace('data-from="P1" data-to="P2"',
                                   'data-from="P2" data-to="P1"', 1)
        rev = work / "rev.svg"
        rev.write_text(bad_svg, encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(rev),
                         "--mapping", str(mapping_path)])
        caught = code == 1 and "A3" in out
        print("[negative] flow arrow reversed", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("reversed flow not caught: %s" % out[-300:])

        # ---- negative 2: ghost part (invented equipment drawn)
        ghost = ('<g id="el-901" data-kind="node" data-layer="parts" '
                 'data-label="Ghost Cold Trap" data-node-id="PX" '
                 'data-source="fabricated">'
                 '<rect x="800" y="300" width="120" height="60" fill="#fff" stroke="#555"/>'
                 '<text x="860" y="335" font-size="14" text-anchor="middle">Ghost Cold Trap</text>'
                 '</g></svg>')
        gh = work / "ghost.svg"
        gh.write_text(svg_text.replace("</svg>", ghost), encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(gh),
                         "--mapping", str(mapping_path)])
        caught = code == 1 and "A1" in out
        print("[negative] ghost part", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("ghost part not caught")

        # ---- negative 3: ledger part removed from the figure
        strip = re.compile(
            r'<g id="el-\d+"(?:(?!</g>).)*data-node-id="P5"(?:(?!</g>).)*</g>',
            re.S)
        bad_svg = strip.sub("", svg_text, count=1)
        if 'data-node-id="P5"' in bad_svg:
            failures.append("P5 strip regex failed")
        miss = work / "missing.svg"
        miss.write_text(bad_svg, encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(miss),
                         "--mapping", str(mapping_path)])
        caught = code == 1 and "A2" in out
        print("[negative] ledger part not drawn", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("missing part not caught")

        # ---- negative 4: a ledger flow edge removed (dangling connection)
        strip = re.compile(
            r'<g id="el-\d+"(?:(?!</g>).)*data-from="P2" data-to="P3"(?:(?!</g>).)*</g>',
            re.S)
        bad_svg = strip.sub("", svg_text, count=1)
        dang = work / "dangling.svg"
        dang.write_text(bad_svg, encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(dang),
                         "--mapping", str(mapping_path)])
        caught = code == 1 and "A4" in out
        print("[negative] flow edge removed (dangling)", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("dangling flow not caught")

        # ---- negative 5: step number tampered on the route strip
        bad_svg = svg_text.replace('data-step="3"', 'data-step="9"', 1)
        if 'data-step="9"' not in bad_svg:
            failures.append("step tamper regex failed")
        st = work / "step.svg"
        st.write_text(bad_svg, encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(st),
                         "--mapping", str(mapping_path)])
        caught = code == 1 and "A5" in out
        print("[negative] step number tampered", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("step tamper not caught")

        # ---- negative 6: mapping claims an export that is not on disk
        dirty = json.loads(json.dumps(mapping))
        dirty["exports"] = list(dirty.get("exports", [])) + [str(work / "nope.png")]
        mfile = work / "mapping_export.json"
        mfile.write_text(json.dumps(dirty, ensure_ascii=False), encoding="utf-8")
        code, out = run([str(HERE / "apparatus_check.py"), "--ledger", str(ledger),
                         "--source", str(source), "--svg", str(base) + ".svg",
                         "--mapping", str(mfile)])
        caught = code == 1 and "A7" in out
        print("[negative] missing export", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("missing export not caught")

        # ---- negative 7: hallucinated quote, figure rebuilt from it
        tampered_ledger = work / "ledger_halluc.json"
        tampered_ledger.write_text(
            ledger.read_text(encoding="utf-8").replace(
                "加热套对蒸汽发生器供热", "加热套以 2 kW 恒定功率持续供热（转述）"),
            encoding="utf-8")
        base2 = work / "fig2"
        run([str(HERE / "figure_build.py"), "--ledger", str(tampered_ledger),
             "--source", str(source), "--out", str(base2)], iso=bool(flags))
        code, out = run([str(HERE / "apparatus_check.py"),
                         "--ledger", str(tampered_ledger), "--source", str(source),
                         "--svg", str(base2) + ".svg",
                         "--mapping", str(base2) + "_mapping.json"])
        caught = code == 1 and "A6" in out
        print("[negative] hallucinated quote (rebuilt figure)", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("hallucinated quote not caught")

        # ---- honest degradation: export_unavailable must assemble to partial
        deg = json.loads(json.dumps(mapping))
        deg["exports"] = [p for p in deg.get("exports", []) if str(p).endswith(".svg")]
        deg["export_unavailable"] = "matplotlib missing; SVG + ledger + mapping only"
        mfile = work / "mapping_deg.json"
        mfile.write_text(json.dumps(deg, ensure_ascii=False), encoding="utf-8")
        code, out = run([str(HERE / "assemble_result.py"),
                         "--case", str(EX / "case.json"), "--input-root", str(EX),
                         "--ledger", str(ledger), "--source", str(source),
                         "--svg", str(base) + ".svg", "--mapping", str(mfile),
                         "--work", str(work / "w2"), "--output", str(work / "r_deg.json")])
        d = audit_out(work / "r_deg.json") if (work / "r_deg.json").is_file() else {}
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
