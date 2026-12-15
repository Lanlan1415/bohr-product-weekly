#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- end-to-end self-check on the toy chart, plus negatives.

Positive path: chart_gen really renders PNG/SVG/PDF into a temp dir (EXAMPLE
ONLY, not an official case) -> assemble embeds the chart_audit ->
validate passes -> rendered bytes are sanity-checked (PNG/PDF magic, SVG
keeps real <text> so the source stays editable).

Negative tests (all must be CAUGHT):
  1. legend/series mismatch  -- mapping renamed to a column that is not in
     the data (and does not match the spec) -> A2 fires
  2. value drift             -- mapping.value_range forged -> A4 fires
  3. missing export          -- a claimed export file absent on disk -> A8
  4. stale mapping after a   -- source cell edited, old mapping re-audited
     source-data edit           -> A4 fires (figure bound to data version)

Honest-degradation check: a mapping carrying export_unavailable (matplotlib
missing) must assemble to status=partial, never success.

Usage:  python3 run_example.py
Exit 0 only when every check is green.
"""
from __future__ import annotations

import json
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


def assemble(work: Path, mapping_obj: dict, out: Path) -> tuple[int, str]:
    mapping_file = work / "mapping_tmp.json"
    mapping_file.write_text(json.dumps(mapping_obj, ensure_ascii=False),
                            encoding="utf-8")
    return run([str(HERE / "assemble_result.py"),
                "--case", str(EX / "case.json"),
                "--input-root", str(EX),
                "--data", str(EX / "data.csv"),
                "--spec", str(EX / "chart.json"),
                "--mapping", str(mapping_file),
                "--work", str(work / "w"),
                "--output", str(out)])


def main() -> int:
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        flags = mpl_flags()
        mode = ("unavailable" if flags is None else
                ("-I (system site)" if flags else "plain python (user site)"))
        print("[render] matplotlib probe:", mode)

        base = work / "fig"
        if flags is not None:
            code, out = run([str(HERE / "chart_gen.py"),
                             "--data", str(EX / "data.csv"),
                             "--spec", str(EX / "chart.json"),
                             "--out", str(base)], iso=bool(flags))
            print("[chart_gen]", out.strip().splitlines()[-2] if out.strip() else "(no output)")
            if code != 0:
                failures.append("chart_gen exit %d: %s" % (code, out[-400:]))
            png = base.with_suffix(".png").read_bytes()
            pdf = base.with_suffix(".pdf").read_bytes()
            svg = base.with_suffix(".svg").read_bytes()
            if not png.startswith(b"\x89PNG"):
                failures.append("rendered PNG lacks PNG magic bytes")
            if not pdf.startswith(b"%PDF"):
                failures.append("rendered PDF lacks %PDF magic bytes")
            if b"<svg" not in svg or b"<text" not in svg:
                failures.append("rendered SVG is not a text-layered editable source")
            if len(png) < 5000:
                failures.append("rendered PNG suspiciously small (%d B)" % len(png))
            print("[render] PNG=%dB PDF=%dB SVG=%dB magic+text OK" %
                  (len(png), len(pdf), len(svg)))
        mapping_file_path = Path(str(base) + "_mapping.json")
        mapping = json.loads(mapping_file_path.read_text(encoding="utf-8")) \
            if flags is not None else None

        if mapping is None:
            # No renderer anywhere: prove the honest-degradation path only.
            mapping = json.loads((EX / "chart.json").read_text(encoding="utf-8-sig"))
            mapping = {"source": str(EX / "data.csv"), "x": mapping["x"],
                       "series": [], "rows_used": 5,
                       "export_unavailable": "matplotlib missing; data+mapping only"}
        result = work / "result.json"
        code, out = assemble(work, mapping, result)
        print("[assemble]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("assemble exit %d" % code)
        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)
        expected_status = "success" if flags is not None else "partial"
        payload = json.loads(result.read_text(encoding="utf-8"))
        if payload.get("status") != expected_status:
            failures.append("toy should be %s, got %s (%s)"
                            % (expected_status, payload.get("status"),
                               payload.get("status_reason")))

        # Negative 1: legend/series mismatch (column not in data).
        dirty = json.loads(json.dumps(mapping))
        dirty["series"] = [{"column": "inh_2uM", "points": 5,
                            "value_range": [0.0, 1.0], "color": "#000"}]
        code, out = assemble(work, dirty, work / "r_legend.json")
        d = json.loads((work / "r_legend.json").read_text(encoding="utf-8"))
        caught = any("A2" in (u.get("reason") or "")
                     for u in d.get("uncertainty", []))
        print("[negative] legend-series mismatch", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("legend mismatch not caught")

        # Negative 2: forged value_range (plotted value drifts from source).
        dirty = json.loads(json.dumps(mapping))
        if dirty.get("series"):
            dirty["series"][0]["value_range"] = [0.0, 1.0]
        code, out = assemble(work, dirty, work / "r_drift.json")
        d = json.loads((work / "r_drift.json").read_text(encoding="utf-8"))
        caught = any("value_range_fresh" in (u.get("reason") or "")
                     for u in d.get("uncertainty", []))
        print("[negative] value drift", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("value drift not caught")

        # Negative 3: claimed export missing on disk.
        dirty = json.loads(json.dumps(mapping))
        dirty.pop("export_unavailable", None)
        dirty["exports"] = [str(work / "nope.png"), str(work / "nope.svg"),
                            str(work / "nope.pdf")]
        code, out = assemble(work, dirty, work / "r_export.json")
        d = json.loads((work / "r_export.json").read_text(encoding="utf-8"))
        caught = any("A8" in (u.get("reason") or "")
                     for u in d.get("uncertainty", []))
        print("[negative] missing export", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("missing export not caught")

        # Negative 4: source data edited, stale mapping re-audited.
        edited = work / "data_edited.csv"
        edited.write_text((EX / "data.csv").read_text(encoding="utf-8-sig")
                          .replace("58.2", "88.2"), encoding="utf-8")
        dirty = json.loads(json.dumps(mapping))
        dirty["source"] = str(EX / "data.csv")
        mapping_file = work / "mapping_stale.json"
        mapping_file.write_text(json.dumps(dirty, ensure_ascii=False), encoding="utf-8")
        code, out = run([str(HERE / "chart_audit.py"),
                         "--data", str(edited),
                         "--spec", str(EX / "chart.json"),
                         "--mapping", str(mapping_file)])
        caught = code == 1 and "value_range_fresh" in out
        print("[negative] stale mapping after data edit", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("stale mapping not caught")

        # Honest degradation: export_unavailable must assemble to partial.
        if flags is not None:
            deg = json.loads(json.dumps(mapping))
            deg.pop("exports", None)
            deg["export_unavailable"] = "matplotlib missing; data+mapping only"
            deg["series"] = []
            code, out = assemble(work, deg, work / "r_deg.json")
            d = json.loads((work / "r_deg.json").read_text(encoding="utf-8"))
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
