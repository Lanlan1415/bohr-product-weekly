"""Shared, standard-library utilities for source-bound academic review CLIs.

Derived from the module shared by the review packages (same loading, locator and
Harbor result contract).  This copy extends it for compliance-audit: an optional
PDF text fallback (PyMuPDF, then pypdf, when pdftotext is absent), a wider
heading vocabulary and a whitespace-tolerant quote locator.  Scientific verdicts
remain in the package's own engine.
"""
from __future__ import annotations

import bisect
import copy
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "source-review/v1"
EXIT_CODES = {"clean": 0, "review": 3, "blocked": 4, "undetermined": 5}
TEXT_KEYS = ("manuscript_text", "paper_text", "full_text", "source_text", "draft", "text")
BULKY_KEYS = {
    "text", "draft", "manuscript_text", "paper_text", "full_text", "source_text",
    "materials", "documents", "references", "evidence", "paragraphs", "claims",
    "output_contract", "case", "input", "inputs", "metadata_registry", "doi_registry",
}
SECTION_NAMES = (
    "abstract", "introduction", "background", "methods", "method", "methodology",
    "materials and methods", "results", "discussion", "conclusion", "conclusions",
    "limitations", "acknowledgements", "acknowledgments", "references", "bibliography",
    "appendix", "supplementary", "摘要", "引言", "前言", "方法", "材料与方法", "结果",
    "讨论", "结论", "局限", "参考文献", "附录", "补充材料",
)
# Headings seen in real extracted papers that the closed list above misses
# ("MATERIAL AND METHODS", "Patients and methods", "伦理审批声明", ...).  A heading
# that is not recognised turns into "no Methods section", which silently disables
# the subject/ethics rules; the cost of one false heading is a wrong section label
# on a sentence, the cost of a missed one is a missed HIGH-severity gap.
EXTRA_HEADING_RX = re.compile(
    r"(?:graphical\s+abstract|highlights|key\s+points|summary|keywords?|index\s+terms|"
    r"background|introduction|literature\s+review|related\s+work|"
    r"(?:materials?|material|patients?|subjects?|data|mice|animals|chemicals|reagents)?\s*(?:and|&|/)?\s*"
    r"(?:methods?|methodology)(?:\s*(?:and|&|/)\s*(?:materials?|patients?|subjects?|data|results?|procedures?|design))?|"
    r"experimental(?:\s*(?:section|methods?|procedures?|design|part|setup))?|"
    r"study\s+(?:design|population|setting|sample|cohort|participants?|subjects?|procedure)"
    r"(?:\s*(?:and|&)\s*(?:design|population|setting|participants?|subjects?|cohort|procedure))?|"
    r"materials?\s*(?:and|&)?\s*(?:reagents|chemicals)?|"
    r"statistical\s+(?:analysis|methods?)|data\s+(?:collection|analysis|sources?)|"
    r"results?\s*(?:and|&)?\s*(?:discussion)?|discussion\s*(?:and|&)?\s*(?:conclusions?|implications|limitations)?|"
    r"conclusions?|concluding\s+remarks|general\s+discussion|limitations|"
    r"acknowledge?ments?|funding|financial\s+support|funding\s+sources?|"
    r"author\s+contributions?|contributions?|"
    r"conflicts?\s+of\s+interest(?:\s+statement)?|competing\s+interests?|"
    r"declaration\s+of\s+(?:competing|conflicting)\s+interest|disclosures?|disclosure\s+statement|"
    r"declarations?|ethics\s+(?:approval|statement|declarations?)|ethical\s+(?:approval|considerations?|standards)|"
    r"informed\s+consent|consent\s+(?:to\s+participate|for\s+publication|to\s+publish)|consent|"
    r"data\s+availability(?:\s+statement)?|availability\s+of\s+(?:data|data\s+and\s+materials|supporting\s+data|data\s+and\s+code)|"
    r"data\s+sharing\s+statement|"
    r"code\s+availability|availability\s+of\s+(?:code|source\s+code|computational\s+code)|software\s+availability|"
    r"(?:ai|llm|generative\s+ai)[- ]use\s+(?:disclosure|statement|declaration)|(?:use|declaration)\s+of\s+(?:ai|generative\s+ai|ai[- ]based\s+tools|llms?)|"
    r"references|bibliography|literature\s+cited|works\s+cited|reference\s+list|cited\s+literature|"
    r"supplementary(?:\s+(?:materials?|information|data|methods?|figures?|tables?|references))?|"
    r"appendi(?:x|ces)|supporting\s+information|figure\s+legends|figure\s+captions?|table\s+captions?|legends|abbreviations|"
    r"clinical\s+trial\s+registration|trial\s+registration|"
    r"摘要|关键词|主题词|引言|前言|绪论|综述|文献综述|研究背景|"
    r"(?:研究对象|研究资料|资料|材料|实验材料|临床资料)(?:与|和)?(?:方法|资料)|研究方法|实验方法|研究设计|方法|实验|"
    r"结果(?:与|和)?讨论|结果|讨论|结论|总结|小结|局限|不足|展望|"
    r"致谢(?:语|说明)?|基金(?:项目|资助)?|资助|经费|作者贡献(?:声明|说明)?|贡献声明|利益冲突(?:声明|说明)?|竞争性利益(?:声明)?|"
    r"声明|伦理(?:审批|审查|声明|批准)(?:声明|说明)?|伦理声明|知情同意(?:声明|说明)?|"
    r"数据(?:可用性|共享|获取)(?:声明|说明)?|代码(?:可用性|共享)(?:声明|说明)?|参考文献|文献|附录|补充材料|图注|表注|缩略语|"
    r"临床试验注册|注册号)"
    r"\s*[.:：]?\s*", re.I)
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by",
    "from", "that", "this", "these", "those", "is", "are", "was", "were", "be", "been",
    "being", "as", "at", "we", "our", "us", "it", "its", "their", "they", "them", "than",
    "then", "there", "here", "into", "between", "among", "using", "used", "use", "based",
    "study", "studies", "paper", "article", "results", "result", "show", "showed", "shows",
    "found", "find", "demonstrate", "demonstrated", "significantly", "significant", "however",
    "also", "can", "could", "may", "might", "not", "no", "et", "al", "fig", "figure", "table",
    "的", "了", "和", "与", "在", "对", "为", "是", "我们", "本文", "研究", "结果", "显示",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: str | Path) -> tuple[Any, str | None]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig")), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{path} is not readable JSON: {type(exc).__name__}: {exc}"


def _pdf_fallback_text(path: Path) -> tuple[str, str | None]:
    """Extract PDF text with an optional Python backend, one form feed per page.

    Page separators are what makes the ``p.N`` part of a locator truthful.
    Neither library is assumed: when none imports, the caller gets an explicit
    limitation and the platform PDF/OCR tool remains the documented route.
    """
    fitz = _import_pymupdf()
    if fitz is not None:
        try:
            with fitz.open(str(path)) as handle:
                pages = [page.get_text("text") for page in handle]
            if any(page.strip() for page in pages):
                return "\f".join(pages), None
            return "", "PDF has no extractable text layer (scanned or image-only); run the platform OCR tool and pass its text output"
        except Exception as exc:  # a damaged PDF is a limitation, never a traceback
            return "", f"PDF extraction failed (PyMuPDF): {type(exc).__name__}: {exc}"
    try:
        from pypdf import PdfReader
    except Exception:
        return "", "PDF text backend unavailable (no pdftotext, PyMuPDF or pypdf); run the platform PDF/OCR tool and pass its text output"
    try:
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        if any(page.strip() for page in pages):
            return "\f".join(pages), None
        return "", "PDF has no extractable text layer (scanned or image-only); run the platform OCR tool and pass its text output"
    except Exception as exc:
        return "", f"PDF extraction failed (pypdf): {type(exc).__name__}: {exc}"


def read_text_file(path: str | Path) -> tuple[str, str | None]:
    """Read a material without importing anything from its directory.

    PDF extraction uses an installed pdftotext binary when available, then falls
    back to an optional Python PDF library (PyMuPDF, pypdf) when importable.
    Lack of any backend is an explicit limitation, never an invented text layer.
    """
    p = Path(path)
    try:
        if p.suffix.lower() == ".pdf":
            exe = shutil.which("pdftotext")
            pdftotext_error = "PDF text backend unavailable (no pdftotext); "
            if exe:
                try:
                    proc = subprocess.run([exe, "-layout", str(p), "-"], capture_output=True,
                                          timeout=120, check=False)
                except (OSError, subprocess.SubprocessError) as exc:
                    pdftotext_error = f"pdftotext failed: {type(exc).__name__}: {exc}"
                else:
                    if proc.returncode == 0 and proc.stdout.strip():
                        return proc.stdout.decode("utf-8", "replace"), None
                    detail = proc.stderr.decode("utf-8", "replace").strip()
                    pdftotext_error = "PDF extraction failed: " + (detail or f"pdftotext exit {proc.returncode}")
            if _HAS_PDF_FALLBACK:
                text, error = _pdf_fallback_text(p)
                if text:
                    return text, None
                return "", error or pdftotext_error
            return "", pdftotext_error + "run the platform PDF/OCR tool and pass its text output"
        return p.read_text(encoding="utf-8-sig"), None
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError) as exc:
        return "", f"material {p} could not be read: {type(exc).__name__}: {exc}"


def _import_pymupdf():
    """Import PyMuPDF quietly (new ``pymupdf`` name first; ``fitz`` prints a deprecation notice)."""
    import contextlib
    import io
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            import pymupdf  # PyMuPDF >= 1.24
            return pymupdf
        except Exception:
            pass
        try:
            import fitz  # older PyMuPDF
            return fitz
        except Exception:
            return None


def _pdf_fallback_available() -> bool:
    if _import_pymupdf() is not None:
        return True
    try:
        from pypdf import PdfReader  # noqa: F401
        return True
    except Exception:
        return False


_HAS_PDF_FALLBACK = _pdf_fallback_available()


def _path_value(value: Any, base: Path) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    p = Path(value)
    if not p.is_absolute():
        p = base / p
    return str(p)


def _record_text(record: dict, base: Path) -> tuple[str, str | None, str | None]:
    for key in TEXT_KEYS:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value, None, None
    for key in ("path", "file", "file_path", "source_path", "artifact"):
        path = _path_value(record.get(key), base)
        if path:
            text, error = read_text_file(path)
            return text, error, path
    return "", None, None


def material_records(case: dict, case_path: str | Path | None = None,
                     extra_materials: Iterable[str] | None = None) -> tuple[list[dict], list[str]]:
    """Return the primary manuscript first and all other readable sources after it.

    Only explicitly named text/material fields are consumed; prompts and domain labels
    are never treated as scientific evidence.
    """
    base = Path(case_path).resolve().parent if case_path else Path.cwd()
    records: list[dict] = []
    errors: list[str] = []
    seen: set[str] = set()

    def add(name: str, text: str, role: str, path: str | None = None) -> None:
        if not isinstance(text, str) or not text.strip():
            return
        digest = sha256_text(text)
        marker = path or digest
        if marker in seen:
            return
        seen.add(marker)
        records.append({"name": name, "role": role, "path": path, "text": text,
                        "sha256": digest, "chars": len(text)})

    for pos, value in enumerate(extra_materials or []):
        path = _path_value(value, Path.cwd())
        if not path:
            continue
        text, error = read_text_file(path)
        if error:
            errors.append(error)
        add(Path(path).name, text, "manuscript" if pos == 0 else "supplied_material", path)

    def existing_material_file(value: Any) -> str | None:
        """A short single-line string that resolves to an existing text/PDF sibling is a path, not prose."""
        if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value or len(value) > 400:
            return None
        candidate = Path(_path_value(value.strip(), base))
        try:
            if candidate.suffix.lower() in {".pdf", ".txt", ".md", ".markdown"} and candidate.is_file():
                return str(candidate)
        except OSError:
            pass
        return None

    def add_file(path: str, role: str, name: str | None = None) -> None:
        text, error = read_text_file(path)
        if error:
            errors.append(error)
        add(name or Path(path).name, text, role, path)

    direct = next((case.get(k) for k in TEXT_KEYS
                   if isinstance(case.get(k), str) and case.get(k).strip()), None)
    if direct and not records:
        direct_path = existing_material_file(direct)
        if direct_path:
            add_file(direct_path, "manuscript")
        else:
            add("case manuscript", direct, "manuscript")

    nested = case.get("manuscript") or case.get("paper") or case.get("document")
    if isinstance(nested, dict):
        text, error, path = _record_text(nested, base)
        if error:
            errors.append(error)
        add(str(nested.get("name") or nested.get("id") or "manuscript"), text, "manuscript", path)
    elif isinstance(nested, str) and nested.strip() and not records:
        nested_path = existing_material_file(nested)
        if nested_path:
            add_file(nested_path, "manuscript")
        else:
            add("manuscript", nested, "manuscript")

    if not records:
        for key in ("manuscript_path", "paper_path", "article_path", "file_path", "input_file", "pdf_path", "input_path"):
            path = existing_material_file(case.get(key))
            if path:
                add_file(path, "manuscript")
                break

    materials = case.get("materials") or case.get("documents") or case.get("artifacts") or case.get("files") or case.get("input_files") or []
    if isinstance(materials, dict):
        materials = list(materials.values())
    if isinstance(materials, list):
        for pos, item in enumerate(materials):
            if isinstance(item, str):
                item = {"path": item}
            if not isinstance(item, dict):
                errors.append(f"material entry {pos} has unsupported type {type(item).__name__}")
                continue
            text, error, path = _record_text(item, base)
            if error:
                errors.append(error)
            name = str(item.get("name") or item.get("id") or (Path(path).name if path else f"material-{pos+1}"))
            role = str(item.get("role") or item.get("kind") or item.get("type") or "supplied_material")
            add(name, text, role, path)

    if not records:
        for container_key in ("input", "inputs", "case"):
            nested_case = case.get(container_key)
            if isinstance(nested_case, dict):
                text = next((nested_case.get(k) for k in TEXT_KEYS
                             if isinstance(nested_case.get(k), str) and nested_case.get(k).strip()), None)
                if text:
                    add("nested case manuscript", text, "manuscript")
                    break

    non_manuscript = re.compile(r"guideline|guide(?:lines)?|期刊|指南|须知|comparison|corpus|前作|prior[_ -]?pub", re.I)

    def promotable(r: dict) -> bool:
        return not non_manuscript.search(str(r.get("role") or "") + " " + str(r.get("name") or ""))

    if len(records) > 1 and not any(r["role"].lower() == "manuscript" for r in records):
        manuscript_words = re.compile(r"manuscript|paper|article|full[ _-]?text|main[ _-]?text|稿件|论文|全文", re.I)
        primary = [r for r in records if promotable(r) and manuscript_words.search(r["name"] + " " + r["role"])]
        if primary:
            first = primary[0]
            first["role"] = "manuscript"
            records.remove(first)
            records.insert(0, first)
    if records and not any(r["role"].lower() == "manuscript" for r in records):
        candidates = [r for r in records if promotable(r)]
        if candidates:
            first = candidates[0]
            first["role"] = "manuscript"
            records.remove(first)
            records.insert(0, first)
    elif records:
        primary = next(r for r in records if r["role"].lower() == "manuscript")
        records.remove(primary)
        records.insert(0, primary)
    return records, errors


def source_documents(case: dict, materials: list[dict]) -> list[dict]:
    """Collect cited-source full texts separately from bibliographic metadata."""
    out: list[dict] = []
    for material in materials[1:]:
        out.append(dict(material))
    containers = [case.get(k) for k in
                  ("source_documents", "cited_sources", "external_sources", "evidence_sources", "sources")]
    for container in containers:
        entries = container.values() if isinstance(container, dict) else container
        if not isinstance(entries, (list, tuple)):
            continue
        for pos, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            text = next((entry.get(k) for k in ("text", "full_text", "source_text", "content")
                         if isinstance(entry.get(k), str) and entry.get(k).strip()), None)
            if not text:
                continue
            item = dict(entry)
            item.update({"name": str(entry.get("name") or entry.get("key") or entry.get("id") or f"source-{pos+1}"),
                         "text": text, "sha256": sha256_text(text), "chars": len(text)})
            out.append(item)
    unique = []
    seen = set()
    for item in out:
        marker = (str(item.get("doi") or "").lower(), item.get("sha256"))
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(item)
    return unique


def normalise_space(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def normalise_doi(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    doi = value.strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
    return doi.strip().strip("<>[]{}.,;，。；").lower()


def tokenize(text: Any) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,}|[\u3400-\u9fff]+", str(text or ""))]
    tokens: list[str] = []
    for word in words:
        if word in STOPWORDS or len(word) <= 2 and word.isascii():
            continue
        if re.fullmatch(r"[\u3400-\u9fff]+", word):
            if len(word) <= 3:
                if word not in STOPWORDS:
                    tokens.append(word)
            else:
                tokens.extend(word[i:i+2] for i in range(len(word)-1))
        else:
            tokens.append(word)
    return tokens


def overlap(claim: Any, evidence: Any) -> float:
    a, b = set(tokenize(claim)), set(tokenize(evidence))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a)


def f1(a_text: Any, b_text: Any) -> float:
    a, b = set(tokenize(a_text)), set(tokenize(b_text))
    if not a or not b:
        return 0.0
    common = len(a & b)
    if not common:
        return 0.0
    precision, recall = common / len(a), common / len(b)
    return 2 * precision * recall / (precision + recall)


class Document:
    """An immutable text snapshot with deterministic page/paragraph/sentence locators."""

    def __init__(self, text: str, name: str = "manuscript") -> None:
        self.name = name
        self.text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        self.sha256 = sha256_text(self.text)
        self._line_starts = [0]
        self._line_pages = [1]
        page = 1
        for match in re.finditer(r"\n|\f", self.text):
            if match.group() == "\n":
                self._line_starts.append(match.end())
                self._line_pages.append(page)
            else:
                page += 1
                if match.end() < len(self.text) and self.text[match.end()] == "\n":
                    self._line_starts.append(match.end() + 1)
                    self._line_pages.append(page)
        self.page_count = page
        self.spans: list[dict] = []
        self._build_spans()

    def page_at(self, offset: int) -> int:
        return self.text[:max(0, offset)].count("\f") + 1

    def line_at(self, offset: int) -> int:
        return max(1, bisect.bisect_right(self._line_starts, offset))

    def _section_before(self, offset: int) -> str:
        section = "front matter"
        for line in self.text[:offset].splitlines():
            title = self.heading(line)
            if title:
                section = title
        return section

    @staticmethod
    def heading(line: str) -> str | None:
        value = normalise_space(line).strip("#:：")
        if not value or len(value) > 120:
            return None
        plain = re.sub(r"^\d+(?:\.\d+)*[.)、]?\s*", "", value).strip()
        for name in SECTION_NAMES:
            if plain.lower() == name.lower() or (name in {"方法", "结果", "讨论", "结论", "参考文献", "摘要"}
                                               and plain.startswith(name) and len(plain) <= len(name) + 8):
                return plain
        if EXTRA_HEADING_RX.fullmatch(plain):
            return plain
        if re.match(r"^\d+(?:\.\d+)*\s+\S", value) and len(value.split()) <= 16:
            return plain
        return None

    @staticmethod
    def _flatten(text: str) -> tuple[str, list[int]]:
        """Search-friendly text: NFKC, de-hyphenated line breaks, single spaces.

        Returns the flattened text and, for each of its characters, the offset of
        the original character it came from, so a match can be located exactly.
        """
        import unicodedata
        flat: list[str] = []
        offsets: list[int] = []
        index = 0
        length = len(text)
        while index < length:
            char = text[index]
            if char == "-" and index + 1 < length and text[index + 1] == "\n" and index + 2 < length \
                    and text[index - 1:index].isalnum() and text[index + 2:index + 3].isalnum():
                index += 2  # a word broken at the line end: join it, drop nothing else
                continue
            if char.isspace():
                run = re.match(r"\s+", text[index:]).group(0)
                if flat and flat[-1] != " ":
                    flat.append(" ")
                    offsets.append(index)
                index += len(run)
                continue
            folded = unicodedata.normalize("NFKC", char)
            if folded in "\u201c\u201d\u2018\u2019":
                folded = '"'
            elif folded in "\u2013\u2014":
                folded = "-"
            elif folded == "\u2026":
                folded = "..."
            for piece in folded:
                flat.append(piece)
                offsets.append(index)
            index += 1
        return "".join(flat), offsets

    def locate_fuzzy(self, quote: str, hint: str | None = None) -> tuple[dict | None, str]:
        """Locate a quote allowing whitespace, line-wrap, quote-mark and dash differences.

        Returns ``(located, match)`` where match is ``exact`` (after the tolerated
        normalisations) or ``not_found``.  A paraphrase is never forced to match.
        When the quote occurs several times, the occurrence whose section matches
        ``hint`` (e.g. the section the reviewer named) is preferred over the first.
        """
        if not isinstance(quote, str) or not quote.strip():
            return None, "empty"
        flat_text, offsets = self._flatten(self.text)
        flat_quote, _ = self._flatten(quote)
        target = flat_quote.strip().casefold()
        if not target:
            return None, "empty"
        haystack = flat_text.casefold()
        wanted = (hint or "").casefold().strip()
        position = haystack.find(target)
        chosen = None
        while position >= 0:
            if position + len(target) <= len(offsets):
                start = offsets[position]
                span = min(self.spans, key=lambda s: abs(s["start"] - start)) if self.spans else None
                section = span["section"] if span else self._section_before(start)
                if chosen is None:
                    chosen = (position, span, section)
                if wanted and (wanted in section.casefold() or wanted in self._section_before(start).casefold()):
                    chosen = (position, span, section)
                    break
            position = haystack.find(target, position + 1)
        if chosen is None:
            return None, "not_found"
        position, span, section = chosen
        start = offsets[position]
        end = offsets[position + len(target) - 1] + 1
        return {"start": start, "end": end, "page": self.page_at(start),
                "line_start": self.line_at(start), "line_end": self.line_at(max(start, end - 1)),
                "paragraph": span["paragraph"] if span else None,
                "sentence_id": span["id"] if span else None,
                "section": span["section"] if span else self._section_before(start),
                "text": self.text[start:end]}, "normalized"

    def _build_spans(self) -> None:
        paragraph = 0
        sentence_no = 0
        section = "front matter"

        def add_chunk(raw: str, start: int, current_section: str, is_heading: bool = False) -> None:
            nonlocal sentence_no
            pieces = [raw] if is_heading else list(re.finditer(
                r".+?(?:[!?。！？](?=\s|$)|(?<![Ee][Tt] [Aa][Ll])(?<![A-Z])\.(?=\s|$)|$)", raw, re.S))
            for piece in pieces:
                value = piece if isinstance(piece, str) else piece.group(0)
                piece_start = 0 if isinstance(piece, str) else piece.start()
                if not value.strip():
                    continue
                lead = len(value) - len(value.lstrip())
                trail = len(value.rstrip())
                s = start + piece_start + lead
                e = start + piece_start + trail
                quote = self.text[s:e]
                if not quote:
                    continue
                sentence_no += 1
                self.spans.append({
                    "id": f"S{sentence_no:04d}", "text": quote, "start": s, "end": e,
                    "page": self.page_at(s), "line_start": self.line_at(s), "line_end": self.line_at(max(s, e-1)),
                    "paragraph": paragraph, "sentence": sentence_no,
                    "section": normalise_space(quote) if is_heading else current_section,
                    "kind": "heading" if is_heading else "sentence",
                })

        # Headings are separate spans and update the section for following text.
        # Blank lines create paragraphs, while PDF single-line wrapping stays intact.
        cursor = 0
        content_start: int | None = None
        content_lines: list[str] = []
        for line_match in re.finditer(r"[^\n\f]*(?:\n|\f|$)", self.text):
            line = line_match.group(0).rstrip("\n\f")
            if line_match.start() == line_match.end():
                break
            heading = self.heading(line)
            blank = not line.strip()
            if heading or blank:
                if content_lines and content_start is not None:
                    paragraph += 1
                    add_chunk("\n".join(content_lines), content_start, section)
                    content_lines, content_start = [], None
                if heading:
                    paragraph += 1
                    section = normalise_space(line).strip("#:：")
                    add_chunk(line, line_match.start(), section, True)
            else:
                if content_start is None:
                    content_start = line_match.start()
                content_lines.append(line)
            cursor = line_match.end()
        if content_lines and content_start is not None:
            paragraph += 1
            add_chunk("\n".join(content_lines), content_start, section)

    def locator(self, span: dict) -> str:
        return (f"p.{span['page']}; {span['section']}; para {span['paragraph']}; "
                f"sentence {span['sentence']}; lines {span['line_start']}-{span['line_end']}")

    def evidence(self, span: dict, source: str | None = None) -> dict:
        return {"source": source or self.name, "quote": span["text"], "locator": self.locator(span),
                "page": span["page"], "paragraph": span["paragraph"], "sentence_id": span["id"],
                "start": span["start"], "end": span["end"], "exact_match": True}

    def find_quote(self, quote: str) -> tuple[dict | None, str]:
        if not isinstance(quote, str) or not quote.strip():
            return None, "empty"
        pos = self.text.find(quote)
        if pos >= 0:
            span = min(self.spans, key=lambda s: abs(s["start"] - pos)) if self.spans else None
            if span:
                located = dict(span)
                located.update({"text": quote, "start": pos, "end": pos + len(quote),
                                "page": self.page_at(pos), "line_start": self.line_at(pos),
                                "line_end": self.line_at(pos + len(quote) - 1)})
                return located, "exact"
        target = normalise_space(quote).casefold()
        for span in self.spans:
            if normalise_space(span["text"]).casefold() == target:
                return span, "whitespace_normalized"
        return None, "not_found"

    def section_spans(self, pattern: str, include_headings: bool = False) -> list[dict]:
        rx = re.compile(pattern, re.I)
        return [s for s in self.spans if rx.search(str(s["section"]))
                and (include_headings or s["kind"] != "heading")]


def field_names(contract: Any) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    if contract is None:
        return [], warnings
    if isinstance(contract, dict):
        raw = list(contract)
    elif isinstance(contract, str):
        raw = [contract]
    elif isinstance(contract, (list, tuple)):
        raw = list(contract)
    else:
        return [], [f"output_contract has unsupported type {type(contract).__name__}"]
    fields: list[str] = []
    for pos, entry in enumerate(raw):
        if isinstance(entry, str):
            name = entry.strip()
        elif isinstance(entry, dict):
            name = str(entry.get("field") or entry.get("name") or entry.get("key") or "").strip()
        else:
            name = ""
        if name:
            if name not in fields:
                fields.append(name)
        else:
            warnings.append(f"output_contract entry {pos} has no usable field/name/key")
    return fields, warnings


def complete_contract(result: dict, case: dict, aliases: dict[str, str] | None = None) -> dict:
    """Complete fields with engine value > explicit case value > null + limits.

    The original case identity and contract are authoritative; a spec can never
    rebrand them.  Contract completion also runs on structured refusals.
    """
    result = dict(result)
    result["case_id"] = case.get("case_id") if isinstance(case, dict) else None
    limits = result.setdefault("limits", [])
    if not isinstance(limits, list):
        limits = result["limits"] = [str(limits)]
    fields, warnings = field_names(case.get("output_contract") if isinstance(case, dict) else None)
    limits.extend(w for w in warnings if w not in limits)
    if isinstance(case, dict) and "output_contract" in case:
        result["output_contract"] = copy.deepcopy(case["output_contract"])
    result["output_contract_fields"] = fields
    aliases = aliases or {}
    for field in fields:
        if result.get(field) is not None:
            continue
        alias = aliases.get(field)
        if alias and result.get(alias) is not None:
            result[field] = copy.deepcopy(result[alias])
        elif field in case and case.get(field) is not None and field not in BULKY_KEYS:
            result[field] = copy.deepcopy(case[field])
        else:
            result[field] = None
            note = f"output_contract field '{field}' remains null: no evidenced value from this run"
            if note not in limits:
                limits.append(note)
    ordered = {"case_id": result["case_id"]}
    ordered.update(result)
    return ordered


def severity_counts(findings: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for finding in findings:
        severity = str(finding.get("severity") or "undetermined")
        if severity != "undetermined":
            counts[severity] = counts.get(severity, 0) + 1
    return dict(sorted(counts.items()))


def finalise_findings(findings: Iterable[dict]) -> list[dict]:
    unique: list[dict] = []
    seen = set()
    for finding in findings:
        item = dict(finding)
        marker = json.dumps({k: item.get(k) for k in
                             ("rule", "location", "excerpt", "claim_id", "reference_key", "facet")},
                            ensure_ascii=False, sort_keys=True, default=str)
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(item)
    unique.sort(key=lambda f: (str(f.get("location") or "zzz"), str(f.get("rule") or ""),
                               str(f.get("claim_id") or ""), str(f.get("excerpt") or "")))
    for pos, finding in enumerate(unique, 1):
        finding.setdefault("id", f"F{pos:03d}")
        finding.setdefault("severity", "medium")
        finding.setdefault("verdict", "evidence_gap")
        finding.setdefault("basis", "source-bound deterministic review rule")
        finding.setdefault("fix", "Inspect the quoted source and revise or supply the missing evidence.")
        finding.setdefault("location", None)
        finding.setdefault("excerpt", None)
    return unique


def result_state(findings: list[dict], passed: list[Any], pending: list[Any], not_checked: list[Any]) -> dict:
    return {"passed": passed,
            "problems": [f.get("id") for f in findings if f.get("severity") in {"high", "medium", "low"}],
            "pending_review": pending, "not_checked": not_checked}


def write_artifacts(out_dir: str | Path, result: dict) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=False)
    (out / "result.json").write_text(payload + "\n", encoding="utf-8")
    lines = ["# Academic compliance review report (学术规范与合规审查报告)", "",
             f"Case: {result.get('case_id')}",
             f"Status: {result.get('status')} - {result.get('status_reason') or ''}", ""]
    findings = result.get("audit_report") or result.get("findings") or []
    if not findings:
        lines.extend(["No manuscript findings are reported on this run (see limits / pending review below).", ""])
    for finding in findings:
        lines.extend([f"## {finding.get('id', '')} {finding.get('rule', finding.get('category', ''))}",
                      f"- Severity: {finding.get('severity')}",
                      f"- Type: {finding.get('finding_type_label') or finding.get('finding_type') or 'insufficient_evidence'}",
                      f"- Location: {finding.get('location')}",
                      f"- Excerpt: {finding.get('excerpt')}",
                      f"- Verdict: {finding.get('verdict')}",
                      f"- Basis: {finding.get('basis')}",
                      f"- Action: {finding.get('fix') or finding.get('suggestion')}", ""])
    state = result.get("result_state") or {}
    if state.get("pending_review"):
        lines.extend(["## Pending review", ""] + [f"- {x}" for x in state["pending_review"]] + [""])
    if result.get("limits"):
        lines.extend(["## Limits", ""] + [f"- {x}" for x in result["limits"]])
    markdown = "\n".join(lines) + "\n"
    (out / "audit_report.md").write_text(markdown, encoding="utf-8")
    (out / "review_report.md").write_text(markdown, encoding="utf-8")
    log = {"case_id": result.get("case_id"), "status": result.get("status"),
           "checked": result.get("checked"), "change_records": result.get("change_records") or [],
           "deterministic": True, "network_metadata_refresh": bool(result.get("network_metadata_refresh", False))}
    (out / "run_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def refused(case: dict, out_dir: str | Path, rule: str, message: str,
            aliases: dict[str, str] | None = None) -> dict:
    finding = {"id": "RUN01", "rule": rule, "category": "run_state", "severity": "high",
               "finding_type": "insufficient_evidence", "finding_type_label": "证据不足",
               "verdict": "undetermined", "location": None, "excerpt": None,
               "basis": message, "fix": "Provide readable source material and rerun; no scientific verdict was inferred.",
               "suggestion": "Provide readable source material and rerun; no scientific verdict was inferred."}
    evidence_bounds = {"excerpts": [], "citation_evidence": [], "pending_review": [message]}
    result_state = {"passed": [], "problems": [], "pending_review": [message],
                    "not_checked": ["all scientific review facets"], "status": "undetermined",
                    "status_reason": message}
    result = {"schema_version": SCHEMA_VERSION, "case_id": case.get("case_id") if isinstance(case, dict) else None,
              "status": "undetermined", "ok": False, "status_reason": message,
              "summary": {"case_id": case.get("case_id") if isinstance(case, dict) else None, "status": "undetermined",
                          "status_label": "未确定", "status_reason": message, "facets_total": 0, "facets_checked": 0,
                          "facet_counts": {"pass": 0, "problem": 0, "pending": 0, "not_checked": 0},
                          "declared_items_total": 0, "declared_items_checked": 0,
                          "declared_item_counts": {"pass": 0, "problem": 0, "pending": 0, "not_checked": 0},
                          "findings_total": 0, "severity_counts": {}, "finding_type_counts": {}, "most_severe_findings": []},
              "审查报告": [], "依据与边界": evidence_bounds, "结果状态": result_state,
              "findings": [finding], "audit_report": [], "severity_counts": {},
              "evidence_bounds": evidence_bounds,
              "uncertainty": [{"reason": message, "needed": "readable source material"}],
              "result_state": result_state,
              "sources": [], "checked": {}, "limits": [message],
              "change_records": [{"stage": "refusal", "action": "write_structured_undetermined_result",
                                  "values_fabricated": False}]}
    result = complete_contract(result, case if isinstance(case, dict) else {}, aliases)
    write_artifacts(out_dir, result)
    return result


def summary_for_stdout(result: dict) -> str:
    return json.dumps({"case_id": result.get("case_id"), "status": result.get("status"),
                       "findings": len(result.get("findings") or []),
                       "audit_report": len(result.get("audit_report") or []),
                       "undetermined": len(result.get("uncertainty") or [])}, ensure_ascii=False)
