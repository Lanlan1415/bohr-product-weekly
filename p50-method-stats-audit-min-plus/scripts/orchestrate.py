"""Run the unmodified p50 engines end-to-end and assemble the delivery contract.

This orchestrator never alters engine rules and never removes engine findings:
  1) v2 statsrun.py --case (statistical recalculation and 14-dimension review);
  2) optional secrun.py legacy passes (method_stats / results_discussion / reproduce)
     when --spec supplies the reviewer's spec;
it then merges every finding and fills the three delivery sections required by the
challenge statement (audit_report, evidence_and_boundaries, result_status), which
the raw secrun output leaves null. Always writes result.json and review_report.md
and exits 0 so a partial deliverable is never lost.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
V2_SCRIPT = HERE / "statsrun.py"
SEC_SCRIPT = HERE / "secrun.py"
SECTIONS = ("method_stats", "results_discussion", "reproduce")
SEVERITY_ORDER = {"high": 3, "medium": 2, "low": 1, "info": 0}
CONTRACT_SECTION_KEYS = {
    "审查报告": "audit_report",
    "依据与边界": "evidence_and_boundaries",
    "结果状态": "result_status",
    "review_report": "audit_report",
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_process(command: list[str], cwd: Path, timeout: int = 180) -> dict:
    try:
        p = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return {"rc": p.returncode, "stderr_tail": (p.stderr or "")[-400:], "timeout": False}
    except subprocess.TimeoutExpired:
        return {"rc": -1, "stderr_tail": "timeout", "timeout": True}
    except Exception as exc:
        return {"rc": -1, "stderr_tail": f"{type(exc).__name__}: {exc}", "timeout": False}


def location_of(item: dict, fallback: str) -> str:
    for key in ("location", "source_locator", "locator"):
        if item.get(key):
            return str(item[key])
    parts = []
    for key in ("section_name", "dimension", "variable", "field", "stage", "metric", "parameter"):
        if item.get(key):
            parts.append(f"{key}={item[key]}")
    if parts:
        return "; ".join(parts[:3])
    return fallback


def map_legacy_finding(item: dict, section: str) -> dict:
    sev = item.get("severity", "low")
    gap = bool(item.get("reporting_gap"))
    message = item.get("message") or item.get("finding") or ""
    basis = item.get("basis") or ("报告未声明/缺口字段：按原包口径归为报告不全" if gap else "确定性规则触发（详见原 finding 字段）")
    suggestion = item.get("suggestion") or ("补充说明该项，或说明不适用的理由" if gap else "核对原句与方法学依据后修正")
    dc = item.get("defect_class") or ("报告不全" if gap else "方法缺陷")
    return {
        "rule": item.get("rule"),
        "severity": sev,
        "location": location_of(item, f"secrun {section}"),
        "finding": item.get("finding_zh") or (f"{message}" if message else str(item.get("rule"))),
        "basis": basis,
        "suggestion": suggestion,
        "defect_class": dc,
        "source_section": section,
        "engine_finding": item,
    }


def contract_keys(contract) -> list[str]:
    if isinstance(contract, list):
        return [str(k) for k in contract if isinstance(k, (str, int))]
    if isinstance(contract, dict):
        for sub in ("required", "fields"):
            if isinstance(contract.get(sub), list) and not contract.get("properties"):
                if all(isinstance(x, str) for x in contract[sub]):
                    return list(contract[sub])
        props = contract.get("properties")
        if isinstance(props, dict):
            keys = list(props.keys())
            req = contract.get("required")
            if isinstance(req, list):
                for r in req:
                    if r not in keys:
                        keys.append(r)
            return [str(k) for k in keys]
        return [str(k) for k in contract.keys()]
    return []


def render_markdown(result: dict) -> str:
    lines = [
        "# 研究方法与统计审查单（由 orchestrate.py 组装，EXAMPLE 仅在工作成果意义上使用）",
        "",
        f"- case_id：`{result.get('case_id')}`",
        f"- 状态：`{result.get('status')}` — {result.get('status_reason') or ''}",
        f"- 严重度计数（合并后）：`{json.dumps(result.get('severity_counts'), ensure_ascii=False)}`",
        "",
        "## 审查报告（逐条问题、位置、严重度、依据、修改建议）",
        "",
        "| # | 严重度 | 规则 | 位置 | 问题 | 依据 | 修改建议 | 缺陷分类 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    report = result.get("audit_report") or []
    def rank(r):
        return -SEVERITY_ORDER.get(str(r.get("severity")), 0)
    rows = sorted([r for r in report if isinstance(r, dict)], key=rank)
    for i, r in enumerate(rows, 1):
        cells = [i, r.get("severity"), r.get("rule"), r.get("location"), r.get("finding"),
                 r.get("basis"), r.get("suggestion"), r.get("defect_class")]
        clean = [str(c if c is not None else "").replace("|", "\\|").replace("\n", " ")[:400] for c in cells]
        lines.append("| " + " | ".join(clean) + " |")
    rs = result.get("result_status") or {}
    lines += ["", "## 结果状态", ""]
    for key in ("pass", "problems", "pending", "not_checked"):
        vals = rs.get(key) or []
        lines.append(f"- **{key}**（{len(vals)}）：" + ("；".join(str(v)[:120] for v in vals[:40]) or "无"))
    lines += ["", "## 依据与边界（摘要）", ""]
    eb = result.get("evidence_and_boundaries") or {}
    pr = eb.get("pending_review") or result.get("limits") or []
    lines.append("- 待复核 / 限制项：")
    for item in (pr[:30] if isinstance(pr, list) else [pr]):
        lines.append("  - " + json.dumps(item, ensure_ascii=False)[:300])
    lines.append("")
    return "\n".join(lines)


def assemble(args, case: dict, limits: list[str], run_notes: list[dict]) -> dict:
    case_id = case.get("case_id")
    contract = case.get("output_contract")
    keys = contract_keys(contract)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    # 1) v2 original engine
    v2_out = work / "v2"
    v2_cmd = [sys.executable, "-B", str(V2_SCRIPT), "--case", str(args.case), "--out", str(v2_out)]
    for m in args.manuscript or []:
        v2_cmd += ["--manuscript", str(m)]
    if args.data:
        v2_cmd += ["--data", str(args.data)]
    t0 = time.time()
    v2_run = run_process(v2_cmd, work, timeout=args.v2_timeout)
    run_notes.append({"engine": "statsrun.py --case", **v2_run, "seconds": round(time.time() - t0, 3)})
    v2_result = {}
    if (v2_out / "result.json").is_file():
        try:
            v2_result = read_json(v2_out / "result.json")
        except Exception as exc:
            limits.append(f"v2 result unreadable: {type(exc).__name__}")
    else:
        limits.append("v2 statsrun produced no result.json (see run_receipts)")

    result = dict(v2_result) if isinstance(v2_result, dict) else {}
    report = list(result.get("audit_report") or [])
    findings = list(result.get("findings") or [])

    # 2) optional legacy secrun passes (only when reviewer supplies a spec)
    sections_run = []
    if args.spec:
        spec_path = Path(args.spec)
        for section in args.sections:
            out_dir = work / f"sec_{section}"
            cmd = [sys.executable, "-B", str(SEC_SCRIPT), "--spec", str(spec_path),
                   "--out", str(out_dir), "--section", section]
            if case_id is not None and args.pass_case_id_to_spec:
                try:
                    sp = read_json(spec_path)
                    if isinstance(sp, dict) and "case_id" not in sp:
                        sp["case_id"] = case_id
                        sp = dict(sp, output_contract=sp.get("output_contract") or keys)
                        patched = work / f"spec_{section}.json"
                        write_json(patched, sp)
                        cmd = [sys.executable, "-B", str(SEC_SCRIPT), "--spec", str(patched),
                               "--out", str(out_dir), "--section", section]
                except Exception:
                    pass
            t0 = time.time()
            sec_run = run_process(cmd, work, timeout=args.sec_timeout)
            run_notes.append({"engine": f"secrun.py --section {section}", **sec_run, "seconds": round(time.time() - t0, 3)})
            sec_result = {}
            if (out_dir / "result.json").is_file():
                try:
                    sec_result = read_json(out_dir / "result.json")
                except Exception as exc:
                    limits.append(f"legacy {section} result unreadable: {type(exc).__name__}")
            else:
                limits.append(f"legacy {section} produced no result.json")
                continue
            sections_run.append({"section": section, "status": sec_result.get("status"),
                                 "findings": len(sec_result.get("findings") or []), "rc": sec_run["rc"]})
            for item in sec_result.get("findings") or []:
                if isinstance(item, dict):
                    findings.append(dict(item, _engine="secrun", _section=section))
                    report.append(map_legacy_finding(item, section))

    # Merge by rule+location+severity to avoid duplicate identical entries while keeping every distinct finding
    seen, dedup_report = set(), []
    for r in report:
        if not isinstance(r, dict):
            continue
        key = (str(r.get("rule")), str(r.get("location")), str(r.get("severity")), str(r.get("finding"))[:80])
        if key in seen:
            continue
        seen.add(key)
        dedup_report.append(r)
    result["audit_report"] = dedup_report
    result["findings"] = findings

    sev_counts = {}
    for r in dedup_report:
        s = str(r.get("severity") or "low")
        sev_counts[s] = sev_counts.get(s, 0) + 1
    for s in ("high", "medium", "low"):
        sev_counts.setdefault(s, 0)
    result["severity_counts"] = sev_counts

    # result_status per challenge wording: pass / problems / pending / not_checked
    rs = result.get("result_status")
    if not isinstance(rs, dict):
        rs = {}
    for bucket in ("pass", "problems", "pending", "not_checked"):
        if not isinstance(rs.get(bucket), list):
            rs[bucket] = []
    existing = set(str(x) for x in rs["problems"])
    for r in dedup_report:
        rule = str(r.get("rule"))
        if r.get("finding_type") in ("证据不足", "insufficient_evidence") or r.get("status") == "pending":
            target = rs["pending"]
        else:
            target = rs["problems"]
        if rule not in [str(x) for x in target]:
            target.append(rule)
    rs.setdefault("pending", [])
    if not rs["pending"] and result.get("evidence_and_boundaries", {}).get("pending_review"):
        rs["pending"] = list(result["evidence_and_boundaries"]["pending_review"])[:30]
    highs = [r for r in dedup_report if r.get("severity") == "high"]
    mediums = [r for r in dedup_report if r.get("severity") == "medium"]
    lows = [r for r in dedup_report if r.get("severity") in ("low", "info")]
    if not v2_result:
        status = "undetermined" if not dedup_report else ("blocked" if highs else "review")
    elif highs:
        status = "blocked"
    elif mediums or lows or dedup_report:
        status = "review"
    else:
        status = v2_result.get("status") or "clean"
    if v2_result.get("status") == "undetermined" and not dedup_report:
        status = "undetermined"
    rs["status"] = status
    rs["status_reason"] = (f"合并审查发现 {len(dedup_report)} 条（high {sev_counts['high']} / "
                           f"medium {sev_counts['medium']} / low {sev_counts['low']}），覆盖 "
                           f"{len(set(str(r.get('rule')) for r in dedup_report))} 条不同规则；v2 与 legacy 结果见 run_receipts")
    result["result_status"] = rs
    result["status"] = status
    result["status_reason"] = rs["status_reason"]

    eb = result.get("evidence_and_boundaries")
    if not isinstance(eb, dict):
        eb = {"manuscript_quotes": [], "field_evidence": [], "pending_review": []}
    for k in ("manuscript_quotes", "field_evidence", "pending_review"):
        if not isinstance(eb.get(k), list):
            eb[k] = [] if eb.get(k) is None else [eb[k]]
    eb["merged_sections_run"] = sections_run
    result["evidence_and_boundaries"] = eb

    result["run_receipts"] = run_notes
    if case_id is not None or "case_id" not in result:
        result["case_id"] = case_id
    existing_limits = result.get("limits")
    if isinstance(existing_limits, list):
        for lim in limits:
            if lim not in existing_limits:
                existing_limits.append(lim)
        result["limits"] = existing_limits
    else:
        result["limits"] = limits if not isinstance(existing_limits, str) else [existing_limits] + limits

    # output_contract pass-through: case-provided values win when present, engine-assembled values never overwritten with null
    for k in keys:
        has_value = result.get(k) is not None
        if not has_value and isinstance(case, dict) and k in case and case[k] is not None:
            result[k] = case[k]
            has_value = True
        if not has_value:
            if k in CONTRACT_SECTION_KEYS and CONTRACT_SECTION_KEYS[k] in result:
                result[k] = result[CONTRACT_SECTION_KEYS[k]]
            else:
                result[k] = None
                note = f"contract key {k!r} not derivable by deterministic engines; left null (fill from case materials)"
                if note not in result["limits"]:
                    result["limits"].append(note)
    # Chinese three-part aliases always filled alongside canonical ones
    for alias, canonical in (("审查报告", "audit_report"), ("依据与边界", "evidence_and_boundaries"), ("结果状态", "result_status")):
        if result.get(alias) is None:
            result[alias] = result.get(canonical)
    result["summary"] = {
        "case_id": result.get("case_id"), "status": status,
        "confirmed_findings": len(dedup_report), "severity_counts": sev_counts,
        "engines_run": [n["engine"] for n in run_notes], "legacy_sections": sections_run,
        "contract_keys": keys,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--spec", help="optional reviewer-written legacy spec JSON (passed to original secrun.py)")
    parser.add_argument("--sections", default="method_stats,results_discussion",
                        help="comma list among method_stats,results_discussion,reproduce")
    parser.add_argument("--manuscript", action="append", default=[])
    parser.add_argument("--data", default=None)
    parser.add_argument("--v2-timeout", type=int, default=180)
    parser.add_argument("--sec-timeout", type=int, default=120)
    parser.add_argument("--pass-case-id-to-spec", action="store_true", default=True)
    args = parser.parse_args()
    args.sections = [s.strip() for s in str(args.sections).split(",") if s.strip() in SECTIONS]
    if not args.sections:
        args.sections = ["method_stats", "results_discussion"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    limits: list[str] = []
    case = {}
    try:
        case = read_json(Path(args.case))
        if not isinstance(case, dict):
            limits.append(f"case.json is {type(case).__name__}, expected object; continuing with defaults")
            case = {}
    except Exception as exc:
        limits.append(f"case.json unreadable ({type(exc).__name__}: {exc}); continuing with degraded run")
        try:
            import re
            raw_text = Path(args.case).read_text(encoding="utf-8", errors="replace")
            cid = re.search(r'"case_id"\s*:\s*"([^"]+)"', raw_text)
            if cid:
                case["case_id"] = cid.group(1)
            m = re.search(r'"output_contract"\s*:\s*\[([^\]]*)\]', raw_text)
            if m:
                keys_found = re.findall(r'"([^"\\]+)"', m.group(1))
                case["output_contract"] = keys_found
        except Exception:
            pass
    try:
        result = assemble(args, case, limits, [])
    except Exception as exc:
        result = {"case_id": case.get("case_id"), "status": "undetermined",
                  "audit_report": [], "findings": [], "result_status": {"pass": [], "problems": [], "pending": [], "not_checked": [], "status": "undetermined"},
                  "evidence_and_boundaries": {"manuscript_quotes": [], "field_evidence": [], "pending_review": [f"orchestrator degraded: {type(exc).__name__}"]},
                  "limits": limits + [f"internal orchestrator exception: {type(exc).__name__}: {exc}"]}
    write_json(out / "result.json", result)
    (out / "review_report.md").write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps({"status": result.get("status"), "case_id": result.get("case_id"),
                      "audit_report_items": len(result.get("audit_report") or []),
                      "severity_counts": result.get("severity_counts"),
                      "wrote": str(out / "result.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
