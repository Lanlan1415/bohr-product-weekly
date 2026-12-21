"""Clean a table, compute declared analyses, and audit statistical prose.

Direct analyses use the actual cleaned table, not the pre-conversion cells.
CSV/TSV and read-only SQLite are supported. Every readable case preserves
case_id and all output_contract fields, including structured refusals.
Exit codes: 0 clean, 3 review, 4 blocked, 5 undetermined.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleaning as C  # noqa: E402
import statscore as SC  # noqa: E402
import statsinterp as S  # noqa: E402
import tableio  # noqa: E402

_BULKY = {"output_contract", "spec", "rows", "columns", "table_path", "sqlite_path",
          "database_path", "db_path", "query", "sql", "stats", "analyses", "analysis",
          "correlations", "key_columns", "value_columns", "missing_tokens", "group_col",
          "field_aliases", "synonyms", "source_column", "quality_report"}
_DERIVED = {"cleaned_table": "cleaned_table", "descriptives": "descriptives",
            "stats_audit": "stats_audit", "analysis_results": "analysis_results",
            "statistical_analysis": "analysis_results", "analyses": "analysis_results",
            "correlations": "correlations", "assumption_diagnostics": "assumption_diagnostics",
            "assumptions": "assumption_diagnostics", "result_text": "result_text",
            "power_and_sample_size": "power_and_sample_size", "data_dictionary": "data_dictionary",
            "changes": "changes", "quality_report": "quality_report", "run_manifest": "run_manifest",
            "input_metadata": "input_metadata", "analysis_population": "analysis_population",
            "analysis_table": "analysis_table", "cleaned_table_sha256": "cleaned_table_sha256",
            "artifacts": "artifacts", "evidence_files": "evidence_files"}


def _load_case(case_path):
    if case_path is None:
        return None
    try:
        case = json.loads(Path(case_path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return case if isinstance(case, dict) else None


def _refused(out_dir: Path, message: str, spec=None, rule="clean.spec_unreadable",
             *, code="spec_unreadable", case_error=None, input_metadata=None,
             exception=None, result_name="result.json") -> dict:
    result = {"schema_version": "stats-interp/v4", "status": "undetermined",
              "case_id": spec.get("case_id") if isinstance(spec, dict) else None,
              "findings": [{"rule": rule, "severity": "high", "message": str(message),
                            "error_code": code}],
              "severity_counts": {"high": 1}, "run_status": {"state": "not_completed",
              "reason": str(message)}, "pending_review": [],
              "limits": ["the case could not be run as declared; no scientific result is claimed"],
              "result_text": ["运行未完成：" + str(message)]}
    if case_error:
        result["findings"].append({"rule": "clean.case_metadata_unreadable", "severity": "high",
                                   "error_code": "case_metadata_unreadable", "message": case_error})
        result["limits"].append("--case metadata was unavailable; the spec contract, if any, was used")
    if input_metadata is not None:
        result["input_metadata"] = input_metadata
    if exception is not None:
        result["run_status"].update({"exception_type": type(exception).__name__,
                                     "exception_message": str(exception),
                                     "traceback": traceback.format_exc()})
    if isinstance(spec, dict):
        _echo_contract(result, spec)
    else:
        result["limits"].append("case metadata was unavailable; case_id could not be recovered")
    result["output_contract_fields"] = list(result.get("output_contract_fields") or [])
    if result.get("status") == "undetermined":
        result["evidence_files"] = ["result.json", "run.log"]
    try:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        (out_dir / result_name).write_text(payload, encoding="utf-8")
        (out_dir / "run.log").write_text(
            f"status=undetermined\ncode={code}\n{message}\n"
            + (result.get("run_status", {}).get("traceback") or ""), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return result


def _echo_contract(result: dict, spec: dict) -> dict:
    if not isinstance(spec, dict):
        return result
    result.setdefault("case_id", spec.get("case_id"))
    limits = result.setdefault("limits", [])
    contract = spec.get("output_contract")
    if isinstance(contract, dict):
        keys = [str(k) for k in contract]
    elif isinstance(contract, list):
        keys = [k for k in contract if isinstance(k, str)]
        if len(keys) != len(contract):
            limits.append("non-string output_contract entries were invalid")
    elif contract is None:
        return result
    else:
        limits.append("output_contract was neither an object nor a list")
        result["output_contract_fields"] = []
        return result
    for key in keys:
        if key in result:
            continue
        if key in spec and key not in _BULKY:
            result[key] = spec[key]
            continue
        source = _DERIVED.get(key)
        if result.get("status") != "undetermined" and source in result:
            result[key] = result[source]
            continue
        result[key] = None
        limits.append(f"output_contract field '{key}' was not derivable in status {result.get('status')}")
    result["output_contract_fields"] = keys
    return result


def _merge_case(spec: dict, case: dict | None) -> dict:
    if not isinstance(case, dict):
        return spec
    for key in ("case_id", "output_contract"):
        if spec.get(key) is None and case.get(key) is not None:
            spec[key] = case[key]
    contract = spec.get("output_contract")
    keys = contract.keys() if isinstance(contract, dict) else contract if isinstance(contract, list) else []
    for key in keys:
        if isinstance(key, str) and key not in spec and key in case and key not in _BULKY:
            spec[key] = case[key]
    return spec


def _apply_claim_corrections(computed, spec):
    """Compute a real adjustment for recomputed p values across claim families."""
    eligible = [(i, rec) for i, rec in enumerate(computed)
                if isinstance(rec.get("p_computed"), (int, float))
                and 0 <= rec["p_computed"] <= 1]
    if len(eligible) < 2:
        return None, []
    claims = spec.get("stats") or []
    declared = {str(c.get("correction")).strip().lower() for c in claims
                if isinstance(c, dict) and str(c.get("correction") or "").strip()}
    alpha = spec.get("alpha", SC.ALPHA)
    if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not 0 < alpha < 1:
        return None, [{"rule": "stats.multiplicity_malformed", "severity": "high",
                       "message": "claim correction requires a numeric alpha strictly between zero and one",
                       "error_code": "invalid_alpha"}]
    if len(declared) > 1:
        return None, [{"rule": "stats.multiplicity_conflict", "severity": "high",
                       "message": "different claim correction methods require separate families; no p values were adjusted",
                       "declared_methods": sorted(declared)}]
    requested_method = next(iter(declared)) if declared else "holm"
    aliases = {"bonf": "bonferroni", "holm-bonferroni": "holm", "bh": "fdr_bh",
               "fdr": "fdr_bh", "unadjusted": "none"}
    method = aliases.get(requested_method, requested_method)
    try:
        adjusted = SC.adjust_pvalues([rec["p_computed"] for _, rec in eligible], method, alpha)
    except ValueError as exc:
        return None, [{"rule": "stats.multiplicity_malformed", "severity": "high",
                       "message": str(exc), "declared_methods": sorted(declared)}]
    findings = []
    for (index, rec), adjustment in zip(eligible, adjusted):
        rec["p_adjusted"] = adjustment["p_adjusted"]
        rec["significant_adjusted"] = adjustment["reject"]
        rec["correction_applied"] = adjustment
        claimed_sig = rec.get("claimed_significant")
        if claimed_sig is not None and claimed_sig != adjustment["reject"]:
            findings.append({"rule": "stats.adjusted_significance_mismatch", "severity": "medium",
                             "claim_index": index,
                             "message": "the prose's significance does not match the multiplicity-adjusted result",
                             "p_adjusted": adjustment["p_adjusted"], "method": method})
    return {"family": "all recomputed pairwise claim p values", "m": len(eligible),
            "method": method, "alpha": alpha, "declared_methods": sorted(declared),
            "applied_by": "declared" if declared else "engine_default_holm",
            "adjustments": adjusted}, findings


def _prepare_analysis_rows(rows, spec):
    """Resolve duplicates explicitly before any inferential n can be computed."""
    dupes = C.find_duplicates(rows, spec.get("key_columns") or [], spec.get("value_columns") or [])
    policy = str(spec.get("duplicate_policy") or "review").lower()
    exact = int(dupes.get("duplicate_records") or 0)
    experiments = int(dupes.get("duplicate_experiments") or 0)
    drop = set()
    if policy == "drop_exact_copies":
        for group in dupes.get("rule_duplicate_records", []):
            indices = sorted(i for i in group.get("rows", []) if isinstance(i, int))
            drop.update(indices[1:])
    prepared = [row for i, row in enumerate(rows) if i not in drop]
    justification = str(spec.get("duplicate_justification") or "").strip()
    justified = policy in ("keep_as_independent", "keep_replicates") and bool(justification)
    restriction = None
    if policy not in ("review", "drop_exact_copies", "keep_as_independent", "keep_replicates"):
        restriction = "unknown duplicate_policy; choose review, drop_exact_copies or a justified keep policy"
    elif experiments and not justified:
        restriction = ("duplicate experiments/share entity keys remain; declare an explicit justified replicate role "
                       "before treating rows as independent")
    elif exact and policy == "review":
        restriction = ("exact duplicate records detected; set duplicate_policy=drop_exact_copies after reviewing the "
                       "ledger, or provide a justified keep policy")
    metadata = {"duplicate_policy": policy, "duplicate_record_groups": exact,
                "duplicate_experiment_groups": experiments, "duplicate_rows_removed": len(drop),
                "dropped_duplicate_rows_zero_based": sorted(drop),
                "duplicate_justification": justification or None,
                "duplicate_census": "key_based" if spec.get("key_columns") else "not_evaluated_no_keys"}
    return prepared, restriction, metadata


def _requested_tasks(spec: dict):
    """Explicit inference requests only; an empty cleaning-only request is not an error."""
    analyses = spec.get("analyses")
    if analyses is None and isinstance(spec.get("analysis"), dict):
        analyses = [spec["analysis"]]
    if analyses is None and spec.get("metrics") and spec.get("group_col"):
        analyses = [{"metric": m} for m in spec["metrics"] if isinstance(m, str)]
    correlations = spec.get("correlations") or []
    claims = spec.get("stats") or []
    return analyses or [], correlations if isinstance(correlations, list) else [], \
        claims if isinstance(claims, list) else []


def run(rows: list, original_spec: dict) -> dict:
    """Cleaning + direct computations + descriptives + prose audit (no file IO)."""
    spec = copy.deepcopy(original_spec)
    inferred = False
    if not isinstance(spec.get("columns"), list) or not spec.get("columns"):
        spec["columns"] = tableio.infer_columns(rows)
        inferred = True
    result = C.clean(rows, spec)
    cleaned_rows = result.get("cleaned_table") or []
    analysis_rows, duplicate_restriction, duplicate_meta = _prepare_analysis_rows(cleaned_rows, spec)
    analysis_spec = spec
    if duplicate_restriction:
        analysis_spec = copy.deepcopy(spec)
        analysis_spec["_analysis_restriction"] = duplicate_restriction
    result["analysis_table"] = analysis_rows
    result["data_dictionary"] = {"columns": copy.deepcopy(spec.get("columns") or []),
                                 "source": "conservatively inferred because no dictionary was supplied" if inferred
                                           else "case-declared spec.columns",
                                 "key_columns": list(spec.get("key_columns") or []),
                                 "inference_limit": None if not inferred else
                                     "keys, units and causal/design roles are never inferred; declare them explicitly"}
    computed = []
    if duplicate_restriction:
        stats_findings = []
        if spec.get("stats"):
            stats_findings.append({"rule": "stats.claims_duplicate_restricted", "severity": "high",
                                   "message": "claim audit withheld because duplicate design is unresolved",
                                   **duplicate_meta})
    else:
        stats_findings, computed = S.audit_stats(analysis_rows, spec)
    result["stats_audit"] = {
        "n_claims": len(spec.get("stats") or []) if isinstance(spec.get("stats"), list) else 0,
        "claims": computed, "audit_performed": bool(spec.get("stats")) and not duplicate_restriction,
    }
    claim_family, correction_findings = _apply_claim_corrections(computed, spec)
    result["claim_multiplicity"] = claim_family
    stats_findings.extend(correction_findings)

    analyses_requested, correlations_requested, _ = _requested_tasks(spec)
    if duplicate_restriction and (analyses_requested or correlations_requested):
        stats_findings.append({"rule": "stats.duplicates_unresolved", "severity": "high",
                               "message": duplicate_restriction,
                               **duplicate_meta})
    direct = SC.run_statistical(analysis_rows, analysis_spec)
    result["analysis_results"] = direct["analyses"]
    result["correlations"] = direct["correlations"]
    result["multiple_testing_families"] = direct["multiple_testing_families"]
    result_text_lines = ([rec.get("result_text") for rec in direct["analyses"] if rec.get("result_text")]
                         + [rec.get("result_text") for rec in direct["correlations"] if rec.get("result_text")])
    if not result_text_lines:
        result_text_lines = ["未请求直接统计检验；仅保留清洗、描述统计、质量记录与图表建议，不构成推断结论。"]
    result["result_text"] = result_text_lines
    # Cross-check every numeral in generated prose against nested computed values.
    try:
        prose_block = " ".join(result_text_lines)
        prose_findings = SC.audit_prose_numbers(
            direct["analyses"] + direct["correlations"], prose_block)
        prose_error = None
    except Exception as exc:
        prose_findings = []
        prose_error = f"{type(exc).__name__}: {exc}"
    result["prose_number_audit"] = {
        "checked_chars": len(prose_block) if result_text_lines else 0,
        "findings": prose_findings, "error": prose_error,
        "clean": prose_error is None and not prose_findings,
    }
    consistency_findings = []
    for kind, recs in (("analysis", direct["analyses"]), ("correlation", direct["correlations"])):
        for rec in recs:
            try:
                issues = SC.audit_computation_prose(rec, str(rec.get("result_text") or ""))
            except Exception as exc:
                issues = [{"issue": "consistency_audit_refused", "error": f"{type(exc).__name__}: {exc}"}]
            for issue in issues:
                consistency_findings.append({"kind": kind, "request_index": rec.get("request_index"), **issue})
    result["computation_prose_audit"] = {"checked_records": len(direct["analyses"]) + len(direct["correlations"]),
                                          "findings": consistency_findings, "clean": not consistency_findings}
    try:
        multiplicity_findings = SC.audit_multiplicity_ledger(
            direct["analyses"] + direct["correlations"], direct["multiple_testing_families"])
    except Exception as exc:
        multiplicity_findings = [{"issue": "multiplicity_audit_refused", "error": f"{type(exc).__name__}: {exc}"}]
    result["multiplicity_ledger_audit"] = {"findings": multiplicity_findings, "clean": not multiplicity_findings}
    if multiplicity_findings:
        stats_findings.append({"rule": "stats.multiple_comparison", "severity": "high",
                               "message": "multiplicity ledger is incomplete or inconsistent",
                               "findings": multiplicity_findings[:20]})
    if consistency_findings:
        stats_findings.append({"rule": "stats.computation_prose_mismatch", "severity": "high",
                               "message": "result text contradicts computed fields or multiplicity state",
                               "findings": consistency_findings[:20]})
    if prose_findings:
        stats_findings.append({"rule": "stats.prose_number_mismatch", "severity": "high",
                               "message": "generated result text contains numerals not traceable to computed values",
                               "findings": prose_findings[:20]})
    if prose_error:
        stats_findings.append({"rule": "stats.prose_audit_refused", "severity": "high",
                               "message": prose_error})
    result["assumption_diagnostics"] = [{"request_index": rec.get("request_index"),
                                         "test": rec.get("test"), "assumptions": rec.get("assumptions")}
                                        for rec in direct["analyses"] if rec.get("assumptions")]
    result["power_and_sample_size"] = [{"request_index": rec.get("request_index"), **rec["power_and_sample_size"]}
                                       for rec in direct["analyses"]]
    result["limits"] = list(direct["limitations"]) if direct["analyses"] or direct["correlations"] else []

    col_defs = [c for c in (spec.get("columns") or []) if isinstance(c, dict) and c.get("name")]
    semantic_of = {str(c["name"]): str(c.get("semantic") or "") for c in col_defs}
    unit_of = {str(c["name"]): c.get("target_unit") for c in col_defs}
    columns = [str(c["name"]) for c in col_defs]
    descriptives = [S.describe_column(analysis_rows, name, semantic_of.get(name), unit_of.get(name))
                    for name in columns]
    result["descriptives"] = descriptives
    outliers = []
    for name in columns:
        if str(semantic_of.get(name) or "").strip().lower() in ("categorical", "text", "id"):
            continue
        rec = S.outlier_rows_iqr(analysis_rows, name)
        if rec and rec["outliers"]:
            outliers.append(rec)
    result["outliers"] = outliers
    result["charts"] = S.recommend_charts(analysis_rows, spec)
    result["run_manifest"] = S.run_manifest(rows, spec)
    result["run_manifest"]["engine"] = "stats-interp/v4"
    result["run_manifest"]["analysis_input"] = "cleaned_table after declared unit/date/whitespace conversions and duplicate policy"
    result["analysis_population"] = {"input_rows": len(rows), "cleaned_rows": len(cleaned_rows),
                                    "analysis_rows": len(analysis_rows), "missing_values_imputed": False,
                                    "duplicate_restriction": duplicate_restriction, **duplicate_meta,
                                    "row_reference": "zero-based row in analysis_table/original.json after documented drops",
                                    "rule": "per-analysis available values; exclusions are counted per request"}

    for rec in outliers:
        stats_findings.append({"rule": "stats.outliers_iqr", "severity": "medium",
                               "message": "values outside 1.5 IQR fences; listed and kept for human review",
                               "column": rec["column"], "fences": [rec["lower_fence"], rec["upper_fence"]],
                               "outliers": rec["outliers"][:20]})

    # Shape advisories also apply when no direct test was requested.
    flagged = {f.get("group") for f in stats_findings if f.get("rule") == "stats.assumption_normality"}
    group_col = str(spec.get("group_col") or "group")
    group_values = sorted({str(r.get(group_col, "")).strip() for r in analysis_rows
                           if isinstance(r, dict) and str(r.get(group_col, "")).strip()})
    for name in columns:
        if str(semantic_of.get(name) or "").strip().lower() in ("categorical", "text", "id"):
            continue
        for gname in group_values:
            if gname in flagged:
                continue
            gvals = S.column_values([r for r in analysis_rows if isinstance(r, dict)
                                     and str(r.get(group_col, "")).strip() == gname], name)
            if len(gvals) < 5:
                continue
            moments = S._moments(gvals)
            if abs(moments["skew"]) > 1.0 or (len(gvals) >= 8 and abs(moments["excess_kurtosis"]) > 1.0):
                stats_findings.append({"rule": "stats.assumption_normality", "severity": "medium",
                                       "message": "strong skew/kurtosis indicators; verify distribution before a parametric reading",
                                       "group": gname, "column": name, "n": len(gvals),
                                       "skew": moments["skew"], "excess_kurtosis": moments["excess_kurtosis"]})
                flagged.add(gname)

    stats_findings.extend(direct["findings"])
    for finding in result.get("findings") or []:
        finding.setdefault("error_code", finding["rule"])
    result["findings"] = list(result.get("findings") or []) + stats_findings
    counts = {}
    for finding in result["findings"]:
        finding.setdefault("error_code", finding["rule"])
        counts[finding["severity"]] = counts.get(finding["severity"], 0) + 1
    result["severity_counts"] = counts
    result["status"] = "blocked" if counts.get("high") else "review" if counts else "clean"

    pending = []
    for rec in descriptives:
        if rec.get("n_unparsed"):
            pending.append({"column": rec["column"], "what": "unparsed", "count": rec["n_unparsed"],
                            "why": "unparsed/nested cells are named gaps, never zero"})
        if rec.get("n_unit_refused"):
            pending.append({"column": rec["column"], "what": "unit_refused", "count": rec["n_unit_refused"],
                            "why": "unit conversion failed; no mixed-unit statistic was computed"})
        if rec.get("n_nonfinite"):
            pending.append({"column": rec["column"], "what": "nonfinite", "count": rec["n_nonfinite"],
                            "why": "NaN/Infinity excluded and counted, never serialised as valid JSON"})
        if rec.get("n_missing"):
            pending.append({"column": rec["column"], "what": "missing", "count": rec["n_missing"],
                            "why": "not-reported values excluded and counted per analysis"})
    for rec in outliers:
        pending.append({"column": rec["column"], "what": "outlier",
                        "rows": [o["row"] for o in rec["outliers"]],
                        "why": "outside 1.5 IQR fences; kept for a documented decision"})
    if result.get("duplicates", {}).get("duplicate_experiments"):
        pending.append({"what": "duplicate_experiment",
                        "rows": [de["rows"] for de in result["duplicates"]["rule_duplicate_experiments"]],
                        "why": "same entity, different values; not merged or used to inflate n silently"})
    for rec in direct["analyses"] + direct["correlations"]:
        if rec.get("status") != "computed":
            pending.append({"what": rec.get("design", "correlation") + "_undetermined",
                            "request_index": rec.get("request_index"), "why": rec.get("reason")})
    result["pending_review"] = pending
    result["completion"] = {
        "state": "completed_with_findings" if counts else "completed",
        "n_analyses_computed": sum(rec.get("status") == "computed" for rec in direct["analyses"]),
        "n_correlations_computed": sum(rec.get("status") == "computed" for rec in direct["correlations"]),
        "n_pending_review": len(pending), "inferential_claim_made": bool(direct["analyses"] or direct["correlations"]),
    }
    result["schema_version"] = "stats-interp/v4"
    return result


def _fingerprint(spec: dict, rows: list):
    payload = {"spec": spec, "rows": rows}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                      allow_nan=False).encode("utf-8")).hexdigest()
    return digest[:16], digest


def _write_json(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def _write_table(path: Path, rows: list[dict]):
    cols = sorted({k for row in rows for k in row})
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8", newline="")


def _record_artifacts(out_dir: Path):
    records = []
    for path in sorted(out_dir.iterdir()):
        if not path.is_file() or path.name == "result.json":
            continue
        raw = path.read_bytes()
        records.append({"file": path.name, "bytes": len(raw),
                        "sha256": hashlib.sha256(raw).hexdigest(),
                        "kind": ("csv" if path.suffix == ".csv" else
                                 "log" if path.suffix == ".log" else "json")})
    return records


def build_and_audit(spec_path: Path, out_dir: Path, case_path=None) -> dict:
    case = _load_case(case_path)
    case_error = None
    if case_path is not None and case is None:
        case_error = "--case file was missing, unreadable, or not a JSON object"
    try:
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return _refused(out_dir, "the spec file is not readable JSON: " + str(exc), case,
                        code="spec_invalid_json", case_error=case_error, exception=exc)
    except OSError as exc:
        return _refused(out_dir, "the spec file could not be read (missing or inaccessible): " + str(exc),
                        case, code="spec_unreadable", case_error=case_error, exception=exc)
    if not isinstance(spec, dict):
        return _refused(out_dir, "the spec file is not a JSON object", case,
                        code="spec_not_object", case_error=case_error)
    spec = _merge_case(spec, case)
    out_dir = Path(out_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return _refused(out_dir, f"output directory could not be created: {exc}", spec,
                        code="output_unwritable", exception=exc)

    rows, source, input_metadata, load_error = tableio.load_table(spec)
    if load_error:
        return _refused(out_dir, load_error, spec, code="input_loading_failed",
                        input_metadata=input_metadata)
    if not rows:
        return _refused(out_dir, f"no rows to analyse from inline/table/SQLite input ({source})", spec,
                        code="input_empty", input_metadata=input_metadata)
    try:
        input_sha, input_sha_full = _fingerprint(spec, rows)
    except (TypeError, ValueError) as exc:
        return _refused(out_dir, f"input/spec could not be fingerprinted: {exc}", spec,
                        code="input_not_json_safe", exception=exc, input_metadata=input_metadata)
    prior = out_dir / "result.json"
    if prior.exists():
        try:
            prev = json.loads(prior.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            prev = {}
        if prev.get("input_sha256") == input_sha or prev.get("original_sha256") == input_sha:
            message = "this exact input and spec were already analysed here; first result left intact"
            result = _refused(out_dir, message, spec, rule="clean.already_cleaned",
                              code="already_cleaned", input_metadata=input_metadata,
                              result_name="result-refused.json")
            result["status"] = "blocked"
            result["input_sha256"] = input_sha
            _echo_contract(result, spec)
            _write_json(out_dir / "result-refused.json", result)
            return result

    try:
        result = run(rows, spec)
    except Exception as exc:
        return _refused(out_dir, f"analysis was refused after an internal validation failure: {exc}", spec,
                        rule="stats.internal_refused", code="internal_error", exception=exc,
                        input_metadata=input_metadata)
    result["row_source"] = source
    result["spec"] = spec
    result["original_sha256"] = input_sha  # backwards-compatible display name; now spec-sensitive
    result["input_sha256"] = input_sha
    result["input_sha256_full"] = input_sha_full
    result["input_metadata"] = input_metadata
    result["run_manifest"]["input_metadata"] = input_metadata
    if result.get("case_id") is None:
        result["case_id"] = spec.get("case_id")
    if result.get("case_id") is None:
        result.setdefault("limits", []).append("case_id was absent from spec and case metadata")
    _echo_contract(result, spec)
    result["limits"] = list(dict.fromkeys(result.get("limits") or []))

    try:
        _write_json(out_dir / "original.json", rows)
        if result.get("cleaned_table"):
            _write_table(out_dir / "cleaned.csv", result["cleaned_table"])
        if result.get("analysis_table") != result.get("cleaned_table"):
            _write_table(out_dir / "analysis.csv", result["analysis_table"])
        _write_json(out_dir / "analysis.json", {
            "case_id": result.get("case_id"), "schema_version": result["schema_version"],
            "analysis_results": result["analysis_results"], "correlations": result["correlations"],
            "result_text": result["result_text"], "assumption_diagnostics": result["assumption_diagnostics"],
            "power_and_sample_size": result["power_and_sample_size"]})
        _write_json(out_dir / "changes.json", {
            "rules_applied": result.get("rules_applied"), "changes_by_rule": result.get("changes_by_rule"),
            "changes": result.get("changes"), "duplicate_rows_removed":
                result["analysis_population"]["duplicate_rows_removed"],
            "dropped_duplicate_rows_zero_based":
                result["analysis_population"]["dropped_duplicate_rows_zero_based"]})
        result["cleaned_table_sha256"] = hashlib.sha256(
            json.dumps(result["cleaned_table"], sort_keys=True, ensure_ascii=False, allow_nan=False)
            .encode("utf-8")).hexdigest()
        result["artifacts"] = _record_artifacts(out_dir)
        result["evidence_files"] = list(result["artifacts"]) + ["result.json"]
        result["completion"]["artifacts_written"] = len(result["artifacts"])
        _write_json(out_dir / "result.json", result)
        result["artifacts"] = _record_artifacts(out_dir)
        result["evidence_files"] = list(result["artifacts"]) + ["result.json"]
        (out_dir / "run.log").write_text(
            f"schema={result['schema_version']}\nstatus={result['status']}\n"
            f"case_id={result.get('case_id')}\ninput_sha256={input_sha}\n"
            f"engine={result['run_manifest']['engine']}\npython={result['run_manifest']['python']}\n"
            f"analyses={len(result['analysis_results'])} correlations={len(result['correlations'])}\n"
            f"findings={len(result['findings'])} pending_review={len(result['pending_review'])}\n"
            "powers: not estimated\n", encoding="utf-8")
        # Re-record run.log, but never embed result.json's own hash (self-reference).
        result["artifacts"] = _record_artifacts(out_dir)
        result["evidence_files"] = list(result["artifacts"]) + ["result.json"]
        result["completion"]["artifacts_written"] = len(result["artifacts"])
        _write_json(out_dir / "result.json", result)
    except (OSError, ValueError, TypeError) as exc:
        return _refused(out_dir, f"outputs could not be written or serialised: {exc}", spec,
                        rule="stats.output_refused", code="output_serialization_failed", exception=exc)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cleandata", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True, help="case spec JSON")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--case", default=None, help="original /input/case.json for contract echo")
    args = ap.parse_args(argv)
    result = build_and_audit(Path(args.spec), Path(args.out), args.case)
    print(json.dumps({"status": result.get("status"), "case_id": result.get("case_id"),
                      "findings": [f["rule"] for f in result.get("findings", [])],
                      "n_analyses": len(result.get("analysis_results") or []),
                      "n_correlations": len(result.get("correlations") or []),
                      "wrote": str(Path(args.out) / "result.json")}, ensure_ascii=False))
    return {"clean": 0, "review": 3, "blocked": 4, "undetermined": 5}.get(result.get("status"), 1)


if __name__ == "__main__":
    raise SystemExit(main())
