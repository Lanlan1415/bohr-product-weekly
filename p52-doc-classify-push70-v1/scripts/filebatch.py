"""Classify an actual file tree and materialise a non-destructive organised copy."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import classify
import land

SCHEMA_VERSION = "doc-filebatch/v2"
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml",
             ".yml", ".ris", ".bib", ".tex", ".log", ".py"}
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.I)


def _xml_text(raw: bytes) -> str:
    root = ET.fromstring(raw)
    return " ".join(el.text for el in root.iter()
                    if el.tag.rsplit("}", 1)[-1] in {"t", "v"} and el.text)


def _ooxml(path: Path) -> tuple[str, dict, str]:
    meta: dict = {}
    chunks: list[str] = []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "docProps/core.xml" in names:
            root = ET.fromstring(zf.read("docProps/core.xml"))
            for el in root.iter():
                key, value = el.tag.rsplit("}", 1)[-1], (el.text or "").strip()
                if value and key in {"title", "creator", "subject", "description"}:
                    meta[{"creator": "author"}.get(key, key)] = value
        suffix = path.suffix.lower()
        if suffix == ".docx":
            targets = ["word/document.xml"] if "word/document.xml" in names else []
        elif suffix == ".pptx":
            targets = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                             key=lambda n: int(re.search(r"\d+", Path(n).stem).group()))
        else:
            targets = sorted(n for n in names if n == "xl/sharedStrings.xml" or
                             re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        chunks = [_xml_text(zf.read(n)) for n in targets]
    return "\n".join(c for c in chunks if c.strip()), meta, "ooxml-xml"


def _pdf(path: Path) -> tuple[str, dict, str]:
    errors = []
    try:
        import fitz  # type: ignore
        try:
            with fitz.open(path) as doc:
                if doc.is_encrypted:
                    raise ValueError("encrypted PDF")
                text = "\f".join(page.get_text("text") for page in doc)
                raw = doc.metadata or {}
            if text.strip():
                return text, {k: str(raw[k]) for k in ("title", "author") if raw.get(k)}, "pymupdf"
            errors.append("pymupdf:no_text_layer")
        except Exception as exc:
            errors.append("pymupdf:" + str(exc)[:120])
    except ImportError:
        errors.append("pymupdf:unavailable")
    try:
        import pypdf  # type: ignore
        try:
            rd = pypdf.PdfReader(str(path))
            if rd.is_encrypted:
                raise ValueError("encrypted PDF")
            text = "\f".join((p.extract_text() or "") for p in rd.pages)
            if text.strip():
                md = rd.metadata or {}
                meta = {}
                if md.get("/Title"):
                    meta["title"] = str(md["/Title"])
                if md.get("/Author"):
                    meta["author"] = str(md["/Author"])
                return text, meta, "pypdf"
            errors.append("pypdf:no_text_layer")
        except Exception as exc:
            errors.append("pypdf:" + str(exc)[:120])
    except ImportError:
        errors.append("pypdf:unavailable")
    exe = shutil.which("pdftotext")
    if exe:
        try:
            proc = subprocess.run([exe, "-layout", "-enc", "UTF-8", str(path), "-"],
                                  capture_output=True, timeout=90)
            text = proc.stdout.decode("utf-8", errors="strict")
            if proc.returncode == 0 and text.strip():
                return text, {}, "pdftotext"
            errors.append("pdftotext:no_text_or_error")
        except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
            errors.append("pdftotext:" + str(exc)[:120])
    else:
        errors.append("pdftotext:unavailable")
    raise ValueError("; ".join(errors))


def extract(path: Path, max_bytes: int = 16 * 1024 * 1024) -> dict:
    try:
        size = path.stat().st_size
        if size > max_bytes:
            return {"status": "skipped_large", "text": "", "meta": {}, "backend": None,
                    "detail": f"file exceeds {max_bytes}-byte extraction budget"}
        if size == 0:
            return {"status": "no_text_layer", "text": "", "meta": {}, "backend": None,
                    "detail": "0-byte file; no content evidence exists"}
        if path.suffix.lower() in TEXT_EXTS:
            raw = path.read_bytes()
            encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            text = raw.decode(encoding)
            return {"status": "extracted", "text": text, "meta": {},
                    "backend": encoding, "detail": ""}
        if path.suffix.lower() == ".pdf":
            text, meta, backend = _pdf(path)
        elif path.suffix.lower() in {".docx", ".pptx", ".xlsx"}:
            text, meta, backend = _ooxml(path)
        else:
            return {"status": "unsupported", "text": "", "meta": {}, "backend": None,
                    "detail": "no declared safe extractor for this suffix"}
        if not text.strip():
            return {"status": "no_text_layer", "text": "", "meta": meta, "backend": backend,
                    "detail": "no real text layer; no content-based classification was invented"}
        return {"status": "extracted", "text": text, "meta": meta, "backend": backend,
                "detail": ""}
    except UnicodeError as exc:
        return {"status": "failed", "text": "", "meta": {}, "backend": None,
                "detail": f"undecodable text ({exc.__class__.__name__}); no lossy replacement characters invented"}
    except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
        return {"status": "failed", "text": "", "meta": {}, "backend": None,
                "detail": str(exc)[:400]}


def _norm_rel(rel) -> str:
    """Normalize separators/dot segments without touching the filesystem."""
    text = str(rel or "").strip().replace("\\", "/")
    parts = []
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise ValueError("relative path escapes the source root")
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def _meta_field(key) -> str | None:
    """Map common sidecar/export names onto one provenance-tracked field."""
    aliases = {
        "authors": "author", "creator": "author", "created_by": "author",
        "publication_year": "year", "published": "year", "date": "year",
        "name": "title", "article_title": "title", "book_title": "title",
        "doi_url": "doi", "doi_link": "doi", "identifier": "doi",
        "pubstate": "version", "publication_status": "version",
        "version_state": "version", "tags": "keywords", "keyword": "keywords",
        "abstract_note": "abstract", "abstractnote": "abstract", "summary": "abstract",
        "container_title": "journal", "journal_title": "journal", "journalname": "journal",
    }
    clean = str(key).strip()
    return aliases.get(clean.casefold(), clean)


def _string_list(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [v.strip() for v in re.split(r"[;,]", value) if v.strip()]
    return [str(value).strip()]


def _declared_records(root: Path, names: list[str]) -> tuple[dict, list[str]]:
    by_path: dict[str, dict] = {}
    warnings: list[str] = []
    for name in names:
        path = root / name
        try:
            resolved = path.resolve()
            if not path.is_file() or root not in resolved.parents:
                raise ValueError("sidecar missing or outside root")
            rows = []
            if path.suffix.lower() == ".json":
                value = json.loads(path.read_text(encoding="utf-8-sig"))
                if isinstance(value, dict):
                    for key in ("documents", "records", "files", "items"):
                        if isinstance(value.get(key), list):
                            value = value[key]
                            break
                    else:
                        value = [{"path": k, "meta": v} for k, v in value.items()
                                 if isinstance(v, dict)]
                rows = value if isinstance(value, list) else []
                if not rows:
                    warnings.append(f"metadata sidecar {name!r} contained no usable record rows")
            elif path.suffix.lower() in {".csv", ".tsv"}:
                with path.open(encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.DictReader(fh, delimiter="\t" if path.suffix.lower() == ".tsv" else ","))
                if not rows:
                    warnings.append(f"metadata sidecar {name!r} contained no header/records")
            else:
                raise ValueError("supported metadata sidecars are .json, .csv and .tsv")
            seen_here = set()
            for i, rec in enumerate(rows):
                if not isinstance(rec, dict):
                    warnings.append(f"{name}#{i + 1}: non-object metadata row skipped")
                    continue
                rel = _norm_rel(rec.get("path") or rec.get("file") or rec.get("filename") or "")
                if not rel:
                    warnings.append(f"{name}#{i + 1}: metadata row has no path/file and was skipped")
                    continue
                if rel in seen_here:
                    warnings.append(f"{name}#{i + 1}: repeated path {rel!r}; first row retained")
                    continue
                seen_here.add(rel)
                target = by_path.setdefault(rel, {})
                values = rec.get("meta") if isinstance(rec.get("meta"), dict) else rec
                source = f"{name}#{i + 1}"
                for key, value in values.items():
                    if str(key).strip() in {"path", "file", "filename", "meta", "attachments", "aliases"} \
                            or value in (None, "", [], {}):
                        continue
                    canonical = _meta_field(key)
                    if canonical in {"keywords", "author"}:
                        value = _string_list(value)
                        if not value:
                            continue
                    if canonical in target and target[canonical] != value:
                        warnings.append(f"{rel}: conflicting {canonical} declarations; first value retained")
                        continue
                    target[canonical] = value
                    target.setdefault("_sources", {})[canonical] = f"{source}:{key}"
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError, csv.Error) as exc:
            warnings.append(f"metadata sidecar {name!r} not used: {exc}")
    return by_path, warnings


def _content_metadata(text: str) -> tuple[dict, dict]:
    meta: dict = {}
    sources: dict = {}
    for match in DOI_RE.finditer(text):
        # Remove sentence punctuation while preserving balanced DOI brackets.
        doi = match.group(0)
        while doi and doi[-1] in ".;,":
            doi = doi[:-1]
        while doi and doi[-1] in ")]}":
            pairs = {")": "(", "]": "[", "}": "{"}
            if doi.count(doi[-1]) <= doi.count(pairs[doi[-1]]):
                break
            doi = doi[:-1]
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            continue
        meta["doi"] = doi
        sources["doi"] = f"content_regex:[{match.start()}:{match.start() + len(doi)}]:{doi}"
        break
    return meta, sources


def _inventory_notes(inv: dict, extracts: dict, sidecars: list[str]) -> list[dict]:
    """One recovery finding per unplanned file, including extraction failures."""
    findings = []
    for f in inv.get("files") or []:
        rel, status = f["path"], extracts.get(f["path"], {}).get("status", "unknown")
        if not f.get("sha256"):
            rule, why = "inv.unreadable", "file could not be hashed; no plan/copy is proposed"
        elif not f.get("usable"):
            if f.get("encrypted"):
                rule, why = "inv.pdf_encrypted", "encrypted file; no classification/copy is claimed"
            elif f.get("size") == 0:
                rule, why = "inv.zero_byte", "0-byte file; no classification/copy is claimed"
            else:
                rule, why = "inv.unreadable", "file was hashed but marked unusable; no plan/copy is proposed"
        elif rel in sidecars:
            rule, why = "inv.sidecar_control", "declared metadata sidecar is control data, not a document to organise"
        elif status != "extracted":
            rule = "inv.extraction_failed" if status in {"failed", "skipped_large"} else "inv.no_text_layer"
            why = f"content extraction status {status}; file stays inventoried but receives no plan/copy"
        else:
            continue
        findings.append({"rule": rule, "severity": "medium" if rule == "inv.unreadable" else "low",
                         "path": rel, "status": status, "why": why,
                         "extraction_detail": extracts.get(rel, {}).get("detail", ""),
                         "recovery": "inspect/permission-repair or extract the original separately; source remains untouched"})
    return findings


def run(spec: dict, root, out_dir) -> dict:
    if not isinstance(spec, dict):
        return {"schema_version": SCHEMA_VERSION, "status": "undetermined",
                "refusal": {"rule": "filebatch.spec_unreadable", "message": "spec must be an object"}}
    root = Path(root).resolve() if root else None
    if root is None or not root.is_dir():
        return {"schema_version": SCHEMA_VERSION, "status": "undetermined",
                "refusal": {"rule": "filebatch.root_missing", "message": f"root is not a directory: {root}"}}
    if not isinstance(spec.get("taxonomy"), list) or not spec["taxonomy"]:
        return {"schema_version": SCHEMA_VERSION, "status": "undetermined",
                "refusal": {"rule": "cls.empty_taxonomy",
                            "message": "a declared multi-level taxonomy is required; no categories are guessed"}}
    inv = land.inventory(root)
    if inv.get("status") == "undetermined":
        return inv
    if spec.get("metadata_files") is not None and not isinstance(spec["metadata_files"], list):
        return {"schema_version": SCHEMA_VERSION, "status": "undetermined",
                "refusal": {"rule": "filebatch.spec_unreadable",
                            "message": "metadata_files must be a list of relative sidecar paths"}}
    sidecars = []
    warnings: list[str] = []
    for raw_name in spec.get("metadata_files") or []:
        try:
            name = _norm_rel(raw_name)
            if not name:
                raise ValueError("empty relative sidecar path")
        except ValueError as exc:
            warnings.append(f"declared metadata sidecar {raw_name!r} ignored: {exc}")
            continue
        if name not in sidecars:
            sidecars.append(name)
    for name in ("metadata.json", "metadata.csv", "metadata.tsv"):
        if (root / name).is_file() and name not in sidecars:
            sidecars.append(name)
    declared, sidecar_warnings = _declared_records(root, sidecars)
    warnings.extend(sidecar_warnings)
    records: list[dict] = []
    extracts: dict[str, dict] = {}
    provenance: dict[str, dict] = {}
    metadata_by_path: dict[str, dict] = {}
    for i, file in enumerate(inv["files"]):
        rel = file["path"]
        path = root / rel
        got = extract(path) if file.get("readable", True) and file.get("sha256") else {
            "status": "failed", "text": "", "meta": {}, "backend": None,
            "detail": "file could not be read or hashed"}
        extracts[rel] = {k: v for k, v in got.items() if k not in {"text", "meta"}}
        declared_meta = {k: v for k, v in declared.get(rel, {}).items() if k != "_sources"}
        meta = dict(declared_meta)
        meta_src = dict(declared.get(rel, {}).get("_sources") or {})
        for key, value in (got.get("meta") or {}).items():
            if key not in meta:
                meta[key] = value
                meta_src[key] = f"embedded:{got.get('backend')}:{key}"
        # A metadata sidecar DESCRIBES other files; its DOI-looking strings are
        # not automatically identifiers of the sidecar itself.
        content_meta, content_src = ({}, {}) if rel in sidecars else _content_metadata(
            got.get("text") or "")
        for key, value in content_meta.items():
            if key not in meta:
                meta[key] = value
                meta_src[key] = content_src[key]
        metadata_by_path[rel] = meta
        provenance[rel] = meta_src
        records.append({"id": rel, "path": rel,
                        "title": str(meta.get("title") or ""),
                        "abstract": str(meta.get("abstract") or ""),
                        "keywords": meta.get("keywords") or meta.get("subject") or "",
                        "text": got.get("text") or "", "meta": meta,
                        "journal": str(meta.get("journal") or meta.get("container_title") or ""),
                        "subject": str(meta.get("subject") or "")})
    cls = classify.run({"taxonomy": spec["taxonomy"], "records": records},
                       min_hits=spec.get("min_hits", 1))
    if cls.get("status") == "undetermined":
        return cls
    cls_by_id = {r["id"]: r for r in cls["records"]}
    entries = []
    file_results = []
    inv_by_path = {f["path"]: f for f in inv["files"]}
    planned_records = {rel: rec for rel, rec in ((r["path"], r) for r in records)
                       if inv_by_path[rel].get("usable") and extracts[rel]["status"] == "extracted"
                       and rel not in sidecars}
    for rec in records:
        rel = rec["path"]
        result = cls_by_id[rel]
        labels = result.get("labels") or []
        meta = metadata_by_path[rel]
        if rel not in planned_records:
            file_results.append({"path": rel, "inventory": inv_by_path[rel],
                                 "classification": result, "metadata": meta,
                                 "metadata_provenance": provenance[rel],
                                 "text_extraction": extracts[rel], "planned": False})
            continue
        entry = {"path": rel, "category": result["primary"],
                 "author": meta.get("author") or meta.get("creator"),
                 "year": meta.get("year"), "title": meta.get("title"),
                 "doi": land._norm_doi(meta.get("doi")) if meta.get("doi") else None,
                "version": meta.get("version") or meta.get("pubstate"),
                "role": meta.get("role") or meta.get("document_type") or meta.get("attachment_type"),
                 "secondary_categories": [x["category"] for x in labels[1:]],
                 "classification_confidence": result["confidence"],
                 "classification_reason": result["reason"],
                 "classification_evidence": result.get("source_evidence") or [],
                 "metadata_provenance": provenance[rel], "text_extraction": extracts[rel]}
        entries.append(entry)
        file_results.append({"path": rel, "inventory": inv_by_path[rel],
                             "classification": result, "metadata": meta,
                             "metadata_provenance": provenance[rel],
                             "text_extraction": extracts[rel], "planned": True})
    landed = land.land_run({"entries": entries, "organize": spec.get("organize") or {}},
                           root, out_dir, execute_now=False) if entries else {
        "status": "review", "plan": [], "duplicates": [], "near_duplicates": [],
        "version_relations": [], "findings": []}
    fingerprint = hashlib.sha256(json.dumps({
        "files": [{"path": f["path"], "sha256": f["sha256"]} for f in inv["files"]],
        "taxonomy": spec["taxonomy"], "metadata": provenance,
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    status = "review" if landed["status"] == "review" or any(
        r.get("review_required") for r in cls["records"]) else landed["status"]
    return {"schema_version": SCHEMA_VERSION, "status": status,
            "counts": {"files": len(records), "classifications": len(cls["records"]),
                       "unplanned": sum(not any(p["old"] == f["path"] for p in landed["plan"])
                                        for f in inv["files"]),
                       "unclassified": len(cls["summary"]["unclassified_ids"]),
                       "multi_label": len(cls["summary"]["multi_label_ids"]),
                       "needs_review": len(cls["summary"]["needs_review_ids"]),
                       "planned": len(landed["plan"]), "source_writes": 0},
            "files": file_results, "classification_summary": cls["summary"],
            "taxonomy_declared": cls["taxonomy_declared"],
            "plan": landed["plan"], "duplicates": landed["duplicates"],
            "near_duplicates": landed["near_duplicates"],
            "version_relations": landed["version_relations"],
            "material_roles": landed.get("material_roles") or {},
            "findings": cls["findings"] + _inventory_notes(inv, extracts, sidecars) + landed["findings"],
            "unplanned_files": [{"path": f["path"], "reason": "unusable inventory entry or no extractable content"}
                                for f in inv["files"] if not any(p["old"] == f["path"] for p in landed["plan"])],
            "metadata_warnings": warnings, "batch_sha256": fingerprint,
            "limits": ["source filenames/extensions never supply classification evidence",
                       "confidence is deterministic evidence calibration, not a neural-model probability"]}


def run_with_output(spec: dict, root, out_dir, materialize=None) -> dict:
    result = run(spec, root, out_dir)
    if result.get("status") == "undetermined" or materialize is None:
        return result
    copy_result = land.materialize_plan(result["plan"], root, materialize, out_dir)
    result["materialized"] = copy_result
    result["findings"] = result.get("findings", []) + copy_result["findings"]
    if copy_result["status"] == "blocked":
        result["status"] = "blocked"
    elif copy_result["status"] == "review" and result["status"] != "blocked":
        result["status"] = "review"
    result["counts"]["copied"] = copy_result["changed"]
    result["counts"]["copy_already_done"] = copy_result["already_done"]
    result["operation_evidence"] = {"source_mode": "read_only", "source_writes": 0,
                                    "copy_journal": copy_result.get("journal_path"),
                                    "destination": copy_result.get("destination"),
                                    "post_copy_hashes_verified": copy_result["changed"]}
    return result


def render_summary(result: dict) -> str:
    lines = ["# Actual file classification and safe landing", "",
             f"batch_sha256: {result.get('batch_sha256', '-')}", "",
             "| file | primary | confidence | review | secondary | target |",
             "|---|---|---:|---|---|---|"]
    plans = {p["old"]: p for p in result.get("plan") or []}
    for item in result.get("files") or []:
        path, c = item["path"], item["classification"]
        target = plans.get(path, {}).get("new", "")
        secondary = ", ".join(x["category"] for x in (c.get("labels") or [])[1:])
        lines.append(f"| {path} | {c['primary']} | {c['confidence']} | {c.get('review_required')} | "
                     f"{secondary} | {target} |")
    lines.extend(["", "Source files were not moved, renamed, overwritten or deleted.",
                  "When materialisation is requested, only verified copies are created in the separate output tree."])
    return "\n".join(lines) + "\n"
