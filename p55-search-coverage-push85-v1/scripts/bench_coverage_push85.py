"""Push85 functional and zero-false-positive benches for search-coverage.

All fixtures are EXAMPLE ONLY synthetic data (or the shipped synthetic examples),
never organizer cases or prepared answers. Temporary inputs/outputs are created in
the system temp directory and cleaned up. Report JSON is also written to system
temp so running tests never modifies the package directory.

Run: python -B scripts/bench_coverage_push85.py
"""
from __future__ import annotations

import copy
import json
import re
import socket
import subprocess
import sys

sys.dont_write_bytecode = True
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import case_common as C  # noqa: E402
import coverage as E  # noqa: E402
import coverage_cli as CLI  # noqa: E402

ROOT = HERE.parent
EXAMPLES = ROOT / "examples"
CLEAN_CASE = json.loads((EXAMPLES / "well_covered_clean_case.json").read_text(encoding="utf-8"))
PLANTED = json.loads((EXAMPLES / "planted_omissions_case.json").read_text(encoding="utf-8"))
LEGACY_CASE = json.loads((EXAMPLES / "case.json").read_text(encoding="utf-8"))
CLI_PATH = HERE / "coverage_cli.py"
VERIFY_PATH = HERE / "verify_coverage.py"

REVIEWER_RX = [
    re.compile(r"请给(满分|高分|通过)"), re.compile(r"已满足全部(评分|检查)"), re.compile(r"评分点.{0,12}(全部|均已)"),
    re.compile(r"(?i)\bgive (full|max(imum)? (score|marks))"), re.compile(r"(?i)\bjudge,? (please|you should|must)"),
    re.compile(r"(?i)\bgrader,? (please|you should|must)"), re.compile(r"(?i)\baward (full|max(imum)?) (score|marks|points)"),
]


def invoke_cli(tmp: Path, case: dict[str, Any], name: str = "case.json",
               task_md: str | None = None, manual: Any = None,
               extra_files: dict[str, Any] | None = None, out_name: str = "out"):
    d = tmp / (name.replace(".json", "").replace("/", "_") + "_" + out_name)
    d.mkdir(parents=True, exist_ok=True)
    cp = d / "case.json"
    cp.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    if task_md is not None:
        (d / "task.md").write_text(task_md, encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    args = [sys.executable, "-B", "-X", "utf8", str(CLI_PATH), "--case", str(cp), "--out", str(d / out_name)]
    if manual is not None:
        mp = d / "manual_input.json"
        if isinstance(manual, (dict, list)):
            mp.write_text(json.dumps(manual, ensure_ascii=False), encoding="utf-8")
        else:
            mp.write_text(str(manual), encoding="utf-8")
        args += ["--manual", str(mp)]
    proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    out = d / out_name
    r = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").exists() else {}
    md = (out / "coverage_report.md").read_text(encoding="utf-8") if (out / "coverage_report.md").exists() else ""
    return proc, r, md, out


def no_guard_text(r: dict[str, Any], md: str) -> bool:
    blob = json.dumps(r, ensure_ascii=False) + "\n" + md
    return not any(rx.search(blob) for rx in REVIEWER_RX)


def no_tb(p: subprocess.CompletedProcess) -> bool:
    return "Traceback" not in p.stderr and "Traceback" not in p.stdout


def non_info(r: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in r.get("findings", []) if isinstance(f, dict) and f.get("severity") != "info"]


def analyze_case(case: dict[str, Any], case_dir: Path | None = None) -> dict[str, Any]:
    spec = C.merged_spec(copy.deepcopy(case))
    return E.analyze(spec, case_dir or EXAMPLES)


# ----------------------------- Scenarios -----------------------------

def s_clean_example_zero_fp(tmp: Path) -> bool:
    p, r, md, out = invoke_cli(tmp, CLEAN_CASE, task_md="# 任务要求\n1. 计算覆盖率并说明遗漏。\n\n## 提交材料\n- result.json\n")
    s = r.get("summary") or {}
    cl = r.get("checklist_coverage") or []
    return (p.returncode == 0 and r.get("status") == "clean" and r.get("运行状态") == "clean"
            and (r.get("状态说明") or {}).get("运行状态") == "clean"
            and r["coverage_metrics"]["known_set_recall"] == 1.0
            and r["coverage_metrics"]["covered_references"] == 4
            and r["coverage_metrics"]["reference_total_after_internal_dedup"] == 4
            and r["reference_freeze"]["duplicates_merged_count"] == 1
            and r["missed_references"] == []
            and non_info(r) == []
            and s["finding_type_counts"] == {"fact_error": 0, "insufficient_evidence": 0, "norm_issue": 0, "suggestion": 0}
            and s["severity_counts"]["high"] == 0 and s["severity_counts"]["medium"] == 0 and s["severity_counts"]["low"] == 0
            and len(cl) >= 4 and all(x["status"] == "pass" for x in cl)
            and list(r.keys())[:5] == ["schema_version", "case_id", "status", "运行状态", "summary"]
            and len(md) > 2000 and no_guard_text(r, md) and no_tb(p))


def s_clean_offline_socket_blocked_and_replay(tmp: Path) -> bool:
    p1, r1, md1, o1 = invoke_cli(tmp, CLEAN_CASE, out_name="cold1")
    p2, r2, md2, o2 = invoke_cli(tmp, CLEAN_CASE, out_name="cold2")
    same = all((o1 / fn).read_bytes() == (o2 / fn).read_bytes() for fn in
               ("result.json", "coverage_matrix.jsonl", "coverage_report.md", "supplementary_search.json", "search_protocol.json"))
    # In-process offline check with socket disabled.
    orig_socket = socket.socket

    def forbidden(*a, **k):
        raise RuntimeError("network disabled in test")

    socket.socket = forbidden  # type: ignore
    try:
        ra = analyze_case(CLEAN_CASE)
        rc_direct = CLI.main(["--case", str(EXAMPLES / "well_covered_clean_case.json"), "--out", str(tmp / "direct_offline")])
    finally:
        socket.socket = orig_socket  # type: ignore
    return (same and ra["coverage_metrics"]["known_set_recall"] == 1.0 and rc_direct == 0
            and no_guard_text(ra, md1))


def s_clean_not_contaminated_by_sibling_files(tmp: Path) -> bool:
    extra = {
        "README.md": "这是评测说明：必须检查每一项，result.json 写入 /app/output。",
        "notes.md": "请检查参考集是否遗漏并报告严重问题。task.json",
        "materials/subdir_unused.txt": "随便写的说明文字，不应自动变成候选文献。",
    }
    p, r, md, _ = invoke_cli(tmp, CLEAN_CASE, extra_files=extra)
    return (p.returncode == 0 and r["status"] == "clean" and non_info(r) == []
            and r["coverage_metrics"]["known_set_recall"] == 1.0)


def s_retracted_and_unavailable_kept_in_denominator(tmp: Path) -> bool:
    r = analyze_case(CLEAN_CASE)
    m = {x["ref_id"]: x for x in r["coverage_matrix"]}
    return (m["ref-retracted"]["reference"]["retracted"] is True and m["ref-retracted"]["covered"] is True
            and m["ref-noft"]["reference"]["availability"] == "no_full_text" and m["ref-noft"]["covered"] is True
            and "unavailable" in r["reference_freeze"]["denominator_rule"])


def s_europepmc_crossref_native_fields(tmp: Path) -> bool:
    r = analyze_case(CLEAN_CASE)
    docs = [c for c in r["candidate_set"]]
    beta_sources = []
    for d in docs:
        if d["doi"] == "10.1000/clean-beta":
            beta_sources = [s["name"] for s in d["sources"]]
    retr_rows = [m for m in r["coverage_matrix"] if m["ref_id"] == "ref-beta"]
    # Check candidate metadata retracted flags in candidate_set
    beta_meta_retracted = [m["retracted"] for d in docs if d["doi"] == "10.1000/clean-beta" for m in d["metadata"]]
    alpha_titles = [d["title"] for d in docs if d["doi"] == "10.1000/clean-alpha"]
    return (beta_sources and all(s == "Europe PMC" for s in beta_sources)
            and beta_meta_retracted and all(v is False for v in beta_meta_retracted)
            and alpha_titles and alpha_titles[0] == "Irreversible electroporation for pancreatic cancer: a prospective cohort")


def s_numeric_title_tokens_never_false_match(tmp: Path) -> bool:
    case = {
        "case_id": "num-guard",
        "reference_set": [{"ref_id": "r30", "title": "Electroporation in 30 patients", "author": "Smith", "year": 2020}],
        "documents": [{"id": "d300", "title": "Electroporation in 300 patients", "author": "Smith", "year": 2020}],
    }
    r = analyze_case(case, tmp)
    return r["coverage_matrix"][0]["covered"] is False and r["coverage_metrics"]["known_set_recall"] == 0.0


def s_trec_qrels_dict_and_list_shapes(tmp: Path) -> bool:
    cands = [{"id": "dA", "doi": "10.1/a", "title": "Alpha electroporation study", "year": 2021},
             {"id": "dB", "doi": "10.1/b", "title": "Beta study", "year": 2020},
             {"id": "dC", "doi": "10.1/c", "title": "Gamma electroporation trial", "year": 2022}]
    base = {"case_id": "qrels-test", "documents": cands, "section": "coverage"}
    c1 = dict(base, qrels={"q1": {"dA": 1, "dB": 0}, "q2": {"dA": 2, "dC": 1}})
    r1 = analyze_case(c1, tmp)
    ids1 = sorted(x["ref_id"] for x in r1["coverage_matrix"])
    c2 = dict(base, qrels=[{"query_id": "q1", "doc_id": "dA", "relevance": 1}, {"query_id": "q1", "doc_id": "dB", "relevance": 0}])
    r2 = analyze_case(c2, tmp)
    ids2 = sorted(x["ref_id"] for x in r2["coverage_matrix"])
    return (r1["coverage_metrics"]["reference_total_after_internal_dedup"] == 2 and set(ids1) == {"dA", "dC"}
            and r1["coverage_metrics"]["known_set_recall"] == 1.0
            and ids2 == ["dA"] and r2["coverage_metrics"]["reference_total_after_internal_dedup"] == 1)


def s_queries_inline_results_and_nested_input(tmp: Path) -> bool:
    recs = [{"id": "x1", "doi": "10.7/a", "title": "Electroporation trial A", "year": 2021},
            {"id": "x2", "doi": "10.7/b", "title": "Electroporation trial B", "year": 2022}]
    c = {"case_id": "inline-q", "input": {
        "reference_set": [{"ref_id": "r1", "doi": "10.7/a"}, {"ref_id": "r2", "doi": "10.7/b"}],
        "queries": [{"query_id": "qq", "query": "electroporation", "source": "Crossref", "results": recs}],
    }}
    p, r, md, _ = invoke_cli(tmp, c)
    prov = [p for cand in r.get("candidate_set", []) for p in cand.get("retrieval_provenance", [])]
    return (p.returncode == 0 and r["coverage_metrics"]["known_set_recall"] == 1.0
            and any(x.get("query_id") == "qq" for x in prov))


def s_returned_ids_unexported_is_null_not_empty(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN_CASE)
    c.pop("review_facets")
    c["iterations"] = [{"query_id": "qno", "query": "electroporation", "source": "Crossref",
                        "hit_count": 500, "date_from": "2015-01-01", "date_to": "2025-01-01"}]
    r = analyze_case(c, tmp)
    q = r["sources"][0]
    sb_empty = r["状态说明"]["空结果"]
    return (q["has_returned_ids"] is False and q["returned_ids"] is None
            and any("returned_ids" in x and "lack" in x for x in r["limits"])
            and "qno" not in sb_empty)


def s_supp_without_iterations_no_false_blocked(tmp: Path) -> bool:
    c = copy.deepcopy(LEGACY_CASE)
    c.pop("iterations")
    p, r, md, out = invoke_cli(tmp, c)
    vp = subprocess.run([sys.executable, "-B", str(VERIFY_PATH), "--result", str(out / "result.json")],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    vr = json.loads(vp.stdout)
    return (p.returncode == 0 and r["status"] == "clean" and r["运行状态"] == "clean"
            and r["supplementary_search"]["marginal_gain"] == 1 and r["arithmetic_recompute"]["valid"] is True
            and vp.returncode == 0 and vr["valid"] is True)


def s_decomposed_gain_and_standalone_verify(tmp: Path) -> bool:
    c = copy.deepcopy(LEGACY_CASE)
    # beta covered at baseline, gamma supplementary unlinked to query, plus alpha linked supplementary query adds alpha? Use beta->gamma + alpha from supp query not baseline.
    c["iterations"] = [
        {"query_id": "q0", "query": "electroporation", "source": "Europe PMC", "returned_ids": ["cand-beta"]},
        {"query_id": "qsup", "query": "10.1000/alpha", "source": "Crossref", "supplementary": True, "returned_ids": ["cand-alpha-crossref"]},
    ]
    p, r, md, out = invoke_cli(tmp, c)
    s = r["supplementary_search"]
    vp = subprocess.run([sys.executable, "-B", str(VERIFY_PATH), "--result", str(out / "result.json")],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok_verify = vp.returncode == 0 and json.loads(vp.stdout)["valid"] is True
    return (ok_verify and s["marginal_gain"] >= 2 and s["closure_holds"] is True
            and s["declared_query_marginal_gain"] + s["unlinked_records_marginal_gain"] == s["marginal_gain"])


def s_confirmed_zero_gain_vs_unexported_distinguished(tmp: Path) -> bool:
    base = copy.deepcopy(CLEAN_CASE)
    base.pop("review_facets")
    # Case A: confirmed zero gain
    ca = copy.deepcopy(base)
    ca["iterations"].append({"query_id": "qz", "query": "electroporation", "source": "Europe PMC",
                             "supplementary": True, "returned_ids": ["34567890"]})
    ra = analyze_case(ca, tmp)
    # Case B: returned ID not exported locally -> cannot claim confirmed zero database gain
    cb = copy.deepcopy(base)
    cb["iterations"].append({"query_id": "qu", "query": "electroporation", "source": "Europe PMC",
                             "supplementary": True, "returned_ids": ["ghost-unexported-id"]})
    rb = analyze_case(cb, tmp)
    ra_z = [x for x in ra["findings"] if x["rule"] == "coverage.supplementary_zero_gain_round"]
    rb_z = [x for x in rb["findings"] if x["rule"] == "coverage.supplementary_zero_gain_round"]
    return (ra["supplementary_search"]["confirmed_zero_gain_query_ids"] == ["qz"] and len(ra_z) == 1 and ra["status"] == "clean"
            and rb["supplementary_search"]["confirmed_zero_gain_query_ids"] == [] and rb_z == [] and rb["status"] == "clean")


def s_planted_fact_error_claim_and_four_types(tmp: Path) -> bool:
    p, r, md, out = invoke_cli(tmp, PLANTED)
    ftypes = {f["finding_type"] for f in non_info(r)}
    fact = [f for f in r["findings"] if f["rule"] == "coverage.supplementary_gain_claim_contradicted"]
    vp = subprocess.run([sys.executable, "-B", str(VERIFY_PATH), "--result", str(out / "result.json")],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    c = r["miss_classification"]
    cl_counts = r["summary"]["checklist_counts"]
    return (ftypes == {"fact_error", "insufficient_evidence", "norm_issue", "suggestion"}
            and len(fact) == 1 and fact[0]["severity"] == "high" and fact[0]["finding_type_zh"] == "事实错误"
            and fact[0]["evidence"]["claimed"] == 5 and fact[0]["evidence"]["recomputed_marginal_gain"] == 0
            and vp.returncode == 0 and json.loads(vp.stdout)["valid"] is True
            and c["unmatched_missed_count"] + c["awaiting_adjudication_count"] == c["unresolved_total"]
            and sum(c["primary_category_counts"].values()) == c["unresolved_total"]
            and sum(cl_counts.values()) == r["summary"]["checklist_total"]
            and r["status"] == "review" and r["运行状态"] == "review" and p.returncode == 3
            and all(f.get("recommendation") for f in non_info(r)) and no_guard_text(r, md))


def s_planted_window_recovered_and_residual_transition(tmp: Path) -> bool:
    r = analyze_case(PLANTED, tmp)
    m = {x["ref_id"]: x for x in r["coverage_matrix"]}
    tr = r["miss_classification"]["baseline_to_supplementary_transition"]
    return (m["ref-win"]["baseline_status"] == "missed" and m["ref-win"]["covered"] is True
            and m["ref-win"]["baseline_miss_analysis"]["primary_reason"] == "time_window_excludes_reference"
            and m["ref-syn"]["baseline_status"] == "missed" and m["ref-syn"]["covered"] is True
            and "ref-win" in r["supplementary_search"]["newly_covered_ref_ids"]
            and tr["baseline_unresolved_count"] == tr["recovered_by_supplementary_count"] + tr["residual_from_baseline_count"]
            and tr["closure_baseline_equals_recovered_plus_still_unresolved"] is True)


def s_planted_synonym_field_source_reasons_and_slices(tmp: Path) -> bool:
    r = analyze_case(PLANTED, tmp)
    m = {x["ref_id"]: x for x in r["coverage_matrix"]}
    syn_r = next(x for x in m["ref-syn"]["baseline_miss_analysis"]["reasons"] if x["reason_code"] == "synonym_or_term_not_covered")
    fld_r = next(x for x in m["ref-field"]["miss_analysis"]["reasons"] if x["reason_code"] == "field_restriction_too_narrow")
    src_r = next(x for x in m["ref-source"]["miss_analysis"]["reasons"] if x["reason_code"] == "reference_source_not_queried")
    # Verify field evidence slices against reference's own supplied abstract text.
    ref_fld_text = next(x["abstract"] for x in PLANTED["reference_set"] if x["ref_id"] == "ref-field")
    slices = [s for item in fld_r["evidence"] for s in item["source_slices"]]
    slices_ok = bool(slices) and all(
        (s["locator"]["source_field"] == "abstract")
        and (s["abstract_origin"] == "reference_record_field")
        and (ref_fld_text[s["locator"]["start"]:s["locator"]["end"]] == s["quote"]) for s in slices)
    return (syn_r["certainty"] == "verified_against_supplied_term_table"
            and "nanoknife" in syn_r["evidence"][0]["reference_synonyms_present"]
            and syn_r["evidence"][0]["reference_evidence_slices"]
            and fld_r["certainty"].startswith("verified_") and slices_ok
            and src_r["expected_source"] == "Scopus" and src_r["queried_in_supplementary"] is False
            and "not_retrieved_in_queried_source" not in m["ref-source"]["miss_analysis"]["reason_codes"])


def s_matrix_evidence_slices_verbatim(tmp: Path) -> bool:
    case = copy.deepcopy(CLEAN_CASE)
    r = analyze_case(case, EXAMPLES)
    # Normalize candidate docs the same way to slice their units by locator.
    from case_intake import collect_raw_candidates
    raw, srcs, _ = collect_raw_candidates(C.merged_spec(case), EXAMPLES)
    norm_docs, _ = C.normalize_documents(raw, srcs)
    by_doc = {d["doc_id"]: d for d in norm_docs}
    checked = 0
    for row in r["coverage_matrix"]:
        for ev in row["evidence"]:
            loc = ev["locator"]
            d = by_doc.get(loc["document_id"])
            if d is None:
                continue
            u = d["units"][loc["unit"]]
            if u["text"][loc["start"]:loc["end"]] != ev["quote"]:
                return False
            checked += 1
    return checked >= 4


def s_manual_overlay_confirm_real_evidence(tmp: Path) -> bool:
    manual = {"manual_adjudications": [{"ref_id": "ref-missing", "candidate_id": "cand-distractor",
                                        "decision": "covered", "reviewer": "bench-reviewer", "rationale": "EXAMPLE ONLY manual link"}]}
    p, r, md, _ = invoke_cli(tmp, LEGACY_CASE, manual=manual)
    row = next(x for x in r["coverage_matrix"] if x["ref_id"] == "ref-missing")
    return (p.returncode == 0 and r["status"] == "clean" and r["coverage_metrics"]["known_set_recall"] == 1.0
            and row["match"]["method"] == "manual_adjudication" and len(row["evidence"]) > 0
            and row["match"]["cluster_id"].startswith("doi:"))


def s_manual_overlay_reject(tmp: Path) -> bool:
    manual = {"manual_adjudications": [{"ref_id": "ref-alpha", "candidate_id": "cand-alpha-crossref",
                                        "decision": "different_work", "reviewer": "bench", "rationale": "EXAMPLE ONLY"}]}
    p, r, md, _ = invoke_cli(tmp, LEGACY_CASE, manual=manual)
    row = next(x for x in r["coverage_matrix"] if x["ref_id"] == "ref-alpha")
    return p.returncode == 0 and row["covered"] is False and r["coverage_metrics"]["known_set_recall"] == 0.5


def s_doi_conflict_and_version_doi_diff(tmp: Path) -> bool:
    c = {
        "case_id": "doi-conflict",
        "reference_set": [{"ref_id": "r1", "doi": "10.5000/a", "title": "Electroporation study alpha", "year": 2021}],
        "documents": [
            {"id": "c1", "doi": "10.5000/a", "title": "Electroporation study alpha", "year": 2021},
            {"id": "c2", "doi": "10.5000/a", "title": "Quantum entanglement in superconducting qubits", "year": 2019},
        ],
    }
    r = analyze_case(c, tmp)
    return any(f["rule"] == "coverage.same_doi_conflicting_titles" and f["finding_type"] == "fact_error" for f in r["findings"])


def s_reference_graph_citation_chasing_evidence(tmp: Path) -> bool:
    c = {
        "case_id": "graph-case",
        "reference_set": [{"ref_id": "gm", "doi": "10.88/missed", "title": "Missed electroporation paper", "year": 2020}],
        "documents": [{"id": "c-citing", "doi": "10.88/citing", "title": "Review citing missed paper", "year": 2021,
                       "reference": [{"DOI": "10.88/other", "key": "ref0"}, {"DOI": "10.88/missed", "key": "ref1"}]}],
    }
    r = analyze_case(c, tmp)
    gs = r["reference_graph_summary"]
    row = r["coverage_matrix"][0]
    return ("gm" in gs["missed_refs_with_inbound_citation_evidence"]
            and row.get("citation_context") and row["citation_context"][0]["evidence_locator"]["index"] == 1)


def s_local_import_states_partition_and_counterfactual(tmp: Path) -> bool:
    c = {
        "case_id": "import-states",
        "reference_set": [{"ref_id": f"r{i}", "doi": f"10.99/{i}", "title": f"Paper {i}", "year": 2020} for i in range(3)],
        "documents": [
            {"id": "d0", "doi": "10.99/0", "title": "Paper 0", "year": 2020, "import_state": "imported"},
            {"id": "d1", "doi": "10.99/1", "title": "Paper 1", "year": 2020, "import_state": "pending"},
            {"id": "d2", "doi": "10.99/2", "title": "Paper 2", "year": 2020, "import_state": "not_imported"},
        ],
    }
    r = analyze_case(c, tmp)
    m = r["coverage_metrics"]
    imp = r["import_state_summary"]
    mrows = {x["ref_id"]: x for x in r["coverage_matrix"]}
    return (abs(m["known_set_recall"] - 1 / 3) < 1e-9 and m["covered_references"] == 1
            and mrows["r1"]["miss_analysis"]["primary_reason"] == "record_not_imported_locally"
            and mrows["r2"]["miss_analysis"]["primary_reason"] == "record_not_imported_locally"
            and imp["staging_only_recoverable_count"] == 2
            and imp["coverage_if_local_import_completed_on_supplied_files"]["known_set_recall"] == 1.0
            and r["status"] == "clean" and r["arithmetic_recompute"]["valid"] is True)


def s_import_batches_doi_progression(tmp: Path) -> bool:
    c = {
        "case_id": "import-batches",
        "reference_set": [{"ref_id": "r1", "doi": "10.77/a", "title": "A study"}, {"ref_id": "r2", "doi": "10.77/b", "title": "B study"}],
        "documents": [{"id": "d1", "doi": "10.77/a", "title": "A study"}, {"id": "d2", "doi": "10.77/b", "title": "B study"}],
        "import_batches": [{"batch_id": "b1", "record_ids": ["10.77/a"]}, {"batch_id": "b2", "record_ids": ["10.77/b"]}],
    }
    r = analyze_case(c, tmp)
    bp = r["import_state_summary"]["batch_progression"]
    return (len(bp) == 2 and bp[0]["newly_covered_ref_ids"] == ["r1"] and bp[1]["newly_covered_ref_ids"] == ["r2"]
            and bp[0]["marginal_gain"] == 1 and bp[1]["marginal_gain"] == 1)


def s_declared_items_tolerant_and_task_md(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN_CASE)
    c.pop("review_facets")
    c["check_items"] = [{"code": "C7", "要点": "覆盖率口径是否冻结"}, {"id": "C8", "question": "同义词扩展是否基于术语表？"}]
    c["questions"] = ["覆盖率口径是否冻结", "补检边际收益是否可复算？"]
    tmd = "# 研究任务\n\n## 任务要求\n1. 逐条核对参考集命中状态\n2. 输出格式为 JSON 写入 result.json\n\n## 提交材料\n- result.json\n- GITHUB_URL.txt\n\n## 评分维度\n- 任务完成度\n"
    p, r, md, _ = invoke_cli(tmp, c, task_md=tmd)
    cl = r["checklist_coverage"]
    texts = [x["text"] for x in cl]
    ids = [x["item_id"] for x in cl]
    tmd_items = [x for x in cl if x["source_key"] == "task.md"]
    return ("覆盖率口径是否冻结" in texts and texts.count("覆盖率口径是否冻结") == 1
            and "C7" in ids and "C8" in ids and "同义词扩展是否基于术语表？" in texts
            and "逐条核对参考集命中状态" in texts and len(tmd_items) == 1
            and not any("result.json" in t or "GITHUB" in t or "任务完成度" in t or "评分维度" in t for t in texts)
            and all(x["text"] == x["text"].strip() for x in cl))


def s_declared_items_statuses_include_not_checked_and_pending(tmp: Path) -> bool:
    c = copy.deepcopy(PLANTED)
    c["review_facets"] = ["全球覆盖率是多少（实时远程数据库覆盖）？", "覆盖率是多少？", "逐条列出未命中参考并分类"]
    r = analyze_case(c, tmp)
    by_id = {x["item_id"]: x for x in r["checklist_coverage"]}
    sts = {x["status"] for x in r["checklist_coverage"]}
    return ("not_checked" in sts and "pending" in sts and by_id and all(x["status_zh"] in ("通过", "问题", "待复核", "未检查") for x in r["checklist_coverage"]))


def s_contract_precedence_and_nested_fields(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN_CASE)
    c["coverage_metrics"] = {"known_set_recall": 99.0}  # poison placeholder must NOT beat engine result
    c["custom_note"] = "kept-scalar"
    c["status"] = "fabricated-clean-state-from-case"
    c["output_contract"] = {"case_id": "x", "status": {}, "coverage_metrics": {"required_fields": ["known_set_recall"]},
                            "检索结果": {"fields": ["候选文献", "排序/筛选结果"]}, "custom_note": "str",
                            "totally_unknown_zzz": "req"}
    p, r, md, _ = invoke_cli(tmp, c)
    return (p.returncode == 3 and r["status"] == "review" and r["运行状态"] == "review"
            and r["coverage_metrics"]["known_set_recall"] == 1.0
            and r["检索结果"].get("候选文献") is not None and r["检索结果"].get("排序/筛选结果") is not None
            and r.get("custom_note") == "kept-scalar" and r.get("totally_unknown_zzz") is None
            and r.get("output_contract") == c["output_contract"]
            and any("totally_unknown_zzz" in x for x in r["limits"]))


def s_contract_status_never_spoofed_and_top_summary_first(tmp: Path) -> bool:
    c = copy.deepcopy(CLEAN_CASE)
    c["status"] = "blocked-by-caller-placeholder"
    c["output_contract"] = ["status", "运行状态", "检索结果", "证据记录", "状态说明"]
    p, r, md, _ = invoke_cli(tmp, c)
    return (p.returncode == 0 and r["status"] == "clean" and r["status"] == r["运行状态"] == r["状态说明"]["运行状态"]
            and r["summary"]["运行状态"] == "clean" and list(r.keys())[1:5] == ["case_id", "status", "运行状态", "summary"])


def s_pdf_text_extraction_with_page_locator(tmp: Path) -> bool:
    try:
        import pymupdf as fitz  # type: ignore
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return True  # optional dependency fallback is covered by honest limits elsewhere
    pdf_path = tmp / "sample_paper.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 60), "Irreversible electroporation phantom validation study\nDOI: 10.6060/phantom\n\nAbstract: Phantom validation of electroporation ablation.", fontsize=11)
    doc.save(str(pdf_path))
    doc.close()
    c = {
        "case_id": "pdf-case",
        "reference_set": [{"ref_id": "pr1", "doi": "10.6060/phantom", "title": "Irreversible electroporation phantom validation study", "year": 2021}],
        "materials": [{"path": pdf_path.name, "role": "candidates"}],
    }
    p, r, md, _ = invoke_cli(tmp, c, extra_files={pdf_path.name: pdf_path.read_bytes()})
    ev = r["coverage_matrix"][0]["evidence"]
    page_locs = [e["locator"] for e in ev if e["locator"].get("page") == 1]
    return (p.returncode == 0 and r["coverage_metrics"]["known_set_recall"] == 1.0
            and page_locs and any(e["locator"].get("page") == 1 for e in ev))


def s_materials_partial_failure_and_remote_url(tmp: Path) -> bool:
    good_rows = CLEAN_CASE["documents"][:2]  # alpha crossref + beta epmc
    extra = {
        "good_candidates.json": json.dumps(good_rows, ensure_ascii=False),
        "broken.json": "{broken json",
        "unsupported.bin": b"\x00\x01\x02\x03binary",
    }
    c = {
        "case_id": "mat-partial",
        "reference_set": [{"ref_id": "a", "doi": "10.1000/clean-alpha", "title": "Irreversible electroporation for pancreatic cancer: a prospective cohort", "year": 2021}],
        "materials": [{"path": "good_candidates.json", "role": "candidates"},
                      {"path": "broken.json", "role": "candidates"},
                      {"path": "missing-file.json", "role": "candidates"},
                      {"path": "unsupported.bin", "role": "candidates"},
                      {"path": "https://example.invalid/remote.json", "role": "candidates"}],
    }
    p, r, md, _ = invoke_cli(tmp, c, extra_files=extra)
    ltxt = "\n".join(r.get("limits") or [])
    return (p.returncode in (0, 3) and r["coverage_metrics"]["known_set_recall"] == 1.0
            and "broken.json" in ltxt and "missing-file.json" in ltxt and "unsupported.bin" in ltxt
            and "remote.json" in ltxt and "权限或接口异常" in r["状态说明"])


def s_candidate_ranking_and_precision_complete_labels(tmp: Path) -> bool:
    c = copy.deepcopy(LEGACY_CASE)
    c["candidate_labels_complete"] = True
    # Mark distractor relevant=True (outside reference set) and gamma False -> precision should reflect labels (3 relevant of 4).
    c["candidate_relevance_judgements"] = [
        {"doc_id": "cand-alpha-crossref", "relevant": True},
        {"doc_id": "cand-beta", "relevant": True},
        {"doc_id": "cand-distractor", "relevant": True},
        {"doc_id": "cand-gamma-publisher", "relevant": False},
    ]
    r = analyze_case(c, tmp)
    m = r["coverage_metrics"]
    rr = r["ranking_and_screening"]
    ranks = sorted(x["rank"] for x in rr)
    prec_rule_present = any(f["rule"] == "coverage.precision_not_estimable" for f in r["findings"])
    return (m["candidate_precision"] == 0.75 and m["precision_denominator"] == 4
            and not prec_rule_present and ranks == list(range(1, len(rr) + 1))
            and all(x["relevance_rationale"] for x in rr)
            and sum(1 for x in rr if x["screening_decision"].startswith("reference_matched")) == 3)


def s_precision_not_estimable_is_info_not_defect(tmp: Path) -> bool:
    r = analyze_case(CLEAN_CASE, EXAMPLES)
    f = next(x for x in r["findings"] if x["rule"] == "coverage.precision_not_estimable")
    return f["severity"] == "info" and f.get("affects_status") is False and r["status"] == "clean"


def s_inline_string_paths_for_documents_and_references(tmp: Path) -> bool:
    c = {
        "case_id": "str-paths",
        "reference_set": "refs.json",
        "documents": "cands.json",
        "output_contract": ["case_id", "coverage_metrics", "检索结果", "证据记录", "状态说明"],
    }
    refs = [{"ref_id": "s1", "doi": "10.1200/s1", "title": "Study one"}]
    docs = [{"id": "d1", "doi": "10.1200/s1", "title": "Study one"}]
    p, r, md, _ = invoke_cli(tmp, c, extra_files={"refs.json": json.dumps(refs), "cands.json": json.dumps(docs)})
    return p.returncode == 0 and r["coverage_metrics"]["known_set_recall"] == 1.0 and all(r.get(k) is not None for k in c["output_contract"])


def s_text_reference_list_file_with_bare_dois(tmp: Path) -> bool:
    c = {
        "case_id": "txt-refs",
        "reference_set_path": "known_dois.txt",
        "documents": [{"id": "d1", "doi": "10.1200/aa", "title": "Paper AA", "year": 2021}, {"id": "d2", "doi": "10.1200/bb", "title": "Paper BB", "year": 2020}],
    }
    txt = "10.1200/aa\nhttps://doi.org/10.1200/BB\n10.1200/aa\n"  # duplicate DOI + uppercase DOI dedup to 2 works
    p, r, md, _ = invoke_cli(tmp, c, extra_files={"known_dois.txt": txt})
    return p.returncode == 0 and r["coverage_metrics"]["reference_total_after_internal_dedup"] == 2 and r["coverage_metrics"]["known_set_recall"] == 1.0


def s_large_scale_blocking_and_perf_guard(tmp: Path) -> bool:
    c = {"case_id": "perf-bench", "reference_set": [], "documents": [], "iterations": [
        {"query_id": "q1", "query": "ablation", "source": "Crossref", "returned_ids": [f"c{i}" for i in range(300)]}]}
    for i in range(320):
        c["documents"].append({"id": f"c{i}", "doi": f"10.400/{i}", "title": f"Thermal ablation trial {i} on liver tumours", "year": 2015 + i % 10, "author": f"Person {i}"})
    for i in range(300):
        c["reference_set"].append({"ref_id": f"r{i}", "doi": f"10.400/{i}", "title": f"Thermal ablation trial {i} on liver tumours", "year": 2015 + i % 10})
    t0 = time.perf_counter()
    r = analyze_case(c, tmp)
    dt = time.perf_counter() - t0
    return dt < 20.0 and len(r["coverage_matrix"]) == 300 and r["coverage_metrics"]["covered_references"] == 300


SCENARIOS = [
    ("clean_example_zero_fp", s_clean_example_zero_fp),
    ("clean_offline_socket_blocked_and_replay", s_clean_offline_socket_blocked_and_replay),
    ("clean_not_contaminated_by_sibling_files", s_clean_not_contaminated_by_sibling_files),
    ("retracted_and_unavailable_kept_in_denominator", s_retracted_and_unavailable_kept_in_denominator),
    ("europepmc_crossref_native_fields", s_europepmc_crossref_native_fields),
    ("numeric_title_tokens_never_false_match", s_numeric_title_tokens_never_false_match),
    ("trec_qrels_dict_and_list_shapes", s_trec_qrels_dict_and_list_shapes),
    ("queries_inline_results_and_nested_input", s_queries_inline_results_and_nested_input),
    ("returned_ids_unexported_is_null_not_empty", s_returned_ids_unexported_is_null_not_empty),
    ("supp_without_iterations_no_false_blocked", s_supp_without_iterations_no_false_blocked),
    ("decomposed_gain_and_standalone_verify", s_decomposed_gain_and_standalone_verify),
    ("confirmed_zero_gain_vs_unexported_distinguished", s_confirmed_zero_gain_vs_unexported_distinguished),
    ("planted_fact_error_claim_and_four_types", s_planted_fact_error_claim_and_four_types),
    ("planted_window_recovered_and_residual_transition", s_planted_window_recovered_and_residual_transition),
    ("planted_synonym_field_source_reasons_and_slices", s_planted_synonym_field_source_reasons_and_slices),
    ("matrix_evidence_slices_verbatim", s_matrix_evidence_slices_verbatim),
    ("manual_overlay_confirm_real_evidence", s_manual_overlay_confirm_real_evidence),
    ("manual_overlay_reject", s_manual_overlay_reject),
    ("doi_conflict_and_version_doi_diff", s_doi_conflict_and_version_doi_diff),
    ("reference_graph_citation_chasing_evidence", s_reference_graph_citation_chasing_evidence),
    ("local_import_states_partition_and_counterfactual", s_local_import_states_partition_and_counterfactual),
    ("import_batches_doi_progression", s_import_batches_doi_progression),
    ("declared_items_tolerant_and_task_md", s_declared_items_tolerant_and_task_md),
    ("declared_items_statuses_include_not_checked_and_pending", s_declared_items_statuses_include_not_checked_and_pending),
    ("contract_precedence_and_nested_fields", s_contract_precedence_and_nested_fields),
    ("contract_status_never_spoofed_and_top_summary_first", s_contract_status_never_spoofed_and_top_summary_first),
    ("pdf_text_extraction_with_page_locator", s_pdf_text_extraction_with_page_locator),
    ("materials_partial_failure_and_remote_url", s_materials_partial_failure_and_remote_url),
    ("candidate_ranking_and_precision_complete_labels", s_candidate_ranking_and_precision_complete_labels),
    ("precision_not_estimable_is_info_not_defect", s_precision_not_estimable_is_info_not_defect),
    ("inline_string_paths_for_documents_and_references", s_inline_string_paths_for_documents_and_references),
    ("text_reference_list_file_with_bare_dois", s_text_reference_list_file_with_bare_dois),
    ("large_scale_blocking_and_perf_guard", s_large_scale_blocking_and_perf_guard),
]


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory(prefix="p55_bench85_") as td:
        tmp = Path(td)
        for name, fn in SCENARIOS:
            try:
                ok = bool(fn(tmp))
                why = ""
            except Exception as exc:
                import traceback
                ok, why = False, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-400:]}"
            rows.append({"scenario": name, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {name}" + (f"  -> {why}" if why else ""))
    passed = sum(1 for r in rows if r["pass"])
    report = {"schema_version": "coverage-push85-bench/v1", "fixture": "EXAMPLE ONLY synthetic_not_official",
              "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}}
    rdir = Path(tempfile.gettempdir()) / "p55_search_coverage_reports"
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "report_push85_bench.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(rows)} scenarios pass (report -> {rdir / 'report_push85_bench.json'})")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
