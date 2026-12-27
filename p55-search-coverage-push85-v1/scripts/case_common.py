"""Deterministic Harbor case I/O shared by this package's specialist CLI.

Only caller-supplied local JSON/JSONL/CSV/TXT/MD/XML/PDF materials are read.  This
module never fetches network content, invents a timestamp or treats a translation
as an original quotation.  All offsets refer to the exact retained source field.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import re
import subprocess
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = {".txt", ".md"}
PATH_KEYS = {
    "documents_path", "corpus_path", "records_path", "candidates_path",
    "reference_set_path", "references_path", "known_relevant_path", "qrels_path",
    "protocol_path", "materials_path", "path", "file_path",
}
BULKY = {
    "case_id", "output_contract", "output_contract_fields", "spec", "task",
    "documents", "studies", "corpus", "records", "candidates", "results",
    "reference_set", "references", "known_relevant", "known_relevant_set",
    "qrels", "documents_path", "reference_set_path", "records_path",
    "materials", "files", "attachments", "search_history", "iterations",
    "queries", "text", "full_text", "fullText", "body", "content", "abstract",
    "title", "concepts", "term_table", "terminology", "protocol",
    "screening_protocol", "criteria", "inclusion_criteria", "exclusion_criteria",
    "reviewer_decisions", "annotations", "adjudications", "screening_decisions",
    "input", "inputs", "data", "workflow", "payload", "reference_graph",
}

LATIN_RE = re.compile(r"[^\W_][\w'’._-]*", re.UNICODE)
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
TAG_RE = re.compile(r"<[^>]+>")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s<>\"')\]},;]+", re.IGNORECASE)
STOP = {
    "the", "and", "for", "with", "from", "this", "that", "study", "research",
    "using", "were", "was", "are", "our", "their", "between", "into", "among",
    "doi", "http", "https", "abstract", "introduction", "methods", "results",
    "jats", "jats1", "p", "sec", "sup", "sub", "italic", "bold", "html", "xml",
}

# Europe PMC internal record-origin codes (field "source" on resultList.result items).
EPMC_SOURCE_CODES = {"med", "pmc", "ppr", "ppp", "cba", "ctx", "eth", "pat", "agr", "cit", "nbk"}


class MaterialError(Exception):
    """Expected caller/material failure with a stable rule and process exit."""

    def __init__(self, rule: str, message: str, exit_code: int = 5):
        super().__init__(message)
        self.rule = rule
        self.exit_code = exit_code


def as_text(value: Any) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value)


def first(raw: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = raw.get(key)
        if value not in (None, "", []):
            return value
    return None


def parse_bool_flag(value: Any) -> bool:
    """Interpret Crossref/EuropePMC/local boolean flags without bool('N')==True."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = as_text(value).strip().casefold()
    return text in {"y", "yes", "true", "1", "retracted", "is_retracted", "是", "已撤稿"}


def strip_markup(text: str) -> str:
    return TAG_RE.sub(" ", as_text(text))


def normalize_doi(value: Any) -> str:
    text = as_text(value).strip()
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", text, flags=re.I)
    text = text.strip().strip("<>").strip()
    text = text.rstrip(" ;,.]")
    while text.endswith(")") and text.count("(") < text.count(")"):
        text = text[:-1]
    return text.lower()


def looks_like_doi(value: Any) -> bool:
    text = normalize_doi(value)
    return bool(re.match(r"^10\.\d{4,9}/\S+$", text))


def normalize_pmid(value: Any) -> str:
    text = as_text(value).strip()
    text = re.sub(r"^(?:https?://pubmed\.ncbi\.nlm\.nih\.gov/|pmid\s*:\s*)", "", text, flags=re.I)
    match = re.search(r"\d{5,10}", text)
    return match.group(0) if match else ""


def extract_doi_from_text(text: str) -> str:
    match = DOI_RE.search(text[:40000] or "")
    return normalize_doi(match.group(0)) if match else ""


def author_surname(value: Any) -> str:
    """Normalized first-author surname key for corroboration (handles 'Family, G' and 'Family G')."""
    raw_val = value
    if isinstance(raw_val, list):
        raw_val = raw_val[0] if raw_val else ""
    if isinstance(raw_val, dict):
        fam = first(raw_val, "family", "lastName", "last_name", "surname", "literal", "name")
        return normalize_author(fam)
    text = unicodedata.normalize("NFKC", as_text(value)).strip()
    if not text:
        return ""
    text = re.sub(r"\b(?:et al|and others)\b\.?", "", text, flags=re.I).strip()
    cjk = CJK_RE.search(text)
    if cjk and not re.search(r"[A-Za-z]", text[:cjk.start() + 1]):
        return re.sub(r"\s+", "", text.split(",")[0])[:12]
    if "," in text:
        head = text.split(",", 1)[0]
        tokens = re.findall(r"[^\W\d_]+", head, flags=re.UNICODE)
        return "".join(tokens).casefold()
    parts = text.replace(";", " ").split()
    first_part = parts[0] if parts else text
    if len(first_part.rstrip(".")) <= 2 and len(parts) > 1 and len(parts[-1]) > 2:
        first_part = parts[-1]
    tokens = re.findall(r"[^\W\d_]+", first_part, flags=re.UNICODE)
    return "".join(tokens).casefold()


def contract_fields(contract: Any) -> tuple[list[str], list[str]]:
    """Support string, mapping, string-list and field/name/key object-list contracts."""
    warnings: list[str] = []
    if contract is None:
        return [], warnings
    if isinstance(contract, str):
        return ([contract] if contract.strip() else []), warnings
    if isinstance(contract, dict):
        return [str(k) for k in contract if str(k).strip()], warnings
    if isinstance(contract, list):
        names: list[str] = []
        for i, item in enumerate(contract):
            if isinstance(item, str):
                if item.strip():
                    names.append(item)
                else:
                    warnings.append(f"output_contract entry {i} is empty string and ignored")
            elif isinstance(item, dict):
                name = item.get("field", item.get("name", item.get("key", item.get("id"))))
                if name is None or not str(name).strip():
                    warnings.append(f"output_contract entry {i} has no field/name/key")
                else:
                    names.append(str(name))
            else:
                warnings.append(f"output_contract entry {i} has unsupported type {type(item).__name__}")
        return list(dict.fromkeys(names)), warnings
    warnings.append(f"output_contract has unsupported type {type(contract).__name__}")
    return [], warnings


def _subfield_names(spec: Any) -> list[str]:
    if isinstance(spec, list):
        out = []
        for item in spec:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                n = first(item, "field", "name", "key")
                if n is not None:
                    out.append(str(n))
        return out
    if isinstance(spec, dict):
        for k in ("fields", "required_fields", "keys", "properties"):
            if k in spec and isinstance(spec[k], (list, dict)):
                if k == "properties":
                    return [str(pk) for pk in spec[k] if str(pk).strip()]
                return _subfield_names(spec[k])
        return []
    return []


def complete_contract(result: dict[str, Any], case: dict[str, Any],
                      prefix: str, aliases: dict[str, Any] | None = None) -> dict[str, Any]:
    """Engine values win; aliases next; caller scalar values then; absence is null+limit.

    Idempotent: safe to call more than once after final status is set.
    """
    if not isinstance(case, dict):
        return result
    case_id = case.get("case_id")
    if case_id in (None, ""):
        for container in (case.get("input"), case.get("spec"), case.get("task"), case.get("metadata")):
            if isinstance(container, dict) and container.get("case_id") not in (None, ""):
                case_id = container["case_id"]
                break
    if case_id not in (None, "") or result.get("case_id") is None:
        result["case_id"] = case_id
    result.setdefault("limits", [])
    contract = case.get("output_contract")
    if contract is None and isinstance(case.get("spec"), dict):
        contract = case["spec"].get("output_contract")
    fields, warnings = contract_fields(contract)
    for note in warnings:
        if note not in result["limits"]:
            result["limits"].append(note)
    if contract is not None:
        result["output_contract"] = copy.deepcopy(contract)
    result["output_contract_fields"] = fields
    aliases = aliases or {}
    raw_contract_map = contract if isinstance(contract, dict) else {}
    for name in fields:
        if name in {"output_contract", "output_contract_fields"}:
            continue
        value = result.get(name, None)
        if name not in result or value is None:
            resolved = None
            has_resolved = False
            if name in aliases and aliases[name] is not None:
                resolved = copy.deepcopy(aliases[name])
                has_resolved = True
            elif name in case and name not in BULKY and case[name] is not None:
                resolved = copy.deepcopy(case[name])
                has_resolved = True
            if has_resolved:
                result[name] = resolved
                value = resolved
            else:
                result[name] = None
                value = None
                note = f"output_contract field '{name}' remains null: not derivable from supplied evidence"
                if note not in result["limits"]:
                    result["limits"].append(note)
                findings = result.setdefault("findings", [])
                if not any(f.get("rule") == f"{prefix}.contract_field_missing" and f.get("field") == name
                           for f in findings if isinstance(f, dict)):
                    findings.append({
                        "rule": f"{prefix}.contract_field_missing", "severity": "medium", "field": name,
                        "finding_type": "insufficient_evidence", "finding_type_zh": "证据不足",
                    })
                if result.get("status") == "clean":
                    result["status"] = "review"
        sub_spec = raw_contract_map.get(name) if isinstance(raw_contract_map, dict) else None
        sub_names = _subfield_names(sub_spec) if sub_spec is not None else []
        if sub_names and isinstance(value, dict):
            for sub in sub_names:
                if sub not in value:
                    value[sub] = None
    return result


def write_json(path: Path, value: Any) -> None:
    """Atomically replace JSON without changing the successful output format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows))


def status_block(status: str, completed: list[Any], unfinished: list[Any], empty: list[Any],
                 conflicts: list[Any], access: list[Any], uncertainty: list[Any]) -> dict[str, Any]:
    return {"运行状态": status, "已完成": completed, "未完成": unfinished,
            "空结果": empty, "冲突": conflicts, "权限或接口异常": access,
            "不确定性": uncertainty}


def refusal_result(case: Any, rule: str, message: str, prefix: str, schema: str) -> dict[str, Any]:
    result = {
        "schema_version": schema, "status": "undetermined",
        "refusal": {"rule": rule, "message": str(message)[:1000]},
        "summary": {
            "结论概述": f"覆盖分析未能完成：{rule}。{str(message)[:240]}",
            "运行状态": "undetermined", "覆盖状态": "undetermined",
            "reference_total": 0, "covered_references": 0, "known_set_recall": None,
        },
        "findings": [{"rule": rule, "severity": "high", "message": str(message)[:1000],
                      "finding_type": "insufficient_evidence", "finding_type_zh": "证据不足"}],
        "uncertainty": ["No specialist search workflow was completed."], "limits": [str(message)[:1000]],
    }
    result["检索结果"] = {"候选文献": [], "排序/筛选结果": [], "元数据": [], "来源定位": [],
                          "覆盖率": None, "遗漏说明": [], "说明": str(message)[:500]}
    result["证据记录"] = {"参考集冻结": None, "逐条命中与证据": [], "查询字段来源": [],
                          "复算入口": None, "核验方法": "未完成分析，无覆盖率可复算。"}
    result["状态说明"] = status_block("undetermined", [], ["coverage_analysis"], ["检索结果"],
                                      [], [], result["uncertainty"] + [str(message)[:300]])
    result["运行状态"] = "undetermined"
    if isinstance(case, dict):
        return complete_contract(result, case, prefix)
    result["case_id"] = None
    return result


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def merged_spec(case: dict[str, Any]) -> dict[str, Any]:
    nested = case.get("spec") if isinstance(case.get("spec"), dict) else {}
    spec = dict(nested)
    for key, value in case.items():
        if key not in {"case_id", "output_contract", "spec"}:
            spec[key] = value
    return spec


def normalize_title(value: Any) -> str:
    text = strip_markup(as_text(value))
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\W_]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def normalize_author(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        family = first(value, "family", "lastName", "last_name", "surname")
        given = first(value, "given", "firstName", "first_name")
        literal = first(value, "literal", "name")
        value = family or literal or given or ""
    text = unicodedata.normalize("NFKC", as_text(value)).casefold()
    text = re.sub(r"\b(?:et al|and others)\b\.?", "", text)
    return re.sub(r"[^\w]+", "", text, flags=re.UNICODE)


def publication_year(raw: dict[str, Any]) -> str:
    value = first(raw, "year", "pubYear", "publication_year", "published", "publication_date",
                  "published-print", "published-online", "publishedPrint", "publishedOnline",
                  "firstPublicationDate", "issued", "created", "date")
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        parts = value.get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            value = parts[0][0]
        else:
            value = first(value, "date", "year", "dateTime")
    match = re.search(r"(?:18|19|20|21)\d{2}", as_text(value))
    return match.group(0) if match else ""


def authors_value(raw: dict[str, Any]) -> Any:
    value = first(raw, "authors", "author", "authorString", "creator", "creators")
    if isinstance(value, dict):
        return value.get("name") or value
    return value


def _unwrap_crossref_or_epmc(payload: dict[str, Any]) -> list | None:
    message = payload.get("message")
    if isinstance(message, dict):
        if isinstance(message.get("items"), list):
            return message["items"]
        if any(k in message for k in ("title", "DOI", "abstract", "author")):
            return [message]
    rl = payload.get("resultList")
    if isinstance(rl, dict):
        for key in ("result", "reference"):
            if isinstance(rl.get(key), list):
                return rl[key]
    hits = payload.get("hits")
    if isinstance(hits, dict) and isinstance(hits.get("hits"), list):
        return [h.get("_source", h) if isinstance(h, dict) else h for h in hits["hits"]]
    return None


def records_from_payload(payload: Any, path: str = "inline") -> list[Any]:
    """Extract scientific records without converting a response envelope into prose."""
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        raise MaterialError("search.material_shape", f"{path} is neither a record list nor a response object")
    unwrapped = _unwrap_crossref_or_epmc(payload)
    if unwrapped is not None:
        return unwrapped
    for key in ("documents", "studies", "corpus", "records", "candidates", "references",
                "reference_set", "known_relevant", "items", "results", "rows", "views",
                "search_results", "retrieved", "retrieved_records", "data"):
        val = payload.get(key)
        if isinstance(val, list):
            return val
        if key == "data" and isinstance(val, dict):
            for sub in ("items", "results", "records", "documents", "candidates"):
                if isinstance(val.get(sub), list):
                    return val[sub]
    ref_list = payload.get("referenceList")
    if isinstance(ref_list, dict) and isinstance(ref_list.get("reference"), list):
        return ref_list["reference"]
    if any(k in payload for k in ("id", "doc_id", "pmid", "PMID", "doi", "DOI", "title", "article-title",
                                  "abstract", "abstractText", "text", "full_text", "fullText",
                                  "body", "sections", "authorString", "inclusion_reason")):
        return [payload]
    raise MaterialError("search.material_shape", f"{path} contains no recognizable scientific records")


def resolve_path(text: str, case_dir: Path) -> Path:
    path = Path(text)
    if path.is_absolute():
        return path
    for base in (case_dir, Path("/input"), Path("/app/input"), Path.cwd()):
        candidate = base / path
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return case_dir / path


def read_pdf_pages(path: Path, max_pages: int = 40) -> dict[str, Any]:
    """Best-effort local PDF text extraction with page numbers; never raises.

    Order: PyMuPDF (fitz) -> pypdf -> pdftotext CLI.  Scanned PDFs with no text layer
    return ok=False and needs_ocr=True instead of fabricated text.
    """
    pages: list[dict[str, Any]] = []
    errors: list[str] = []
    total_pages = None
    fitz_mod = None
    try:
        import pymupdf as fitz_mod  # type: ignore
    except ImportError:
        try:
            import fitz as fitz_mod  # type: ignore
        except ImportError:
            fitz_mod = None
    if fitz_mod is not None:
        try:
            with fitz_mod.open(str(path)) as doc:
                total_pages = len(doc)
                for i in range(min(total_pages, max_pages)):
                    try:
                        pages.append({"page": i + 1, "text": doc[i].get_text("text") or ""})
                    except Exception as exc:  # pragma: no cover - defensive per-page guard
                        errors.append(f"page {i + 1}: {type(exc).__name__}")
                        pages.append({"page": i + 1, "text": ""})
        except Exception as exc:
            errors.append(f"fitz open: {type(exc).__name__}")
    else:
        errors.append("PyMuPDF not installed")

    text_len = sum(len(p["text"].strip()) for p in pages)
    if text_len < 40:
        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(str(path))
            total_pages = len(reader.pages) if total_pages is None else total_pages
            alt = []
            for i in range(min(len(reader.pages), max_pages)):
                try:
                    alt.append({"page": i + 1, "text": reader.pages[i].extract_text() or ""})
                except Exception:
                    alt.append({"page": i + 1, "text": ""})
            if sum(len(p["text"].strip()) for p in alt) > text_len:
                pages = alt
                text_len = sum(len(p["text"].strip()) for p in pages)
        except Exception as exc:
            errors.append(f"pypdf: {type(exc).__name__}")

    if text_len < 40:
        import shutil
        exe = shutil.which("pdftotext")
        if exe:
            try:
                proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True,
                                      text=True, timeout=20, encoding="utf-8", errors="replace")
                if proc.returncode == 0 and proc.stdout.strip():
                    raw_pages = proc.stdout.split("\f")
                    pages = [{"page": i + 1, "text": t} for i, t in enumerate(raw_pages) if t.strip()][:max_pages]
                    text_len = sum(len(p["text"].strip()) for p in pages)
                    if total_pages is None:
                        total_pages = len(pages)
            except Exception as exc:
                errors.append(f"pdftotext: {type(exc).__name__}")

    full_text = "\n".join(p["text"] for p in pages)
    if text_len < 40:
        return {"ok": False, "needs_ocr": True, "text": "", "pages": [],
                "page_count": total_pages, "reason": "pdf_no_extractable_text_layer",
                "errors": errors}
    first_line = ""
    for p in pages[:2]:
        for line in p["text"].splitlines():
            s = line.strip()
            if len(s) >= 8 and not s.lower().startswith(("doi", "http", "arxiv")):
                first_line = s[:240]
                break
        if first_line:
            break
    doi = extract_doi_from_text("\n".join(p["text"] for p in pages[:3]))
    return {"ok": True, "needs_ocr": False, "text": full_text, "pages": pages,
            "page_count": total_pages, "text_chars": len(full_text),
            "doi": doi, "first_line": first_line, "errors": errors,
            "truncated_pages": bool(total_pages and total_pages > max_pages)}


def _xml_records(path: Path) -> list[dict[str, Any]]:
    root = ET.parse(str(path)).getroot()
    out = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag not in {"article", "pubmedarticle", "doc", "record"}:
            continue
        row: dict[str, Any] = {"id": f"{path.stem}-{len(out) + 1}"}
        for child in elem.iter():
            ctag = child.tag.split("}")[-1].lower()
            txt = "".join(child.itertext()).strip()
            if ctag == "article-title" and not row.get("title"):
                row["title"] = txt
            elif ctag in {"article-id", "id"}:
                pid_type = (child.attrib.get("pub-id-type") or "").lower()
                if pid_type == "doi" or txt.lower().startswith("10."):
                    row.setdefault("doi", txt)
                elif pid_type == "pmid":
                    row.setdefault("pmid", txt)
            elif ctag == "doi" and not row.get("doi"):
                row["doi"] = txt
            elif ctag in {"abstract", "abstracttext"}:
                t = "".join(child.itertext()).strip()
                if t:
                    row["abstract"] = (row.get("abstract", "") + " " + t).strip()
            elif ctag in {"year", "pubdate"} and not row.get("year"):
                m = re.search(r"(?:18|19|20|21)\d{2}", "".join(child.itertext()))
                if m:
                    row["year"] = m.group(0)
        if len(row) > 1:
            out.append(row)
    return out


def read_material(path: Path) -> Any:
    if not path.is_file():
        raise MaterialError("search.material_missing", f"declared material does not exist: {path}")
    suffix = path.suffix.lower()
    try:
        if suffix == ".jsonl":
            rows = []
            for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
                if line.strip():
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError as exc:
                        raise MaterialError("search.material_unreadable",
                                            f"{path} line {line_no} invalid JSON: {exc}") from exc
            return rows
        if suffix == ".json":
            return json.loads(path.read_text(encoding="utf-8-sig"))
        if suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                return list(csv.DictReader(handle))
        if suffix in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            doi = extract_doi_from_text(text)
            row = {"id": path.stem, "text": text, "source": str(path), "source_scope": "provided_text"}
            if doi:
                row["doi"] = doi
            return [row]
        if suffix == ".xml":
            return _xml_records(path)
        if suffix == ".pdf":
            info = read_pdf_pages(path)
            if not info["ok"]:
                raise MaterialError("search.pdf_no_text_layer",
                                    f"PDF has no extractable text layer (needs OCR): {path}")
            row = {
                "id": path.stem, "title": info["first_line"] or path.stem,
                "pages": info["pages"], "source": str(path),
                "source_scope": "provided_pdf_text",
            }
            if info.get("doi"):
                row["doi"] = info["doi"]
            return [row]
    except MaterialError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, csv.Error, ET.ParseError) as exc:
        raise MaterialError("search.material_unreadable", f"cannot read {path}: {exc}") from exc
    raise MaterialError("search.material_unsupported",
                        f"unsupported material type {path.suffix}")


def load_value(spec: dict[str, Any], keys: tuple[str, ...], case_dir: Path) -> tuple[Any, str | None]:
    """Load the first declared value, accepting either inline payload or explicit *_path."""
    for key in keys:
        if key in spec and spec[key] not in (None, ""):
            return spec[key], None
        path_key = key + "_path"
        if path_key in spec and isinstance(spec[path_key], str):
            path = resolve_path(spec[path_key], case_dir)
            return read_material(path), str(path)
    return None, None


def load_document_records(spec: dict[str, Any], case_dir: Path,
                          keys: tuple[str, ...] = ("documents", "studies", "corpus", "records", "candidates")) -> tuple[list[Any], list[str]]:
    value, source = load_value(spec, keys, case_dir)
    if value is None:
        materials = first(spec, "materials", "files", "attachments")
        raw_rows: list[Any] = []
        sources: list[str] = []
        if isinstance(materials, str):
            materials = [materials]
        if isinstance(materials, list):
            for item in materials:
                path_text = item if isinstance(item, str) else first(item, "path", "file_path", "filename") if isinstance(item, dict) else None
                if not path_text or re.match(r"^https?://", str(path_text)):
                    continue
                path = resolve_path(str(path_text), case_dir)
                rows = records_from_payload(read_material(path), str(path))
                raw_rows.extend(rows)
                sources.extend([str(path)] * len(rows))
        if raw_rows:
            return raw_rows, sources
        return [], []
    if source is not None:
        rows = records_from_payload(value, source)
        return rows, [source] * len(rows)
    rows = records_from_payload(value)
    return rows, ["inline"] * len(rows)


def field_unit(value: Any, field: str, doc_id: str, index: int) -> dict[str, Any] | None:
    text = as_text(value)
    if not text.strip():
        return None
    return {"unit": index, "field": field, "document_id": doc_id, "text": text}


def _retraction_flag(raw: dict[str, Any]) -> bool:
    if parse_bool_flag(first(raw, "retracted", "isRetracted", "is_retracted")):
        return True
    pub_types = []
    for key in ("pubTypeList", "publication_types", "pubtype", "pubTypes"):
        v = raw.get(key)
        if isinstance(v, dict):
            v = v.get("pubType") or v.get("types") or []
        if isinstance(v, list):
            pub_types.extend(as_text(x).casefold() for x in v)
        elif v:
            pub_types.append(as_text(v).casefold())
    if any("retracted publication" in t and "retraction of publication" not in t for t in pub_types):
        return True
    upd = raw.get("update-to") or raw.get("update_to")
    if isinstance(upd, list):
        for u in upd:
            if isinstance(u, dict) and "retract" in as_text(u.get("type")).lower():
                return True
    return False


def normalize_document(raw: Any, index: int, source_path: str = "inline") -> dict[str, Any]:
    """Normalize common Crossref/EuropePMC/local shapes while retaining source fields."""
    if isinstance(raw, str):
        if looks_like_doi(raw):
            raw = {"id": raw, "doi": normalize_doi(raw)}
        elif raw.strip().upper().startswith("PMID"):
            raw = {"id": raw, "pmid": normalize_pmid(raw)}
        else:
            raw = {"id": raw}
    if not isinstance(raw, dict):
        raise MaterialError("search.document_invalid", f"record {index} is {type(raw).__name__}, not object/string")
    original = raw
    if isinstance(raw.get("message"), dict) and any(k in raw["message"] for k in ("title", "DOI", "abstract")):
        raw = dict(raw["message"])
        if not raw.get("source") and isinstance(original.get("source"), str):
            raw["source"] = original["source"]
    doi = normalize_doi(first(original, "doi", "DOI") or first(raw, "doi", "DOI"))
    explicit_id_raw = first(original, "id", "doc_id", "uid", "record_id") or first(raw, "id", "doc_id", "uid")
    pmid = normalize_pmid(first(raw, "pmid", "PMID"))
    if not pmid and isinstance(explicit_id_raw, str) and explicit_id_raw.upper().startswith("PMID"):
        pmid = normalize_pmid(explicit_id_raw)
    if not pmid and str(raw.get("source", "")).upper() in {"MED", "MEDLINE"}:
        cand_id = as_text(explicit_id_raw).strip()
        if cand_id.isdigit():
            pmid = cand_id
    raw_ids = first(original, "identifiers", "ids", "external_ids") or first(raw, "identifiers", "ids")
    if isinstance(raw_ids, dict):
        if not doi:
            doi = normalize_doi(first(raw_ids, "doi", "DOI"))
        if not pmid:
            pmid = normalize_pmid(first(raw_ids, "pmid", "PMID"))
    if not doi and isinstance(explicit_id_raw, str) and looks_like_doi(explicit_id_raw):
        doi = normalize_doi(explicit_id_raw)
    doc_id = as_text(explicit_id_raw).strip() or doi or pmid or f"doc-{index + 1:03d}"
    title_value = first(raw, "title", "article-title", "articleTitle", "Title")
    if isinstance(title_value, list):
        parts = [as_text(x).strip() for x in title_value if as_text(x).strip()]
        title_value = ": ".join(parts)
    title = as_text(title_value).strip()
    author = authors_value(raw)
    first_author = normalize_author(author)
    surname = author_surname(author)
    year = publication_year(raw)
    raw_source_val = first(original, "source_name", "database") or first(original, "source")
    raw_source = as_text(raw_source_val).strip()
    is_epmc_item = ("pmid" in raw or "authorString" in raw or "pubYear" in raw) and (
        raw_source.casefold() in EPMC_SOURCE_CODES or "resultType" in raw or "isOpenAccess" in raw)
    if not raw_source or raw_source.casefold() in EPMC_SOURCE_CODES:
        if raw_source.casefold() in EPMC_SOURCE_CODES or is_epmc_item:
            source_name = "Europe PMC"
        elif "reference-count" in raw or "is-referenced-by-count" in raw or raw.get("message-version") or ("DOI" in raw and ("type" in raw or "issued" in raw or "container-title" in raw)):
            source_name = "Crossref"
        else:
            source_name = raw_source
    else:
        source_name = raw_source
    version = first(original, "version", "source_version", "version_kind", "publication_status") or first(raw, "version", "source_version", "version_kind", "publication_status")
    language = first(original, "language", "lang", "body_language", "content_language") or first(raw, "language", "lang", "body_language", "content_language")
    work_id = as_text(first(original, "work_id", "study_id", "cluster_id", "workId", "openalex_id") or first(raw, "work_id", "study_id", "cluster_id", "workId")).strip()
    relation = first(original, "relation", "relation_type", "version_of", "translation_of", "trans_of") or first(raw, "relation_type", "version_of", "translation_of", "trans_of")
    identifiers = {doc_id, doi, pmid}
    aliases = first(original, "identifiers", "aliases", "alternate_ids") or first(raw, "identifiers", "aliases", "alternate_ids")
    if isinstance(aliases, str):
        identifiers.add(aliases)
    elif isinstance(aliases, list):
        identifiers.update(as_text(x) for x in aliases if as_text(x).strip())
    elif isinstance(aliases, dict):
        identifiers.update(as_text(x) for x in aliases.values() if as_text(x).strip())
    identifiers = {x for x in identifiers if x and x.strip()}

    units: list[dict[str, Any]] = []
    for field in ("id", "doc_id", "doi", "DOI", "pmid", "PMID", "title", "article-title", "articleTitle",
                  "authorString", "journal", "journalTitle", "container-title", "source", "database",
                  "language", "lang", "body_language", "content_language", "version", "version_kind",
                  "work_id", "study_id"):
        value = raw.get(field)
        values = value if isinstance(value, list) else [value]
        for j, item in enumerate(values):
            if isinstance(item, (dict, list)):
                continue
            unit = field_unit(item, field + (f"[{j}]" if isinstance(value, list) else ""), doc_id, len(units))
            if unit:
                units.append(unit)
    if author and not any(u["field"].startswith("author") for u in units):
        unit = field_unit(as_text(author) if isinstance(author, str) else surname, "author", doc_id, len(units))
        if unit:
            units.append(unit)
    if isinstance(author, list) and author and isinstance(author[0], dict):
        fams = [as_text(a.get("family")) for a in author if isinstance(a, dict) and a.get("family")]
        if fams:
            unit = field_unit(", ".join(fams), "author.family", doc_id, len(units))
            if unit:
                units.append(unit)
    full_text_available = False
    for key in ("full_text", "fullText", "full_text_xml", "body", "content"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            unit = field_unit(value, key, doc_id, len(units))
            if unit:
                units.append(unit)
            full_text_available = True
    abstract = first(raw, "abstract", "abstractText", "summary")
    if isinstance(abstract, list):
        abstract = "\n".join(as_text(x) for x in abstract if as_text(x))
    unit = field_unit(abstract, "abstract", doc_id, len(units))
    if unit:
        units.append(unit)
    unit = field_unit(raw.get("text"), "text", doc_id, len(units))
    if unit:
        units.append(unit)
    sections = raw.get("sections")
    if isinstance(sections, dict):
        sections = [{"title": k, "text": v} for k, v in sections.items()]
    if isinstance(sections, list):
        for j, sec in enumerate(sections):
            if isinstance(sec, str):
                unit = field_unit(sec, f"sections[{j}]", doc_id, len(units))
                if unit:
                    units.append(unit)
                    full_text_available = True
            elif isinstance(sec, dict):
                text = first(sec, "text", "content", "body")
                if isinstance(text, list):
                    for k, part in enumerate(text):
                        value = first(part, "text", "content") if isinstance(part, dict) else part
                        unit = field_unit(value, f"sections[{j}].paragraphs[{k}]", doc_id, len(units))
                        if unit:
                            units.append(unit)
                            full_text_available = True
                else:
                    unit = field_unit(text, f"sections[{j}].text", doc_id, len(units))
                    if unit:
                        units.append(unit)
                        full_text_available = True
    for field in ("paragraphs", "pages"):
        rows = raw.get(field)
        if isinstance(rows, list):
            for j, row in enumerate(rows):
                value = first(row, "text", "content") if isinstance(row, dict) else row
                unit = field_unit(value, f"{field}[{j}].text", doc_id, len(units))
                if unit:
                    if isinstance(row, dict):
                        for meta in ("page", "page_number", "section", "paragraph"):
                            if meta in row:
                                unit[meta] = row[meta]
                    units.append(unit)
                    full_text_available = True
    units = [u for u in units if u]
    if not units:
        raise MaterialError("search.document_no_text", f"record '{doc_id}' has no usable identifier, title or text")
    if raw.get("full_text_available") is True:
        full_text_available = True
    scope = as_text(first(raw, "source_scope", "coverage", "availability")).lower()
    abstract_only = bool(raw.get("abstract_only")) or "abstract" in scope or (
        bool(unit) and not full_text_available and not raw.get("text") and not sections and not raw.get("pages"))
    if "full translation" in scope or as_text(version).lower() in {"full_translation", "publisher_full_translation"}:
        full_text_available = True
    text_scope = "full_text" if full_text_available else ("title_abstract" if abstract and title else ("abstract_only" if abstract else ("title_only" if title else "identifier_only")))
    source = {
        "material_path": source_path,
        "name": source_name or None,
        "database": as_text(first(raw, "database", "source_name")).strip() or source_name or None,
        "source_code": as_text(raw.get("source")).strip() if source_name == "Europe PMC" else None,
        "type": as_text(first(raw, "source_type", "type")).strip() or None,
        "url": as_text(first(raw, "url", "URL")).strip() or None,
        "version": as_text(version).strip() or None,
        "license": as_text(first(raw, "license", "licence")).strip() or None,
    }
    text = "\n".join(u["text"] for u in units)
    retracted = _retraction_flag(raw)
    availability = first(original, "availability", "access", "access_level", "accessStatus") or first(raw, "availability", "access", "access_level")
    journal_val = first(raw, "journal", "container-title", "journalTitle")
    if isinstance(journal_val, list):
        journal_val = journal_val[0] if journal_val else ""
    metadata = {
        "title": title or None, "doi": doi or None, "pmid": pmid or None, "year": year or None,
        "first_author": first_author or None, "author_surname": surname or None,
        "authors": (author if isinstance(author, str) else
                    (", ".join(as_text(a.get("family") or a.get("name") or "") for a in author if isinstance(a, dict))
                     if isinstance(author, list) else None)),
        "journal": as_text(journal_val).strip() or None,
        "language": as_text(language).strip() or None,
        "version": as_text(version).strip() or None,
        "retracted": retracted,
        "availability": availability,
        "access": first(raw, "access", "access_level", "isOpenAccess"),
        "text_scope": text_scope,
        "source_code": source["source_code"],
    }
    import_state = first(original, "import_state", "import_status", "local_import_state", "ingest_status",
                         "local_status", "availability_state", "local_state", "ingestion_state")
    imported_flag = first(original, "imported", "is_imported", "indexed_locally", "in_local_snapshot",
                          "available_locally", "locally_imported", "ingested")
    import_batch = first(original, "import_batch", "batch_id", "batch", "snapshot_id", "import_round", "snapshot")
    return {
        "doc_id": doc_id, "work_id": work_id or None, "doi": doi, "pmid": pmid,
        "title": title, "normalized_title": normalize_title(title), "first_author": first_author,
        "author_surname": surname,
        "year": year, "identifiers": sorted(identifiers), "units": units, "text": text,
        "metadata": metadata, "source": source, "relation": relation,
        "retracted": retracted, "availability": availability, "text_scope": text_scope,
        "import_state": import_state, "imported_flag": imported_flag, "import_batch": import_batch,
        "full_text_available": full_text_available, "abstract_only": abstract_only,
        "query_id": first(original, "query_id", "queryId", "search_id"),
        "query": first(original, "query", "search_query"),
        "query_field": first(original, "query_field", "field", "search_field"),
        "retrieval_round": first(original, "retrieval_round", "iteration", "round", "phase"),
        "original": original,
    }


def normalize_documents(raw_docs: list[Any], sources: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    docs: list[dict[str, Any]] = []
    omissions: list[dict[str, Any]] = []
    for i, raw in enumerate(raw_docs):
        source = sources[i] if i < len(sources) else "inline"
        if isinstance(raw, dict) and as_text(raw.get("access")).lower() in {"red", "restricted", "paywalled"} \
                and not first(raw, "title", "DOI", "doi", "id", "doc_id"):
            omissions.append({"index": i, "reason": "access restricted and no matchable metadata", "id": raw.get("id"),
                              "kind": "access_restricted_no_metadata"})
            continue
        try:
            docs.append(normalize_document(raw, i, source))
        except MaterialError as exc:
            omissions.append({"index": i, "reason": str(exc), "rule": exc.rule,
                              "kind": "invalid_record",
                              "id": raw.get("id") if isinstance(raw, dict) else None})
    return docs, omissions


def term_occurrences(text: str, term: str, limit: int = 50) -> list[tuple[int, int]]:
    """Case-insensitive exact phrase matching with Latin word boundaries.

    CJK runs use substring semantics because they have no spaces.  Latin uses
    boundaries so 'cat' cannot match 'catastrophe'.  Offsets come from a regex over
    the ORIGINAL text, not a case-folded/normalized copy whose length may change.
    """
    if not text or not term:
        return []
    phrase = str(term).strip()
    if not phrase:
        return []
    if CJK_RE.search(phrase):
        pattern = re.escape(phrase)
    else:
        pattern = r"(?<![\w])" + re.escape(phrase) + r"(?![\w])"
    out: list[tuple[int, int]] = []
    try:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE | re.UNICODE):
            out.append((match.start(), match.end()))
            if len(out) >= limit:
                break
    except re.error:
        return []
    return out


def evidence_for(doc: dict[str, Any], terms: list[str], limit: int = 12) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    seen = set()
    for unit in doc["units"]:
        for term in terms:
            for start, end in term_occurrences(unit["text"], term):
                key = (unit["unit"], start, end)
                if key in seen:
                    continue
                seen.add(key)
                locator = {"document_id": doc["doc_id"], "unit": unit["unit"],
                           "source_field": unit["field"], "start": start, "end": end}
                for meta in ("page", "page_number", "section", "paragraph"):
                    if meta in unit:
                        locator[meta] = unit[meta]
                evidence.append({
                    "term": term, "quote": unit["text"][start:end], "locator": locator,
                    "text_origin": "supplied_original_field",
                    "source_name": (doc.get("source") or {}).get("name"),
                })
                if len(evidence) >= limit:
                    return evidence
    return evidence


def text_terms(text: str) -> list[str]:
    """Language-neutral lexical features, not a claim of linguistic tokenization."""
    clean = strip_markup(text or "")
    terms = {m.group(0).casefold() for m in LATIN_RE.finditer(clean)}
    for run in CJK_RE.findall(clean):
        if len(run) == 1:
            terms.add(run)
        else:
            terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return sorted(t for t in terms if len(t.strip()) > 0 and t not in STOP)
