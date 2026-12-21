"""Read-only adapter for organizer-authorized retained material packages.

The official entry is always the original case.json.  This module discovers
actual files below /input/materials, /input/files and material roots declared
by the case, parses bounded streams, deduplicates files by content hash/source
identity and maps explicit graph/workflow/import evidence.  It never calls a
remote service.  Raw payloads stay on disk: result.json receives SHA-256,
bounded structural summaries and replay locators instead of full responses.

    python -B -I -X utf8 /skills/weekly-skill/scripts/search_cli.py \
        --case /input/case.json --out /app/output
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from pathlib import Path

SCHEMA_VERSION = "multi-db-material-adapter/v3"
FORMATS = {".json", ".jsonl", ".ndjson", ".csv", ".txt", ".md"}
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_RECORDS_PER_SOURCE = 20000
MAX_JSON_DEPTH = 40
MAX_SUMMARY_ITEMS = 50
MAX_STRING_CHARS = 300
MAX_RAW_INLINE_CHARS = 512
MAX_OUTPUT_BYTES = 32 * 1024 * 1024
MAX_OPEN_FILES = 4000
SOURCE_ALIASES = {
    "europe pmc": "europepmc", "europe-pmc": "europepmc", "epmc": "europepmc",
    "cross ref": "crossref", "cross-ref": "crossref", "semantic scholar": "semantic_scholar",
    "semantic-scholar": "semantic_scholar", "s2": "semantic_scholar",
}
CONTAINER_KEYS = {"records", "results", "message", "items", "works", "entries", "data", "documents"}
METADATA_KEYS = {
    "case_id", "mode", "output_contract", "required_sources", "required_fields",
    "databases", "source_priority", "query", "research_question", "topic", "queries",
    "materials", "files", "material_root", "material_roots", "materials_dir",
    "reference_graph", "reference_graph_ref", "workflows", "workflow",
    "query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow",
    "incremental_import", "incremental_import_state", "incremental_import_states",
    "import_state", "import_states", "import_states_ref", "organizer_local",
}


def source_name(value):
    text = str(value or "unknown").strip()
    return SOURCE_ALIASES.get(text.lower(), re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "unknown")


def _list_values(value):
    return value if isinstance(value, list) else [value]


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def summary(value, depth=0):
    """A small structural digest, never a substitute for a scientific answer."""
    if depth >= 4:
        return {"type": "truncated", "reason": "summary depth limit"}
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return {"type": "string", "length": len(value), "sha256": sha256_bytes(value.encode("utf-8")),
                "excerpt": value[:160]}
    if isinstance(value, list):
        return {"type": "array", "count": len(value),
                "item_types": sorted({type(item).__name__ for item in value[:MAX_SUMMARY_ITEMS]}),
                "sample": [summary(item, depth + 1) for item in value[:3]]}
    if isinstance(value, dict):
        keys = sorted(value)[:MAX_SUMMARY_ITEMS]
        return {"type": "object", "keys": keys, "key_count": len(value),
                "values": {str(key): summary(value[key], depth + 1) for key in keys[:4]}}
    return {"type": type(value).__name__}


def compact(value, max_items=MAX_SUMMARY_ITEMS, max_string=MAX_STRING_CHARS, depth=0):
    """Bound workflow/state evidence while preserving actual declared values."""
    if depth >= 4:
        return {"truncated": True, "reason": "evidence depth limit"}
    if isinstance(value, str):
        if len(value) <= max_string:
            return value
        return {"truncated": True, "length": len(value), "sha256": sha256_bytes(value.encode("utf-8")),
                "excerpt": value[:max_string]}
    if isinstance(value, list):
        items = [compact(item, max_items, max_string, depth + 1) for item in value[:max_items]]
        if len(value) > max_items:
            items.append({"truncated": True, "omitted_items": len(value) - max_items})
        return items
    if isinstance(value, dict):
        items = list(value.items())[:max_items]
        return {str(key): compact(item, max_items, max_string, depth + 1)
                for key, item in items} | (
            {"_truncated_keys": len(value) - max_items} if len(value) > max_items else {})
    return value


def _missing(name, path, reason):
    return {"name": name, "path": path, "status": "unavailable", "value": None,
            "reason": reason, "limits": ["No retained evidence; no value was inferred"]}


def _safe_roots(case, case_path):
    bases = [case_path.parent.resolve(), Path("/input").resolve(), Path("/app/work").resolve()]
    roots = []
    declared = []
    for key in ("material_roots", "materials_dirs"):
        declared.extend(case.get(key) if isinstance(case.get(key), list) else [])
    for key in ("material_root", "materials_dir", "files_dir", "materials", "files"):
        value = case.get(key)
        if isinstance(value, str):
            declared.append(value)
        elif isinstance(value, list):
            declared.extend(value)
    for value in declared:
        if not isinstance(value, str) or not value.strip():
            continue
        path = Path(value.strip())
        candidates = [path] if path.is_absolute() else [base / path for base in bases]
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if any(resolved == base or base in resolved.parents for base in bases) and resolved not in roots:
                roots.append(resolved)
                break
    # Conventional organizer layout is the default; /input itself is not scanned
    # recursively so task.md, huge unrelated artifacts and case.json stay out.
    for base in bases[:2]:
        for name in ("materials", "files"):
            candidate = (base / name).resolve()
            if candidate.is_dir() and candidate not in roots:
                roots.append(candidate)
    return roots


class MaterialAdapter:
    def __init__(self, case, case_path, compact_mode=False):
        self.case = case
        self.case_path = Path(case_path).resolve()
        self.compact_mode = compact_mode
        self.roots = _safe_roots(case, self.case_path)
        self.files = []
        self.by_hash = {}
        self.by_hash_source = {}
        self.file_by_path = {}
        self.source_files = {}
        self.errors = []
        self.limits = []
        self.findings = []
        self.raw_inline = not compact_mode
        self.record_id_counts = {}
        self._load_graph_inputs()

    def _relative(self, path):
        try:
            return Path(path).resolve().relative_to(self.case_path.parent).as_posix()
        except ValueError:
            return str(path)

    def _ref(self, value):
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            for key in ("path", "file", "filename", "uri", "url"):
                if isinstance(value.get(key), str):
                    return value[key]
        return None

    def _resolve(self, value, must_exist=True):
        ref = self._ref(value)
        if not ref:
            return None, "material reference has no file path"
        path = Path(ref)
        candidates = [path] if path.is_absolute() else [self.case_path.parent / path, Path("/input") / ref]
        if path.parts and path.parts[0] in ("materials", "files"):
            for base in self.roots:
                candidates.append(base / Path(*path.parts[1:]))
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            allowed = any(resolved == base or base in resolved.parents for base in self.roots)
            if not allowed and resolved != self.case_path:
                return None, "material path is outside declared material roots"
            if resolved.is_file():
                return resolved, None
        return None, "referenced material file is missing" if must_exist else None

    def _source_hint(self, value, path):
        if isinstance(value, dict):
            for key in ("source", "database", "provider", "repository"):
                if value.get(key):
                    return source_name(value[key])
        text = str(value or "").lower() + " " + path.as_posix().lower()
        if "crossref" in text or re.search(r"(^|[/_-])cross[/_-]ref", text):
            return "crossref"
        if "europepmc" in text or re.search(r"(^|[/_-])epmc", text):
            return "europepmc"
        if "openalex" in text or "open_alex" in text:
            return "openalex"
        if "semantic" in text or re.search(r"(^|[/_-])s2([/_-]|$)", text):
            return "semantic_scholar"
        if "arxiv" in text:
            return "arxiv"
        if "publisher" in text:
            return "publisher"
        return "unknown"

    def _file_record(self, path, source="unknown", ref=None, explicit=False):
        try:
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                raise ValueError("material exceeds 64 MiB streaming bound")
            digest = sha256_file(path)
        except (OSError, ValueError) as exc:
            self.errors.append({"path": self._relative(path), "source": source, "error": str(exc)[:300]})
            return None
        ref = ref or self._relative(path)
        source = source if source != "unknown" else self._source_hint(None, path)
        identity = (digest, source)
        if identity in self.by_hash_source:
            old = self.by_hash_source[identity]
            old.setdefault("aliases", [])
            if ref not in old["aliases"]:
                old["aliases"].append(ref)
            if explicit:
                old["explicit_ref"] = True
                self.source_files.setdefault(source, set()).add(digest)
            self.file_by_path[str(path)] = old
            return old
        if digest in self.by_hash and self.by_hash[digest]["source"] == "unknown":
            unknown = self.by_hash.pop(digest)
            if unknown in self.files:
                self.files.remove(unknown)
        record = {"path": self._relative(path), "source": source, "sha256": digest,
                  "bytes": size, "format": path.suffix.lower(), "explicit_ref": explicit,
                  "aliases": [ref] if ref != self._relative(path) else [],
                  "record_count": 0, "parsed_records": 0, "status": "discovered"}
        self.files.append(record)
        self.by_hash[digest] = record
        self.by_hash_source[identity] = record
        self.file_by_path[str(path)] = record
        if explicit:
            self.source_files.setdefault(source, set()).add(digest)
        return record

    def _discover(self):
        for root in self.roots:
            try:
                paths = sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in FORMATS)
            except OSError as exc:
                self.errors.append({"path": str(root), "error": str(exc)[:300]})
                continue
            for path in paths[:MAX_OPEN_FILES]:
                self._file_record(path, self._source_hint(None, path))
            if len(paths) > MAX_OPEN_FILES:
                self.limits.append("material discovery stopped at 4000 files")

    def _iter_values(self, data):
        """Yield source-native records, not response envelopes."""
        if isinstance(data, list):
            for value in data:
                yield from self._iter_values(value)
            return
        if not isinstance(data, dict):
            yield data
            return
        nested = [(key, data[key]) for key in ("message", "result", "response", "payload", "resultList")
                  if isinstance(data.get(key), (dict, list))]
        if nested:
            for _, value in nested:
                yield from self._iter_values(value)
            return
        record_keys = [key for key in ("records", "results", "items", "works", "entries", "documents", "data", "result")
                       if isinstance(data.get(key), list)]
        if record_keys:
            # Prefer records/results over generic data when a response has both.
            key = next((k for k in ("records", "results", "items", "works", "entries", "documents", "result") if k in record_keys), record_keys[0])
            for value in data[key]:
                yield from self._iter_values(value)
            return
        if any(key in data for key in
               ("nodes", "edges", "links", "scope", "cursor", "imported", "checkpoint", "state", "workflows")):
            return
        if isinstance(data.get("references"), list) and not any(key in data for key in ("DOI", "doi", "title")):
            return
        yield data

    def _read_json(self, path, digest):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            return list(self._iter_values(data)), None
        except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
            return [], str(exc)[:300]

    def _read_jsonl(self, path, digest):
        rows, error = [], None
        try:
            with path.open(encoding="utf-8-sig") as handle:
                for number, line in enumerate(handle, 1):
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError as exc:
                        error = "invalid JSONL line %d: %s" % (number, exc)
                        break
                    rows.extend(self._iter_values(data))
                    if len(rows) >= MAX_RECORDS_PER_SOURCE:
                        error = "JSONL record bound reached"
                        break
        except (OSError, UnicodeError) as exc:
            error = str(exc)[:300]
        return rows, error

    def _read_csv(self, path, digest):
        try:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                return list(csv.DictReader(handle)), None
        except (OSError, UnicodeError, csv.Error) as exc:
            return [], str(exc)[:300]

    def _read_text(self, path, digest):
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            return [], str(exc)[:300]
        stripped = text.strip()
        if stripped.startswith(("{", "[")):
            try:
                return list(self._iter_values(json.loads(stripped))), None
            except json.JSONDecodeError:
                pass
        # TXT/MD are retained documents for review, not source-native retrieval
        # records.  Parsing them into a synthetic paper would violate the
        # "raw response is not an answer" boundary.
        if stripped:
            return [], None
        return [], None

    def _parse_file(self, record):
        path = Path(record["path"])
        if not path.is_absolute():
            path = self.case_path.parent / path
        fmt = record["format"]
        if fmt == ".json":
            rows, error = self._read_json(path, record["sha256"])
        elif fmt in (".jsonl", ".ndjson"):
            rows, error = self._read_jsonl(path, record["sha256"])
        elif fmt == ".csv":
            rows, error = self._read_csv(path, record["sha256"])
        else:
            rows, error = self._read_text(path, record["sha256"])
        if error:
            record["status"] = "partial" if rows else "error"
            record["error"] = error
            self.errors.append({"path": record["path"], "source": record["source"], "error": error})
        else:
            record["status"] = "parsed"
        record["record_count"] = len(rows)
        record["records"] = rows
        return rows

    def _explicit_sources(self):
        sources = self.case.get("sources")
        if not isinstance(sources, dict):
            return {}
        result = {}
        for name, payload in sources.items():
            payload = payload if isinstance(payload, dict) else {}
            source = source_name(name)
            refs = []
            for key in ("raw_response_ref", "response_ref", "raw_ref", "file", "path"):
                if self._ref(payload.get(key)):
                    refs.append((payload[key], key))
            for key in ("raw_response_refs", "response_refs", "files"):
                values = payload.get(key)
                if isinstance(values, list):
                    refs.extend((value, key) for value in values if self._ref(value))
            result[source] = {"payload": payload, "refs": refs}
        return result

    def load(self):
        explicit = self._explicit_sources()
        for source, info in explicit.items():
            for ref, key in info["refs"]:
                path, error = self._resolve(ref)
                if error:
                    self.errors.append({"path": self._ref(ref), "source": source, "error": error})
                    continue
                self._file_record(path, source, self._ref(ref), explicit=True)
        self._discover()
        files_by_source = {source: set() for source in explicit}
        parsed = []
        for record in self.files:
            rows = self._parse_file(record)
            parsed.append((record, rows))
            if record["source"] != "unknown":
                files_by_source.setdefault(record["source"], set()).add(record["sha256"])
        # Assign unknown files only when the declared structure gives evidence.
        for source, info in explicit.items():
            payload = info["payload"]
            for key in ("file", "path", "directory", "dir"):
                ref = payload.get(key)
                if isinstance(ref, str):
                    path, _ = self._resolve(ref, must_exist=False)
                    if path:
                        for record, _ in parsed:
                            candidate = Path(record["path"])
                            candidate = candidate if candidate.is_absolute() else self.case_path.parent / candidate
                            try:
                                candidate.resolve().relative_to(path.resolve())
                            except (ValueError, OSError):
                                continue
                            if record["source"] == "unknown":
                                record["source"] = source
                                files_by_source.setdefault(source, set()).add(record["sha256"])
        # Unknown provenance is retained, never guessed into Crossref/EuropePMC.
        for record, rows in parsed:
            source = record["source"]
            if source == "unknown":
                continue
            for row in rows:
                if not isinstance(row, dict):
                    row = {"value": row, "_non_object": True}
                locator = {"path": record["path"], "sha256": record["sha256"],
                           "format": record["format"], "record_index": record["parsed_records"]}
                if not self.compact_mode:
                    locator["record_excerpt"] = compact(row, max_items=12, max_string=120)
                source_info = explicit.get(source, {"payload": {}})
                payload = source_info.get("payload", {})
                row = dict(row)
                row.setdefault("_material_locator", locator)
                # A file is evidence only for its own declared source identity.
                rid = str(row.get("id") or row.get("record_id") or row.get("paperId") or row.get("pmid")
                          or row.get("DOI") or row.get("doi") or row.get("title") or "row-%06d" % record["parsed_records"])
                self.record_id_counts[rid] = self.record_id_counts.get(rid, 0) + 1
                if self.record_id_counts[rid] > 1:
                    row["_material_duplicate"] = True
                source_info.setdefault("_loaded_rows", []).append(row)
                record["parsed_records"] += 1
        # Graph/state documents can contain scientific records; if they are not
        # already assigned to a source, expose the document separately and do not
        # silently add their metadata as retrieval hits.
        for record, rows in parsed:
            if record["source"] == "unknown":
                record["status"] = "retained_document"
        # Free parsed bodies before serialising the protocol mapping.  Locators
        # and hashes are sufficient; material_probe.py re-reads on demand.
        for record, _ in parsed:
            record.pop("records", None)
        output_sources = {}
        output_names = sorted(set(explicit) | {f["source"] for f in self.files if f["source"] != "unknown"})
        for source in output_names:
            info = explicit.get(source, {"payload": {}})
            payload = dict(info["payload"])
            rows = info.get("_loaded_rows", [])
            inline = payload.get("records") or payload.get("results") or []
            if isinstance(inline, dict):
                inline = list(self._iter_values(inline))
            seen = {canonical_json(row) for row in rows}
            rows.extend(row for row in inline if canonical_json(row) not in seen)
            # Deduplicate repeated observations for the same source using stable
            # native IDs first, then the exact canonical record.  Distinct
            # source identities remain distinct observations for global merge.
            unique_rows, source_ids, source_payloads = [], set(), set()
            for row in rows:
                native_id = next((str(row.get(key)) for key in
                                  ("id", "record_id", "paperId", "pmid", "DOI", "doi", "pmcid", "arxiv_id")
                                  if row.get(key) not in (None, "")), None)
                fingerprint = canonical_json({k: v for k, v in row.items() if not k.startswith("_")})
                if (native_id and native_id in source_ids) or fingerprint in source_payloads:
                    continue
                if native_id:
                    source_ids.add(native_id)
                source_payloads.add(fingerprint)
                unique_rows.append(row)
            rows = unique_rows
            if rows:
                payload.pop("results", None)
                payload["records"] = rows
            else:
                payload.setdefault("records", [])
                payload.pop("results", None)
            payload["_material_files"] = [{"path": f["path"], "sha256": f["sha256"], "bytes": f["bytes"],
                                            "record_count": f["record_count"], "summary": summary(f)}
                                           for f in self.files if f["source"] == source]
            payload.setdefault("status", "ok" if any(f["status"] == "parsed" for f in self.files if f["source"] == source) else "missing")
            output_sources[source] = payload
        return output_sources

    def _graph_inputs(self):
        values = []
        for key in ("reference_graph", "references", "citation_graph"):
            if key in self.case:
                values.append((key, self.case[key]))
        ref = self.case.get("reference_graph_ref") or self.case.get("references_ref")
        if self._ref(ref):
            values.append(("reference_graph_ref", ref))
        for key in ("workflows", "workflow"):
            if key in self.case:
                values.append((key, self.case[key]))
        for key in ("incremental_import_states_ref", "incremental_import_state_ref",
                    "import_states_ref", "import_state_ref"):
            ref = self.case.get(key)
            if self._ref(ref):
                values.append((key, ref))
        for key in ("incremental_import", "incremental_import_state", "incremental_import_states",
                    "import_state", "import_states"):
            if key in self.case:
                values.append((key, self.case[key]))
        return values

    def _load_graph_inputs(self):
        # Load explicit graph/workflow/import refs before source rows so metadata
        # files are never misclassified as retrieval results.
        self.metadata_docs = {}
        self.metadata_errors = []
        for name, value in self._graph_inputs():
            if name.endswith("_ref") and self._ref(value):
                path, error = self._resolve(value)
                if error:
                    self.metadata_errors.append(_missing(name, self._ref(value), error))
                    continue
                try:
                    record = {"path": self._relative(path), "sha256": sha256_file(path),
                              "bytes": path.stat().st_size, "format": path.suffix.lower()}
                    if path.suffix.lower() in (".jsonl", ".ndjson"):
                        data = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
                    elif path.suffix.lower() == ".csv":
                        with path.open(encoding="utf-8-sig", newline="") as handle:
                            data = list(csv.DictReader(handle))
                    elif path.suffix.lower() in (".txt", ".md"):
                        data = {"path": self._relative(path), "sha256": record["sha256"],
                                "text_sha256": sha256_bytes(path.read_bytes()),
                                "retained_text": True}
                    else:
                        data = json.loads(path.read_text(encoding="utf-8-sig"))
                except (OSError, UnicodeError, json.JSONDecodeError, csv.Error) as exc:
                    self.metadata_errors.append(_missing(name, self._ref(value), str(exc)[:300]))
                    continue
                self.metadata_docs[name] = {"value": data, "path": self._relative(path),
                                             "sha256": record["sha256"], "bytes": record["bytes"],
                                             "source_ref": self._ref(value)}

    def _workflow_value(self, case_key):
        for key in (case_key, "workflows"):
            value = self.case.get(key)
            if value is None and key == "workflows":
                value = self.case.get("workflow")
            if value is not None:
                if isinstance(value, dict) and case_key in value:
                    return compact(value[case_key]), key
                if key == case_key or isinstance(value, dict):
                    return compact(value), key
        doc = self.metadata_docs.get("workflows") or self.metadata_docs.get("workflow")
        if doc:
            value = doc["value"]
            if isinstance(value, dict):
                value = value.get(case_key, value)
            return compact(value), doc["path"]
        return None, None

    def protocol_mapping(self):
        required = self.case.get("output_contract") or []
        fields = list(required) if isinstance(required, (list, dict)) else [required]
        material_declared = any(key in self.case for key in
                                ("materials", "files", "material_root", "material_roots", "materials_dir"))
        raw_refs = [ref for info in self._explicit_sources().values()
                    for ref, _ in info["refs"]]
        if self.roots or raw_refs or material_declared:
            graph = self.case.get("reference_graph")
            graph_ref = self.case.get("reference_graph_ref")
            graph_info_ref = None
            if graph is None:
                doc = self.metadata_docs.get("reference_graph") or self.metadata_docs.get("reference_graph_ref")
                if doc:
                    graph = doc["value"]
                    graph_info_ref = doc
                elif isinstance(graph_ref, dict) and "value" in graph_ref:
                    graph = graph_ref["value"]
            graph_info = {"status": "retained" if graph is not None else "missing", "value": compact(graph),
                          "raw_payload_inlined": False, "limits": []}
            if graph_info_ref:
                graph_info["source_ref"] = graph_info_ref.get("source_ref")
                graph_info["source_locator"] = {key: graph_info_ref.get(key) for key in ("path", "sha256", "bytes")}
                if graph is not None:
                    graph_info["summary"] = summary(graph)
                # A reference graph is retained metadata, not a retrieval answer.
                # Keep only bounded explicit graph fields in the JSON result.
                if isinstance(graph, dict):
                    graph_info["value"] = {key: compact(graph[key], max_items=50, max_string=MAX_STRING_CHARS)
                                           for key in ("nodes", "edges", "links", "relations", "metadata")
                                           if key in graph}
                    for key in ("node_count", "edge_count", "directed", "schema_version"):
                        if key in graph:
                            graph_info[key] = graph[key]
                    graph_info["value_scope"] = "explicit retained graph fields; full payload available by sha256"
            if graph is None:
                graph_info["limits"].append("reference_graph was not supplied; no edges were inferred from text or topic similarity")
            elif isinstance(graph, dict):
                graph_info["node_count"] = graph.get("node_count", len(graph.get("nodes", [])) if isinstance(graph.get("nodes"), list) else None)
                edges = graph.get("edges", graph.get("links"))
                graph_info["edge_count"] = graph.get("edge_count", len(edges) if isinstance(edges, list) else None)
            workflows = {}
            for name in ("query", "reference", "iteration", "quality"):
                value, locator = self._workflow_value(name + "_workflow")
                workflows[name] = {"status": "retained" if value is not None else "missing", "value": value,
                                   "source_locator": locator, "limits": [] if value is not None else
                                   ["No explicit retained %s workflow; generated query plans are not execution evidence" % name]}
            states = None
            state_locator = None
            for key in ("incremental_import_states", "incremental_import_state", "incremental_import", "import_states", "import_state"):
                if key in self.case:
                    states = self.case[key]
                    state_locator = key
                    break
            if states is None:
                for doc_key in ("incremental_import_states_ref", "incremental_import_state_ref",
                                "import_states_ref", "import_state_ref", "incremental_import_states",
                                "incremental_import_state", "import_states", "import_state"):
                    if doc_key in self.metadata_docs:
                        states, state_locator = self.metadata_docs[doc_key]["value"], self.metadata_docs[doc_key]["path"]
                        break
            state_info = {"status": "retained" if states is not None else "missing", "value": compact(states),
                          "source_locator": state_locator, "scope": "organizer-local only",
                          "remote_sync_claimed": False,
                          "limits": [] if states is not None else ["No organizer-local incremental import state was supplied"]}
            if states is not None:
                state_info["limits"].append("State describes the organizer-local retained snapshot only; it is not live database coverage")
            mapping = {"schema_version": SCHEMA_VERSION, "case_entry": "original /input/case.json",
                       "case_id": self.case.get("case_id"), "output_contract": self.case.get("output_contract"),
                       "required_output_fields": fields, "material_roots": [str(root) for root in self.roots],
                       "materials": compact(self.files), "reference_graph": graph_info,
                       "workflows": workflows, "incremental_import_states": state_info,
                       "on_demand_read": {"method": "python scripts/material_probe.py --case CASE --path PATH [--record N]",
                                          "rule": "use path + sha256 locator; do not copy raw_response into model context"},
                       "limits": list(self.limits) + [error["reason"] for error in self.metadata_errors]}
            return mapping
        # Old inline-only cases keep the v1 shape; unknown required fields are
        # handled by output_contract echo rather than invented material data.
        return {"schema_version": SCHEMA_VERSION, "case_entry": "original /input/case.json",
                "case_id": self.case.get("case_id"), "output_contract": self.case.get("output_contract"),
                "required_output_fields": fields, "material_roots": [], "materials": [],
                "reference_graph": {"status": "not_requested", "value": None, "limits": []},
                "workflows": {name: {"status": "not_requested", "value": None, "limits": []}
                              for name in ("query", "reference", "iteration", "quality")},
                "incremental_import_states": {"status": "not_requested", "value": None,
                                               "scope": "organizer-local only", "remote_sync_claimed": False,
                                               "limits": []}, "limits": []}

    def attach(self, result):
        mapping = self.protocol_mapping()
        result["material_manifest"] = mapping["materials"]
        result["reference_graph"] = mapping["reference_graph"]
        result["query_workflow"] = mapping["workflows"]["query"]
        result["reference_workflow"] = mapping["workflows"]["reference"]
        result["iteration_workflow"] = mapping["workflows"]["iteration"]
        result["quality_workflow"] = mapping["workflows"]["quality"]
        result["incremental_import_states"] = mapping["incremental_import_states"]
        result["protocol_mapping"] = mapping
        result["material_errors"] = self.errors
        result["limits"].extend(self.limits)
        result["limits"].extend(error["reason"] for error in self.metadata_errors)
        if self.errors:
            result["findings"].append({"rule": "multidb.material_unavailable", "severity": "high",
                                       "count": len(self.errors), "entries": compact(self.errors)})
            if result["status"] == "clean":
                result["status"] = "review"
        # Replace bulky inline raw records only for file-derived rows.  Legacy
        # inline records keep their previous shape and regression hashes.
        for work in result.get("merged_records", []):
            for observation in work.get("source_records", []):
                raw = observation.get("raw_record")
                locator = raw.get("_material_locator") if isinstance(raw, dict) else None
                if not locator:
                    locator = observation.get("raw_response_ref")
                if isinstance(locator, dict):
                    locator = {key: locator.get(key) for key in ("path", "sha256", "format", "record_index")}
                    clean = {key: value for key, value in raw.items() if not key.startswith("_") and key != "text"}
                    # Bounded normalized record only; the actual payload remains
                    # replayable through path+sha256+record_index.
                    clean = compact(clean, max_items=50, max_string=MAX_RAW_INLINE_CHARS)
                    clean = {key: value for key, value in clean.items()
                             if not (isinstance(value, dict) and value.get("truncated"))}
                    observation["raw_record"] = clean if self.raw_inline else {"record_id": observation.get("record_id")}
                    observation["raw_response_ref"] = locator
                    observation["raw_response_sha256"] = locator["sha256"]
                    observation["raw_response_summary"] = {"format": locator["format"], "record_index": locator["record_index"]}
                    observation["raw_payload_inlined"] = False
                    observation["on_demand_reader"] = {"script": "scripts/material_probe.py", "case": str(self.case_path),
                                                       "path": locator["path"], "sha256": locator["sha256"],
                                                       "record_index": locator["record_index"]}
            # evidence_records aliases source_lineage objects from source_records.
        for evidence in result.get("evidence_records", []):
            for observation in evidence.get("source_lineage", []):
                if "raw_response_ref" in observation:
                    evidence.setdefault("raw_response_ref", observation["raw_response_ref"])
        return result


def run_case(case, case_path, compact=False):
    """Return (result, adapter); caller performs output_contract echo."""
    import federated_search
    adapter = MaterialAdapter(case, case_path, compact_mode=compact)
    sources = adapter.load()
    spec = dict(case)
    required = [source_name(s) for s in _list_values(case.get("required_sources") or case.get("databases"))]
    if required:
        spec["required_sources"] = required
    if sources or isinstance(case.get("sources"), dict):
        spec["sources"] = sources
    spec["_material_adapter"] = True
    if compact:
        spec["_compact_results"] = True
    result = federated_search.run(spec)
    return adapter.attach(result), adapter
