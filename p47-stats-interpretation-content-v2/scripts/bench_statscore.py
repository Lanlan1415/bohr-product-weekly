"""Independent regression anchors for the direct statistical-analysis layer.

No third-party package is required. Exact small-sample rank p values, hand-
computed paired-t and multiplicity-adjusted p values are asserted explicitly.
"""
from __future__ import annotations

import copy
import json
import math
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleandata as CL  # noqa: E402
import statscore as SC  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="stats-interp-v2-statscore-"))


def cols(*names):
    result = [{"name": "group", "semantic": "categorical"},
              {"name": "response", "semantic": "numeric"}]
    if "pair" in names:
        result.append({"name": "pair", "semantic": "id"})
    return result


def close(got, want, tol=1e-8):
    return got is not None and abs(got - want) <= tol


def test_mann_whitney_exact():
    rec = SC.mann_whitney([1, 2], [3, 4])
    problems = [] if close(rec["U"], 4) and close(rec["p"], 1 / 3) and close(rec["rank_biserial"], 1) else [rec]
    # Independent enumeration of all six assignments is the hand check:
    # U=4 only for the observed split; U=0 for its reverse split => 2/6.
    return problems


def test_multiplicity_anchors():
    p = [0.01, 0.04, 0.03]
    expected = {"bonferroni": [0.03, 0.12, 0.09],
                "holm": [0.03, 0.06, 0.06],
                "fdr_bh": [0.03, 0.04, 0.04]}
    problems = []
    for method, want in expected.items():
        got = [r["p_adjusted"] for r in SC.adjust_pvalues(p, method)]
        if any(abs(a - b) > 1e-12 for a, b in zip(got, want)):
            problems.append({"method": method, "got": got, "want": want})
    if [r["reject"] for r in SC.adjust_pvalues(p, "holm")] != [True, False, False]:
        problems.append("Holm reject decisions differ from adjusted p<=alpha")
    return problems


def test_paired_t_hand_anchor():
    rows = []
    for pair, (before, after) in enumerate(((1, 2), (2, 4), (3, 6)), 1):
        rows.extend([{"pair": pair, "group": "before", "response": before},
                     {"pair": pair, "group": "after", "response": after}])
    spec = {"rows": rows, "columns": cols("pair"),
            "analyses": [{"metric": "response", "group_col": "group", "design": "paired",
                          "pair_id": "pair", "group_a": "before", "group_b": "after",
                          "test": "paired_t"}]}
    result = CL.run(rows, spec)
    rec = result["analysis_results"][0]
    # Hand: differences=[1,2,3], mean=2, sd=1, se=1/sqrt(3),
    # t=2*sqrt(3)=3.464101615, df=2. Exact p is the two-sided Student tail.
    problems = []
    if not close(rec["mean_difference"], 2) or not close(rec["t"], 2 * math.sqrt(3), 1e-10):
        problems.append("paired hand t/difference mismatch")
    if not close(rec["p"], 0.0741799002274486, 1e-10) or rec["df"] != 2:
        problems.append("paired p/df mismatch: " + str(rec.get("p")))
    if not (rec["ci95"]["low"] < 2 < rec["ci95"]["high"] and close(rec["cohen_dz"], 2)):
        problems.append("paired CI/effect missing")
    if rec["power_and_sample_size"]["post_hoc_power_computed"] is not False:
        problems.append("post-hoc power should not be fabricated")
    return problems


def test_wilcoxon_exact():
    rows = []
    for pair, difference in enumerate((1, 2, 3), 1):
        rows.extend([{"pair": pair, "group": "before", "response": 0},
                     {"pair": pair, "group": "after", "response": difference}])
    spec = {"rows": rows, "columns": cols("pair"),
            "analyses": [{"metric": "response", "group_col": "group", "design": "paired",
                          "pair_id": "pair", "group_a": "before", "group_b": "after",
                          "test": "wilcoxon"}]}
    rec = CL.run(rows, spec)["analysis_results"][0]
    # Three positive non-tied ranks: 2^3=8 sign assignments, two extremes => .25.
    return [] if close(rec["W_plus"], 6) and close(rec["p"], 0.25) and close(rec["matched_rank_biserial"], 1) else [rec]


def test_kruskal_hand_anchor():
    groups = {"a": [1, 2, 3], "b": [4, 5, 6], "c": [7, 8, 9]}
    rec = SC._kruskal(groups)
    # Hand: rank sums 6,15,24 -> H=7.2; chi-square df=2 tail = exp(-H/2).
    problems = []
    if not close(rec["H"], 7.2) or not close(rec["p"], math.exp(-3.6), 1e-12):
        problems.append(rec)
    if not close(SC.chi_square_sf(7.2, 2), math.exp(-3.6), 1e-12):
        problems.append("chi-square df=2 anchor failed")
    return problems


def test_anova_and_posthoc():
    rows = [{"group": g, "response": x} for g, vals in
            (("a", [1, 2, 3]), ("b", [4, 5, 6]), ("c", [7, 8, 9])) for x in vals]
    spec = {"rows": rows, "columns": cols(),
            "analyses": [{"metric": "response", "group_col": "group", "test": "anova",
                          "correction": "holm"}]}
    rec = CL.run(rows, spec)["analysis_results"][0]
    # Hand: SSB=54, SSW=6 -> F=(54/2)/(6/6)=27; df=(2,6).
    problems = []
    if rec.get("status") != "computed" or "单因素 ANOVA" not in rec.get("result_text", ""):
        problems.append("ANOVA status/result text was not marked computed")
    if not close(rec["F"], 27) or (rec["df1"], rec["df2"]) != (2, 6):
        problems.append("ANOVA hand F mismatch")
    if len(rec.get("pairwise_comparisons", [])) != 3:
        problems.append("three pairwise post-hoc comparisons missing")
    if any(p.get("p_adjusted") is None or p.get("reject") is None for p in rec["pairwise_comparisons"]):
        problems.append("post-hoc adjusted p/reject missing")
    return problems


def test_cleaned_units_drive_statistics():
    rows = [{"group": "a", "response": f"{x} mg/L"} for x in (1, 2, 3)]
    rows += [{"group": "b", "response": f"{x} ug/L"} for x in (4000, 5000, 6000)]
    spec = {"rows": rows,
            "columns": [{"name": "group", "semantic": "categorical"},
                        {"name": "response", "semantic": "numeric", "target_unit": "mg/L"}],
            "analyses": [{"metric": "response", "group_col": "group", "test": "welch"}]}
    rec = CL.run(rows, spec)["analysis_results"][0]
    # 4000/5000/6000 ug/L are 4/5/6 mg/L. Using raw cells would be a factor-1000 bug.
    return [] if close(rec["mean_difference"], 3) and close(rec["descriptives_by_group"]["b"]["mean"], 5) else [rec]


def test_correlation_and_causation():
    rows = [{"x": x, "y": y} for x, y in ((1, 1), (2, 2), (3, 4), (4, 8))]
    spec = {"rows": rows, "columns": [{"name": "x", "semantic": "numeric"},
                                      {"name": "y", "semantic": "numeric"}],
            "correlations": [{"x": "x", "y": "y", "method": "pearson"},
                             {"x": "x", "y": "y", "method": "spearman"}]}
    result = CL.run(rows, spec)
    pearson, spearman = result["correlations"]
    n = 4
    mx, my = sum(r["x"] for r in rows) / n, sum(r["y"] for r in rows) / n
    numerator = sum((r["x"] - mx) * (r["y"] - my) for r in rows)
    independent_r = numerator / math.sqrt(sum((r["x"] - mx) ** 2 for r in rows)
                                           * sum((r["y"] - my) ** 2 for r in rows))
    problems = []
    if not close(pearson["r"], independent_r, 1e-12):
        problems.append("independent Pearson formula mismatch")
    if not close(spearman["r"], 1.0):
        problems.append("monotonic Spearman must equal one")
    if pearson["causation_established"] is not False or "相关不等于因果" not in pearson["result_text"]:
        problems.append("correlation/causation boundary missing")
    return problems


def test_correlation_multiplicity_family():
    rows = [{"x": x, "y": y, "z": z} for x, y, z in
            ((1, 1, 3), (2, 3, 1), (3, 2, 4), (4, 4, 2), (5, 5, 5))]
    base = {"rows": rows, "columns": [{"name": "x", "semantic": "numeric"},
                                      {"name": "y", "semantic": "numeric"},
                                      {"name": "z", "semantic": "numeric"}],
            "correlations": [{"x": "x", "y": "y", "method": "pearson"},
                             {"x": "x", "y": "z", "method": "pearson"}]}
    result = CL.run(rows, base)
    recs = result["correlations"]
    problems = []
    # x,y has raw p=.0373860734685; Holm m=2 -> .074772146937 and flips
    # the raw-significant decision. x,z has raw/adjusted p=.391002218956.
    for rec, want, reject in zip(recs, (0.07477214693699727, 0.3910022189557709), (False, False)):
        if not close(rec["p_adjusted"], want, 1e-12) or rec["reject"] is not reject:
            problems.append(f"adjusted p/reject mismatch: {rec.get('p_adjusted')}/{rec.get('reject')}")
        if "原始 p=" not in rec["result_text"] or "未校正" not in rec["result_text"]:
            problems.append("result text omits raw/adjusted or pointwise CI scope")
    family = result["multiple_testing_families"][0]
    if family["method"] != "holm" or family["m"] != 2 or family["engine_default_holm"] is not True:
        problems.append("default correlation family ledger is incomplete")
    if recs[0]["correction_status"] != "computed" or recs[0]["multiple_testing"] != family:
        problems.append("record/family multiplicity metadata mismatch")

    bh_spec = copy.deepcopy(base); bh_spec["correlation_correction"] = "bh"
    bh = CL.run(rows, bh_spec)["correlations"]
    if not close(bh[0]["p_adjusted"], 2 * bh[0]["p"]) or bh[0]["reject"] is not False:
        problems.append("explicit BH selection was not applied")

    single = CL.run(rows, {**base, "correlations": base["correlations"][:1]})["correlations"][0]
    if single["correction_status"] != "not_applicable" or not close(single["p_adjusted"], single["p"]):
        problems.append("single-test scope was not marked not_applicable")
    if "单项请求未作多重校正" not in single["result_text"]:
        problems.append("single-test result text overstates adjustment")

    mixed = copy.deepcopy(base)
    mixed["correlations"][0]["correction"] = "holm"
    mixed["correlations"][1]["correction"] = "bonferroni"
    refused = CL.run(rows, mixed)
    if any(rec["p_adjusted"] is not None or rec["reject"] is not None for rec in refused["correlations"]):
        problems.append("mixed methods received an adjusted decision")
    if not any(f["rule"] == "stats.multiple_comparison" for f in refused["findings"]):
        problems.append("mixed-method refusal has no finding")

    partial_rows = rows + [{"x": 100, "y": 100, "constant": 100}]
    partial_spec = copy.deepcopy(base)
    partial_spec["correlations"].append({"x": "x", "y": "constant"})
    partial = CL.run(partial_rows, partial_spec)
    partial_family = partial["multiple_testing_families"][0]
    if partial_family["m"] != 2 or partial_family["n_undetermined"] != 1 \
            or partial["correlations"][2]["p_adjusted"] is not None:
        problems.append("undetermined correlation contaminated the adjustment family")
    return problems


def test_diagnostics():
    values = list(range(1, 9))
    jb = SC.jarque_bera(values)
    bf = SC.brown_forsythe({"a": [1, 2, 3], "b": [1, 10, 100]})
    problems = []
    if jb.get("df") != 2 or not close(jb["p"], math.exp(-jb["statistic"] / 2), 1e-12):
        problems.append("JB df2 identity failed")
    if bf.get("status") != "computed" or bf.get("df1") != 1 or bf.get("df2") != 4:
        problems.append("Brown-Forsythe diagnostic failed")
    return problems


def test_auto_and_degenerate():
    request = {"metric": "response", "group_col": "group", "test": "auto"}
    rows = [{"group": "a", "response": 1}, {"group": "a", "response": 2},
            {"group": "b", "response": 3}, {"group": "b", "response": 4}]
    rec = CL.run(rows, {"rows": rows, "columns": cols(), "analyses": [request]})["analysis_results"][0]
    problems = [] if rec["test"] == "mann_whitney" else ["small-sample auto did not choose exact rank test"]
    rows2 = [{"group": "a", "response": 1}, {"group": "a", "response": 1},
             {"group": "b", "response": 2}, {"group": "b", "response": 2}]
    rec2 = CL.run(rows2, {"rows": rows2, "columns": cols(),
                          "analyses": [{"metric": "response", "group_col": "group", "test": "welch"}]})["analysis_results"][0]
    if rec2["status"] != "undetermined" or rec2.get("p") is not None:
        problems.append("zero-variance groups produced a statistic")
    return problems


def test_duplicate_design_guard():
    rows = [{"subject": "s1", "group": "a", "response": 1},
            {"subject": "s1", "group": "a", "response": 1},
            {"subject": "s2", "group": "a", "response": 2},
            {"subject": "s3", "group": "b", "response": 4},
            {"subject": "s4", "group": "b", "response": 5}]
    dictionary = cols() + [{"name": "subject", "semantic": "id"}]
    request = {"metric": "response", "group_col": "group", "test": "welch"}
    base = {"rows": rows, "columns": dictionary, "key_columns": ["subject"], "analyses": [request]}
    blocked = CL.run(rows, base)
    problems = []
    if blocked["analysis_results"][0]["status"] != "undetermined" or blocked["analysis_results"][0].get("p") is not None:
        problems.append("default review let duplicate copies inflate inferential n")
    dropped = copy.deepcopy(base); dropped["duplicate_policy"] = "drop_exact_copies"
    resolved = CL.run(rows, dropped)
    if resolved["analysis_results"][0].get("mean_difference") != 3 \
            or resolved["analysis_population"]["duplicate_rows_removed"] != 1 \
            or len(resolved["analysis_table"]) != 4:
        problems.append("explicit exact-copy policy did not produce a logged four-row analysis table")
    conflict = copy.deepcopy(rows); conflict[1]["response"] = 9
    conflict_spec = copy.deepcopy(dropped); conflict_spec["rows"] = conflict
    unresolved = CL.run(conflict, conflict_spec)
    if unresolved["analysis_results"][0]["status"] != "undetermined":
        problems.append("dropping exact copies hid a same-key value conflict")
    conflict_spec["duplicate_policy"] = "keep_as_independent"
    conflict_spec["duplicate_justification"] = "pre-registered independent replicate assays"
    kept = CL.run(conflict, conflict_spec)
    if kept["analysis_results"][0]["status"] != "computed" or not kept["analysis_population"]["duplicate_justification"]:
        problems.append("justified replicate policy was not respected and logged")
    return problems


def test_dictionary_inference_and_determinism():
    rows = [{"group": "a", "response": 1}, {"group": "a", "response": 2},
            {"group": "b", "response": 4}, {"group": "b", "response": 5}]
    spec = {"rows": rows, "analyses": [{"metric": "response", "group_col": "group", "test": "welch"}]}
    a, b = CL.run(rows, spec), CL.run(rows, spec)
    problems = []
    if a != b:
        problems.append("same in-memory run was not deterministic")
    if (a.get("data_dictionary") or {}).get("source", "").startswith("case-declared"):
        problems.append("missing dictionary was not honestly marked inferred")
    if not any(c["name"] == "response" and c["semantic"] == "numeric"
               for c in a["data_dictionary"]["columns"]):
        problems.append("numeric column inference failed")
    return problems


def test_sqlite_and_read_only_refusal():
    dbdir = OUT / "sqlite"
    dbdir.mkdir(parents=True, exist_ok=True)
    db = dbdir / "research.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE observations (id INTEGER, grp TEXT, response REAL)")
    con.executemany("INSERT INTO observations VALUES (?,?,?)",
                    [(1, "a", 1), (2, "a", 2), (3, "b", 4), (4, "b", 5)])
    con.commit(); con.close()
    spec = {"case_id": "sqlite-demo", "sqlite_path": str(db), "table_name": "observations",
            "query": "SELECT grp AS \"group\", response FROM observations ORDER BY id",
            "columns": cols(),
            "analyses": [{"metric": "response", "group_col": "group", "test": "welch"}],
            "output_contract": {"case_id": "id", "analysis_results": "computed", "result_text": "text"}}
    sp = dbdir / "spec.json"
    sp.write_text(json.dumps(spec), encoding="utf-8")
    result = CL.build_and_audit(sp, dbdir / "out")
    problems = []
    if not (result.get("input_metadata") or {}).get("read_only"):
        problems.append("SQLite read-only provenance missing")
    if result.get("analysis_results", [{}])[0].get("mean_difference") != 3:
        problems.append("SQLite-backed analysis incorrect")
    if len(result.get("result_text", [])) != 1 or "均值差" not in result["result_text"][0]:
        problems.append("result_text contract shape inconsistent")
    bad = dict(spec); bad["query"] = "DELETE FROM observations"; bad["case_id"] = "bad-sql"
    sp2 = dbdir / "bad.json"; sp2.write_text(json.dumps(bad), encoding="utf-8")
    refused = CL.build_and_audit(sp2, dbdir / "badout")
    if refused.get("status") != "undetermined" or refused.get("analysis_results") is not None:
        problems.append("non-SELECT was not refused with null derived contract")
    con = sqlite3.connect(db)
    count = con.execute("SELECT COUNT(*) FROM observations").fetchone()[0]; con.close()
    if count != 4:
        problems.append("database changed despite read-only promise")
    return problems


def test_broken_spec_contract():
    case = {"case_id": "case-broken", "note": "pass",
            "output_contract": {"case_id": "id", "analysis_results": "list", "note": "text"}}
    OUT.mkdir(parents=True, exist_ok=True)
    cp = OUT / "broken_case.json"; cp.write_text(json.dumps(case), encoding="utf-8")
    sp = OUT / "broken.json"; sp.write_text("{not json", encoding="utf-8")
    result = CL.build_and_audit(sp, OUT / "broken_out", cp)
    if result.get("case_id") != "case-broken" or result.get("note") != "pass":
        return ["case metadata lost"]
    if "analysis_results" not in result or result["analysis_results"] is not None:
        return ["derived field on refusal must be present and null"]
    return []


def test_descriptive_scope_and_precision():
    rows = [{"x": 0.123456}, {"x": "1 mg/L"}, {"x": 3}, {"x": "ND"},
            {"x": "broken"}, {"x": None}, {"x": [1, 2]}, {"x": "5 frog/L"}]
    rec = CL.run(rows, {"rows": rows, "columns": [{"name": "x", "semantic": "numeric",
                                                   "target_unit": "mg/L"}]})["descriptives"][0]
    problems = []
    if rec["n_total"] != 8 or rec["n"] != 3 or rec["n_missing"] != 1 \
            or rec["n_unparsed"] != 3 or rec["n_unit_refused"] != 1:
        problems.append("cell census does not partition all eight rows")
    if not close(rec["mean"], (0.123456 + 1 + 3) / 3) or rec["sd_ddof"] != 1 or rec["quantile_method"].startswith("R7") is False:
        problems.append("descriptive precision/method metadata mismatch")
    if rec["rounding"] != "none; full stored precision":
        problems.append("stored numeric precision was not declared")
    cat = CL.run([{"g": "a"}, {"g": None}, {"g": "b"}], {"rows": [{"g": "a"}, {"g": None}, {"g": "b"}],
                 "columns": [{"name": "g", "semantic": "categorical"}]})["descriptives"][0]
    if cat["n"] != 2 or cat["n_missing"] != 1 or cat["n_total"] != 3:
        problems.append("categorical n incorrectly includes missing levels")
    return problems


def test_alpha_and_interval_scope():
    rows = [{"group": "a", "response": x} for x in (1, 2, 3)] \
        + [{"group": "b", "response": x} for x in (4, 5, 6)]
    spec = {"rows": rows, "columns": cols(), "analyses": [
        {"metric": "response", "group_col": "group", "test": "welch", "alpha": 0.01}]}
    rec = CL.run(rows, spec)["analysis_results"][0]
    problems = []
    if not close(rec["ci95"]["confidence"], 0.99) or rec["alpha"] != 0.01:
        problems.append("analysis alpha was not propagated to the CI")
    if rec["ci95"].get("parameter") != "difference of means" or "CI 是" not in rec["result_text"]:
        problems.append("CI parameter/interpretation is missing")
    corr_rows = [{"x": x, "y": y} for x, y in ((1, 2), (2, 4), (3, 5), (4, 8))]
    corr_spec = {"rows": corr_rows, "columns": [{"name": "x", "semantic": "numeric"},
                                                {"name": "y", "semantic": "numeric"}],
                 "correlations": [{"x": "x", "y": "y", "alpha": 0.1}]}
    corr = CL.run(corr_rows, corr_spec)["correlations"][0]
    if corr["status"] != "computed" or not close(corr["ci95"]["confidence"], 0.9) \
            or "90% CI" not in corr["result_text"]:
        problems.append("correlation alpha/Fisher interval scope mismatch")
    try:
        SC.adjust_pvalues([0.01, 0.2], "holm", True)
        problems.append("boolean alpha was accepted")
    except ValueError:
        pass
    return problems


def test_partial_posthoc_preserves_nulls():
    rows = [{"group": "a", "response": 1}, {"group": "a", "response": 2},
            {"group": "b", "response": 3}, {"group": "b", "response": 4},
            {"group": "c", "response": 5}, {"group": "c", "response": 5}]
    rec = CL.run(rows, {"rows": rows, "columns": cols(), "analyses": [
        {"metric": "response", "group_col": "group", "test": "anova", "correction": "bh"}]})["analysis_results"][0]
    pairs = rec["pairwise_comparisons"]
    problems = []
    if rec["status"] != "computed" or len(pairs) != 3:
        problems.append("partial post-hoc should preserve the omnibus result")
    for pair in pairs:
        if "c" in (pair["group_a"], pair["group_b"]):
            if pair["status"] != "undetermined" or pair["p_adjusted"] is not None or pair["reject"] is not None:
                problems.append("degenerate pair was assigned a correction/rejection")
        elif pair["correction_status"] != "computed" or pair["p_adjusted"] is None:
            problems.append("valid pair lost its correction")
    if rec["multiple_testing"]["adjusted_values_computed"] is not False \
            or "pointwise" not in rec["multiple_testing"]["ci_scope"]:
        problems.append("partial-family CI/adjustment scope was not explicit")
    return problems


def test_claim_correction_conflict_and_alpha():
    rows = [{"group": "a", "response": x} for x in (1, 2, 3)] \
        + [{"group": "b", "response": x} for x in (4, 5, 6)] \
        + [{"group": "c", "response": x} for x in (7, 8, 9)]
    claims = [{"metric": "response", "group_col": "group", "group_a": a, "group_b": b,
               "p": 0.01, "interpretation": "b mean is higher than a"} for a, b in (("a", "b"), ("a", "c"), ("b", "c"))]
    spec = {"rows": rows, "columns": cols(), "stats": claims, "alpha": 0.01}
    claims[0]["correction"], claims[1]["correction"] = "holm", "bonferroni"
    result = CL.run(rows, spec)
    problems = []
    if result["claim_multiplicity"] is not None or not any(
            f["rule"] == "stats.multiplicity_conflict" for f in result["findings"]):
        problems.append("mixed correction methods were pooled instead of refused")
    claims[0]["correction"] = claims[1]["correction"] = "holm"
    result = CL.run(rows, spec)
    if result["claim_multiplicity"]["alpha"] != 0.01 or any(
            not close(a["alpha"], 0.01) for a in result["claim_multiplicity"]["adjustments"]):
        problems.append("claim correction ignored the declared alpha")
    return problems


def test_perfect_and_near_perfect_correlation():
    rows = [{"x": x, "y": 2 * x} for x in (1, 2, 3, 4)]
    rec = CL.run(rows, {"rows": rows, "columns": [{"name": "x", "semantic": "numeric"},
                                                 {"name": "y", "semantic": "numeric"}],
                        "correlations": [{"x": "x", "y": "y"}]})["correlations"][0]
    problems = []
    if rec["status"] != "computed" or rec["r"] != 1 or rec["t"] is not None \
            or rec["t_status"] != "infinite" or rec["df"] != 2 \
            or rec["p"] != 0 or rec["ci95"]["low"] is not None:
        problems.append("perfect correlation t/df/CI semantics mismatch")
    if "Infinity" in json.dumps(rec, allow_nan=False) or "NaN" in json.dumps(rec, allow_nan=False):
        problems.append("non-finite statistic leaked into JSON")
    return problems


def test_duplicate_claims_do_not_bypass_guard():
    rows = [{"subject": "s1", "group": "a", "response": 1},
            {"subject": "s1", "group": "a", "response": 1},
            {"subject": "s2", "group": "a", "response": 2},
            {"subject": "s3", "group": "b", "response": 4},
            {"subject": "s4", "group": "b", "response": 5}]
    dictionary = cols() + [{"name": "subject", "semantic": "id"}]
    spec = {"rows": rows, "columns": dictionary, "key_columns": ["subject"],
            "analyses": [{"metric": "response", "test": "welch"}],
            "stats": [{"metric": "response", "group_a": "a", "group_b": "b", "p": 0.01,
                       "interpretation": "b mean is higher than a"}]}
    result = CL.run(rows, spec)
    problems = []
    if result["stats_audit"]["claims"] or result["analysis_results"][0]["status"] != "undetermined":
        problems.append("claim audit bypassed the unresolved duplicate restriction")
    if not any(f["rule"] == "stats.claims_duplicate_restricted" for f in result["findings"]):
        problems.append("withheld claim audit was not explicit")
    return problems


def test_failure_archives_and_spec_fingerprint():
    root = OUT / "archive"
    root.mkdir(parents=True, exist_ok=True)
    case = {"case_id": "archive-case", "output_contract": {"case_id": "id", "analysis_results": "list",
            "evidence_files": "list", "input_metadata": "object", "result_text": "text"}}
    cp, sp = root / "case.json", root / "spec.json"
    cp.write_text(json.dumps(case), encoding="utf-8")
    rows = [{"x": x} for x in (1, 2, 3)]
    spec = {"rows": [], "columns": [{"name": "x", "semantic": "numeric"}], "analyses": []}
    sp.write_text(json.dumps(spec), encoding="utf-8")
    out = root / "empty"
    first = CL.build_and_audit(sp, out, cp)
    problems = []
    if first["status"] != "undetermined" or first.get("error_code", first["findings"][0].get("error_code")) != "input_empty":
        problems.append("zero-row input was not an explicit undetermined result")
    if first["analysis_results"] is not None or first["case_id"] != "archive-case" \
            or not first.get("evidence_files") or first.get("input_metadata") is None:
        problems.append("empty-input archive lacks contract/evidence fields")
    if not (out / "run.log").exists() or not (out / "result.json").exists():
        problems.append("empty-input failure left no log/result")
    spec["rows"] = rows
    spec["analyses"] = []
    sp.write_text(json.dumps(spec), encoding="utf-8")
    out2 = root / "success"
    success = CL.build_and_audit(sp, out2, cp)
    before = (out2 / "result.json").read_bytes()
    refused = CL.build_and_audit(sp, out2, cp)
    if (out2 / "result.json").read_bytes() != before or refused["status"] != "blocked" \
            or not (out2 / "result-refused.json").exists():
        problems.append("same-input guard overwrote the first successful result")
    artifacts = {a["file"]: a for a in success["artifacts"]}
    required = {"original.json", "cleaned.csv", "analysis.json", "changes.json", "run.log"}
    if not required <= artifacts.keys() or "result.json" in artifacts:
        problems.append("artifact ledger is incomplete or self-referential")
    return problems


def test_shipped_examples_end_to_end():
    examples = Path(__file__).resolve().parent.parent / "examples"
    root = OUT / "examples"
    root.mkdir(parents=True, exist_ok=True)
    problems = []
    for name in ("direct-analysis-spec.json", "example-spec.json", "spec-contract.json"):
        out = root / name.replace(".json", "")
        result = CL.build_and_audit(examples / name, out)
        if result["status"] not in ("clean", "review") or result["completion"]["state"] not in (
                "completed", "completed_with_findings"):
            problems.append(name + " did not complete")
        if result["prose_number_audit"]["clean"] is not True:
            problems.append(name + " has a false-positive/untraceable prose numeral")
        if not result.get("artifacts") or not (out / "run.log").exists():
            problems.append(name + " did not write a complete artifact ledger")
    return problems


def test_cli_exit_codes_and_partial_archives():
    import subprocess
    root = OUT / "exit_codes"
    root.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve().parent / "cleandata.py"
    cases = [("empty", {"rows": []}, 5),
             ("all_missing", {"rows": [{"x": "ND"}, {"x": "not reported"}],
                              "columns": [{"name": "x", "semantic": "numeric"}],
                              "analyses": [{"metric": "x", "test": "auto"}]}, 4),
             ("cleaning_only", {"rows": [{"x": 1}], "columns": [{"name": "x", "semantic": "numeric"}]}, 0)]
    problems = []
    for name, spec, expected in cases:
        sp, out = root / (name + ".json"), root / name
        sp.write_text(json.dumps(spec), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", str(script), "--spec", str(sp), "--out", str(out)],
                              capture_output=True, text=True, encoding="utf-8", timeout=30)
        if proc.returncode != expected or not (out / "result.json").exists() or not (out / "run.log").exists():
            problems.append(f"{name}: exit={proc.returncode}, expected={expected}, stderr={proc.stderr[:120]}")
        if name == "all_missing":
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            if result["analysis_results"][0]["status"] != "undetermined" or result["descriptives"][0]["n"] != 0 \
                    or not result["pending_review"] or not result["artifacts"]:
                problems.append("all-missing partial result did not preserve archive/undetermined evidence")
    return problems


def test_json_safety_and_metadata_refusals():
    root = OUT / "json_safety"
    root.mkdir(parents=True, exist_ok=True)
    problems = []
    for name, rows in (("nan", [{"x": float("nan")}]),):
        spec = {"rows": rows, "columns": [{"name": "x", "semantic": "numeric"}]}
        sp = root / (name + ".json"); sp.write_text(json.dumps(spec), encoding="utf-8")
        result = CL.build_and_audit(sp, root / name)
        if result["status"] != "undetermined" or not (root / name / "run.log").exists():
            problems.append(name + " input did not fail explicitly")
    nested_rows = [{"x": [1, 2]}]
    nested = CL.run(nested_rows, {"rows": nested_rows, "columns": [{"name": "x", "semantic": "numeric"}]})
    if nested["descriptives"][0]["n_unparsed"] != 1 or nested["descriptives"][0]["n"] != 0:
        problems.append("nested scalar was not retained as a named unparsed gap")
    duplicate = {"rows": [{"x": 1}], "columns": [{"name": "x", "semantic": "numeric"},
                                                   {"name": "x", "semantic": "numeric"}]}
    sp = root / "duplicate_columns.json"; sp.write_text(json.dumps(duplicate), encoding="utf-8")
    result = CL.build_and_audit(sp, root / "duplicate_columns")
    if result["status"] != "undetermined" or "duplicate declared column" not in result["findings"][0]["message"]:
        problems.append("duplicate dictionary names could double-count a column")
    return problems


SCENARIOS = [
    ("mann_whitney_exact", test_mann_whitney_exact),
    ("multiplicity_anchors", test_multiplicity_anchors),
    ("paired_t_hand_anchor", test_paired_t_hand_anchor),
    ("wilcoxon_exact", test_wilcoxon_exact),
    ("kruskal_hand_anchor", test_kruskal_hand_anchor),
    ("anova_and_posthoc", test_anova_and_posthoc),
    ("cleaned_units_drive_statistics", test_cleaned_units_drive_statistics),
    ("correlation_and_causation", test_correlation_and_causation),
    ("correlation_multiplicity_family", test_correlation_multiplicity_family),
    ("diagnostics", test_diagnostics),
    ("auto_and_degenerate", test_auto_and_degenerate),
    ("duplicate_design_guard", test_duplicate_design_guard),
    ("dictionary_inference_and_determinism", test_dictionary_inference_and_determinism),
    ("sqlite_and_read_only_refusal", test_sqlite_and_read_only_refusal),
    ("broken_spec_contract", test_broken_spec_contract),
    ("descriptive_scope_and_precision", test_descriptive_scope_and_precision),
    ("alpha_and_interval_scope", test_alpha_and_interval_scope),
    ("partial_posthoc_preserves_nulls", test_partial_posthoc_preserves_nulls),
    ("claim_correction_conflict_and_alpha", test_claim_correction_conflict_and_alpha),
    ("perfect_and_near_perfect_correlation", test_perfect_and_near_perfect_correlation),
    ("duplicate_claims_do_not_bypass_guard", test_duplicate_claims_do_not_bypass_guard),
    ("failure_archives_and_spec_fingerprint", test_failure_archives_and_spec_fingerprint),
    ("json_safety_and_metadata_refusals", test_json_safety_and_metadata_refusals),
    ("cli_exit_codes_and_partial_archives", test_cli_exit_codes_and_partial_archives),
    ("shipped_examples_end_to_end", test_shipped_examples_end_to_end),
]


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    rows = []
    for name, fn in SCENARIOS:
        try:
            problems = fn()
        except Exception as exc:
            problems = [f"raised: {exc!r}"]
        rows.append({"scenario": name, "problems": problems, "pass": not problems})
        print(f"{'PASS' if not problems else 'FAIL'}  {name:<38} {problems}")
    report = {"schema_version": "statscore-bench/v2", "scenarios": rows,
              "engine_schema": "stats-interp/v4", "scratch_root": str(OUT),
              "totals": {"passed": sum(r["pass"] for r in rows), "of": len(rows)},
              "cross_checks": {"paired_t": "differences [1,2,3] -> t=2*sqrt(3), df=2",
                               "mann_whitney": "U=4 for [1,2] vs [3,4] -> exact p=2/6",
                               "kruskal": "H=7.2, df=2 -> p=exp(-3.6)",
                               "holm": "[.01,.04,.03] -> [.03,.06,.06]"}}
    (Path(__file__).resolve().parent.parent / "report_statscore.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{report['totals']['passed']}/{len(rows)} scenarios pass (direct-analysis)")
    print(f"scratch artifacts: {OUT}")
    return 0 if all(r["pass"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
