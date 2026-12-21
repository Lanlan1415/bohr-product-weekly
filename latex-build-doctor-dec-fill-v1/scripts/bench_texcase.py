#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regression probes for the restored 2026-12 LaTeX build-doctor package.

All projects and cases are synthetic, never official answers. Run with --real
to execute a real MiKTeX/TeX Live compiler when one is installed.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import build_loop

TEX = r"""\documentclass{article}
\usepackage{amsmath}
\title{Synthetic Regression Fixture}
\author{Test Fixture}
\begin{document}
\maketitle
\section{Method}
Figure~\ref{fig:method} and Eq.~\eqref{eq:energy} and \cite{smith2020}.
\begin{figure}[h]\centering\fbox{synthetic}\caption{Method}\label{fig:method}\end{figure}
\begin{equation}E = mc^2\label{eq:energy}\end{equation}
\begin{table}[h]\centering\caption{Measurements}\begin{tabular}{lr}\hline
Sample & Value \\\hline A & 12.5 \\\hline\end{tabular}\end{table}
\bibliographystyle{plain}\bibliography{refs}
\end{document}
"""
BIB = """@article{smith2020,
 author={Smith, Alex and Doe, Jordan}, title={Synthetic Regression Study},
 journal={Fixture Journal}, year={2020}, volume={1}, pages={1--2}}
"""
CASE = {
    "case_id": "synthetic-regression",
    "title": "pass exact case title",
    "output_contract": {
        "case_id": "identifier", "status": "honest status",
        "deliverable": "editable source and actual output", "pdf": "actual PDF",
        "build_report": "build_report.json", "source_files": "source manifest",
        "changes": "changes", "title": "case-owned title",
        "unknown_scalar": "must stay null", "unknown_panel": {"decision": "human", "items": []},
    },
}


def run_cli(case, project, out, *extra):
    cmd = [sys.executable, "-I", "-B", str(SCRIPTS / "texcase.py"), "--case", str(case),
           "--project", str(project), "--out", str(out), *map(str, extra)]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=400)


def project(root, text=TEX):
    root.mkdir(parents=True)
    (root / "main.tex").write_text(text, encoding="utf-8")
    (root / "refs.bib").write_text(BIB, encoding="utf-8")


def main():
    rows = []

    def check(name, ok, detail=""):
        rows.append({"scenario": name, "pass": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")

    with tempfile.TemporaryDirectory(prefix="latex_dec_regression_") as td:
        tmp = Path(td)
        case = tmp / "case.json"
        case.write_text(json.dumps(CASE), encoding="utf-8")
        clean = tmp / "clean"
        project(clean)

        cold = subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "import runpy; runpy.run_path(" + repr(str(SCRIPTS / "texcase.py")) +
             ", run_name='cold_import'); print('ok')"],
            capture_output=True, text=True, timeout=120)
        check("cold_import", cold.returncode == 0 and "ok" in cold.stdout, cold.stderr[-100:])
        out = tmp / "out_static"
        proc = run_cli(case, clean, out, "--static-only")
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        check("static_honest_partial", proc.returncode == 3 and result["status"] == "partial"
              and result["compilation_attempted"] is False and result["pdf_generated"] is False
              and not (out / "main.pdf").exists(), f"rc={proc.returncode}")
        check("contract_top_and_nested", all(k in result for k in CASE["output_contract"])
              and result["title"] == CASE["title"] and result["unknown_scalar"] is None
              and set(result["unknown_panel"]) == {"decision", "items"}, str(sorted(result)))
        check("source_reports_and_preview_claim", (out / "main.tex").is_file()
              and (out / "src/refs.bib").is_file() and (out / "repro_record.json").is_file()
              and result["deliverable"]["preview"] == [])

        first = (out / "result.json").read_bytes()
        (out / "main.pdf").write_bytes(b"%PDF-stale")
        proc = run_cli(case, clean, out, "--static-only")
        result2 = json.loads((out / "result.json").read_text(encoding="utf-8"))
        check("static_deterministic_and_stale_removed", proc.returncode == 3
              and (out / "result.json").read_bytes() == first
              and not (out / "main.pdf").exists()
              and any("no compiler log" in str(x) for x in result2.get("limits", [])),
              f"rc={proc.returncode}, deterministic={(out / 'result.json').read_bytes() == first}")

        broken = tmp / "broken"
        project(broken, TEX.replace("\\ref{fig:method}", "\\ref{fig:missing}")
                .replace("\\end{document}", "\\begin{itemize}\\item x\\end{enumerate}\\end{document}"))
        bad_out = tmp / "out_broken"
        proc = run_cli(case, broken, bad_out, "--static-only")
        bad = json.loads((bad_out / "result.json").read_text(encoding="utf-8"))
        checks = {x.get("check") for x in bad.get("findings", []) if x.get("check")}
        check("hostile_static_localization", proc.returncode == 4
              and {"ref_undefined", "env_mismatch"}.issubset(checks)
              and (bad_out / "main.tex").is_file(), str(sorted(checks)))

        bad_json = tmp / "bad.json"
        bad_json.write_text("{bad", encoding="utf-8")
        proc = run_cli(bad_json, clean, tmp / "out_bad_json")
        refused = json.loads((tmp / "out_bad_json/result.json").read_text(encoding="utf-8"))
        check("refuse_bad_json", proc.returncode == 5 and refused["status"] == "refused"
              and "case_id" in refused, f"rc={proc.returncode}")
        proc = run_cli(case, tmp / "no_project", tmp / "out_no_project")
        refused = json.loads((tmp / "out_no_project/result.json").read_text(encoding="utf-8"))
        check("refuse_missing_project_contract", proc.returncode == 5
              and all(k in refused for k in CASE["output_contract"]), f"rc={proc.returncode}")

        list_contract = copy.deepcopy(CASE)
        list_contract["output_contract"] = ["case_id", "status", "deliverable", "build_report"]
        list_case = tmp / "list_case.json"
        list_case.write_text(json.dumps(list_contract), encoding="utf-8")
        proc = run_cli(list_case, clean, tmp / "out_list", "--static-only")
        listed = json.loads((tmp / "out_list/result.json").read_text(encoding="utf-8"))
        check("list_contract", proc.returncode == 3
              and all(k in listed for k in list_contract["output_contract"]), f"rc={proc.returncode}")
        check("manual_engine_command", build_loop.find_engine("pdflatex") == ("manual", "pdflatex")
              if shutil.which("pdflatex") else True)

        stale = tmp / "stale"
        project(stale, "\\documentclass{article}\\begin{document}\\undefinedstale\\end{document}\n")
        (stale / "main.pdf").write_bytes(b"%PDF-stale")
        report = build_loop.run_build(str(stale / "main.tex"), "manual", "pdflatex",
                                      str(stale), 2, 60, "none", str(stale / "logs"))
        check("stale_pdf_not_reused", not report.get("pdf_path")
              and not (stale / "main.pdf").exists(), report.get("status", "unknown"))

        if "--real" in sys.argv:
            real = tmp / "real"
            project(real)
            real_out = tmp / "out_real"
            proc = run_cli(case, real, real_out, "--engine", "pdflatex", "--max-rounds", 6,
                           "--time-budget", 180)
            build = json.loads((real_out / "build_report.json").read_text(encoding="utf-8"))
            real_result = json.loads((real_out / "result.json").read_text(encoding="utf-8"))
            pdf = real_out / "main.pdf"
            check("real_manual_compile_converges", proc.returncode == 0
                  and real_result["status"] == "success" and build["converged"] is True
                  and pdf.is_file() and pdf.read_bytes()[:4] == b"%PDF"
                  and (real_out / "preview").is_dir()
                  and any((real_out / "preview").glob("*.png")),
                  f"rc={proc.returncode}, status={real_result['status']}, rounds={build.get('rounds_engine')}")
            check("real_environment_and_hashes", (real_out / "environment.json").is_file()
                  and all(x.get("sha256") for x in real_result["source_manifest"])
                  and build.get("compilation_attempted") is True
                  and build.get("pdf_generated") is True)
            log_report = json.loads((real_out / "log_report.json").read_text(encoding="utf-8"))
            check("real_log_diagnostics", not log_report.get("errors")
                  and any(p.get("kind") == "bib" for p in build.get("passes", [])),
                  f"errors={len(log_report.get('errors', []))}")

            source = (real / "main.tex").read_text(encoding="utf-8")
            (real / "main.tex").write_text(
                source.replace("\\section{Method}", "\\section{Method}\n\\badbuildmacro"), encoding="utf-8")
            proc = run_cli(case, real, real_out, "--engine", "pdflatex", "--max-rounds", 4,
                           "--time-budget", 120, "--no-preview")
            error_result = json.loads((real_out / "result.json").read_text(encoding="utf-8"))
            errors = json.loads((real_out / "log_report.json").read_text(encoding="utf-8"))["errors"]
            check("real_error_localized", proc.returncode == 4
                  and any(x.get("category") == "undefined_control_sequence" and x.get("line") for x in errors)
                  and error_result["build"]["converged"] is not True,
                  f"rc={proc.returncode}, errors={len(errors)}")
            (real / "main.tex").write_text(source, encoding="utf-8")
            proc = run_cli(case, real, real_out, "--engine", "pdflatex", "--max-rounds", 6,
                           "--time-budget", 180)
            fixed = json.loads((real_out / "result.json").read_text(encoding="utf-8"))
            check("real_repair_recompile", proc.returncode == 0 and fixed["status"] == "success"
                  and fixed["build"]["converged"] is True, f"rc={proc.returncode}")

    report = {"schema_version": "latex-dec-regression/v1", "fixtures_are_synthetic": True,
              "real_compile_requested": "--real" in sys.argv, "scenarios": rows,
              "totals": {"passed": sum(x["pass"] for x in rows), "of": len(rows)}}
    (SCRIPTS / "report_texcase.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
    print(f"RESULT {report['totals']['passed']}/{report['totals']['of']}")
    return 0 if all(x["pass"] for x in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
