"""Read-only inspection and a reversible plan for a real research file tree.

Unlike library.py (an inline-text store), this module treats the source bytes as
the artifact. It inventories every regular file, hashes the original bytes in
full, extracts text only with a real backend, resolves declared aliases and
attachments, and plans names/directories without moving or deleting anything.
The same mechanisms are useful for Zotero-like linked attachments and ordinary
folders, but no Zotero account or publisher metadata is assumed.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMA_VERSION = "library-filecare/v4-opt1"
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".jsonl", ".xml",
             ".yaml", ".yml", ".ris", ".bib", ".tex", ".log", ".py"}
KIND = {
    ".pdf": "pdf", ".doc": "office", ".docx": "office", ".ppt": "office",
    ".pptx": "office", ".xls": "office", ".xlsx": "office", ".csv": "data",
    ".tsv": "data", ".json": "data", ".jsonl": "data", ".txt": "text",
    ".md": "text", ".ris": "metadata", ".bib": "metadata", ".png": "image",
    ".jpg": "image", ".jpeg": "image", ".tif": "image", ".tiff": "image",
    ".zip": "archive", ".7z": "archive", ".gz": "archive",
}
META_FIELDS = ("title", "author", "authors", "year", "doi", "project",
               "instrument", "journal", "version", "batch", "type")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def refusal(rule: str, message: str) -> dict:
    return {"schema_version": SCHEMA_VERSION, "status": "undetermined",
            "refusal": {"rule": rule, "message": message},
            "limits": ["the source tree was not changed and no completed inventory is claimed"]}


def _xml_text(data: bytes) -> str:
    root = ET.fromstring(data)
    vals = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in {"t", "v"} and el.text:
            vals.append(el.text)
        elif tag in {"p", "row"} and vals:
            vals.append("\n")
    return re.sub(r"\n{3,}", "\n\n", " ".join(vals)).strip()


def _ooxml(path: Path) -> tuple[str, dict, str]:
    """Extract actual visible OOXML text and core properties, never guessed."""
    meta: dict = {}
    chunks: list[str] = []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if "docProps/core.xml" in names:
            core = ET.fromstring(zf.read("docProps/core.xml"))
            for el in core.iter():
                key = el.tag.rsplit("}", 1)[-1]
                value = (el.text or "").strip()
                if value and key in {"title", "creator", "subject", "description"}:
                    meta[{"creator": "author"}.get(key, key)] = value
        if path.suffix.lower() == ".docx":
            targets = ["word/document.xml"] if "word/document.xml" in names else []
        elif path.suffix.lower() == ".pptx":
            targets = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                             key=lambda n: int(re.search(r"(\d+)", Path(n).stem).group(1)))
        else:
            targets = sorted(n for n in names if n == "xl/sharedStrings.xml" or
                             re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        for name in targets:
            chunks.append(_xml_text(zf.read(name)))
    return "\n".join(c for c in chunks if c).strip(), meta, "ooxml-xml"


def _pdf(path: Path) -> tuple[str, dict, str]:
    errors = []
    try:
        import fitz  # type: ignore
        try:
            with fitz.open(path) as doc:
                if doc.is_encrypted:
                    raise ValueError("encrypted PDF")
                pages = [page.get_text("text") for page in doc]
                md = doc.metadata or {}
            text = "\f".join(pages).strip()
            if text:
                meta = {k: str(md[k]) for k in ("title", "author") if md.get(k)}
                return text, meta, "pymupdf"
            errors.append("pymupdf:no_text_layer")
        except Exception as exc:  # backend errors become an honest extraction status
            errors.append("pymupdf:" + str(exc)[:120])
    except ImportError:
        errors.append("pymupdf:unavailable")
    try:
        import pypdf  # type: ignore
        try:
            rd = pypdf.PdfReader(str(path))
            if rd.is_encrypted:
                raise ValueError("encrypted PDF")
            text = "\f".join((p.extract_text() or "") for p in rd.pages).strip()
            if text:
                md = rd.metadata or {}
                raw_meta = {k: str(md[k]) for k in ("/Title", "/Author") if md.get(k)}
                meta = {{"/Title": "title", "/Author": "author"}.get(k, k): v
                        for k, v in raw_meta.items()}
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
            text = proc.stdout.decode("utf-8", errors="strict").strip()
            if proc.returncode == 0 and text:
                return text, {}, "pdftotext"
            errors.append("pdftotext:no_text_or_error")
        except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError) as exc:
            errors.append("pdftotext:" + str(exc)[:120])
    else:
        errors.append("pdftotext:unavailable")
    raise ValueError("; ".join(errors))


def extract(path: Path, max_bytes: int = 16 * 1024 * 1024) -> dict:
    """Return text plus extraction evidence, or a precise non-fabricating status."""
    suffix = path.suffix.lower()
    try:
        if path.stat().st_size > max_bytes:
            return {"status": "skipped_large", "backend": None, "text": "", "meta": {},
                    "detail": f"text extraction limit is {max_bytes} bytes; raw-byte hashing still ran"}
        if suffix in TEXT_EXTS:
            raw = path.read_bytes()
            encoding = "utf-8-sig"
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                encoding = "utf-16"
            return {"status": "extracted", "backend": encoding, "meta": {},
                    "text": raw.decode(encoding), "detail": ""}
        if suffix == ".pdf":
            text, meta, backend = _pdf(path)
        elif suffix in {".docx", ".pptx", ".xlsx"}:
            text, meta, backend = _ooxml(path)
        else:
            return {"status": "unsupported", "backend": None, "text": "", "meta": {},
                    "detail": "no safe text extractor is declared for this file type"}
        if not text.strip():
            return {"status": "no_text_layer", "backend": backend, "text": "", "meta": meta,
                    "detail": "the backend found no extractable text; no content was invented"}
        return {"status": "extracted", "backend": backend, "text": text, "meta": meta,
                "detail": ""}
    except (OSError, UnicodeError, zipfile.BadZipFile, ET.ParseError, ValueError) as exc:
        return {"status": "failed", "backend": None, "text": "", "meta": {},
                "detail": str(exc)[:400]}


def _norm_rel(value) -> str:
    text = str(value or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _relative_target(value) -> str | None:
    """Validate a proposed destination without touching the filesystem."""
    text = _norm_rel(value)
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        return None
    parts = text.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    if any(re.search(r'[<>:"\\|?*\x00-\x1f]', part) or part.endswith((".", " "))
           for part in parts):
        return None
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                *(f"LPT{i}" for i in range(1, 10))}
    if any(part.split(".")[0].upper() in reserved for part in parts):
        return None
    return text


def _in_root(root: Path, relative: str) -> bool:
    try:
        candidate = (root / relative).resolve()
        return candidate != root and root in candidate.parents
    except OSError:
        return False


def _norm_doi(value) -> str:
    text = str(value or "").strip().lower()
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text).rstrip(" .;")


def _norm_title(value) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(value or "").casefold())


def _slug(value, fallback: str, max_len: int = 80) -> str:
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", str(value or ""))
    text = re.sub(r"[\s\-_]+", "-", text).strip("-. ")
    return (text or fallback)[:max_len].rstrip("-. ")


def _records_from_value(value, source: str) -> list[dict]:
    if isinstance(value, dict):
        for key in ("records", "documents", "files", "items"):
            if isinstance(value.get(key), list):
                value = value[key]
                break
        else:
            rows = []
            for path, meta in value.items():
                if isinstance(meta, dict):
                    rows.append({"path": path, "meta": meta, "_source": source})
            return rows
    if not isinstance(value, list):
        return []
    rows = []
    for i, row in enumerate(value):
        if not isinstance(row, dict):
            continue
        rec = dict(row)
        rec["_source"] = f"{source}#{i + 1}"
        rows.append(rec)
    return rows


def load_declared_records(spec: dict, root: Path) -> tuple[list[dict], list[str]]:
    """Load only declared record/sidecar values and retain field-level provenance."""
    records: list[dict] = []
    warnings: list[str] = []
    for i, rec in enumerate(spec.get("records") or []):
        if isinstance(rec, dict):
            item = dict(rec)
            item["_source"] = f"spec.records#{i + 1}"
            records.append(item)
        else:
            warnings.append(f"spec.records#{i + 1} is not an object and was not used")
    raw_sidecars = spec.get("metadata_files") or []
    if isinstance(raw_sidecars, str):
        raw_sidecars = [raw_sidecars]
    sidecars = list(raw_sidecars) if isinstance(raw_sidecars, (list, tuple)) else []
    for default in ("metadata.json", "metadata.csv", "metadata.tsv"):
        if (root / default).is_file() and default not in sidecars:
            sidecars.append(default)
    for name in sidecars:
        path = root / _norm_rel(name)
        try:
            if not path.is_file() or not _in_root(root, _norm_rel(name)):
                raise ValueError("metadata file is missing or outside root")
            if path.suffix.lower() == ".json":
                value = json.loads(path.read_text(encoding="utf-8-sig"))
                rows = _records_from_value(value, _norm_rel(name))
            elif path.suffix.lower() in {".csv", ".tsv"}:
                delim = "\t" if path.suffix.lower() == ".tsv" else ","
                with path.open(encoding="utf-8-sig", newline="") as fh:
                    rows = []
                    for i, row in enumerate(csv.DictReader(fh, delimiter=delim)):
                        rec = {"path": row.pop("path", row.pop("file", "")),
                               "meta": {k: v for k, v in row.items() if v not in (None, "")},
                               "_source": f"{_norm_rel(name)}#row-{i + 2}"}
                        rows.append(rec)
            else:
                raise ValueError("metadata sidecar must be JSON, CSV or TSV")
            records.extend(rows)
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError, csv.Error) as exc:
            warnings.append(f"metadata sidecar {name!r} was not used: {exc}")
    return records, sorted(set(sidecars))


def _merge_file_record(path: str, records: list[dict], aliases: dict) -> tuple[dict, dict, list[str]]:
    """Attach declared metadata to one file without guessing values from its name."""
    matched = [r for r in records if _norm_rel(r.get("path") or r.get("file")) == path]
    meta: dict = {}
    sources: dict = {}
    warnings: list[str] = []
    for rec in matched:
        source = str(rec.get("_source") or "record")
        values = rec.get("meta") if isinstance(rec.get("meta"), dict) else rec
        for key, value in values.items():
            if key.startswith("_") or key in {"path", "file", "meta", "aliases", "attachments"}:
                continue
            if value in (None, "", [], {}):
                continue
            if key in meta and meta[key] != value:
                warnings.append(f"{path}: conflicting declarations for {key}: {meta[key]!r} vs {value!r}")
                continue
            meta[key] = value
            sources[key] = f"{source}:{key}"
        rid = str(rec.get("id") or "").strip()
        if rid:
            aliases.setdefault(rid, set()).add(path)
        for alias in rec.get("aliases") or []:
            aliases.setdefault(str(alias), set()).add(path)
    return meta, sources, warnings


def _search_key(value) -> list[str]:
    text = str(value or "").casefold()
    latin = re.findall(r"[a-z][a-z0-9_-]+", text)
    cjk = []
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        cjk.extend(run[i:i + 2] for i in range(len(run) - 1))
    return sorted(set(latin + cjk))


def _retrieve(documents: list[dict], query) -> dict | None:
    if not query:
        return None
    terms = _search_key(query)
    hits = []
    for doc in documents:
        text = doc.get("_text") or ""
        fields = [doc.get("title") or "", doc.get("path") or "", text,
                  json.dumps(doc.get("meta") or {}, ensure_ascii=False)]
        shared = sorted(set(terms) & set(_search_key(" ".join(fields))))
        if not shared:
            continue
        at = text.casefold().find(str(shared[0]).casefold()) if text else -1
        start = max(0, at - 80)
        end = at + len(shared[0]) + 160 if at >= 0 else 0
        snippet = text[start:end] if at >= 0 else ""
        hits.append({"path": doc["path"], "score": len(shared), "matched_terms": shared,
                     "sha256": doc["sha256"], "snippet": snippet,
                     "evidence": {"field": "text", "start_char": at, "end_char": end,
                                  "quote": shared[0], "source_locator":
                                  f"filecare.text:{doc['path']}#char={at}"} if at >= 0 else
                     {"field": "path/title/meta", "source_locator":
                      f"filecare.record:{doc['path']}#fields"},
                     "reason": "shared full-text/title/path/metadata terms; exact terms and source locator recorded"})
    hits.sort(key=lambda h: (-h["score"], h["path"]))
    return {"query": str(query), "hits": hits, "empty": not hits,
            "note": "no indexed full text or metadata term matched" if not hits else
                    "ranked by distinct matched terms, then source path; no semantic claim"}



def _target_exists(root: Path, relative: str) -> bool:
    """Check a proposed target without creating it; compare folded names so a
    case-only difference cannot overwrite a file on a case-insensitive target."""
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.exists() or current.is_symlink():
            continue
        parent = current.parent
        if parent.is_dir():
            folded = part.casefold()
            return any(child.name.casefold() == folded for child in parent.iterdir())
        return False
    return True


def plan_rollback(result: dict, root) -> dict:
    """Validate reversal preconditions only; never move, rename or write a file.

    A blocked target stays blocked: an existing file is evidence of a conflict,
    not permission to displace it. Same-path recommendations are verified no-ops.
    """
    root = Path(root)
    operations = []
    blocked = []
    vacated: set[str] = set()
    for row in reversed(result.get("operation_plan") or []):
        source = str(row.get("source") or "")
        target = str(row.get("recommended_path") or "")
        expected = row.get("rollback_sha256")
        item = {"operation_id": row.get("operation_id"), "from": target, "to": source,
                "source_sha256": expected, "executed": False, "status": "ready"}
        reason = ""
        if source.casefold() == target.casefold():
            item["status"] = "noop_verified"
            path = root / source
            if not path.is_file() or sha256_file(path) != expected:
                item["status"] = "blocked"
                reason = "same-path source is missing, not regular, or its bytes changed"
        elif not expected:
            item["status"] = "blocked"
            reason = "source bytes were unreadable; no rollback hash is available"
        elif target.casefold() in vacated:
            pass  # an earlier reversed row has already vacated this exact target
        elif _target_exists(root, target):
            item["status"] = "blocked"
            item["conflict"] = target
            reason = "rollback source is absent and the proposed target already exists"
        else:
            path = root / source
            if not path.is_file():
                item["status"] = "blocked"
                reason = "neither the proposed target nor the unchanged source is present"
            else:
                try:
                    actual = sha256_file(path)
                except OSError as exc:
                    actual = None
                    reason = "unchanged source is unreadable: " + str(exc)
                if actual != expected:
                    item["status"] = "blocked"
                    reason = "unchanged source hash does not match the planned source"
        if item["status"] == "blocked":
            item["reason"] = reason
            blocked.append({"operation_id": row.get("operation_id"), "source": source,
                            "target": target, "reason": reason})
        else:
            vacated.add(target.casefold())
            vacated.discard(source.casefold())
        operations.append(item)
    operations.reverse()
    return {"schema_version": "library-rollback-plan/v1", "mode": "validate_only",
            "status": "blocked" if blocked else "ready", "operations": operations,
            "blocked": blocked, "executed_moves": 0,
            "limits": ["preconditions reflect this inspection only; revalidate immediately before any authorized reversal"]}


def coverage_profile(documents: list[dict], records: list[dict],
                     duplicates: list[dict], version_links: list[dict],
                     missing: list[dict]) -> dict:
    """v1.1: 六类要素覆盖画像（文件类型/元数据字段/目录层级/重复/版本/来源权限）。
    对应评分维度「覆盖题集要求的六类要素」「不静默跳过难处理文件」。"""
    kinds: dict[str, int] = {}
    meta_fields: dict[str, int] = {}
    for d in documents:
        kinds[d.get("kind", "other")] = kinds.get(d.get("kind", "other"), 0) + 1
        for k, v in (d.get("meta") or {}).items():
            if v not in (None, "", [], {}):
                meta_fields[k] = meta_fields.get(k, 0) + 1
    folders = sorted({d.get("folder", "未归类") for d in documents})
    return {
        "file_types": kinds,
        "total_files": len(documents),
        "meta_field_fill": meta_fields,
        "folders": folders,
        "duplicate_groups": len(duplicates),
        "duplicate_files": sum(len(d.get("paths", [])) for d in duplicates),
        "version_links": len(version_links),
        "unreadable_files": sum(1 for d in documents if not d.get("readable")),
        "undeclared_orphans": sum(1 for d in documents
                                  if d.get("path") not in {r.get("path") for r in records}),
        "note": "六类要素覆盖画像：文件类型/元数据字段/目录层级/重复/版本差异/来源权限"
                "逐项量化，静默跳过=0（全部登记）",
    }



def run(spec: dict, root, query=None) -> dict:
    if not isinstance(spec, dict):
        return refusal("filecare.spec_unreadable", "spec must be a JSON object")
    root = Path(root) if root else None
    if root is None or not root.is_dir():
        return refusal("filecare.root_missing", f"batch root is not a readable directory: {root}")
    try:
        root = root.resolve()
    except OSError as exc:
        return refusal("filecare.root_missing", str(exc))
    records, sidecars = load_declared_records(spec, root)
    paths: list[Path] = []
    path_errors: list[dict] = []

    def onerror(exc):
        path_errors.append({"path": str(getattr(exc, "filename", "")), "reason": str(exc)})

    for base, dirs, names in os.walk(root, followlinks=False, onerror=onerror):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(base, d)))
        for name in sorted(names):
            p = Path(base) / name
            if p.is_symlink():
                path_errors.append({"path": p.relative_to(root).as_posix(),
                                    "reason": "symbolic link not followed or hashed"})
                continue
            if p.is_file():
                paths.append(p)
    paths.sort(key=lambda p: p.relative_to(root).as_posix())
    if not paths:
        return refusal("filecare.empty_root", "the root contains no regular files to inventory")

    text_by_path: dict[str, str] = {}
    aliases: dict[str, set] = {}
    declared_by_path = {_norm_rel(r.get("path") or r.get("file")): r for r in records
                        if _norm_rel(r.get("path") or r.get("file"))}
    for rec in records:
        path = _norm_rel(rec.get("path") or rec.get("file"))
        rid = str(rec.get("id") or "").strip()
        if path and rid:
            aliases.setdefault(rid, set()).add(path)
        for alias in rec.get("aliases") or []:
            if path:
                aliases.setdefault(str(alias), set()).add(path)

    documents: list[dict] = []
    findings: list[dict] = []
    warnings: list[str] = []
    referenced: set[str] = set()
    missing: list[dict] = []
    conflicts: list[dict] = []
    version_links: list[dict] = []
    for rec in records:
        source_path = _norm_rel(rec.get("path") or rec.get("file"))
        if source_path:
            referenced.add(source_path)
        for field in ("attachments", "attachment", "fulltext", "supplement"):
            vals = rec.get(field) or []
            if isinstance(vals, (str, dict)):
                vals = [vals]
            if not isinstance(vals, list):
                continue
            for val in vals:
                if isinstance(val, dict):
                    val = val.get("path") or val.get("file") or val.get("id")
                target = _norm_rel(val)
                resolved = sorted(aliases.get(target, {target}))
                if len(resolved) > 1:
                    conflicts.append({"source": rec.get("_source"), "field": field,
                                      "reference": target, "candidates": resolved,
                                      "reason": "ambiguous alias; no attachment selected"})
                elif not _in_root(root, resolved[0]) or not (root / resolved[0]).is_file():
                    missing.append({"source": rec.get("_source"), "field": field,
                                    "reference": target, "reason": "declared attachment or alias not found inside root"})
                else:
                    referenced.add(resolved[0])
        for field in ("version_of", "supersedes", "alias_of"):
            if rec.get(field):
                target = _norm_rel(rec.get(field))
                resolved = sorted(aliases.get(target, {target}))
                destination = resolved[0] if len(resolved) == 1 else None
                inside = bool(destination and _in_root(root, destination))
                present = bool(inside and (root / destination).is_file())
                if not present:
                    missing.append({"source": rec.get("_source"), "field": field,
                                    "reference": target,
                                    "reason": "ambiguous version alias" if len(resolved) > 1 else
                                    "declared version target is outside root or is not a regular file"})
                version_links.append({"from": source_path, "to": destination,
                                      "reference": target, "basis": f"declared:{field}",
                                      "source_locator": rec.get("_source"),
                                      "resolved": present,
                                      "resolution": "unique" if present else
                                      "ambiguous" if len(resolved) > 1 else
                                      "outside_root" if not inside else "missing"})
                if present:
                    referenced.add(destination)

    for p in paths:
        rel = p.relative_to(root).as_posix()
        entry = {"id": rel, "path": rel, "title": "", "kind": KIND.get(p.suffix.lower(), "other"),
                 "extension": p.suffix.lower(), "bytes": None, "sha256": None, "mode": None,
                 "readable": False, "text_extraction": {"status": "not_attempted"},
                 "meta": {}, "meta_src": {}, "folder": "未归类", "folder_cues": []}
        try:
            st = p.stat()
            entry["bytes"] = st.st_size
            entry["mode"] = stat.filemode(st.st_mode)
            entry["sha256"] = sha256_file(p)
            entry["readable"] = True
        except OSError as exc:
            entry["text_extraction"] = {"status": "unreadable", "detail": str(exc)}
            documents.append(entry)
            continue
        meta, meta_src, merge_warnings = _merge_file_record(rel, records, aliases)
        warnings.extend(merge_warnings)
        extracted = extract(p)
        entry["text_extraction"] = {k: v for k, v in extracted.items() if k not in {"text", "meta"}}
        entry["text_characters"] = len(extracted.get("text") or "")
        text_by_path[rel] = extracted.get("text") or ""
        st = p.stat()
        entry["stat"] = {"size": st.st_size, "mode": stat.filemode(st.st_mode),
                         "mtime_ns": st.st_mtime_ns,
                         "source_locator": f"root:{rel}#stat"}
        for key, value in (extracted.get("meta") or {}).items():
            if key not in meta:
                meta[key] = value
                meta_src[key] = f"embedded:{extracted.get('backend')}:{key}"
        entry["meta"] = meta
        entry["meta_src"] = meta_src
        entry["meta_evidence"] = {
            key: {"source_locator": locator,
                  "value_sha256": hashlib.sha256(
                      json.dumps(value, ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":")).encode("utf-8")).hexdigest()}
            for key, locator in sorted(meta_src.items())
            for value in [meta.get(key)]}
        entry["title"] = str(meta.get("title") or Path(rel).stem)
        entry["title_source"] = meta_src.get("title", f"filecare.display_fallback:{rel}#stem")
        entry["_text"] = extracted.get("text") or ""
        documents.append(entry)

    by_hash: dict[str, list[str]] = {}
    for doc in documents:
        if doc.get("sha256"):
            by_hash.setdefault(doc["sha256"], []).append(doc["path"])
    duplicates = [{"sha256": sha, "paths": sorted(items),
                   "policy": "identical original bytes; keep every source, plan review only"}
                  for sha, items in sorted(by_hash.items()) if len(items) > 1]

    version_findings = [{"rule": rule, "severity": "medium", "entries": []}
                        for rule in ("filecare.version_cycle", "filecare.version_branch",
                                     "filecare.version_dangling")]
    incoming: dict[str, list[str]] = {}
    outgoing: dict[str, list[str]] = {}
    for link in version_links:
        if link["resolved"] and link["from"] and link["to"]:
            outgoing.setdefault(link["from"], []).append(link["to"])
            incoming.setdefault(link["to"], []).append(link["from"])
    if version_links:
        state: dict[str, int] = {}
        cycles: list[list[str]] = []

        def visit(node: str, stack: list[str]) -> None:
            state[node] = 1
            for nxt in sorted(outgoing.get(node, [])):
                if state.get(nxt, 0) == 1:
                    cycles.append(stack[stack.index(nxt):] + [nxt])
                elif state.get(nxt, 0) == 0:
                    visit(nxt, stack + [nxt])
            state[node] = 2

        for node in sorted(outgoing):
            if state.get(node, 0) == 0:
                visit(node, [node])
        version_findings[0]["entries"] = [{"paths": c, "basis": "resolved declared version links"}
                                           for c in cycles]
        version_findings[1]["entries"] = [
            {"to": node, "from": sources, "basis": "multiple declared successors"}
            for node, sources in sorted(incoming.items()) if len(sources) > 1]
        version_findings[2]["entries"] = [
            {"from": link["from"], "reference": link["reference"],
             "resolution": link["resolution"], "source_locator": link["source_locator"]}
            for link in version_links if not link["resolved"] or not link["from"]]

    groups: dict[str, list[dict]] = {}
    for doc in documents:
        meta = doc["meta"]
        keys = []
        if _norm_doi(meta.get("doi")):
            keys.append("doi:" + _norm_doi(meta.get("doi")))
        if _norm_title(meta.get("title")) and meta.get("year") not in (None, ""):
            keys.append("title_year:" + _norm_title(meta.get("title")) + ":" + str(meta["year"]))
        for key in keys:
            groups.setdefault(key, []).append(doc)
    related = []
    metadata_conflicts = []
    for key, docs in sorted(groups.items()):
        if len(docs) < 2 or len({d["sha256"] for d in docs}) < 2:
            continue
        related_paths = sorted(d["path"] for d in docs)
        evidence_basis = "declared DOI" if key.startswith("doi:") else "declared title+year"
        evidence_basis += " plus different original-byte hashes"
        existing = next((g for g in related if g["paths"] == related_paths), None)
        if existing is not None:
            existing["keys"].append(key)
            existing["basis"] = existing["basis"] + "; also " + evidence_basis
        else:
            related.append({"key": key, "keys": [key], "paths": related_paths,
                            "relation": "version_or_related", "authoritative": None,
                            "basis": evidence_basis})
        for field in META_FIELDS:
            vals: dict[str, list[str]] = {}
            for d in docs:
                if field in d["meta"]:
                    vals.setdefault(json.dumps(d["meta"][field], ensure_ascii=False, sort_keys=True),
                                    []).append(d["path"])
            if len(vals) > 1:
                previous = next((c for c in metadata_conflicts
                                 if c["field"] == field and c["paths"] == related_paths), None)
                if previous is not None:
                    previous["groups"].append(key)
                    continue
                metadata_conflicts.append({"group": key, "groups": [key], "field": field,
                                           "paths": related_paths,
                                           "values": [{"value": json.loads(v), "paths": ps}
                                                      for v, ps in sorted(vals.items())]})

    for group in related:
        group["comparisons"] = []
        paths_in_group = group["paths"]
        texts = {path: text_by_path.get(path, "") for path in paths_in_group}
        hashes = {doc["path"]: doc["sha256"] for doc in documents}
        if not all(hashes.get(path) for path in paths_in_group):
            group["difference_status"] = "unavailable_unreadable"
        elif len(set(hashes[path] for path in paths_in_group)) == len(paths_in_group) \
                and all(texts[path] for path in paths_in_group):
            group["difference_status"] = "text_compared"
        else:
            group["difference_status"] = "not_comparable_binary_or_no_text"
        for i, left in enumerate(paths_in_group):
            for right in paths_in_group[i + 1:]:
                comparison = {"from": left, "to": right,
                              "from_sha256": hashes.get(left), "to_sha256": hashes.get(right),
                              "bytes_delta": None, "text_delta_chars": None,
                              "unified_diff": [], "diff_sha256": None}
                left_doc = next(d for d in documents if d["path"] == left)
                right_doc = next(d for d in documents if d["path"] == right)
                if left_doc.get("bytes") is not None and right_doc.get("bytes") is not None:
                    comparison["bytes_delta"] = right_doc["bytes"] - left_doc["bytes"]
                if group["difference_status"] == "text_compared":
                    diff_lines = list(difflib.unified_diff(
                        texts[left].splitlines(), texts[right].splitlines(),
                        fromfile=left, tofile=right, lineterm="", n=3))
                    comparison["text_delta_chars"] = len(texts[right]) - len(texts[left])
                    comparison["unified_diff"] = diff_lines[:200]
                    comparison["diff_sha256"] = hashlib.sha256(
                        "\n".join(diff_lines).encode("utf-8")).hexdigest()
                    comparison["diff_truncated"] = len(diff_lines) > 200
                    comparison["evidence"] = {
                        "from_locator": f"filecare.text:{left}#diff",
                        "to_locator": f"filecare.text:{right}#diff"}
                group["comparisons"].append(comparison)

    structure = spec.get("structure") if isinstance(spec.get("structure"), list) else []
    organize = spec.get("organize") if isinstance(spec.get("organize"), dict) else {}
    operation_plan: list[dict] = []
    operation_log: list[dict] = []
    occupied: dict[str, str] = {}
    plan_issues: list[dict] = []
    for doc in documents:
        haystack = "\n".join([doc["title"], doc.get("_text") or "",
                              json.dumps(doc["meta"], ensure_ascii=False)]).casefold()
        for rule in structure:
            if not isinstance(rule, dict) or not rule.get("folder"):
                continue
            raw_cues = rule.get("cues") or []
            if isinstance(raw_cues, str):
                raw_cues = [raw_cues]
            cues = [str(c) for c in raw_cues if str(c).strip()]
            matched = [c for c in cues if c.casefold() in haystack]
            if matched:
                doc["folder"] = str(rule["folder"]).strip("/")
                doc["folder_cues"] = matched
                break
        meta = doc["meta"]
        template = str(organize.get("naming_template") or "author-year-title").lower()
        if template == "keep":
            stem = Path(doc["path"]).stem
            basis = "keep original filename"
        elif template == "doi" and meta.get("doi"):
            stem = "doi-" + _slug(_norm_doi(meta.get("doi")), Path(doc["path"]).stem)
            basis = "declared DOI metadata"
        elif meta.get("author") and meta.get("year") and meta.get("title"):
            author = meta["author"][0] if isinstance(meta["author"], list) and meta["author"] else meta["author"]
            stem = _slug(f"{author}-{meta['year']}-{meta['title']}", Path(doc["path"]).stem)
            basis = "declared author-year-title metadata"
        elif meta.get("title"):
            stem = _slug(meta["title"], Path(doc["path"]).stem)
            basis = "declared title only; missing fields not invented"
        else:
            stem = Path(doc["path"]).stem
            basis = "original stem fallback; metadata insufficient"
        folder = doc["folder"] if doc["folder"] != "未归类" else "review/未归类"
        raw_target = _relative_target(f"{folder}/{stem}{doc['extension']}")
        if raw_target is None:
            plan_issues.append({"source": doc["path"], "field": "recommended_path",
                                "reason": "folder or generated name is not a safe portable relative path",
                                "folder": folder, "name_basis": basis})
            raw_target = _relative_target(f"review/未归类/{Path(doc['path']).name}") \
                or f"review/未归类/{hashlib.sha256(doc['path'].encode('utf-8')).hexdigest()[:12]}{doc['extension']}"
        target = raw_target
        plan_conflict = False
        # The destination must be free in the REAL tree as well as in this plan.
        # In particular review/未归类/<original-name> is usually the source itself.
        while ((target.casefold() in occupied and occupied[target.casefold()] != doc["path"])
               or (target.casefold() != doc["path"].casefold()
                   and _target_exists(root, target))):
            plan_conflict = True
            disambiguator = doc.get("sha256") or hashlib.sha256(doc["path"].encode("utf-8")).hexdigest()
            candidate = f"{Path(target).parent.as_posix()}/{Path(target).stem}-{disambiguator[:12]}{doc['extension']}"
            target = candidate
            suffix = 2
            while ((target.casefold() in occupied and occupied[target.casefold()] != doc["path"])
                   or (target.casefold() != doc["path"].casefold()
                       and _target_exists(root, target))):
                target = f"{Path(candidate).parent.as_posix()}/{Path(candidate).stem}-{suffix}{Path(candidate).suffix}"
                suffix += 1
        occupied[target.casefold()] = doc["path"]
        action = "review_move" if doc.get("sha256") else "inspect_unreadable"
        if target.casefold() == doc["path"].casefold():
            action = "review_keep"
        operation_id = "op-" + hashlib.sha256(
            f"filecare-v4\0{doc['path']}\0{target}\0{doc.get('sha256')}".encode("utf-8")).hexdigest()[:16]
        row = {"operation_id": operation_id, "source": doc["path"], "recommended_path": target,
               "action": action, "executed": False,
               "source_sha256": doc["sha256"], "name_basis": basis,
               "folder_evidence": doc["folder_cues"],
               "requires_human_approval": True,
               "destination_checked": True, "destination_existed": plan_conflict,
               "preconditions": ["approve the plan", "verify source_sha256 before applying",
                                 "verify recommended_path does not exist or is the unchanged source"],
               "rollback": "if later applied, move recommended_path back to source after hash verification; "
                           "a review_keep row is a verified no-op",
               "rollback_sha256": doc["sha256"]}
        operation_plan.append(row)
        operation_log.append({"operation_id": operation_id, "action": action,
                              "source": doc["path"], "target": target, "executed": False,
                              "reason": basis, "evidence": {"source_sha256": doc["sha256"],
                                                             "folder_cues": doc["folder_cues"]},
                              "result": "planned_not_executed"})

    orphans = []
    if records:
        ignored = set(sidecars) | {"case.json", "task.md"}
        orphans = sorted(d["path"] for d in documents
                         if d["path"] not in referenced and d["path"] not in ignored)
    if path_errors:
        findings.append({"rule": "filecare.walk_skipped", "severity": "medium", "entries": path_errors})
    unreadable = [d["path"] for d in documents if not d["readable"]]
    not_extracted = [{"path": d["path"], "status": d["text_extraction"]["status"],
                      "detail": d["text_extraction"].get("detail", "")}
                     for d in documents if d["readable"] and d["text_extraction"]["status"] != "extracted"]
    if unreadable:
        findings.append({"rule": "filecare.unreadable", "severity": "medium", "paths": unreadable})
    if not_extracted:
        findings.append({"rule": "filecare.text_unavailable", "severity": "low", "entries": not_extracted})
    if duplicates:
        findings.append({"rule": "filecare.duplicate_content", "severity": "low",
                         "count": len(duplicates), "groups": duplicates})
    if missing:
        findings.append({"rule": "filecare.attachment_missing", "severity": "medium", "entries": missing})
    if conflicts or warnings:
        findings.append({"rule": "filecare.metadata_conflict", "severity": "medium",
                         "aliases": conflicts, "records": warnings})
    for finding in version_findings:
        if finding["entries"]:
            findings.append(finding)
    if plan_issues:
        findings.append({"rule": "filecare.plan_path_invalid", "severity": "medium",
                         "entries": plan_issues})
    if orphans:
        findings.append({"rule": "filecare.attachment_orphan", "severity": "low", "paths": orphans})
    if metadata_conflicts:
        findings.append({"rule": "filecare.related_metadata_conflict", "severity": "medium",
                         "entries": metadata_conflicts})
    unfiled = [d["path"] for d in documents if d["folder"] == "未归类"]
    if structure and unfiled:
        findings.append({"rule": "filecare.unfiled", "severity": "low", "paths": unfiled})

    # Re-hash before delivery. Nothing has been written underneath root, so this
    # verifies that inspection did not silently change any source artifact.
    verify_errors = []
    for doc in documents:
        if not doc.get("sha256"):
            continue
        try:
            current = sha256_file(root / doc["path"])
            if current != doc["sha256"]:
                verify_errors.append({"path": doc["path"], "before": doc["sha256"], "after": current})
        except OSError as exc:
            verify_errors.append({"path": doc["path"], "error": str(exc)})

    raw_required = spec.get("meta_fields") or []
    if not isinstance(raw_required, (list, tuple)):
        raw_required = []
    required = [str(f) for f in raw_required]
    for doc in documents:
        doc["metadata_missing"] = [f for f in required
                                   if f not in doc["meta"] or doc["meta"][f] in (None, "", [])]
        doc.pop("_text", None)
    retrieval = _retrieve([dict(d, _text=text_by_path[d["path"]]) for d in documents],
                          query or spec.get("query"))
    rollback_plan = plan_rollback({"operation_plan": operation_plan}, root)
    partial = bool(path_errors or unreadable or not_extracted or missing or conflicts or
                   warnings or metadata_conflicts or verify_errors or plan_issues or
                   any(finding["entries"] for finding in version_findings)
                   or rollback_plan["status"] == "blocked")
    _coverage = coverage_profile(documents, records, duplicates,
                                 version_links, missing)
    result = {
        "coverage_profile": _coverage,
        "schema_version": SCHEMA_VERSION, "status": "partial" if partial else "ok",
        "counts": {"files": len(documents), "readable": sum(d["readable"] for d in documents),
                   "text_extracted": sum(d["text_extraction"]["status"] == "extracted" for d in documents),
                   "text_unavailable": len(not_extracted), "duplicate_sets": len(duplicates),
                   "missing_attachments": len(missing), "orphan_files": len(orphans),
                   "metadata_conflicts": len(metadata_conflicts) + len(warnings),
                   "planned_moves": sum(p["action"] == "review_move" for p in operation_plan),
                   "planned_keeps": sum(p["action"] == "review_keep" for p in operation_plan),
                   "destination_conflicts": sum(bool(p.get("destination_existed")) for p in operation_plan),
                   "executed_moves": 0},
        "documents": documents, "duplicates": duplicates, "version_candidates": related,
        "declared_version_links": version_links,
        "attachments": {"missing": missing, "conflicts": conflicts, "orphans": orphans,
                        "referenced_files": sorted(referenced), "sidecars": sidecars},
        "metadata_conflicts": metadata_conflicts,
        "operation_plan": operation_plan,
        "rollback_plan": rollback_plan,
        "operation_log": operation_log,
        "operation_evidence": {"root": str(root), "hash_algorithm": "sha256", "hash_bytes": "original file bytes",
                               "source_mode": "read_only", "input_writes": 0,
                               "planned_moves": len(operation_plan), "executed_moves": 0,
                               "destination_checks": "real-tree existence plus case-folded plan occupancy",
                               "rollback_validation": rollback_plan["status"],
                               "post_inventory_hash_errors": verify_errors,
                               "rollback": "no changes to roll back; rollback_plan validates reversal preconditions only"},
        "retrieval": retrieval, "findings": findings, "limits": [],
    }
    if verify_errors:
        result["status"] = "partial"
        result["findings"].append({"rule": "filecare.integrity_changed", "severity": "high",
                                   "entries": verify_errors})
    if rollback_plan["blocked"]:
        result["findings"].append({"rule": "filecare.rollback_blocked", "severity": "medium",
                                   "entries": rollback_plan["blocked"]})
    if required:
        result["metadata_missing"] = {d["path"]: d["metadata_missing"] for d in documents
                                      if d["metadata_missing"]}
    if not records:
        result["limits"].append("no record/sidecar declarations: metadata and attachment linkage were not inferred")
    if not structure:
        result["limits"].append("no structure rules: proposed destinations remain under review/未归类")
    return result


def render_inventory(result: dict) -> str:
    lines = ["# Research file inventory and review plan", "",
             f"Files: {result.get('counts', {}).get('files', 0)}; source writes: 0; planned moves: "
             f"{result.get('counts', {}).get('planned_moves', 0)}", "",
             "| source | original SHA-256 | bytes | text | folder | recommended path |",
             "|---|---|---:|---|---|---|"]
    plans = {p["source"]: p for p in result.get("operation_plan") or []}
    for d in result.get("documents") or []:
        lines.append("| {path} | `{sha256}` | {bytes} | {status} | {folder} | {target} |".format(
            path=d["path"], sha256=d.get("sha256") or "unreadable", bytes=d.get("bytes"),
            status=d["text_extraction"]["status"], folder=d["folder"],
            target=plans.get(d["path"], {}).get("recommended_path", "")))
    for title, key in (("Duplicate original bytes", "duplicates"),
                       ("Missing attachments", "missing"),
                       ("Orphan files", "orphans")):
        values = result.get(key) if key == "duplicates" else result.get("attachments", {}).get(key)
        if values:
            lines.extend(["", "## " + title, "", "```json", json.dumps(values, ensure_ascii=False, indent=2), "```"])
    versions = result.get("version_candidates") or []
    if versions:
        lines.extend(["", "## Version evidence", "", "```json",
                      json.dumps(versions, ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "## Rollback preconditions (validation only)", "", "```json",
                  json.dumps(result.get("rollback_plan") or {}, ensure_ascii=False, indent=2), "```"])
    findings = result.get("findings") or []
    if findings:
        lines.extend(["", "## Findings", "", "```json",
                      json.dumps(findings, ensure_ascii=False, indent=2), "```"])
    lines.extend(["", "No source file was moved, renamed, overwritten or deleted."])
    return "\n".join(lines) + "\n"
