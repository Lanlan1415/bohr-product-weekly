#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- G01 self-check (positive chain + 3 negative tests).

Positive: tokens+assets+figures -> render -> audit clean -> assemble ->
validate (status=success, 2-figure series, style tokens reusable).

Negatives (each must be CAUGHT):
  N1 off-token color injected into a delivered SVG  -> A1
  N2 entity removed from fig2                       -> A4 content altered
  N3 asset over-use (A2 placed twice more)          -> A3 count mismatch

Usage: python3 run_example.py    (exit 0 = all green)
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EX = PKG / "examples" / "minimal"
PY = sys.executable or "python3"


def run(args):
    p = subprocess.run([PY, "-I"] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main() -> int:
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        # 1 render
        code, outp = run([str(HERE / "svg_series.py"),
                          "--tokens", str(EX / "tokens.json"),
                          "--figures", str(EX / "figures.json"),
                          "--assets", str(EX / "asset_map.json"),
                          "--out-dir", str(out)])
        print("[render]", outp.strip().splitlines()[-1] if outp.strip() else "(none)")
        if code != 0:
            failures.append("render exit %d: %s" % (code, outp[:200]))
        # 2 audit clean
        code, outp = run([str(HERE / "style_audit.py"),
                          "--out-dir", str(out),
                          "--tokens", str(EX / "tokens.json"),
                          "--assets", str(EX / "asset_map.json"),
                          "--inventory", str(EX / "source_inventory.json"),
                          "--json", str(out / "style_audit.json")])
        print("[audit]", outp.strip().splitlines()[0] if outp.strip() else "(none)")
        if code != 0:
            failures.append("audit flagged the clean series: %s" % outp[:200])
        # 3 assemble
        result = out / "result.json"
        code, outp = run([str(HERE / "assemble_result.py"),
                          "--case", str(EX / "case.json"),
                          "--input-root", str(EX),
                          "--out-dir", str(out),
                          "--tokens", str(EX / "tokens.json"),
                          "--assets", str(EX / "asset_map.json"),
                          "--work", str(Path(tmp) / "w"),
                          "--output", str(result)])
        print("[assemble]", outp.strip().splitlines()[-1] if outp.strip() else "(none)")
        if code != 0:
            failures.append("assemble exit %d" % code)
        # 4 validate
        code, outp = run([str(HERE / "validate_result.py"), str(result),
                          "--contract", str(PKG / "resources" / "output_contract.json"),
                          "--case", str(EX / "case.json")])
        print("[validate]", outp.strip().splitlines()[-1] if outp.strip() else "(none)")
        if code != 0:
            failures.append("validate exit %d" % code)
        payload = json.loads(result.read_text(encoding="utf-8"))
        if payload.get("status") != "success":
            failures.append("toy should be success, got %s" % payload.get("status"))

        # N1: off-token color injected into fig1
        dirty = out / "fig_fig1.svg"
        svg = dirty.read_text(encoding="utf-8").replace("#2e74b5", "#123456")
        dirty.write_text(svg, encoding="utf-8")
        code, outp = run([str(HERE / "style_audit.py"), "--out-dir", str(out),
                          "--tokens", str(EX / "tokens.json"),
                          "--assets", str(EX / "asset_map.json")])
        n1 = code == 1 and "off-token color" in outp
        print("[negative] off-token color", "CAUGHT" if n1 else "MISSED",
              "" if n1 else f"(code={code} out={outp[:200]!r})")
        if not n1:
            failures.append("off-token color not caught")
        dirty.write_text(svg.replace("#123456", "#2e74b5"), encoding="utf-8")  # restore

        # N2: entity removed from fig2 (content altered)
        fig2 = out / "fig_fig2.svg"
        svg2 = fig2.read_text(encoding="utf-8")
        i = svg2.find('data-kind="entity"')
        j = svg2.find("</g>", i) + 4
        fig2.write_text(svg2[:i] + svg2[j:], encoding="utf-8")
        code, outp = run([str(HERE / "style_audit.py"), "--out-dir", str(out),
                          "--tokens", str(EX / "tokens.json"),
                          "--assets", str(EX / "asset_map.json"),
                          "--inventory", str(EX / "source_inventory.json")])
        n2 = code == 1 and "content altered" in outp
        print("[negative] entity removal", "CAUGHT" if n2 else "MISSED")
        if not n2:
            failures.append("entity removal not caught")
        fig2.write_text(svg2, encoding="utf-8")  # restore

        # N3: asset over-use
        svg1 = dirty.read_text(encoding="utf-8")
        extra = svg1.replace('data-kind="asset" data-asset="A2"',
                             'data-kind="asset" data-asset="A2"', 1)
        # simulate an extra A2 placement by duplicating the A2 group
        k = svg1.find('data-asset="A2"')
        g_start = svg1.rfind("<g ", 0, k)
        g_end = svg1.find("</g>", k) + 4
        group = svg1[g_start:g_end].replace('data-asset="A2"', 'data-asset="A2"')
        dirty.write_text(svg1[:g_end] + group + svg1[g_end:], encoding="utf-8")
        code, outp = run([str(HERE / "style_audit.py"), "--out-dir", str(out),
                          "--tokens", str(EX / "tokens.json"),
                          "--assets", str(EX / "asset_map.json")])
        n3 = code == 1 and "required 1 placement(s), found 2" in outp
        print("[negative] asset over-use", "CAUGHT" if n3 else "MISSED")
        if not n3:
            failures.append("asset over-use not caught")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
