#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy pathway, plus negatives.

Positive path: make_figure really renders a PNG preview (EXAMPLE ONLY, not an
official case) plus PDF and the layered editable SVG from ledger.json +
layout.json -> assemble embeds the pathway_check -> validate passes ->
rendered bytes are sanity-checked (PNG/PDF magic, SVG keeps real <text> and
data-source provenance).

Negative tests (all must be CAUGHT by pathway_check on a corrupted copy of
the figure):
  1. synonym naming       -- a node <text> drawn as the alias "ERK1/2" instead
                             of the canonical "ERK" -> P9 (and P4)
  2. semantic arrow flip  -- the "结合" (bind) edge rewritten to an activating
                             arrow -> P6 (arrow_kind_semantics)
  3. reversed direction   -- the U0126->MEK inhibitory line's start/end
                             coordinates swapped -> P7 (direction geometry)
  4. legend mismatch      -- a legend swatch color changed so it no longer
                             matches the node fill of that etype -> P10
  5. undrawn relation     -- a whole edge group removed from the SVG -> P5
  6. compartment error    -- the receptor rect moved into the cytosol panel
                             (跨膜受体画进胞质) -> P8

Honest-degradation check: an inventory carrying export_unavailable (matplotlib
missing) must assemble to status=partial, never success.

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


def run(args: list, iso: bool = True) -> tuple:
    cmd = [PY] + (["-I"] if iso else []) + args
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def mpl_flags():
    """matplotlib may live in user site (invisible under -I) or system site."""
    for extra in (["-I"], []):
        proc = subprocess.run([PY] + extra + ["-c", "import matplotlib"],
                              capture_output=True)
        if proc.returncode == 0:
            return extra
    return None


def group_slice(svg: str, marker: str) -> tuple:
    i = svg.find(marker)
    if i < 0:
        raise SystemExit("marker not found in svg: %s" % marker)
    start = svg.rfind('<g id="', 0, i)
    end = svg.find("</g>", i) + len("</g>")
    return start, end


def edit_group(svg: str, marker: str, fn) -> str:
    a, b = group_slice(svg, marker)
    return svg[:a] + fn(svg[a:b]) + svg[b:]


def main() -> int:
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flags = mpl_flags()
        mode = ("unavailable" if flags is None else
                ("-I (system site)" if flags else "plain python (user site)"))
        print("[render] matplotlib probe:", mode)

        base = work / "fig"
        code, out = run([str(HERE / "make_figure.py"),
                         "--ledger", str(EX / "ledger.json"),
                         "--layout", str(EX / "layout.json"),
                         "--out", str(base)], iso=bool(flags))
        print("[make_figure]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        svg_path = Path(str(base) + ".svg")
        if not svg_path.is_file():
            failures.append("make_figure produced no SVG")
        exports = [str(base) + ".png", str(base) + ".pdf", str(base) + ".svg"]
        degrade = flags is None
        if not degrade:
            if code != 0:
                failures.append("make_figure exit %d: %s" % (code, out[-400:]))
            png = Path(exports[0]).read_bytes()
            pdf = Path(exports[1]).read_bytes()
            svg = svg_path.read_bytes()
            if not png.startswith(b"\x89PNG"):
                failures.append("rendered PNG lacks PNG magic bytes")
            if len(png) < 20000:
                failures.append("rendered PNG preview suspiciously small (%d B)" % len(png))
            if not pdf.startswith(b"%PDF"):
                failures.append("rendered PDF lacks %PDF magic bytes")
            if b"<svg" not in svg or b"<text" not in svg or b"data-source" not in svg:
                failures.append("SVG is not a provenance-carrying editable source")
            print("[render] PNG=%dB PDF=%dB SVG=%dB magic+text+provenance OK"
                  % (len(png), len(pdf), len(svg)))
        else:
            print("[render] no renderer: honest export_unavailable path")

        # Positive: assemble + validate (audit embeds into result.json).
        result = work / "result.json"
        code_a, out_a = run([str(HERE / "assemble_result.py"),
                             "--case", str(EX / "case.json"),
                             "--input-root", str(EX),
                             "--ledger", str(EX / "ledger.json"),
                             "--layout", str(EX / "layout.json"),
                             "--figure-base", str(base),
                             "--source", str(EX / "source.txt"),
                             "--work", str(work / "w"), "--output", str(result)])
        if code_a != 0:
            failures.append("assemble exit %d: %s" % (code_a, out_a[-400:]))
        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)
        payload = json.loads(result.read_text(encoding="utf-8"))
        expected_status = "partial" if degrade else "success"
        if payload.get("status") != expected_status:
            failures.append("toy should be %s, got %s (%s)"
                            % (expected_status, payload.get("status"),
                               payload.get("status_reason")))
        if expected_status == "success" and payload.get("pathway_audit", {}).get("all_pass") is not True:
            failures.append("positive chain must embed an all-pass audit")

        # Negative helper: corrupt a copy of the SVG, audit must fail with id.
        def negative(name, corrupt, expect_id):
            svg = svg_path.read_text(encoding="utf-8")
            try:
                dirty = corrupt(svg)
            except Exception as exc:
                failures.append("%s: corruption failed: %s" % (name, exc))
                return
            p = work / ("bad_%s.svg" % name)
            p.write_text(dirty, encoding="utf-8")
            code_n, out_n = run([str(HERE / "pathway_check.py"),
                                 "--ledger", str(EX / "ledger.json"),
                                 "--layout", str(EX / "layout.json"),
                                 "--svg", str(p),
                                 "--source", str(EX / "source.txt"),
                                 "--exports", ",".join(exports)])
            caught = code_n == 1 and expect_id in out_n
            print("[negative]", name, "CAUGHT" if caught else "MISSED")
            if not caught:
                failures.append("%s not caught (exit %d): %s"
                                % (name, code_n, out_n[-300:]))

        # N1 synonym drawn instead of the canonical name.
        negative("synonym-naming",
                 lambda s: s.replace(">ERK</text>", ">ERK1/2</text>"),
                 "P9")

        # N2 semantic arrow flip: the bind edge (R1) drawn as activating.
        def flip_r1(seg):
            if 'data-arrow="bind"' not in seg:
                raise ValueError("R1 bind arrow not found")
            return seg.replace('data-arrow="bind"', 'data-arrow="activ"')
        negative("arrow-kind-flip",
                 lambda s: edit_group(s, 'data-rel="R1"', flip_r1), "P6")

        # N3 reversed direction: swap the R10 (U0126 inhib MEK) line endpoints.
        def swap_r10(seg):
            m = re.search(r'x1="([-\d.]+)" y1="([-\d.]+)" '
                          r'x2="([-\d.]+)" y2="([-\d.]+)"', seg)
            if not m:
                raise ValueError("R10 line not found")
            return seg.replace(m.group(0), 'x1="%s" y1="%s" x2="%s" y2="%s"' % (
                m.group(3), m.group(4), m.group(1), m.group(2)))
        negative("arrow-direction-reversed",
                 lambda s: edit_group(s, 'data-rel="R10"', swap_r10),
                 "P7")

        # N4 legend mismatch: kinase swatch recolored away from the node fill.
        def legend_flip(s):
            i = s.find('data-kind="legend"')
            j = s.find("#fadbd8", i)
            if i < 0 or j < 0:
                raise ValueError("legend swatch not found")
            return s[:j] + "#00ff00" + s[j + 7:]
        negative("legend-color-mismatch", legend_flip, "P10")

        # N5 undrawn relation: delete the R5 (Ras activates RAF) edge group.
        def drop_r5(s):
            a, b = group_slice(s, 'data-rel="R5"')
            return s[:a] + s[b:]
        negative("undrawn-relation", drop_r5, "P5")

        # N6 compartment error: receptor moved out of the membrane panel.
        negative("receptor-out-of-membrane",
                 lambda s: s.replace('<rect x="250" y="210"', '<rect x="250" y="410"'),
                 "P8")

        # Honest degradation: export_unavailable must assemble to partial.
        if not degrade:
            inv = json.loads(Path(str(base) + "_inventory.json")
                             .read_text(encoding="utf-8"))
            inv["exports"] = []
            inv["export_unavailable"] = "matplotlib missing; SVG+ledger only"
            base2 = str(work / "figdeg")
            Path(str(base2) + "_inventory.json").write_text(
                json.dumps(inv, ensure_ascii=False), encoding="utf-8")
            res = work / "r_deg.json"
            code_d, out_d = run([str(HERE / "assemble_result.py"),
                                 "--case", str(EX / "case.json"),
                                 "--input-root", str(EX),
                                 "--ledger", str(EX / "ledger.json"),
                                 "--layout", str(EX / "layout.json"),
                                 "--figure-base", base2,
                                 "--source", str(EX / "source.txt"),
                                 "--work", str(work / "w"), "--output", str(res)])
            d = json.loads(res.read_text(encoding="utf-8")) if res.is_file() else {}
            ok = code_d == 0 and d.get("status") == "partial" and \
                "export_unavailable" in (d.get("status_reason") or "")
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
