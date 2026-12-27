"""Push85 hostile / malformed / degradation black-box probes.

Checks that failures degrade to honest result.json + coverage_report.md on disk
with case_id and all output_contract fields preserved and never leak tracebacks,
and that hostile manual overlays never fabricate coverage or candidates.

Run: python -B scripts/probe_coverage_push85.py
"""
from __future__ import annotations

import copy
import io
import json
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import case_common as C  # noqa: E402
import coverage as E  # noqa: E402
import coverage_cli as CLI  # noqa: E402

CLEAN = json.loads((HERE.parent / "examples" / "well_covered_clean_case.json").read_text(encoding="utf-8"))
CLI_PATH = HERE / "coverage_cli.py"


def run_raw(d: Path, raw_bytes: bytes, out_name: str = "out", manual_bytes: bytes | None = None) -> tuple[subprocess.CompletedProcess, dict, Path, str]:
    cp = d / "case.json"
    cp.write_bytes(raw_bytes)
    out = d / out_name
    args = [sys.executable, "-B", "-X", "utf8", str(CLI_PATH), "--case", str(cp), "--out", str(out)]
    if manual_bytes is not None:
        mp = d / "manual_probe.json"
        mp.write_bytes(manual_bytes)
        args += ["--manual", str(mp)]
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    r = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").exists() else {}
    md = (out / "coverage_report.md").read_text(encoding="utf-8") if (out / "coverage_report.md").exists() else ""
    return p, r, out, md


def run_case_obj(d: Path, case: Any, **kw) -> tuple[subprocess.CompletedProcess, dict, Path, str]:
    raw = json.dumps(case, ensure_ascii=False).encode("utf-8")
    return run_raw(d, raw, **kw)


def no_tb(p: Any) -> bool:
    return "Traceback" not in (p.stderr or "") and "Traceback" not in (p.stdout or "")


def contract_ok(case: Any, r: dict) -> bool:
    if not isinstance(case, dict):
        return "case_id" in r
    if r.get("case_id") != case.get("case_id"):
        return False
    fields, _ = C.contract_fields(case.get("output_contract"))
    return all(k in r for k in fields)


def clean_env(d: Path, name: str) -> Path:
    p = d / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def p_missing_case_file(tmp: Path) -> bool:
    d = clean_env(tmp, "p1")
    out = d / "out"
    p = subprocess.run([sys.executable, "-B", str(CLI_PATH), "--case", str(d / "nonexistent.json"), "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = json.loads((out / "result.json").read_text(encoding="utf-8"))
    md = (out / "coverage_report.md").read_text(encoding="utf-8")
    return p.returncode == 5 and r["status"] == "undetermined" and r["refusal"]["rule"] == "coverage.case_unreadable" \
        and len(md) > 200 and "Traceback" not in p.stderr


def p_case_array_exit4_with_contract(tmp: Path) -> bool:
    d = clean_env(tmp, "p2")
    # case array has no case_id; use case_not_object path and verify result.json + report exist
    p, r, out, md = run_raw(d, b'[1, 2, 3]')
    return p.returncode == 4 and r["refusal"]["rule"] == "coverage.case_not_object" and r.get("status") == "undetermined" \
        and len(md) > 200 and "Traceback" not in p.stderr


def p_invalid_utf8_case_exit5(tmp: Path) -> bool:
    d = clean_env(tmp, "p3")
    p, r, out, md = run_raw(d, b'\xff\xfe\x80invalid utf8')
    return p.returncode == 5 and r["refusal"]["rule"] == "coverage.case_unreadable" and len(md) > 200 and "Traceback" not in p.stderr


def p_non_string_and_unknown_section_exit5_with_contract(tmp: Path) -> bool:
    d = clean_env(tmp, "p4")
    ok_all = True
    for i, sec in enumerate((42, ["coverage"], "totally-unrelated-topic")):
        c = copy.deepcopy(CLEAN)
        c["section"] = sec
        sub = clean_env(d, f"sub{i}")
        p, r, out, md = run_case_obj(sub, c)
        ok_all = ok_all and p.returncode == 5 and r["refusal"]["rule"] == "coverage.unknown_section" \
            and contract_ok(c, r) and r.get("status") == "undetermined" and r.get("运行状态") == "undetermined" \
            and len(md) > 200 and "Traceback" not in p.stderr
    return ok_all


def p_search_sections_accepted(tmp: Path) -> bool:
    d = clean_env(tmp, "p5")
    ok_all = True
    for i, sec in enumerate(("search", "literature_search", "information_retrieval", "检索覆盖率与遗漏分析", None)):
        sub = clean_env(d, f"sub{i}")
        c = copy.deepcopy(CLEAN)
        c["section"] = sec
        p, r, out, md = run_case_obj(sub, c)
        ok_all = ok_all and p.returncode == 0 and r.get("status") == "clean" and (r.get("coverage_metrics") or {}).get("known_set_recall") == 1.0
    return ok_all


def p_hostile_query_item_types_no_crash(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["queries"] = [None, 42, [], {"query": 123, "returned_ids": 7, "fields": {"x": 1}, "date_from": [], "date_to": {"bad": 1}},
                    {"query_id": "ok", "query": "electroporation", "source": "Crossref", "returned_ids": ["cr-alpha"]}]
    c.pop("iterations")
    p, r, out, md = run_case_obj(clean_env(tmp, "p6"), c)
    return p.returncode in (0, 3) and r.get("coverage_metrics") and r["coverage_metrics"]["reference_total_after_internal_dedup"] == 4 \
        and no_tb(p) and contract_ok(c, r)


def p_hostile_reference_entries_named_review(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["reference_set"].extend([None, 42, {"ref_id": None}, {"ref_id": "weird", "doi": 12345, "title": 999}])
    p, r, out, md = run_case_obj(clean_env(tmp, "p7"), c)
    return p.returncode == 3 and r["status"] == "review" and r["运行状态"] == "review" \
        and r["coverage_metrics"]["reference_total_after_internal_dedup"] >= 4 \
        and r["reference_freeze"]["unusable_reference_count"] >= 2 and contract_ok(c, r) and no_tb(p)


def p_hostile_output_contract_entries(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["output_contract"] = [{"field": None}, 7, ["x"], "", "case_id", "coverage_metrics"]
    p, r, out, md = run_case_obj(clean_env(tmp, "p8"), c)
    return "" not in r and r.get("case_id") == c["case_id"] and isinstance(r.get("coverage_metrics"), dict) \
        and p.returncode == 0 and len(r.get("limits") or []) > 0 and no_tb(p)


def p_manual_overlay_deeply_wrong_types_degrade(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    m = {"manual_adjudications": [{"ref_id": {"bad": 1}, "candidate_id": [1], "decision": {"no": 2}}, "string-item", None],
         "extra_documents": "not-a-list", "extra_reference_items": {"a": 1}, "synonyms": [1, 2, 3],
         "candidate_relevance_judgements": 3.14, "notes": ["人工备注示例"], "candidate_labels_complete": "yes"}
    p, r, out, md = run_case_obj(clean_env(tmp, "p9"), c, manual_bytes=json.dumps(m).encode("utf-8"))
    return p.returncode == 0 and r["status"] == "clean" and r["coverage_metrics"]["known_set_recall"] == 1.0 \
        and len(r["limits"]) > 3 and no_tb(p)


def p_manual_broken_bytes_degrade_clean(tmp: Path) -> bool:
    p, r, out, md = run_case_obj(clean_env(tmp, "p10"), CLEAN, manual_bytes=b'\xff\xfe{bad manual json')
    return p.returncode == 0 and r["status"] == "clean" and any("manual overlay ignored" in x for x in r["limits"]) and no_tb(p)


def p_manual_unknown_candidate_never_fabricates(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["reference_set"] = c["reference_set"] + [{"ref_id": "r-never", "doi": "10.9000/never", "title": "Never retrieved phantom title", "year": 2020}]
    m = {"manual_adjudications": [
        {"ref_id": "r-never", "candidate_id": "ghost-candidate-not-in-pool", "decision": "covered"},
        {"ref_id": "ref-beta", "decision": "covered"},  # missing candidate_id
    ]}
    p, r, out, md = run_case_obj(clean_env(tmp, "p11"), c, manual_bytes=json.dumps(m).encode("utf-8"))
    row = next(x for x in r["coverage_matrix"] if x["ref_id"] == "r-never")
    beta = next(x for x in r["coverage_matrix"] if x["ref_id"] == "ref-beta")
    return row["covered"] is False and beta["covered"] is True and r["coverage_metrics"]["covered_references"] == 4 \
        and any("not applied" in x for x in r["limits"]) and no_tb(p)


def p_blank_scanned_pdf_degrades_not_fabricated(tmp: Path) -> bool:
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return True
    d = clean_env(tmp, "p12")
    pdf = fitz.open()
    pg = pdf.new_page()
    pg.draw_rect(fitz.Rect(20, 20, 200, 200))  # graphic only, no text layer
    pdf.save(str(d / "scan_blank.pdf"))
    pdf.close()
    c = {
        "case_id": "scan-pdf-case",
        "reference_set": [{"ref_id": "r1", "doi": "10.1234/has-text", "title": "Electroporation with text record", "year": 2021}],
        "documents": [{"id": "d-text", "doi": "10.1234/has-text", "title": "Electroporation with text record", "year": 2021}],
        "materials": [{"path": "scan_blank.pdf", "role": "candidates"}],
    }
    (d / "case.json").write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    out = d / "out"
    p = subprocess.run([sys.executable, "-B", str(CLI_PATH), "--case", str(d / "case.json"), "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = json.loads((out / "result.json").read_text(encoding="utf-8"))
    ltxt = "\n".join(r.get("limits") or [])
    return (p.returncode == 0 and r["coverage_metrics"]["known_set_recall"] == 1.0
            and "scan_blank.pdf" in ltxt and "text layer" in ltxt and no_tb(p))


def p_overlong_reference_path_exit5_clean(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c.pop("reference_set", None)
    c["reference_set_path"] = "missing_" + ("x" * 280) + ".json"
    p, r, out, md = run_case_obj(clean_env(tmp, "p13"), c)
    return p.returncode == 5 and isinstance(r.get("refusal"), dict) \
        and r["refusal"]["rule"] == "search.material_missing" and len(md) > 200 and no_tb(p)


def p_unicode_case_id_and_chinese_contract_preserved(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["case_id"] = "案例-αβ-🧪-2026"
    c["output_contract"] = {"case_id": "string", "检索结果": {"fields": ["候选文献", "排序/筛选结果", "覆盖率"]},
                            "证据记录": {"fields": ["参考集冻结摘要", "核验方法"]}, "状态说明": ["运行状态"], "自定义中文键": {}}
    p, r, out, md = run_case_obj(clean_env(tmp, "p14"), c)
    return (p.returncode == 3 and r["status"] == "review" and r["运行状态"] == "review"
            and r["case_id"] == c["case_id"] and bool(r["检索结果"]["候选文献"]) and bool(r["检索结果"]["排序/筛选结果"])
            and r["状态说明"]["运行状态"] == "review" and r.get("自定义中文键") is None)


def p_explicit_missing_documents_path_keeps_material_missing(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c.pop("documents")
    c["documents_path"] = "definitely_missing_docs.json"
    p, r, out, md = run_case_obj(clean_env(tmp, "p15"), c)
    return p.returncode == 5 and r["refusal"]["rule"] == "search.material_missing" and contract_ok(c, r) and len(md) > 200


def p_internal_exception_boundary_no_traceback_and_contract_kept(tmp: Path) -> bool:
    # In-process simulation of unexpected engine crash: must be caught, partial replaced by honest undetermined result.
    orig = CLI.engine.analyze

    def boom(*a, **k):
        raise RuntimeError("simulated unexpected engine crash")

    CLI.engine.analyze = boom
    d = clean_env(tmp, "p16")
    buf_out, buf_err = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            rc = CLI.main(["--case", str(EXAMPLES_PATH()), "--out", str(d / "out")])
    finally:
        CLI.engine.analyze = orig
    r = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
    md = (d / "out" / "coverage_report.md").read_text(encoding="utf-8")
    return (rc == 5 and r["status"] == "undetermined" and r["refusal"]["rule"] == "coverage.internal_error"
            and contract_ok(json.loads((EXAMPLES_PATH()).read_text(encoding="utf-8")), r)
            and "Traceback" not in buf_err.getvalue() and "Traceback" not in buf_out.getvalue() and len(md) > 200)


def EXAMPLES_PATH() -> Path:
    return HERE.parent / "examples" / "well_covered_clean_case.json"


def p_cold_runs_byte_identical_for_all_outputs(tmp: Path) -> bool:
    d1, d2 = clean_env(tmp, "p17a"), clean_env(tmp, "p17b")
    case_path = HERE.parent / "examples" / "planted_omissions_case.json"
    outs = []
    for d in (d1, d2):
        out = d / "out"
        p = subprocess.run([sys.executable, "-B", str(CLI_PATH), "--case", str(case_path), "--out", str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        outs.append(out)
    names = ("result.json", "coverage_matrix.jsonl", "coverage_report.md", "supplementary_search.json",
             "search_protocol.json", "miss_classification.json", "reference_freeze.json", "review_report.md")
    return all((outs[0] / n).read_bytes() == (outs[1] / n).read_bytes() for n in names)


def p_reference_set_empty_and_candidates_missing_keep_exit_codes(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["reference_set"] = []
    p1, r1, _, _ = run_case_obj(clean_env(tmp, "p18a"), c)
    c2 = copy.deepcopy(CLEAN)
    c2.pop("documents")
    p2, r2, _, _ = run_case_obj(clean_env(tmp, "p18b"), c2)
    return p1.returncode == 5 and r1["refusal"]["rule"] == "coverage.no_reference_set" \
        and p2.returncode == 5 and r2["refusal"]["rule"] == "coverage.no_candidates"


def p_sibling_directories_and_case_json_never_auto_loaded_as_candidates(tmp: Path) -> bool:
    # Simulate a directory containing case.json plus an out/ folder from an earlier run with result.json inside.
    d = clean_env(tmp, "p19")
    out1 = d / "out"
    p1 = subprocess.run([sys.executable, "-B", str(CLI_PATH), "--case", str(EXAMPLES_PATH()), "--out", str(out1)],
                        capture_output=True, text=True)
    # Now place a case.json with only reference_set and documents omitted -> should NOT read out/result.json or own case.json as candidates.
    c = {"case_id": "no-cands-here", "reference_set": [{"ref_id": "r1", "doi": "10.1234/x", "title": "X"}], "output_contract": ["case_id", "coverage_metrics"]}
    (d / "case.json").write_text(json.dumps(c), encoding="utf-8")
    out2 = d / "out2"
    p2 = subprocess.run([sys.executable, "-B", str(CLI_PATH), "--case", str(d / "case.json"), "--out", str(out2)],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    r2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    return p1.returncode == 0 and p2.returncode == 5 and r2["refusal"]["rule"] == "coverage.no_candidates" and no_tb(p2)


def p_quality_screening_reviewer_conflicts_reported_not_guessed(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN)
    c["candidate_relevance_judgements"] = [{"doc_id": "cr-alpha", "relevant": True}]
    c["screening_decisions"] = [{"doc_id": "cr-alpha", "decision": "include", "reviewer": "r1"},
                                {"doc_id": "cr-alpha", "decision": "exclude", "reviewer": "r2"}]
    p, r, out, md = run_case_obj(clean_env(tmp, "p20"), c)
    return (any(f["rule"] == "coverage.screening_label_conflict" for f in r["findings"])
            and any("cr-alpha" in json.dumps(f, ensure_ascii=False) for f in r["findings"] if f["rule"] == "coverage.screening_label_conflict")
            and contract_ok(c, r) and no_tb(p))


PROBES = [
    ("missing_case_file_writes_partial_and_report_exit5", p_missing_case_file),
    ("case_array_exit4_report_written", p_case_array_exit4_with_contract),
    ("invalid_utf8_case_exit5_report_written", p_invalid_utf8_case_exit5),
    ("non_string_and_unknown_section_exit5_with_contract", p_non_string_and_unknown_section_exit5_with_contract),
    ("search_sections_accepted", p_search_sections_accepted),
    ("hostile_query_item_types_no_crash", p_hostile_query_item_types_no_crash),
    ("hostile_reference_entries_named_review", p_hostile_reference_entries_named_review),
    ("hostile_output_contract_entries", p_hostile_output_contract_entries),
    ("manual_overlay_deeply_wrong_types_degrade", p_manual_overlay_deeply_wrong_types_degrade),
    ("manual_broken_bytes_degrade_clean", p_manual_broken_bytes_degrade_clean),
    ("manual_unknown_candidate_never_fabricates", p_manual_unknown_candidate_never_fabricates),
    ("blank_scanned_pdf_degrades_not_fabricated", p_blank_scanned_pdf_degrades_not_fabricated),
    ("overlong_reference_path_exit5_clean", p_overlong_reference_path_exit5_clean),
    ("unicode_case_id_and_chinese_contract_preserved", p_unicode_case_id_and_chinese_contract_preserved),
    ("explicit_missing_documents_path_keeps_material_missing", p_explicit_missing_documents_path_keeps_material_missing),
    ("internal_exception_boundary_no_traceback_contract_kept", p_internal_exception_boundary_no_traceback_and_contract_kept),
    ("cold_runs_byte_identical_for_all_outputs", p_cold_runs_byte_identical_for_all_outputs),
    ("empty_refs_and_missing_candidates_keep_exit5", p_reference_set_empty_and_candidates_missing_keep_exit_codes),
    ("sibling_out_and_case_json_never_candidates", p_sibling_directories_and_case_json_never_auto_loaded_as_candidates),
    ("quality_screening_reviewer_conflicts_reported", p_quality_screening_reviewer_conflicts_reported_not_guessed),
]


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory(prefix="p55_probe85_") as td:
        tmp = Path(td)
        for name, fn in PROBES:
            try:
                ok = bool(fn(tmp))
                why = ""
            except Exception as exc:
                import traceback
                ok, why = False, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-500:]}"
            rows.append({"probe": name, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {name}" + (f"  -> {why}" if why else ""))
    passed = sum(1 for r in rows if r["pass"])
    report = {"schema_version": "coverage-push85-hostile/v1", "fixture": "EXAMPLE ONLY synthetic_not_official",
              "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}}
    rdir = Path(tempfile.gettempdir()) / "p55_search_coverage_reports"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "report_push85_hostile.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(rows)} probes pass (report -> {rdir / 'report_push85_hostile.json'})")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
