"""Fast-path case.json runner for methods/statistics review.

Usage (normally invoked through statsrun.py --case, which delegates here):
  python -B scripts/statsrun.py --case /input/case.json --out /app/output --work /app/work

Step 1 (no overlay) writes an honest, contract-complete result.json plus a human
report review_report.md, and puts scan candidates and facet-indexed verbatim
excerpts under --work.  Step 2 merges an optional review overlay (JSONL or JSON
array) and reruns deterministically.  Exit code is always 0 whenever the runner
reaches its handler, and a partial result is written on disk before heavy parsing.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import fastpath as FP  # noqa: E402
import statscore as SC  # noqa: E402
import statsrun as SR  # noqa: E402
import textscan as TS  # noqa: E402

CASE_SPEC_KEYS = (
    "design", "model", "model_type", "outcome_type", "research_question_type", "question_type",
    "statistical_checks", "checks", "power_analyses", "comparison_families", "diagnostics",
    "p_value_statements", "independence", "missing_data", "outliers", "sensitivity_analyses",
    "reproducibility", "sample_size", "sample_size_basis", "recruited_n", "analysed_n",
    "dimension_coverage", "variables", "endpoints", "integer_checks", "review_findings",
    "computational_study", "legacy_sections",
)
DECLARED_KEYS = (
    "review_facets", "reviewFacets", "facets", "review_dimensions", "reviewDimensions",
    "checklist", "review_checklist", "reviewChecklist", "review_items", "reviewItems",
    "audit_items", "auditItems", "review_aspects", "reviewAspects", "aspects",
    "review_criteria", "rubric_items", "audit_scope", "required_checks", "checks",
    "审查面", "检查面", "检查项", "审查检查项", "审查清单", "检查清单", "审查要求",
)
NESTED_DECLARED = ("task", "spec", "review", "audit", "requirements", "input")
TEXT_SUFFIXES = {".pdf", ".txt", ".md", ".tex"}

CONFIRM_VERDICTS = {"confirm", "confirmed", "issue", "yes", "true", "problem", "defect",
                    "成立", "是", "确认", "问题"}
DISMISS_VERDICTS = {"dismiss", "dismissed", "pass", "ok", "false", "false_positive", "false-positive",
                    "not_issue", "no_issue", "acceptable", "no", "not_an_issue", "exclude", "rejected",
                    "排除", "否", "不成立", "可接受", "通过"}

CAND_FACET_MAP = {
    "fact_check": (["result_reporting"], ["fact_check"]),
    "statistical_reporting": (["result_reporting"], ["statistical_reporting"]),
    "citation_support": (["result_reporting"], ["citation_support"]),
    "academic_norms": (["research_design"], ["academic_norms"]),
    "argument_chain": (["result_reporting"], ["argument_chain"]),
}
CAND_DEFAULT_TYPE = {
    "p_ci_decision_conflict": ("factual_error", "high"),
    "percentage_count_mismatch": ("factual_error", "medium"),
    "dangling_numeric_citation": ("norm_issue", "medium"),
    "dangling_cross_reference": ("norm_issue", "medium"),
    "uncited_reference": ("norm_issue", "low"),
    "test_without_df": ("norm_issue", "low"),
    "p_reported_as_zero": ("norm_issue", "low"),
    "possible_one_sided_test": ("norm_issue", "low"),
    "declaration_not_found": ("norm_issue", "medium"),
}


def norm_cid(cid):
    s = str(cid or "").strip().upper()
    m = re.fullmatch(r"C0*(\d+)", s)
    if m:
        n = int(m.group(1))
        return f"C{n:02d}" if n < 100 else f"C{n}"
    return s


def discover_declared_items(case):
    """Find case-declared review facets / checklists / review items tolerantly."""
    found = []

    def collect(container, skey):
        if isinstance(container, list):
            for item in container:
                if isinstance(item, str) and item.strip():
                    found.append({"id": None, "text": item.strip(), "source_key": skey, "raw": item})
                elif isinstance(item, dict):
                    iid = item.get("id") or item.get("key") or item.get("code") or item.get("item_id")
                    text = None
                    for tk in ("question", "item", "check", "name", "title", "label", "description",
                               "facet", "dimension", "text", "requirement", "criterion"):
                        v = item.get(tk)
                        if isinstance(v, str) and v.strip():
                            text = v.strip()
                            if tk in ("question", "item", "check"):
                                break
                    if text is None:
                        text = json.dumps(item, ensure_ascii=False)[:160]
                    fref = item.get("facet") or item.get("dimension") or text
                    found.append({"id": str(iid) if iid is not None else None, "text": text,
                                  "source_key": skey, "raw_facet": fref})
        elif isinstance(container, dict) and (skey in ("facets", "review_facets", "checklist", "review_checklist",
                                                    "审查面", "审查清单", "检查清单")):
            for k, v in container.items():
                if isinstance(k, str) and k.strip():
                    label = v if isinstance(v, str) and len(v) < 160 else k
                    found.append({"id": k, "text": label.strip(), "source_key": skey, "raw_facet": k})

    def scan_keys(d, prefix=""):
        if not isinstance(d, dict):
            return
        lower_map = {str(k).replace("_", "").replace("-", "").lower(): k for k in d}
        for dk in DECLARED_KEYS:
            norm = dk.replace("_", "").lower()
            if norm in lower_map:
                real_k = lower_map[norm]
                collect(d[real_k], prefix + real_k)

    scan_keys(case)
    for nk in NESTED_DECLARED:
        if isinstance(case.get(nk), dict):
            scan_keys(case[nk], nk + ".")

    # Deduplicate by normalized text, keeping first occurrence and noting merged keys.
    seen, out, used_ids = {}, [], set()
    en_low = {k.lower(): v for k, v in FP.EN_LABEL_TO_ID.items()}
    for i, it in enumerate(found, 1):
        key = " ".join(it["text"].lower().split())
        if key in seen:
            prev = out[seen[key]]
            if it["source_key"] not in str(prev.get("source_key")):
                prev["source_key"] = str(prev.get("source_key")) + "," + str(it["source_key"])
            continue
        cand_text = it["text"].strip()
        raw_label = str(it.get("raw_facet") or "").strip()
        exact_lbl = (cand_text in TS.LABEL_TO_ID or cand_text.lower() in en_low or raw_label in TS.LABEL_TO_ID)
        if exact_lbl:
            fid = FP.norm_facet(raw_label if raw_label in TS.LABEL_TO_ID else cand_text) or FP.norm_facet(cand_text)
            parent_f = fid
        else:
            iid_tmp = str(it["id"] or f"D{len(out) + 1:02d}")
            fid = f"case_item:{iid_tmp}"
            parent_f = FP.norm_facet(it.get("raw_facet") or cand_text)
        iid = str(it["id"] or f"D{len(out) + 1:02d}")
        base_iid, k2 = iid, 1
        while iid in used_ids:
            k2 += 1
            iid = f"{base_iid}_{k2}"
        used_ids.add(iid)
        if not exact_lbl:
            fid = f"case_item:{iid}"
        row = {"id": iid, "text": it["text"], "label": it["text"], "facet": fid,
               "parent_facet": parent_f, "source_key": it["source_key"]}
        seen[key] = len(out)
        out.append(row)
    return out


def read_task_text(case_dir, input_dir, allowed_dirs):
    for d in (case_dir, input_dir):
        if d is None:
            continue
        if any(str(d) != str(a) for a in allowed_dirs):
            continue
        p = Path(d) / "task.md"
        try:
            if p.is_file():
                return p.read_text(encoding="utf-8", errors="replace"), str(p)
        except OSError:
            continue
    return "", None


def ocr_pdf(path, limits):
    """Best-effort bounded OCR for scanned PDFs.  Never raises."""
    if not shutil.which("tesseract"):
        limits.append(f"PDF appears to have no text layer and OCR (tesseract) is not installed: {path}")
        return ""
    try:
        import fitz  # type: ignore
    except Exception as exc:
        limits.append(f"PDF appears to have no text layer; PyMuPDF unavailable for OCR rendering ({exc}): {path}")
        return ""
    tmp = tempfile.mkdtemp(prefix="msa_ocr_")
    chunks = []
    t0 = time.monotonic()
    try:
        with fitz.open(str(path)) as doc:
            n_pages = min(len(doc), 20)
            for i in range(n_pages):
                if time.monotonic() - t0 > 60:
                    limits.append(f"OCR time budget reached after {i} pages: {path}")
                    break
                try:
                    pix = doc[i].get_pixmap(dpi=140)
                    png = str(Path(tmp) / f"p{i + 1}.png")
                    pix.save(png)
                    p = subprocess.run(["tesseract", png, "stdout", "-l", "eng"],
                                       capture_output=True, timeout=15)
                    txt = p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""
                    if txt.strip():
                        chunks.append(txt.strip())
                except (subprocess.TimeoutExpired, OSError, RuntimeError):
                    continue
    except Exception as exc:
        limits.append(f"OCR failed for {path}: {exc}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    text = "\n\n".join(chunks)
    if text.strip():
        limits.append("Manuscript text came from OCR fallback (scanned PDF); verify quoted wording and small digits against the PDF image.")
    return text


def walk_file_refs(obj, key_hint=""):
    """Yield (key_hint, string_value) pairs that look like file references."""
    kh = str(key_hint).lower()
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_file_refs(v, str(k))
    elif isinstance(obj, list):
        for item in obj:
            yield from walk_file_refs(item, key_hint)
    elif isinstance(obj, str) and obj.strip():
        s = obj.strip()
        suf = Path(s.split("?")[0].split("#")[0]).suffix.lower()
        if suf in TEXT_SUFFIXES or suf == ".csv" or (
                any(w in kh for w in ("path", "file", "pdf", "manuscript", "paper", "material", "attachment", "document"))
                and ("/" in s or "\\" in s or suf)):
            yield kh, s


def resolve_candidate_path(s, bases):
    p = Path(s)
    choices = []
    if p.is_absolute():
        choices.append(p)
    else:
        for b in bases:
            if b is not None:
                choices.append(Path(b) / p)
    for c in choices:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def discover_and_read_manuscripts(case, case_dir, input_dirs, out_dir, work_dir, explicit_ms, task_text,
                                  limits, materials_missing):
    """Returns (combined_text, sources, per_file_info)."""
    bases = [case_dir, out_dir.parent] + list(input_dirs)
    ordered_paths = []
    seen_paths = set()

    def add_path(p, required=False):
        try:
            rp = Path(p).resolve()
        except OSError:
            return
        if rp in seen_paths:
            return
        # Never ingest our own outputs or work artifacts on a rerun.
        try:
            if rp.is_relative_to(Path(out_dir).resolve()) or (work_dir and rp.is_relative_to(Path(work_dir).resolve())):
                return
        except AttributeError:
            if str(rp).startswith(str(Path(out_dir).resolve())):
                return
        if rp.name in ("case.json",) or (rp.name == "task.md"):
            return
        if not rp.is_file():
            if required:
                materials_missing.append(f"稿件/材料文件不存在或不可读: {p}")
            return
        if rp.suffix.lower() not in TEXT_SUFFIXES:
            return
        seen_paths.add(rp)
        ordered_paths.append(rp)

    for m in (explicit_ms or []):
        p = Path(m)
        found = p if p.is_absolute() and p.is_file() else resolve_candidate_path(m, [Path.cwd()] + bases)
        if found is None:
            materials_missing.append(f"--manuscript 指定的文件不存在: {m}")
        else:
            add_path(found, required=True)

    for kh, val in walk_file_refs(case):
        if val.lower().endswith(".csv"):
            continue
        found = resolve_candidate_path(val, bases)
        if found is not None:
            add_path(found, required=True)
        else:
            suf = Path(val.split("?")[0]).suffix.lower()
            if suf in (".pdf", ".tex") or (suf in (".txt", ".md") and ("/" in val or "\\" in val or "path" in kh or "file" in kh)):
                materials_missing.append(f"case.json 引用的材料文件不存在: {val}")

    # Task text explicit relative PDF paths (e.g. materials/paper.pdf).
    for m in re.finditer(r"([\w\-./\\\u4e00-\u9fff]+\.(?:pdf|tex|txt))", task_text or "", re.I):
        s = m.group(1)
        if "/" not in s and "\\" not in s:
            continue
        found = resolve_candidate_path(s, list(input_dirs) + [case_dir])
        if found is not None:
            add_path(found)

    # Fill with PDFs in input directories if not already referenced.
    for d in input_dirs:
        if not d or not Path(d).is_dir():
            continue
        try:
            candidates = sorted(Path(d).rglob("*.pdf"), key=lambda p: (len(p.relative_to(d).parts), str(p)))
        except OSError:
            candidates = []
        for p in candidates:
            rel_parts = p.relative_to(d).parts
            if len(rel_parts) > 4 or any(part.startswith(".") for part in rel_parts):
                continue
            add_path(p)
            if len(ordered_paths) >= 8:
                break

    # If still no manuscript source, look for plain-text/markdown/tex sources in input dirs.
    if not ordered_paths and not SR.walk_text(case):
        for d in input_dirs:
            if not d or not Path(d).is_dir():
                continue
            try:
                pool = []
                for ext in ("*.txt", "*.md", "*.tex"):
                    pool.extend(sorted(Path(d).rglob(ext)))
                pool.sort(key=lambda p: (len(p.relative_to(d).parts), str(p)))
            except OSError:
                pool = []
            for p in pool[:20]:
                rel_parts = p.relative_to(d).parts
                if len(rel_parts) > 3 or any(part.startswith(".") for part in rel_parts):
                    continue
                add_path(p)
                if len(ordered_paths) >= 8:
                    break

    segments, sources, info = [], [], []
    total_chars = 0
    cap = 2_500_000
    for rp in ordered_paths[:12]:
        text, err = SR.read_source(rp)
        ocr_used = False
        if rp.suffix.lower() == ".pdf" and len((text or "").strip()) < 80:
            otext = ocr_pdf(rp, limits)
            if otext.strip():
                text, ocr_used = otext, True
        label = rp.name
        if label in {x.get("label") for x in info}:
            try:
                label = str(rp.relative_to(case_dir))
            except ValueError:
                label = str(rp)
        if err and text.strip():
            limits.append(f"{rp.name}: {err}")
        chars = len(text or "")
        if text.strip() and total_chars + chars > cap:
            keep = max(0, cap - total_chars)
            text = text[:keep]
            chars = len(text)
            limits.append(f"Combined manuscript text reached {cap} character cap; truncated {rp.name} and remaining files.")
        total_chars += chars
        entry = {"label": label, "path": str(rp), "chars": chars, "ocr": ocr_used,
                 "readable": bool(text.strip())}
        info.append(entry)
        if text.strip():
            segments.append(f"--- FILE: {label} ---\n{text.strip()}")
            sources.append(str(rp))
        else:
            materials_missing.append(f"稿件文件无可读文字内容（可能为无文字层扫描件或空文件）: {str(rp)}")
            limits.append(f"manuscript could not be read from {rp}: {err or 'empty text layer'}")

    # Inline manuscript text from case.json (if any and not duplicating file text).
    inline = SR.walk_text(case)
    if inline.strip():
        combined_file_text = "\n".join(segments)
        probe = inline.strip()[:200]
        if probe not in combined_file_text:
            segments.append(f"--- FILE: case.inline_manuscript ---\n{inline.strip()}")
            info.append({"label": "case.inline_manuscript", "path": "case.inline_manuscript",
                         "chars": len(inline.strip()), "ocr": False, "readable": True})
            if "case.inline_manuscript" not in sources:
                sources.append("case.inline_manuscript")

    combined = "\n\n".join(segments)
    return combined, sources, info


def contract_keys_of(case):
    c = case.get("output_contract")
    if c is None:
        c = case.get("outputContract")
    if c is None:
        c = case.get("contract")
    if isinstance(c, str) and c.strip():
        for b in (Path("/input"), Path.cwd()):
            p = b / c
            try:
                if p.is_file():
                    c = json.loads(p.read_text(encoding="utf-8"))
                    break
            except (OSError, ValueError):
                continue
    return c


def prepare_check_quotes(spec, full_text, verifier, limits, pending_extra):
    """Drop non-verbatim source_quote strings on structured checks so reviewer typos never block."""
    keys = ("statistical_checks", "checks", "comparison_families", "power_analyses", "diagnostics",
            "p_value_statements", "independence", "missing_data", "outliers", "reproducibility")
    dropped = 0
    for key in keys:
        val = spec.get(key)
        items = val if isinstance(val, list) else [val] if isinstance(val, dict) else []
        for item in items:
            if not isinstance(item, dict):
                continue
            q = item.get("source_quote") or item.get("quote")
            if q and full_text.strip() and not verifier.verify(str(q))[0]:
                item.pop("source_quote", None)
                item.pop("quote", None)
                dropped += 1
                loc = item.get("source_locator") or item.get("name") or key
                pending_extra.append({"kind": "quote_tidy_note", "facet": "fact_check",
                                      "reason": f"检查项（{loc}）所附 source_quote 未逐字匹配原文，已改为按 source_locator 定位保留数值计算；如需引用请复制原文句子。",
                                      "status": "pending"})
    if dropped:
        limits.append(f"{dropped} 条结构化检查记录附带的非逐字 source_quote 已移除（保留 source_locator 与数值计算），未触发稿件缺陷判定。")


def run_case(args, unknown=None):
    out = Path(args.out).resolve()
    case_path = Path(args.case).resolve()
    if case_path.is_dir() and (case_path / "case.json").is_file():
        case_path = (case_path / "case.json").resolve()
    case_dir = case_path.parent
    explicit_input = args.input_dir is not None
    input_dirs = []
    if args.input_dir:
        input_dirs.append(Path(args.input_dir).resolve())
    if case_dir not in input_dirs:
        input_dirs.append(case_dir)
    if not explicit_input and Path("/input").is_dir() and Path("/input") not in input_dirs:
        input_dirs.append(Path("/input"))

    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work).resolve() if args.work else (
        Path("/app/work") if Path("/app").exists() else out / "work")
    try:
        work.mkdir(parents=True, exist_ok=True)
    except OSError:
        work = out / "work"
        try:
            work.mkdir(parents=True, exist_ok=True)
        except OSError:
            work = None

    raw_case = ""
    case = {}
    parse_errors = []
    try:
        raw_case = case_path.read_text(encoding="utf-8-sig")
        parsed = json.loads(raw_case)
        if isinstance(parsed, dict):
            case = parsed
        else:
            parse_errors.append(f"case.json 顶层不是 JSON 对象（为 {type(parsed).__name__}），按空案例降级")
    except OSError as exc:
        parse_errors.append(f"case.json 不可读或不存在: {exc}")
    except json.JSONDecodeError as exc:
        parse_errors.append(f"case.json 不是合法 JSON（第 {exc.lineno} 行第 {exc.colno} 列: {exc.msg}），已降级写出 result.json")
        m = re.search(r'"case_id"\s*:\s*"([^"]+)"', raw_case)
        if m:
            case["case_id"] = m.group(1)

    case_id = case.get("case_id", case.get("id", case.get("caseId")))
    oc = contract_keys_of(case)
    declared_items = discover_declared_items(case)
    spec_base = {"case_id": case_id, "output_contract": oc, "fastpath_mode": True,
                 "legacy_sections": [], "declared_items": declared_items}
    ckeys = FP.extract_contract_keys(oc)

    # Save honest partial deliverable immediately, before PDF/OCR work.
    partial_spec = dict(spec_base)
    partial = SR.refusal(partial_spec, "审查进行中：已读取 case.json，正在解析稿件与运行检查（本文件将被后续完整结果覆盖；若进程中止则保留为部分交付）。", parse_errors)
    partial["overall_assessment"]["grade"] = "in_progress_partial"
    SR.write(out, partial)

    if parse_errors:
        result = SR.refusal(spec_base, parse_errors[0], parse_errors)
        result["evidence_and_boundaries"]["boundaries"]["materials_missing"] = [
            p for p in parse_errors if "不存在" in p or "不可读" in p or "OCR" in p]
        if not result["evidence_and_boundaries"]["boundaries"]["materials_missing"]:
            result["evidence_and_boundaries"]["boundaries"]["materials_missing"] = ["case.json 可读取但格式非法，无法按正常案例解析（详见 limits）"]
        if not raw_case.strip():
            result["evidence_and_boundaries"]["boundaries"]["materials_missing"].append("case.json 缺失或为空文件")
        else:
            result["evidence_and_boundaries"]["boundaries"]["execution_failures"] = parse_errors
        result["checked"]["case_parse_error"] = True
        result["summary"] = FP.build_summary(result, ckeys)
        result["result_status"]["status"] = "undetermined"
        SR.write(out, result)
        _write_work_files(work, "", {}, {}, [])
        print(json.dumps({"status": result["status"], "case_id": case_id, "limits": result["limits"],
                          "wrote": str(out / "result.json"), "report": str(out / "review_report.md")}, ensure_ascii=False))
        return 0

    limits, materials_missing, task_path = [], [], None
    if unknown:
        limits.append(f"unrecognised CLI arguments ignored: {' '.join(str(u) for u in unknown)}")
    task_text, task_path = read_task_text(case_dir, input_dirs[0] if input_dirs else case_dir, input_dirs)

    # Seed structured spec fields supplied by case.json itself (if any).
    spec = dict(spec_base)
    case_spec_nested = case.get("spec") if isinstance(case.get("spec"), dict) else {}
    for k in CASE_SPEC_KEYS:
        if k in case:
            spec[k] = copy.deepcopy(case[k])
        elif k in case_spec_nested:
            spec[k] = copy.deepcopy(case_spec_nested[k])
    for sk in ("spec_path", "spec_file"):
        sv = case.get(sk)
        if isinstance(sv, str) and sv.strip():
            sp = resolve_candidate_path(sv, [case_dir] + input_dirs)
            if sp is not None:
                try:
                    sd = json.loads(sp.read_text(encoding="utf-8-sig"))
                    if isinstance(sd, dict):
                        for k, v in sd.items():
                            if k not in ("case_id", "output_contract", "manuscript_text"):
                                spec.setdefault(k, copy.deepcopy(v))
                        limits.append(f"Merged structured spec fields from case-referenced file {sp.name} (case_id/output_contract preserved from case.json).")
                except (OSError, ValueError) as exc:
                    materials_missing.append(f"case.json 指定的 spec 文件无法解析: {sv} ({exc})")
            else:
                materials_missing.append(f"case.json 指定的 spec 文件不存在: {sv}")

    spec["case_id"] = case_id
    spec["output_contract"] = oc
    if args.legacy:
        spec["legacy_sections"] = "auto"
    elif "legacy_sections" not in spec:
        spec["legacy_sections"] = []
    elif isinstance(spec["legacy_sections"], str) and spec["legacy_sections"] == "auto":
        spec["legacy_sections"] = "auto"

    full_text, sources, file_info = discover_and_read_manuscripts(
        case, case_dir, input_dirs, out, work, args.manuscript, task_text, limits, materials_missing)

    data_path = args.data or case.get("data_path") or case.get("csv_path")
    if data_path:
        dp = resolve_candidate_path(str(data_path), [case_dir] + input_dirs)
        if dp is None:
            materials_missing.append(f"声明的数据文件 CSV 不存在: {data_path}；原始数据诊断不可计算")
            limits.append(f"CSV data file could not be loaded (missing path): {data_path}; raw-data checks remain non-computable and are not treated as author errors.")
            data_path = None
        else:
            data_path = str(dp)
    elif not data_path:
        for d in input_dirs[:1]:
            if d.is_dir():
                csvs = sorted(d.glob("*.csv"))
                if len(csvs) == 1:
                    data_path = str(csvs[0])

    # Preliminary verifier for tidying quotes before audit.
    verifier = SR._TVer(full_text) if full_text else None
    extra_pre_pending = []
    if verifier is not None:
        prepare_check_quotes(spec, full_text, verifier, limits, extra_pre_pending)

    # Deterministic text scan and candidate triage.
    scan_empty = {"lines": 0, "chars": 0, "sentences": 0, "sections": [], "p_values": [],
                  "test_statistics": [], "confidence_intervals": [], "n_statements": [],
                  "mean_sd": [], "percentages": [], "citations": {}, "cross_references": {},
                  "facet_index": {fid: [] for fid in TS.FACETS}, "assertions": [], "pending": [],
                  "norm_statements": {}, "norm_statements_not_found": []}
    if full_text.strip():
        try:
            cands = TS.scan(full_text)
        except Exception as exc:
            cands = copy.deepcopy(scan_empty)
            limits.append(f"text scan stage failed and was skipped (other checks continued): {type(exc).__name__}: {exc}")
    else:
        cands = copy.deepcopy(scan_empty)
    cands["raw"] = full_text
    scan_assertions, raw_pending_cands = FP.scan_items(cands)
    excerpts_full = cands.get("facet_index") or {fid: [] for fid in TS.FACETS}
    excerpts = {fid: [{"line": e.get("line"), "section": e.get("section"), "quote": e.get("quote")}
                      for e in (excerpts_full.get(fid) or [])[:5]] for fid in TS.FACETS}
    for it in declared_items:
        f_id, pf = it.get("facet"), it.get("parent_facet")
        if f_id and f_id not in excerpts and pf in excerpts:
            excerpts[f_id] = list(excerpts[pf])

    spec["typed_findings"] = list(spec.get("typed_findings") or [])
    for a in scan_assertions:
        spec["typed_findings"].append({
            "rule": a["rule"], "type": "factual_error", "finding_type": "factual_error", "severity": "high",
            "facet": "result_reporting", "facets": ["result_reporting"],
            "review_facets": ["fact_check", "statistical_reporting"],
            "quote": a.get("quote"), "locator": f"{a.get('section') or ''}（第 {a.get('line')} 行）",
            "finding": a.get("finding"), "basis": a.get("basis") or a.get("finding"),
            "suggestion": a.get("suggestion") or "核对统计软件原始输出中的检验统计量、自由度与 p 值并更正。",
        })

    # Review overlay.
    review_source, records, review_file_errors = None, {}, []
    review_paths = []
    if args.review:
        review_paths.append(Path(args.review))
    else:
        bases_r = []
        if work is not None:
            bases_r.append(work)
        if Path("/app/work") not in bases_r and Path("/app/work").exists():
            bases_r.append(Path("/app/work"))
        bases_r.append(out)
        seen_b = set()
        for b in bases_r:
            try:
                br = b.resolve()
            except OSError:
                br = b
            if br in seen_b:
                continue
            seen_b.add(br)
            review_paths.append(b / "review.jsonl")
            review_paths.append(b / "review.json")
    for rp in review_paths:
        try:
            if rp.is_file():
                review_source = str(rp.resolve())
                records, review_file_errors = FP.load_review(str(rp))
                break
        except OSError:
            continue
    if args.review and review_source is None:
        review_file_errors.append(f"--review 指定的审查判断文件不存在: {args.review}")

    spec["declared_items"] = declared_items
    spec, merge_notes = FP.apply_review(spec, records, declared=declared_items)
    # Keep case_id / output_contract / fastpath mode anchored to case.json.
    spec["case_id"] = case_id
    spec["output_contract"] = oc
    spec["fastpath_mode"] = True
    if not args.legacy and "legacy_sections" not in (spec.get("facet_notes") or {}):
        # Unless reviewer explicitly supplied legacy_sections via a field record.
        explicit_legacy = any("legacy_sections" in r for r in records.get("field", []))
        if not explicit_legacy and "legacy_sections" not in (case_spec_nested or {}) and "legacy_sections" not in case:
            spec["legacy_sections"] = []
    limits.extend(review_file_errors + merge_notes)

    # Candidate verdicts -> confirmed findings, dismissed audit trail, or left pending.
    cand_map = {}
    for c in raw_pending_cands:
        cand_map[norm_cid(c["id"])] = c
    dismissed, confirmed_ids = [], set()
    unknown_cids, bad_verdicts = [], []
    verdicts_in = spec.get("candidate_verdicts") or {}
    for cid_raw, vrec in verdicts_in.items():
        cid = norm_cid(cid_raw)
        cand = cand_map.get(cid)
        verdict = str(vrec.get("verdict") or vrec.get("decision") or "").strip()
        vlow = verdict.lower()
        if cand is None:
            # Allow reviewer to supply a self-contained candidate finding via quote/finding.
            if verdict in ("confirm", "issue", "confirmed") or vlow in CONFIRM_VERDICTS:
                if vrec.get("finding") or vrec.get("quote"):
                    rec2 = {k: v for k, v in vrec.items() if not k.startswith("_")}
                    rec2.pop("kind", None)
                    rec2.pop("verdict", None)
                    rec2.setdefault("type", "factual_error" if vrec.get("quote") else "insufficient_evidence")
                    rec2.setdefault("facet", "result_reporting")
                    spec["typed_findings"].append(rec2)
                    confirmed_ids.add(cid)
                    continue
            unknown_cids.append(cid_raw)
            limits.append(f"candidate verdict for id '{cid_raw}' did not match a scan candidate and had no standalone quote/finding; ignored")
            continue
        if vlow in DISMISS_VERDICTS:
            dismissed.append({"id": cand["id"], "kind": cand.get("kind"),
                              "reason": vrec.get("reason") or vrec.get("note") or "审查者核对原文后排除该候选",
                              "original_reason": cand.get("reason"), "quote": cand.get("quote"),
                              "line": cand.get("line"), "section": cand.get("section")})
        elif vlow in CONFIRM_VERDICTS:
            confirmed_ids.add(cand["id"])
            dt, dsev = CAND_DEFAULT_TYPE.get(cand.get("kind"), ("insufficient_evidence", "medium"))
            five, six = CAND_FACET_MAP.get(cand.get("facet"), (["result_reporting"], [cand.get("facet")]))
            q = cand.get("quote")
            if cand.get("kind") == "declaration_not_found":
                q = None
            rec2 = {
                "type": vrec.get("type") or vrec.get("finding_type") or dt,
                "severity": vrec.get("severity") or cand.get("severity") or dsev,
                "facets": [vrec["facet"]] if vrec.get("facet") else five,
                "review_facets": six,
                "quote": q,
                "locator": vrec.get("locator") or (f"{cand.get('section') or ''} 第 {cand.get('line')} 行" if cand.get("line") else "全文声明检索"),
                "finding": vrec.get("finding") or cand.get("finding") or cand.get("reason"),
                "basis": vrec.get("basis") or cand.get("reason"),
                "suggestion": vrec.get("suggestion") or "核对原始材料后补充、修正或收窄该处表述。",
                "item_id": vrec.get("item_id"),
            }
            spec["typed_findings"].append(rec2)
        else:
            bad_verdicts.append({"id": cid, "verdict": verdict})
            limits.append(f"candidate '{cid}' has unrecognised verdict '{verdict}'; kept as 待复核 (use confirm/issue or dismiss/pass)")

    decided_ids = set(confirmed_ids) | {norm_cid(d["id"]) for d in dismissed}
    # For custom id confirmed above (cand None), also exclude by exact id
    decided_ids |= {str(x) for x in confirmed_ids}
    scan_pending_items = []
    for c in raw_pending_cands:
        if c["id"] in decided_ids or norm_cid(c["id"]) in decided_ids:
            continue
        scan_pending_items.append({
            "id": c["id"], "kind": "scan_candidate", "candidate_kind": c.get("kind"),
            "facet": c.get("facet"), "facet_label": TS.FACETS.get(c.get("facet"), c.get("facet")),
            "reason": c.get("reason"), "quote": c.get("quote"), "line": c.get("line"),
            "section": c.get("section"), "status": "pending",
        })

    # Pre-verify facet notes tolerantly.
    raw_notes = spec.get("facet_notes") if isinstance(spec.get("facet_notes"), dict) else {}
    prepared_notes, note_pend = ({}, [])
    note_limits = []
    if raw_notes:
        notes_verifier = SR._TVer(full_text) if full_text else None
        prepared_notes, note_pend = FP.prepare_notes(raw_notes, notes_verifier, note_limits)
    limits.extend(note_limits)
    spec["_prepared_facet_notes"] = prepared_notes
    spec["pending_items"] = list(spec.get("pending_items") or []) + note_pend + extra_pre_pending
    if full_text.strip():
        verifier2 = SR._TVer(full_text)
        extra_qnotes = []
        prepare_check_quotes(spec, full_text, verifier2, limits, extra_qnotes)
        spec["pending_items"].extend(extra_qnotes)

    spec["manuscript_text"] = full_text
    # Carry contract-named non-bulky case fields verbatim so contract() echoes them.
    ckeys_pre = FP.contract_keys(spec)
    for k in ckeys_pre:
        if k in case and k not in spec and k not in FP.BULKY_SPEC_KEYS and k not in CASE_SPEC_KEYS:
            spec[k] = copy.deepcopy(case[k])
    # Run the v2 engine (numeric recomputation, rounding intervals, typed findings, coverage).
    try:
        result = SR.audit(spec, manuscript_override=None, data_override=data_path, base_dir=case_dir)
    except Exception as exc:
        result = SR.refusal(spec, f"审计引擎运行异常，已降级为部分结果: {type(exc).__name__}: {exc}",
                            limits + [f"engine exception: {exc}"])
    res_limits = result.setdefault("limits", [])
    for lim_item in limits:
        if lim_item not in res_limits:
            res_limits.append(lim_item)

    # Assemble full pending review items and facet coverage with real excerpts and sstats.
    audit_pending = copy.deepcopy((result.get("evidence_and_boundaries") or {}).get("pending_review_items") or [])
    all_pending = []
    seen_p_keys = set()
    for p in list(audit_pending) + scan_pending_items:
        if not isinstance(p, dict):
            p = {"reason": str(p), "facet": "fact_check"}
        p = dict(p)
        key = (p.get("kind"), str(p.get("quote") or ""), str(p.get("reason") or p.get("item") or "")[:120])
        if key in seen_p_keys and p.get("kind") != "scan_candidate":
            continue
        seen_p_keys.add(key)
        p.setdefault("facet_label", TS.FACETS.get(p.get("facet"), str(p.get("facet") or "")))
        p["status"] = "pending"
        all_pending.append(p)
    for i, p in enumerate(all_pending, 1):
        if not p.get("id"):
            p["id"] = f"P{i:02d}"

    # Verified variable records for boundary table.
    var_rows = []
    v_verifier = SR._TVer(full_text) if full_text else None
    for v in spec.get("_review_variables") or []:
        if not isinstance(v, dict):
            continue
        q = v.get("quote") or v.get("definition") if v.get("quote") else None
        ver = v_verifier.verify(q)[0] if (q and v_verifier) else None
        var_rows.append({"name": v.get("name"), "role": v.get("role"), "type": v.get("type"),
                         "definition": v.get("definition"), "quote": v.get("quote"),
                         "quote_verified": ver})

    sstats = FP.scan_stats(cands)
    frows = FP.facet_coverage(notes=prepared_notes, findings=result.get("findings", []), pending=all_pending,
                              dimensions=result.get("method_dimensions", []), sstats=sstats,
                              declared_items=declared_items, excerpts=excerpts)
    result["facet_coverage"] = frows
    if declared_items:
        result["checklist_coverage"] = FP.checklist_coverage(declared_items, frows, result.get("findings", []),
                                                            spec.get("item_notes") or {})
    result["audit_report"] = copy.deepcopy(result.get("findings", []))

    # Quotes from findings and verified facet pass quotes.
    quotes, seen_q = [], set()
    for qrow in (result.get("evidence_and_boundaries") or {}).get("manuscript_quotes") or []:
        qq = qrow.get("quote")
        if qq and qq not in seen_q:
            seen_q.add(qq)
            quotes.append(qrow)
    for fid, nv in prepared_notes.items():
        q = nv.get("quote")
        if q and nv.get("quote_verified") and q not in seen_q:
            seen_q.add(q)
            quotes.append({"facet": fid, "quote": q,
                           "location": {"quote": q, "quote_verified": True, "line": nv.get("line"),
                                        "section": nv.get("section"), "file": nv.get("source_file")}})

    # Boundaries: materials missing vs cannot determine vs execution failures.
    cannot_determine = []
    for r in frows:
        if r["status"] in ("not_checked", "pending_review"):
            why = "未检查" if r["status"] == "not_checked" else "待复核"
            cannot_determine.append(f"{r['label_zh']}（{r['facet']}）：{why}")
    for c in result.get("statistical_recalculations") or []:
        if not c.get("computable"):
            cannot_determine.append(f"不可计算：{c.get('name') or c.get('type')} — {c.get('reason')}")
    nc_facets = [r for r in frows if r["status"] == "not_checked"]
    not_checked_labels = [r["label_zh"] for r in nc_facets]
    eab = result.setdefault("evidence_and_boundaries", {})
    prev_bnd = eab.get("boundaries") if isinstance(eab.get("boundaries"), dict) else {}
    exec_failures = [str(x) for x in (prev_bnd.get("execution_failures") or [])] + [
        str(x) for x in (result.get("limits") or [])
        if "stage error (skipped" in str(x) or "normalisation error" in str(x) or str(x).startswith("审计引擎运行异常")]
    exec_failures = list(dict.fromkeys(exec_failures))
    if not full_text.strip() and not exec_failures:
        exec_failures.append("原稿正文不可读且无可用结构化重算输入，稿件审查未执行，已降级为部分结果（详见 limits 与 materials_missing）。")
    mat_missing_all = sorted({str(x) for x in materials_missing} | {str(x) for x in (prev_bnd.get("materials_missing") or [])})
    eab.update({
        "manuscript_quotes": quotes,
        "pending_review": [p["id"] for p in all_pending],
        "pending_review_items": all_pending,
        "dismissed_candidates": dismissed,
        "variables": var_rows,
        "facet_evidence": {fid: excerpts.get(fid, [])[:3] for fid in excerpts if excerpts.get(fid)},
        "not_checked_labels": not_checked_labels,
        "not_checked_facets": [r["facet"] for r in nc_facets],
        "boundaries": {"materials_missing": mat_missing_all,
                       "cannot_determine": list(dict.fromkeys((prev_bnd.get("cannot_determine") or []) + cannot_determine))[:60],
                       "execution_failures": exec_failures},
    })

    pass_rows = [r for r in frows if r["status"] == "pass"]
    pend_rows = [r for r in frows if r["status"] == "pending_review"]
    man = [f for f in result.get("findings", []) if f.get("scope") != "review_process"]
    proc = [f for f in result.get("findings", []) if f.get("scope") == "review_process"]

    readable_manuscript = bool(full_text.strip())
    if not readable_manuscript:
        status = "undetermined"
        grade = "partial_only_manuscript_unreadable" if (result.get("statistical_recalculations") or man) else "not_assessable"
        limits.append("未获得可读的稿件正文文本；本次为部分交付：结构化输入可算部分见 statistical_recalculations，稿件各检查面列为未检查/无法判断。")
    else:
        has_h = any(f.get("severity") == "high" for f in man)
        has_m = any(f.get("severity") == "medium" for f in man)
        status = "blocked" if has_h else "review" if has_m else "clean"
        grade = "major_methods_revision" if has_h else "minor_methods_revision" if has_m else "no_major_defect_detected"

    reason = (f"status={status}：稿件发现 {len(man)} 条（高 {sum(1 for f in man if f.get('severity') == 'high')}、"
              f"中 {sum(1 for f in man if f.get('severity') == 'medium')}、低 {sum(1 for f in man if f.get('severity') == 'low')}）；"
              f"待复核事项 {len(all_pending)} 项、审查面待复核 {len(pend_rows)} 个、未检查 {len(nc_facets)} 个（见 result_status 与 pending_review_items）；"
              f"材料缺失 {len(mat_missing_all)} 项、执行异常 {len(exec_failures)} 项。未报告不等于做错。")

    result["status"] = status
    result["overall_assessment"] = {"grade": grade, "publication_decision": None,
                                   "basis": "结论只基于已核验原文引文与确定性复算；事实错误/证据不足/规范问题/建议分型，未报告与未检查分开列出"}
    result["result_status"] = {
        "status": status, "status_reason": reason,
        "pass": [r["label_zh"] for r in pass_rows], "pass_ids": [r["facet"] for r in pass_rows],
        "pass_labels": [r["label_zh"] for r in pass_rows],
        "problems": [f["id"] for f in man],
        "problem_labels": [f"{f['id']} [{f.get('severity_zh', f.get('severity'))}/{f.get('finding_type_zh', '')}] {str(f.get('finding'))[:80]}" for f in man],
        "pending": [p["id"] for p in all_pending][:80],
        "pending_labels": [f"{p['id']} {str(p.get('reason') or p.get('item') or '')[:70]}" for p in all_pending][:60],
        "not_checked": not_checked_labels, "not_checked_ids": [r["facet"] for r in nc_facets],
        "not_checked_labels": not_checked_labels,
        "process_notes": [f"{f.get('id')} {f.get('rule')}" for f in proc],
    }
    result["sources"] = sources + ([data_path] if data_path else [])
    checked = result.setdefault("checked", {})
    checked.update({
        "dimensions": len(SR.DIMENSIONS), "recalculations": len(result.get("statistical_recalculations", [])),
        "scan": sstats, "manuscript_chars": len(full_text), "files_read": file_info,
        "task_md_read": task_path, "declared_items_total": len(declared_items),
        "declared_source_keys": sorted({it["source_key"] for it in declared_items}),
        "review_overlay": review_source,
        "candidates": {"generated": len(raw_pending_cands), "unconfirmed": len(scan_pending_items),
                       "confirmed": len([c for c in raw_pending_cands if c["id"] in confirmed_ids]),
                       "dismissed": len(dismissed)},
        "unknown_candidate_ids": unknown_cids, "unrecognised_candidate_verdicts": bad_verdicts,
        "legacy_sections_run": checked.get("legacy_sections", []),
    })
    # Contract keys: ensure all original keys exist and case_id preserved verbatim.
    result["case_id"] = case_id
    ckeys = FP.contract_keys(spec)
    result["summary"] = FP.build_summary(result, ckeys)
    SR.contract(spec, result)
    result["summary"] = FP.build_summary(result, ckeys)
    result["summary"]["contract_fields"]["null"] = [k for k in ckeys if k in result and result[k] is None]
    result["summary"]["contract_fields"]["missing"] = [k for k in ckeys if k not in result]

    front = ["summary", "case_id", "status", "overall_assessment"] + [k for k in ckeys if k in result]
    front += ["audit_report", "evidence_and_boundaries", "result_status", "facet_coverage",
              "checklist_coverage", "method_dimensions", "statistical_recalculations", "findings",
              "sources", "checked", "severity_counts", "review_process_severity_counts",
              "schema_version", "limits", "review_receipt"]
    ordered = {}
    for k in front:
        if k in result and k not in ordered:
            ordered[k] = result[k]
    for k, v in result.items():
        if k not in ordered and not k.startswith("_"):
            ordered[k] = v

    # Limit list cleanup (deduplicate preserving order).
    seen_l, clean_limits = set(), []
    for x in result.get("limits") or []:
        s = str(x)
        if s not in seen_l:
            seen_l.add(s)
            clean_limits.append(s)
    ordered["limits"] = clean_limits

    work_info = _write_work_files(work, full_text, cands, excerpts_full, raw_pending_cands, verdicts_in, frows)
    werr = SR.write(out, ordered)
    if werr:
        print(json.dumps({"status": "undetermined", "error": werr, "case_id": case_id}, ensure_ascii=False))
        return 0

    summary = ordered["summary"]
    contract_null = [k for k in ckeys if ordered.get(k) is None]
    stdout_obj = {
        "status": ordered["status"], "grade": ordered["overall_assessment"]["grade"], "case_id": case_id,
        "headline_zh": summary.get("headline_zh"),
        "severity_counts": ordered["severity_counts"],
        "type_counts": summary.get("type_counts"),
        "facet_counts": summary.get("facet_counts"),
        "pending_review_items": len(all_pending),
        "dismissed_candidates": len(dismissed),
        "scan_candidates": {"total": len(raw_pending_cands), "unconfirmed": len(scan_pending_items)},
        "unknown_candidate_ids": unknown_cids,
        "unrecognised_candidate_verdicts": bad_verdicts,
        "contract_null_fields": contract_null,
        "review_overlay_used": review_source,
        "manuscript_chars": len(full_text),
        "materials_missing": len(mat_missing_all),
        "limits_count": len(clean_limits),
        "wrote": str(out / "result.json"),
        "report": str(out / "review_report.md"),
        "work_files": work_info,
        "next_step": ("稿件判断如需补充：阅读 candidates_file（含 C 编号候选与原句）与 manuscript_txt（带一致行号全文），"
                      "将每行一个 JSON 的 facet/candidate/finding/check/contract 记录写入 review.jsonl"
                      "（默认位置为 --work 目录下 review.jsonl，或用 --review 指定），再重跑同一条命令即可。"),
    }
    print(json.dumps(stdout_obj, ensure_ascii=False))
    return 0


def _write_work_files(work, full_text, cands, excerpts_full, raw_pending_cands, verdicts_in=None, frows=None):
    if work is None:
        return {}
    paths = {}
    try:
        p = Path(work) / "manuscript.txt"
        p.write_text(full_text or "", encoding="utf-8")
        paths["manuscript_txt"] = str(p)
    except OSError:
        pass
    try:
        verdicts_in = verdicts_in or {}
        norm_v = {norm_cid(k): v for k, v in verdicts_in.items()}
        tri = []
        for c in raw_pending_cands:
            rec = {k: v for k, v in c.items()}
            v = norm_v.get(norm_cid(c["id"]))
            rec["triage_status"] = ("dismissed" if v and str(v.get("verdict", "")).lower() in DISMISS_VERDICTS
                                    else "confirmed" if v and str(v.get("verdict", "")).lower() in CONFIRM_VERDICTS
                                    else "pending")
            tri.append(rec)
        p2 = Path(work) / "scan_candidates.json"
        p2.write_text(json.dumps({
            "note": "确定性文本扫描候选（非自动判定的缺陷）。确认用 {\"kind\":\"candidate\",\"id\":\"C01\",\"verdict\":\"confirm\"}，排除用 verdict=\"dismiss\"；也可直接写 finding 或 facet 记录。",
            "summary": {"sentences": cands.get("sentences", 0), "sections": len(cands.get("sections") or []),
                        "pending_candidates": len(tri), "assertions": len(cands.get("assertions") or []),
                        "norm_statements": cands.get("norm_statements")},
            "sections": cands.get("sections", [])[:80],
            "candidates": tri,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        paths["candidates_file"] = str(p2)
    except OSError:
        pass
    try:
        compact_ex = {}
        for fid, rows in (excerpts_full or {}).items():
            compact_ex[fid] = [{"line": r.get("line"), "section": r.get("section"), "quote": r.get("quote")} for r in (rows or [])[:12]]
        p3 = Path(work) / "facet_excerpts.json"
        p3.write_text(json.dumps(compact_ex, ensure_ascii=False, indent=2), encoding="utf-8")
        paths["facet_excerpts_file"] = str(p3)
    except OSError:
        pass
    return paths


def main_case(args, unknown=None):
    try:
        return run_case(args, unknown)
    except Exception as exc:
        # Last-resort guard: never expose a traceback, always leave honest result.json.
        out = Path(getattr(args, "out", None) or "out_stats")
        spec = {"case_id": None, "output_contract": {}}
        try:
            raw = Path(args.case).read_text(encoding="utf-8-sig")
            m = re.search(r'"case_id"\s*:\s*"([^"]+)"', raw)
            if m:
                spec["case_id"] = m.group(1)
        except Exception:
            pass
        msg = f"快速路径未预期异常，已写出诚实的部分结果: {type(exc).__name__}: {exc}"
        result = SR.refusal(spec, msg, [msg])
        result["overall_assessment"]["grade"] = "undetermined_partial_on_error"
        result["evidence_and_boundaries"]["boundaries"]["execution_failures"] = [msg]
        result["summary"] = FP.build_summary(result, [])
        try:
            SR.write(out, result)
            print(json.dumps({"status": "undetermined", "error": msg, "wrote": str(out / "result.json")},
                             ensure_ascii=False))
        except Exception:
            pass
        return 0
