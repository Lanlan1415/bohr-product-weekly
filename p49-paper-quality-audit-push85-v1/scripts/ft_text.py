"""Input discovery, page-aware text extraction, section/sentence indexing, and citation parsing.

Quote invariant: every `quote` produced here is whitespace-normalized text taken directly from
the extracted source (doc_text for manuscript quotes, ref_doc doc_text for cited-source quotes),
so `_norm_ws(quote) in _norm_ws(source_text)` always holds. Page numbers are reported only for
paginated sources (PDF with real page boundaries); non-paginated files use line/section locators.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

TEXT_EXTS = {".pdf", ".txt", ".md", ".tex", ".docx"}
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s<>\"'\]\}]+", re.I)

MONTHS = {
    "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
    "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november",
    "dec", "december",
}
AY_STOP = MONTHS | {
    "figure", "figures", "fig", "figs", "table", "tables", "tab", "section", "sec", "equation",
    "eq", "eqs", "theorem", "lemma", "proposition", "corollary", "algorithm", "example", "appendix",
    "supplementary", "chapter", "step", "phase", "part", "group", "arm", "model", "type", "case",
    "year", "volume", "vol", "issue", "page", "pp", "no", "version", "firmware", "grant",
    "irb", "ec", "usg", "nct", "nih", "nsf", "who", "fda", "nhs", "doi", "isbn", "issn",
}
ABBREV = {
    "al", "et al", "eg", "e.g", "ie", "i.e", "fig", "figs", "eq", "eqs", "vs", "dr", "mr", "mrs",
    "prof", "st", "no", "nos", "approx", "ca", "dept", "jr", "sr", "inc", "ltd", "co", "resp", "incl",
}

HEADING_ALIASES = {
    "abstract": ({"abstract", "摘要"}, {"abstract"}),
    "introduction": ({"introduction", "background", "background and introduction", "introduction and background",
                      "引言", "前言", "研究背景"}, {"introduction"}),
    "methods": ({"methods", "method", "methodology", "materials and methods", "materials & methods",
                 "methods and materials", "experimental methods", "experimental procedures",
                 "experimental section", "methods and analysis", "study methods", "patients and methods",
                 "research methods", "methodology and methods", "方法", "研究方法", "材料与方法", "实验方法",
                 "数据与方法", "方法学"}, {"methods"}),
    "results": ({"results", "result", "findings", "结果", "实验结果"}, {"results"}),
    "results_discussion": ({"results and discussion", "results and discussions", "results & discussion",
                            "结果与讨论", "结果和分析", "结果与分析"}, {"results", "discussion"}),
    "discussion": ({"discussion", "general discussion", "讨论"}, {"discussion"}),
    "discussion_conclusion": ({"discussion and conclusion", "discussion and conclusions",
                               "conclusions and discussion", "general discussion and conclusions",
                               "讨论与结论"}, {"discussion", "conclusion"}),
    "conclusion": ({"conclusion", "conclusions", "concluding remarks", "conclusions and perspectives",
                    "summary and conclusions", "conclusion and future work", "conclusions and future work",
                    "结论", "总结", "结论与展望"}, {"conclusion"}),
    "limitations": ({"limitations", "study limitations", "limitations and future work", "limitations and future directions",
                     "局限性", "局限"}, {"limitations"}),
    "references": ({"references", "reference", "bibliography", "literature cited", "works cited",
                    "references and notes", "reference list", "references cited", "参考文献",
                    "参考文献列表"}, {"references"}),
    "acknowledgements": ({"acknowledgements", "acknowledgments", "acknowledgement", "acknowledgment", "致谢"},
                         {"acknowledgements"}),
    "appendix": ({"appendix", "appendices", "supplementary material", "supplementary materials",
                  "supplementary information", "supplementary methods", "supplementary appendix",
                  "附录", "补充材料"}, {"appendix"}),
    "declaration": ({"declarations", "declaration", "data availability", "availability of data and materials",
                     "availability of data", "code availability", "competing interests", "conflicts of interest",
                     "conflict of interest", "ethics statement", "ethics approval and consent to participate",
                     "ethics approval", "ethics approval and consent", "funding", "funding statement",
                     "authors' contributions", "authors’ contributions", "author contributions",
                     "credit authorship contribution statement", "consent for publication", "declarations ethics"},
                    {"declaration"}),
}

STRUCT_ABSTRACT_LABELS = {
    "background", "objectives", "objective", "aims", "aim", "methods", "design", "setting", "participants",
    "interventions", "main outcome measures", "results", "conclusions", "conclusion", "trial registration",
    "registration", "study design", "patients", "measurements", "findings", "background and objective",
    "背景", "目的", "方法", "结果", "结论",
}

_HEAD_ALIAS_LOOKUP = {}
for _canon, (_aliases, _tags) in HEADING_ALIASES.items():
    for _a in _aliases:
        _HEAD_ALIAS_LOOKUP[_a] = (_canon, set(_tags))


def norm_ws(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def strip_accents(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(ch))


def norm_surname(s: str) -> str:
    s = strip_accents(s).lower().replace("’", "'").replace("`", "'")
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", s)


def read_text_file(path: Path) -> tuple[str, str | None]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "", str(exc)
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return raw.decode(enc), None
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "non-UTF8 text decoded with latin-1 fallback"


def _read_docx(path: Path) -> tuple[str, str | None]:
    try:
        with zipfile.ZipFile(str(path)) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paras = []
        for p in root.iter(ns + "p"):
            txt = "".join(t.text or "" for t in p.iter(ns + "t"))
            if txt.strip():
                paras.append(txt)
        return "\n".join(paras), None
    except Exception as exc:
        return "", f"docx extraction failed: {exc}"


def _extract_pdf_pymupdf(path: Path):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return None, None, "pymupdf/fitz not installed"
    try:
        pages = []
        with fitz.open(str(path)) as doc:
            n = min(len(doc), 400)
            for i in range(n):
                pages.append(doc[i].get_text("text") or "")
            meta = doc.metadata or {}
        if sum(len(re.sub(r"\s", "", p)) for p in pages) >= 50:
            return pages, f"pymupdf", None, meta
        return None, None, "pymupdf returned almost no text layer", meta
    except Exception as exc:
        return None, None, f"pymupdf error: {exc}", {}


def _extract_pdf_pypdf(path: Path):
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "pypdf not installed"
    try:
        reader = PdfReader(str(path))
        pages = [(pg.extract_text() or "") for pg in reader.pages[:400]]
        if sum(len(re.sub(r"\s", "", p)) for p in pages) >= 50:
            return pages, None
        return None, "pypdf returned almost no text"
    except Exception as exc:
        return None, f"pypdf error: {exc}"


def _extract_pdf_pdftotext(path: Path):
    if not shutil.which("pdftotext"):
        return None, "pdftotext binary not found"
    try:
        proc = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, timeout=60)
        if proc.returncode != 0:
            return None, f"pdftotext exit {proc.returncode}"
        txt = proc.stdout.decode("utf-8", "replace")
        pages = txt.split("\f")
        if pages and not pages[-1].strip():
            pages = pages[:-1]
        if sum(len(re.sub(r"\s", "", p)) for p in pages) >= 50:
            return pages, None
        return None, "pdftotext returned almost no text"
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"pdftotext error: {exc}"


def extract_file(path, role: str = "manuscript") -> dict:
    """Extract page-aware text from a PDF/DOCX/TXT/MD/TEX/JSON file. Never raises."""
    path = Path(path)
    info = {"path": str(path), "role": role, "method": None, "pages": None, "page_texts": [],
            "chars": 0, "sha256": None, "limits": [], "empty_pages": [], "title_meta": ""}
    try:
        data = path.read_bytes()
        info["sha256"] = sha256_bytes(data)
        info["size_bytes"] = len(data)
    except OSError as exc:
        info["limits"].append(f"file unreadable: {exc}")
        return info
    ext = path.suffix.lower()
    pages = None
    method = None
    if ext == ".pdf":
        pages, method, err, meta = _extract_pdf_pymupdf(path)
        if meta:
            info["title_meta"] = str(meta.get("title") or "").strip()
        if not pages:
            info["limits"].append(str(err))
            pages, err2 = _extract_pdf_pypdf(path)
            if pages:
                method = "pypdf"
            else:
                info["limits"].append(str(err2))
                pages, err3 = _extract_pdf_pdftotext(path)
                if pages:
                    method = "pdftotext"
                else:
                    info["limits"].append(str(err3))
                    pages = []
                    method = "failed"
        info["pages"] = len(pages)
        info["page_texts"] = pages
        info["method"] = method
        info["empty_pages"] = [i + 1 for i, p in enumerate(pages) if len(re.sub(r"\s", "", p)) < 40]
        if info["empty_pages"]:
            info["limits"].append(
                f"PDF pages with little or no extractable text layer: {info['empty_pages'][:30]}"
                + (" (may contain scanned figures/tables; OCR needed for pixel text)" if info["chars"] else ""))
    elif ext == ".docx":
        txt, err = _read_docx(path)
        info["method"] = "docx_xml"
        if err:
            info["limits"].append(err)
        info["page_texts"] = txt.splitlines()
        info["pages"] = None
    elif ext == ".json":
        txt = ""
        try:
            payload = json.loads(data.decode("utf-8-sig"))
            found = _walk_text_strings(payload)
            txt = found[0] if found else ""
            if not txt:
                # treat nested string values joined only if they look like prose
                txts = [s for s in _all_strings(payload) if len(s) > 200]
                txt = "\n\n".join(txts)
        except Exception as exc:
            info["limits"].append(f"JSON text extraction failed: {exc}")
        info["method"] = "json_inline"
        info["page_texts"] = txt.splitlines()
        info["pages"] = None
    else:
        txt, err = read_text_file(path)
        if err:
            info["limits"].append(err)
        if ext == ".tex":
            txt = _clean_latex(txt)
            info["method"] = "latex_text"
        else:
            info["method"] = "plain_text"
        info["page_texts"] = txt.splitlines()
        info["pages"] = None
    info["chars"] = sum(len(p) for p in info["page_texts"])
    return info


def _clean_latex(txt: str) -> str:
    out = []
    for line in txt.splitlines():
        line = re.sub(r"(?<!\\)%.*$", "", line)
        line = re.sub(r"\\(?:textbf|textit|emph|mathbf)\{([^{}]*)\}", r"\1", line)
        line = line.replace("\\", "\\") if "\\section" in line or "\\begin" in line or "\\bibitem" in line else line
        out.append(line)
    return "\n".join(out)


def _walk_text_strings(value):
    keys = ("manuscript_text", "full_text", "paper_text", "draft", "text", "content", "manuscript")
    if isinstance(value, dict):
        for k in keys:
            if isinstance(value.get(k), str) and len(value[k]) > 200:
                return [value[k]]
        for child in value.values():
            r = _walk_text_strings(child)
            if r:
                return r
    elif isinstance(value, list):
        for item in value:
            r = _walk_text_strings(item)
            if r:
                return r
    return []


def _all_strings(value):
    if isinstance(value, str):
        return [value]
    out = []
    if isinstance(value, dict):
        for v in value.values():
            out.extend(_all_strings(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(_all_strings(v))
    return out


def collect_path_strings(value, out=None):
    if out is None:
        out = []
    if isinstance(value, str):
        s = value.strip()
        if Path(s).suffix.lower() in TEXT_EXTS | {".csv", ".json"} and len(s) < 500:
            out.append(s)
    elif isinstance(value, dict):
        for v in value.values():
            collect_path_strings(v, out)
    elif isinstance(value, list):
        for v in value:
            collect_path_strings(v, out)
    return out


def _bad_name_score(name: str) -> int:
    n = name.lower()
    score = 0
    for w in ("manuscript", "paper", "main", "article", "fulltext", "full_text", "全文", "稿件", "论文"):
        if w in n:
            score += 30
    for w in ("supp", "appendix", "response", "rebuttal", "reviewer", "rubric", "contract", "instruction",
              "prompt", "readme", "reference", "cited", "bibliography", "checklist", "schema"):
        if w in n:
            score -= 45
    if n in ("task.md", "case.json", "output_contract.json", "input.json"):
        score -= 200
    return score


SELF_OUTPUT_NAMES = {
    "review_report.md", "result.json", "review_digest.json", "manuscript_text.txt",
    "manuscript_by_page.txt", "review_notes.json",
}


def discover_manuscript_candidates(case: dict, case_path, task_text: str = "",
                                   explicit_paths=None, input_dirs=None, exclude_dirs=None) -> list[Path]:
    """Rank candidate manuscript paths from explicit args, case.json references and input directories.

    Never reads back our own output/work files (prevents self-audit on repeated runs and
    prevents scanning partial deliverables written moments earlier).
    """
    case_path = Path(case_path) if case_path else None
    case_dir = case_path.resolve().parent if case_path and case_path.exists() else None
    scores: dict[str, int] = {}
    resolved_map: dict[str, Path] = {}
    excl_paths = []
    for d in (exclude_dirs or []):
        try:
            excl_paths.append(Path(d).resolve())
        except OSError:
            continue

    def is_excluded(rp: Path, name: str) -> bool:
        if name.lower() in SELF_OUTPUT_NAMES:
            return True
        if any(part in {"output", "__pycache__", ".git", "skills"} for part in rp.parts):
            return True
        for ex in excl_paths:
            if rp == ex or ex in rp.parents:
                return True
        return False

    def add_candidate(raw_path, base_bonus, origin):
        if not raw_path:
            return
        p = Path(str(raw_path)).expanduser()
        bases = [p] if p.is_absolute() else [b / p for b in ([case_dir, Path("/input")] + list(input_dirs or [])) if b]
        chosen = next((b for b in bases if b.exists()), bases[0] if bases else None)
        if chosen is None or not chosen.exists() or not chosen.is_file():
            return
        rp = chosen.resolve()
        if is_excluded(rp, chosen.name):
            return
        key = str(rp)
        scores[key] = scores.get(key, 0) + base_bonus
        resolved_map[key] = chosen

    for p in explicit_paths or []:
        add_candidate(p, 1000, "explicit")
    dirs = []
    for d in list(input_dirs or []) + ([case_dir] if case_dir else []) + [Path("/input")]:
        if d and Path(d).is_dir():
            dd = Path(d).resolve()
            if dd not in dirs and str(dd) not in {"/", str(Path.home())}:
                dirs.append(dd)

    # Directory scan (bounded depth) for supported manuscript formats
    dir_found = {}
    for d in dirs:
        try:
            for p in d.rglob("*"):
                if len(p.relative_to(d).parts) > 4:
                    continue
                if not p.is_file() or p.suffix.lower() not in TEXT_EXTS:
                    continue
                rp = p.resolve()
                if is_excluded(rp, p.name):
                    continue
                dir_found[str(rp)] = p
        except OSError:
            continue

    task_low = (task_text or "").lower()
    for key, p in dir_found.items():
        bonus = 10 + _bad_name_score(p.name)
        if p.suffix.lower() == ".pdf":
            bonus += 18
        elif p.suffix.lower() == ".docx":
            bonus += 14
        elif p.suffix.lower() == ".tex":
            bonus += 12
        elif p.suffix.lower() == ".txt":
            bonus += 9
        # filename explicitly mentioned in task.md or present in case.json gets a strong boost
        if p.name.lower() in task_low:
            bonus += 80
        scores[key] = scores.get(key, 0) + bonus
        resolved_map[key] = p

    for rel in collect_path_strings(case):
        p = Path(rel)
        if p.name.lower() == "task.md" or p.name.lower() in SELF_OUTPUT_NAMES:
            continue
        bonus = 90 + _bad_name_score(p.name)
        add_candidate(rel, bonus, "case.json")

    # Size tie-break: larger readable texts rank slightly higher within same score band
    def sort_key(item):
        k, sc = item
        try:
            sz = Path(k).stat().st_size
        except OSError:
            sz = 0
        return (-sc, -min(sz, 5_000_000), k)

    return [resolved_map[k] for k, _ in sorted(scores.items(), key=sort_key)]


def _strip_heading_prefix(raw: str) -> tuple[str, bool, str | None]:
    """Return (bare_lower_without_num, had_num_or_structured_markup, inline_rest)."""
    s = raw.strip()
    if not s or len(s) > 160:
        return "", False, None
    inline_rest = None
    # LaTeX environments / commands
    if re.match(r"^\\begin\{abstract\}", s):
        rest = s[s.find("}") + 1:].strip()
        return "abstract", True, (rest if rest and rest != "\\end{abstract}" else None)
    if s.startswith("\\end{abstract}"):
        return "", False, None
    if re.match(r"^\\begin\{thebibliography\}", s):
        return "references", True, None
    m = re.match(r"^\\(?:part|chapter|section|subsection|subsubsection)\*?\{([^{}]+)\}\s*(.*)$", s)
    had_struct = False
    if m:
        s = m.group(1).strip()
        inline_rest = m.group(2).strip() or None
        had_struct = True
    else:
        md = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", s)
        if md:
            s = md.group(2).strip()
            had_struct = True
        else:
            bold = re.match(r"^\*\*(.+?)\*\*:?\s*$", s)
            if bold:
                s = bold.group(1).strip()
                had_struct = True
    # Numbered prefix
    mnum = re.match(r"^(\d+(?:\.\d+)*|[IVX]+|[一二三四五六七八九十]+)[.、)）]?\s+(.*)$", s, re.I)
    if mnum:
        s = mnum.group(2).strip()
        had_struct = True
    # Inline "Abstract: ..." or "References 1. ..."
    m_inline = re.match(r"^(abstract|references|摘要|参考文献)\s*[:：—–-]\s*(.+)$", s, re.I)
    if m_inline:
        inline_rest = m_inline.group(2).strip()
        s = m_inline.group(1).strip()
        had_struct = True
    elif re.match(r"^references\s+(?=\[\d+\]|\d+\.)", s, re.I):
        mm = re.match(r"^(references)\s+(.*)$", s, re.I)
        inline_rest = mm.group(2).strip()
        s = "references"
        had_struct = True
    s_clean = s.strip("#:：. ").strip()
    s_clean = re.sub(r"\s+", " ", s_clean)
    bare = s_clean.lower()
    bare = re.sub(r"\s*\(continued\)$", "", bare)
    return bare, had_struct, inline_rest


def detect_heading(raw: str, in_abstract: bool = False, abstract_chars: int = 0):
    """Return dict {canonical, tags, title, inline_rest, bare} or None."""
    # Inline numbered main heading glued to first sentence by PDF extraction:
    # e.g. "2. Materials and methods Participants were recruited ..." (line length > 100)
    s_raw = raw.strip()
    m_glue = re.match(r"^(?:\d+(?:\.\d+)*)\s+(Materials\s+and\s+methods|Methods\s+and\s+materials|Introduction|Methods|Results\s+and\s+discussion|Results|Discussion|Conclusions?)\s*[:.—–-]?\s+(.{20,})$", s_raw, re.I)
    if m_glue and not s_raw.startswith(("Table", "Figure")):
        head_word = m_glue.group(1).strip().lower()
        # avoid matching running headers or sentences like '1. Results showed...' -> those lack space after number pattern? show matched word only exact
        if head_word in {a for a_set, _ in HEADING_ALIASES.values() for a in a_set} or head_word in (
                "materials and methods", "methods and materials", "introduction", "methods", "results", "discussion", "conclusion", "conclusions"):
            lk = _HEAD_ALIAS_LOOKUP.get("results and discussion" if "results and discussion" in head_word else head_word)
            if lk is None:
                if head_word in ("materials and methods", "methods and materials"):
                    lk = _HEAD_ALIAS_LOOKUP["materials and methods"]
                elif head_word == "conclusions":
                    lk = _HEAD_ALIAS_LOOKUP["conclusions"]
            if lk:
                if not (in_abstract and head_word not in ("introduction",)):
                    return {"canonical": lk[0], "tags": set(lk[1]), "title": m_glue.group(1).strip(),
                            "inline_rest": m_glue.group(2).strip(), "bare": head_word}
    bare, had_struct, inline_rest = _strip_heading_prefix(raw)
    if not bare or len(bare) > 100:
        return None
    # Inside an unclosed abstract block, structured abstract labels stay inside abstract
    if in_abstract and not had_struct:
        if bare in STRUCT_ABSTRACT_LABELS or abstract_chars < 120:
            return None
    if in_abstract:
        # Numbered / LaTeX / Markdown top-level heading after substantial abstract ends abstract,
        # except explicit structured-abstract sublabels ("2. Methods" rare in abstract; only escape on Introduction or >=2 Methods after abstract body)
        if bare in ("introduction", "引言", "前言", "background and introduction"):
            pass
        elif bare in STRUCT_ABSTRACT_LABELS and abstract_chars < 600:
            return None
    hit = _HEAD_ALIAS_LOOKUP.get(bare)
    if not hit and bare == "summary":
        hit = ("abstract" if in_abstract else "conclusion", {"abstract" if in_abstract else "conclusion"})
    if not hit:
        # LaTeX subsection not in alias list: ignore as non-main heading (track as subsection separately)
        return None
    canon, tags = hit
    if bare in ("background", "background and rationale") and in_abstract and not had_struct:
        return None
    title = re.sub(r"^(?:\\(?:section|subsection)\*?\{|#{1,6}\s*)", "", raw.strip())
    title = title.rstrip("}").strip() if title.startswith("\\") else raw.strip()
    # keep clean display title
    disp = raw.strip().lstrip("#").strip()
    return {"canonical": canon, "tags": set(tags), "title": disp[:90], "inline_rest": inline_rest, "bare": bare}


def is_generic_subheading(raw: str) -> str | None:
    s = raw.strip()
    if not s or len(s) > 95:
        return None
    m = re.match(r"^(?:#{3,6}\s+)?(\d+\.\d+(?:\.\d+)*)\s+([^\n]{2,70})$", s)
    if m and not s.endswith("."):
        return s.lstrip("#").strip()
    m2 = re.match(r"^\\(?:subsection|subsubsection)\*?\{([^{}]+)\}\s*$", s)
    if m2:
        return m2.group(1)
    return None


def is_caption_or_table_line(s: str) -> bool:
    t = s.strip()
    if not t:
        return False
    if re.match(r"^(?:fig(?:ure)?s?\.?|tab(?:le)?s?\.?|图|表)\s*[0-9IVX]+[.):：\s]", t, re.I):
        return True
    if "|" in t and t.count("|") >= 2:
        return True
    if t.startswith(("\\begin{table}", "\\begin{figure}", "\\toprule", "\\midrule", "\\bottomrule")):
        return True
    return False


class DocIndex:
    """Indexed manuscript with exact char offsets into doc_text and line/page metadata."""

    def __init__(self, extract_info: dict):
        self.info = extract_info
        self.paginated = extract_info.get("pages") is not None and extract_info.get("method") != "plain_text"
        raw_pages = extract_info.get("page_texts") or []
        lines = []  # {text, page, line_in_file, start, end, blank_before, heading, subsection, sec, sec_title, inline_rest}
        offset = 0
        line_no = 0
        page_line = 0
        for pi, ptxt in enumerate(raw_pages):
            page_num = (pi + 1) if extract_info.get("pages") is not None else None
            raw_lines = ptxt.splitlines() or [""]
            for ri, rl in enumerate(raw_lines):
                lc = re.sub(r"[ \t]+", " ", rl.replace("\u00a0", " ").replace("\u00ad", "")).strip()
                blank_before = (ri == 0) or (not raw_lines[ri - 1].strip())
                line_no += 1
                page_line += 1 if ri > 0 else 0
                start = offset
                end = start + len(lc)
                lines.append({"text": lc, "page": page_num, "line_no": line_no,
                              "page_line": page_line if page_num is not None else None,
                              "start": start, "end": end, "blank_before": blank_before,
                              "heading": None, "subsection": None, "sec": "front",
                              "sec_title": "", "inline_rest": None})
                offset = end + 1  # '\n'
        self.lines = lines
        self.doc_text = "\n".join(l["text"] for l in lines)

        # Section assignment
        cur_sec = "front"
        cur_title = ""
        cur_sub = ""
        sec_tags = set()
        abstract_chars = 0
        for idx, l in enumerate(lines):
            txt = l["text"]
            if not txt:
                continue
            if cur_sec == "references" and txt.startswith("\\end{thebibliography}"):
                cur_sec = "post_references"
            h = detect_heading(txt, in_abstract=(cur_sec == "abstract"), abstract_chars=abstract_chars)
            if h:
                l["heading"] = True
                l["sec"] = h["canonical"]
                l["sec_title"] = h["title"]
                l["inline_rest"] = h.get("inline_rest")
                l["tags"] = set(h["tags"])
                cur_sec = h["canonical"]
                cur_title = h["title"]
                cur_sub = ""
                sec_tags = set(h["tags"])
                abstract_chars = 0
                continue
            sub = is_generic_subheading(txt)
            if sub:
                l["heading"] = True
                l["subsection"] = sub
                l["sec"] = cur_sec
                l["sec_title"] = cur_title
                l["sub_title"] = sub
                l["tags"] = set(sec_tags)
                cur_sub = sub
                continue
            l["heading"] = False
            l["sec"] = cur_sec
            l["sec_title"] = cur_title
            l["sub_title"] = cur_sub
            l["tags"] = set(sec_tags)
            if cur_sec == "abstract":
                abstract_chars += len(txt)

        self.nonempty_lines = [l for l in lines if l["text"]]
        self.nonempty_starts = [l["start"] for l in self.nonempty_lines]
        self.sentences = self._build_sentences()
        self.ref_start_idx, self.ref_end_idx, self.ref_heading_found = self._reference_bounds()
        self.refs = self._parse_references()
        self.title = self._infer_title()
        self.abstract_text = self.section_text("abstract")
        self._citations_built = False

    def _line_for_offset(self, pos: int):
        i = bisect.bisect_right(self.nonempty_starts, pos) - 1
        if i < 0:
            return self.nonempty_lines[0] if self.nonempty_lines else None
        return self.nonempty_lines[i]

    def location_for_span(self, s: int, e: int) -> dict:
        l = self._line_for_offset(s) or {}
        sec = l.get("sec", "unsectioned")
        head = l.get("sub_title") or l.get("sec_title") or ""
        page = l.get("page") if self.paginated else None
        loc_s_parts = []
        if page is not None:
            loc_s_parts.append(f"p.{page}")
        else:
            loc_s_parts.append(f"行 {l.get('line_no', '?')}")
        if head:
            loc_s_parts.append(f"§{head[:40]}")
        loc_s = " · ".join(loc_s_parts)
        return {"section": sec, "heading": head, "page": page,
                "line": l.get("line_no") if not page else None,
                "page_line": l.get("page_line"), "paragraph": l.get("line_no"),
                "char_start": s, "char_end": e, "locator": loc_s, "base_locator": loc_s}

    def _build_sentences(self):
        self._sec_sent_counts = {}
        out = []
        # group runs of non-heading, non-reference lines
        runs = []
        cur = None
        for idx, l in enumerate(self.lines):
            if l["sec"] in ("references", "post_references", "appendix"):
                if cur:
                    runs.append(cur)
                    cur = None
                continue
            if l["heading"]:
                if cur:
                    runs.append(cur)
                    cur = None
                # Heading line may carry inline body text after the heading label (PDF glued line)
                rest = l.get("inline_rest")
                if rest and l.get("sec") not in ("references", "appendix"):
                    pos = l["text"].rfind(rest)
                    if pos >= 0:
                        s0 = l["start"] + pos
                        q = norm_ws(self.doc_text[s0:l["end"]])
                        if len(q) >= 2:
                            # include inline body span in sentences by extending a run to inline slice
                            runs.append(("subslice", s0, l["end"]))
                continue
            if not l["text"]:
                # blank line ends paragraph run
                if cur:
                    runs.append(cur)
                    cur = None
                continue
            if is_caption_or_table_line(l["text"]):
                if cur:
                    runs.append(cur)
                    cur = None
                s, e = l["start"], l["end"]
                quote = norm_ws(self.doc_text[s:e])
                if len(quote) >= 2:
                    out.append(self._make_sent(s, e, quote, len(out)))
                continue
            if cur is None:
                cur = [l["start"], l["end"]]
            else:
                # merge continuation line into paragraph run (PDF line wrap) unless previous blank
                prev = self.lines[idx - 1]
                if l.get("blank_before") and prev["text"].endswith((".", "!", "?", "。", "！", "？")):
                    runs.append(cur)
                    cur = [l["start"], l["end"]]
                else:
                    cur[1] = l["end"]
        if cur:
            runs.append(cur)

        for run_item in runs:
            if isinstance(run_item, tuple) and run_item and run_item[0] == "subslice":
                rs, re_end = run_item[1], run_item[2]
            else:
                rs, re_end = run_item
            slice_txt = self.doc_text[rs:re_end]
            bounds = [0]
            for m in re.finditer(r"[.!?。！？]+(?:[\"'”’)\]]+)?\s+", slice_txt):
                punct_end = m.start() + len(m.group(0).rstrip())
                left = slice_txt[max(0, m.start() - 16):punct_end]
                ab = re.search(r"([A-Za-z.]+)\.$", left)
                if ab and ab.group(1).lower() in ABBREV:
                    continue
                if not slice_txt[m.end():].strip():
                    continue
                bounds.append(punct_end)
            bounds.append(len(slice_txt))
            bounds = sorted(set(bounds))
            for a, b in zip(bounds[:-1], bounds[1:]):
                if b <= a:
                    continue
                raw_seg = slice_txt[a:b]
                lead = len(raw_seg) - len(raw_seg.lstrip())
                trail = len(raw_seg.rstrip())
                sa, ea = rs + a + lead, rs + a + trail
                if ea <= sa:
                    continue
                q = norm_ws(self.doc_text[sa:ea])
                if len(q) < 2:
                    continue
                out.append(self._make_sent(sa, ea, q, len(out)))
        return out

    def _make_sent(self, s, e, quote, idx):
        loc = self.location_for_span(s, e)
        l = self._line_for_offset(s) or {}
        tags = set(l.get("tags") or [])
        sec = loc["section"]
        cnt = self._sec_sent_counts.get(sec, 0) + 1
        self._sec_sent_counts[sec] = cnt
        loc["sentence_in_section"] = cnt
        loc["locator"] = f"{loc['base_locator']} · 句 {cnt}"
        return {"sid": idx, "start": s, "end": e, "quote": quote, "loc": loc, "sec": sec,
                "tags": tags, "heading": l.get("sec_title") or ""}

    def _reference_bounds(self):
        ref_lines = [i for i, l in enumerate(self.lines) if l.get("sec") in ("references",) and (l["heading"] or l["text"])]
        if ref_lines:
            first_i = ref_lines[0]
            start = self.lines[first_i]["end"] if self.lines[first_i]["heading"] else self.lines[first_i]["start"]
            rest = self.lines[first_i].get("inline_rest")
            if rest and self.lines[first_i]["heading"]:
                # inline rest is part of line text after 'References' marker
                pos = self.lines[first_i]["text"].find(rest)
                if pos >= 0:
                    start = self.lines[first_i]["start"] + pos
            last_i = ref_lines[-1]
            # stop at any subsequent non-reference heading line (acknowledgements etc.)
            for j in range(first_i + 1, len(self.lines)):
                if self.lines[j]["heading"] and self.lines[j].get("sec") not in ("references",):
                    last_i = j - 1
                    break
                last_i = j
            end = self.lines[last_i]["end"]
            return start, end, bool(self.lines[first_i]["heading"])
        return None, None, False

    def _parse_references(self):
        if self.ref_start_idx is None or self.ref_end_idx is None or self.ref_end_idx <= self.ref_start_idx:
            return []
        block = self.doc_text[self.ref_start_idx:self.ref_end_idx]
        entries = []  # (s, e, number, bib_key)
        bib_matches = list(re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}", block))
        if bib_matches:
            for k, bm in enumerate(bib_matches):
                s = self.ref_start_idx + bm.end()
                e = self.ref_start_idx + (bib_matches[k + 1].start() if k + 1 < len(bib_matches) else len(block))
                while e > s and block[e - self.ref_start_idx - 1] in "}\n":
                    e -= 1
                entries.append((s, e, None, bm.group(1)))
        else:
            rel_lines = []
            for l in self.nonempty_lines:
                if l["end"] <= self.ref_start_idx or l["start"] >= self.ref_end_idx:
                    continue
                s = max(l["start"], self.ref_start_idx)
                e = min(l["end"], self.ref_end_idx)
                if e > s:
                    rel_lines.append((s, e, self.doc_text[s:e].strip()))
            spans = []
            cur = None
            for li, (s, e, txt) in enumerate(rel_lines):
                mnum = re.match(r"^(?:\[(\d+)\]|(\d{1,3})[.)])\s+(.+)$", txt)
                if mnum:
                    if cur:
                        spans.append(cur)
                    num = int(mnum.group(1) or mnum.group(2))
                    body_off = s + mnum.start(3)
                    cur = [body_off, e, num, None]
                    continue
                new_ay = False
                if cur is not None:
                    is_surname_start = bool(
                        re.match(r"^(?:[A-Z][A-Za-z'’\-]+,\s+[A-Z]|[A-Z][A-Za-z'’\-]+\s+(?:[A-Z]\.?\s*){1,3}[,.])", txt)
                        or re.match(r"^[\u4e00-\u9fff]{2,4}[,.，]\s*", txt))
                    lookahead = " ".join(x[2] for x in rel_lines[li:li + 3])[:240]
                    has_year_early = bool(re.search(r"\b(?:18|19|20)\d{2}[a-z]?\b", lookahead))
                    # Surname+initials start + early year identifies a new reference even when the
                    # previous entry ended with a DOI rather than a period. Skip year-first wraps.
                    if is_surname_start and has_year_early and not re.match(r"^(?:18|19|20)\d{2}[;,.]", txt):
                        new_ay = True
                if cur is None:
                    # skip non-entry prefatory words like 'References'
                    if len(txt) < 12 and not re.search(r"\d{4}", txt):
                        continue
                    cur = [s, e, None, None]
                elif new_ay:
                    spans.append(cur)
                    cur = [s, e, None, None]
                else:
                    cur[1] = e
            if cur:
                spans.append(cur)
            for s, e, num, bkey in spans:
                # extend e across subsequent lines belonging to same paragraph (up to next span start handled)
                entries.append((s, e, num, bkey))

        out = []
        for idx, (s, e, num, bkey) in enumerate(entries):
            e = min(max(e, s + 1), self.ref_end_idx)
            raw = norm_ws(self.doc_text[s:e])
            if len(raw) < 8:
                continue
            page = (self._line_for_offset(s) or {}).get("page") if self.paginated else None
            doi_m = DOI_RE.search(raw)
            doi = doi_m.group(0).rstrip(".,;") if doi_m else ""
            if doi and doi.count("(") < doi.count(")") and doi.endswith(")"):
                doi = doi[:-1]
            raw_no_doi = DOI_RE.sub(" ", raw)
            ym = re.search(r"\b(1[89]\d{2}|20\d{2})([a-z]?)\b", raw_no_doi)
            year = (ym.group(1) + (ym.group(2) or "")) if ym else ""
            year_base = ym.group(1) if ym else ""
            surname = _first_author_surname(raw, bool(num is not None or bkey is not None))
            title = _extract_title_guess(raw, surname, year_base)
            # Build all surname/year pairs in author segment for cross-checks
            authors_seg = raw[:180]
            out.append({
                "ref_id": len(out) + 1, "number": num if num is not None else (len(out) + 1 if not bib_matches and all(
                    e2[2] is not None for e2 in entries) else None),
                "explicit_number": num, "bib_key": bkey, "surname": surname, "surname_norm": norm_surname(surname),
                "year": year, "year_base": year_base, "doi": doi, "title": title, "raw": raw,
                "page": page, "loc": self.location_for_span(s, s + min(len(raw), 120)),
                "locator": f"参考文献条目 [{num}]（p.{page}）" if (num is not None and page is not None) else (
                    f"参考文献条目 #{len(out) + 1}（p.{page}）" if page is not None else f"参考文献条目 #{len(out) + 1}"),
            })
        # Also derive last surname-author keys from raw prefix for matching
        for r in out:
            r["all_surname_year"] = _author_surname_year_keys(r["raw"])
        return out

    def _infer_title(self) -> str:
        if self.info.get("title_meta"):
            t = norm_ws(self.info["title_meta"])
            if len(t) > 8 and not t.lower().startswith(("microsoft", "untitled")):
                return t[:240]
        parts = []
        for l in self.nonempty_lines[:8]:
            if l.get("sec") not in ("front",):
                break
            if l["heading"]:
                break
            if len(l["text"]) < 150 or parts:
                parts.append(l["text"])
            if sum(len(p) for p in parts) >= 40:
                break
        return norm_ws(" ".join(parts))[:240]

    def section_text(self, canonical: str) -> str:
        spans = []
        for l in self.nonempty_lines:
            if l["sec"] == canonical and not l["heading"]:
                spans.append(l["text"])
            elif l.get("inline_rest") and canonical in (l.get("tags") or set()):
                spans.append(l["inline_rest"])
        # order inline rest properly when abstract had inline first line
        out = []
        for l in self.nonempty_lines:
            if l["sec"] != canonical:
                continue
            if l.get("inline_rest"):
                out.append(l["inline_rest"])
            elif not l["heading"]:
                out.append(l["text"])
        return norm_ws(" ".join(out))

    def sentences_in(self, secs=None, tags=None, exclude_refs=True):
        out = []
        for s in self.sentences:
            if exclude_refs and s["sec"] in ("references", "post_references", "appendix"):
                continue
            if secs is not None and s["sec"] not in secs:
                continue
            if tags is not None and not (s["tags"] & set(tags)):
                continue
            out.append(s)
        return out

    def full_text_for_search(self) -> str:
        return self.doc_text

    def verbatim_check(self, quote: str) -> bool:
        if not quote:
            return False
        return norm_ws(quote) in norm_ws(self.doc_text)

    def find_quote_span(self, quote: str):
        """Locate a reviewer-supplied quote in doc_text with whitespace/hyphen tolerance.

        Returns (start, end, verbatim_quote, mode) where mode is 'verbatim', 'aligned', or None.
        """
        q = norm_ws(str(quote or "").rstrip("…").strip())
        if len(q) < 6:
            return None
        # 1) whitespace-flexible exact search on tokens (allow hyphen linebreak flexibility)
        tokens = q.split(" ")
        if len(tokens) > 120:
            tokens = tokens[:120]
        pattern_parts = []
        for tok in tokens:
            t = re.escape(tok)
            t = t.replace("\\-", r"[-\u2010\u2011]?\s*")
            pattern_parts.append(t)
        pat = r"\s+".join(pattern_parts)
        m = re.search(pat, self.doc_text)
        if m:
            raw_seg = self.doc_text[m.start():m.end()]
            vq = norm_ws(raw_seg)
            return m.start(), m.end(), vq, "verbatim"

        # 2) Fuzzy alignment to best candidate sentence sharing content words
        q_tokens = _content_tokens(q)
        if len(q_tokens) < 2:
            return None
        best = None
        best_score = 0.0
        import difflib
        nq = norm_ws(q).lower()
        for sent in self.sentences_in(exclude_refs=False):
            ct = _content_tokens(sent["quote"])
            if len(q_tokens & ct) < min(3, len(q_tokens)):
                continue
            ratio = difflib.SequenceMatcher(None, nq, norm_ws(sent["quote"]).lower()).ratio()
            if ratio > best_score:
                best_score = ratio
                best = sent
        if best is not None and best_score >= 0.88:
            return best["start"], best["end"], norm_ws(self.doc_text[best["start"]:best["end"]]), "aligned"
        return None

    def extract_citations(self):
        """Extract in-text citation mentions from non-reference sentences."""
        mentions = []
        invalid_ranges = []
        for sent in self.sentences_in(exclude_refs=True):
            q = sent["quote"]
            # skip pure figure/table caption labels? Captions can cite references too (keep them)
            # 1) Numeric bracket citations [1], [1,2], [1-3] (avoid array indexing A[1] or intervals [0,1])
            for m in re.finditer(r"(?<![\w.\]=])\[([0-9][0-9\s,;–—-]*)\]", q):
                content = m.group(1)
                nums = []
                bad = False
                for part in re.split(r"[,;]", content):
                    part = part.strip()
                    if not part:
                        continue
                    rm = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
                    if rm:
                        a, b = int(rm.group(1)), int(rm.group(2))
                        if a >= 1 and a <= b and b - a <= 50:
                            nums.extend(range(a, b + 1))
                        elif a >= 1 and b >= a and b - a > 50:
                            invalid_ranges.append({"text": m.group(0), "start_ref": a, "end_ref": b,
                                                   "loc": sent["loc"], "quote": q})
                            bad = True
                    elif re.match(r"^\d+$", part):
                        n = int(part)
                        if n >= 1:
                            nums.append(n)
                nums = sorted(set(nums))
                if nums and not bad:
                    for n in nums:
                        mentions.append({"kind": "numeric", "num": n, "label": f"[{n}]",
                                         "sid": sent["sid"], "quote": q, "loc": sent["loc"],
                                         "section": sent["sec"], "sentence": sent})
            # LaTeX \cite{key1,key2} citations when manuscript provided as LaTeX source
            for cm in re.finditer(r"\\(?:cite|citep|citet)\*?(?:\[[^\]]*\])?\{([^}]+)\}", q):
                for key in (k.strip() for k in cm.group(1).split(",") if k.strip()):
                    mentions.append({"kind": "bib_key", "bib_key": key, "label": f"\\cite{{{key}}}",
                                     "sid": sent["sid"], "quote": q, "loc": sent["loc"],
                                     "section": sent["sec"], "sentence": sent})

            # 2) Author-year citations: narrative + parenthetical
            ay_found = []

            def add_ay(surname, year, suffix, display):
                if surname.lower() in AY_STOP or len(surname) < 2:
                    return
                key = (norm_surname(surname), year, suffix)
                if any(k[:3] == key for k in ay_found):
                    return
                ay_found.append(key + (surname, display))

            for m in re.finditer(r"([A-Z][A-Za-z'’\-]{1,40}(?:\s+(?:van|de|der|von|la|di)\s+[A-Z][A-Za-z'’\-]+)?)\s*(?:\s+et\s+al\.?|\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]+)?\s*\(\s*(\d{4})([a-z]?)\s*\)", q):
                add_ay(m.group(1), m.group(2), m.group(3), m.group(0))
            for grp in re.finditer(r"\(([^()\n]{0,220})\)", q):
                content = grp.group(1)
                if not re.search(r"\d{4}", content):
                    continue
                # Skip grant/approval/registration identifier codes like (EC-2022-118) or (IRB 2024-031)
                if re.match(r"^\s*(?:approval|grant|no\.?|ref\.?|irb|ec|nct|protocol|registration)\b", content, re.I):
                    continue
                # Strict author-year: requires comma before year, et al., or coauthor conjunction,
                # and surname never ends with a hyphen (so EC-2022 is never read as author EC).
                pat = (r"(?<![A-Za-z\-])([A-Z][A-Za-z'’]+(?:-[A-Z][A-Za-z'’]+)?)\s*"
                       r"(?:(et\s+al\.?|(?:and|&)\s+[A-Z][A-Za-z'’]+)\s*,?\s*(\d{4})([a-z]?)"
                       r"|,\s*(\d{4})([a-z]?))")
                for m in re.finditer(pat, content):
                    sur = m.group(1)
                    if m.group(3):
                        yr, suf = m.group(3), m.group(4) or ""
                    else:
                        yr, suf = m.group(5), m.group(6) or ""
                    add_ay(sur, yr, suf, m.group(0))
            # CJK author-year (张三, 2020) / 张三等 (2020)
            for m in re.finditer(r"([\u4e00-\u9fff]{2,4})(?:等)?\s*[,，]?\s*[（(]\s*(\d{4})\s*[)）]", q):
                add_ay(m.group(1), m.group(2), "", m.group(0))
            for m in re.finditer(r"([A-Z][A-Za-z'’\-]{1,40})\s+等[（(]\s*(\d{4})", q):
                add_ay(m.group(1), m.group(2), "", m.group(0))

            for surname_norm, year, suffix, surname, display in ay_found:
                mentions.append({"kind": "author_year", "surname": surname, "surname_norm": surname_norm,
                                 "year": year, "suffix": suffix, "label": f"{surname} {year}{suffix}",
                                 "sid": sent["sid"], "quote": q, "loc": sent["loc"],
                                 "section": sent["sec"], "sentence": sent})
        return mentions, invalid_ranges


def _content_tokens(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "our", "their",
        "they", "them", "have", "has", "had", "into", "than", "then", "also", "these", "those",
        "study", "studies", "results", "result", "group", "groups", "between", "among", "after",
        "before", "using", "based", "showed", "show", "found", "significant", "significantly",
        "patients", "participants", "compared", "control", "compared", "report", "reported",
    }
    s = norm_ws(text).lower()
    toks = {t for t in re.findall(r"[a-z][a-z0-9\-]{2,}", s) if t not in stop}
    cjk = re.findall(r"[\u4e00-\u9fff]{2,}", s)
    for run in cjk:
        toks.update(run[i:i + 2] for i in range(len(run) - 1))
    return toks


def _first_author_surname(raw: str, had_marker: bool) -> str:
    s = raw.strip()
    # Remove leading author initials style 'A. Smith' -> handle via regex
    m = re.match(r"^((?:van\s+|de\s+|der\s+|von\s+|del\s+)?[A-Z][A-Za-z'’\-]{1,35})\s*,?\s+(?:[A-Z]\.?\s*){1,3}\b", s)
    if m:
        return m.group(1)
    m2 = re.match(r"^((?:van\s+|de\s+|von\s+)?[A-Z][A-Za-z'’\-]{1,35})(?:\s*,|\s+et\s+al\.?)", s)
    if m2:
        return m2.group(1)
    m3 = re.match(r"^((?:van\s+|de\s+|von\s+)?[A-Z][A-Za-z'’\-]{1,35})\b", s)
    if m3:
        cand = m3.group(1)
        if cand not in ("The", "A", "An", "In", "From", "No"):
            return cand
    mc = re.match(r"^([\u4e00-\u9fff]{2,4})", s)
    if mc:
        return mc.group(1)
    return ""


def _author_surname_year_keys(raw: str):
    keys = set()
    ym = re.search(r"\b(1[89]\d{2}|20\d{2})([a-z]?)\b", DOI_RE.sub(" ", raw))
    if not ym:
        return keys
    yr = ym.group(1)
    sur = _first_author_surname(raw, False)
    if sur:
        keys.add((norm_surname(sur), yr))
    return keys


def _extract_title_guess(raw: str, surname: str, year_base: str) -> str:
    s = DOI_RE.sub("", raw).strip()
    # APA: (2019). Title. Journal
    m_apa = re.search(r"\((?:18|19|20)\d{2}[a-z]?\)\.\s+([^.;]{8,220})\.", s)
    if m_apa:
        return m_apa.group(1).strip()
    # Strip authors segment: find first '. ' after surname occurrence
    pos = 0
    if surname:
        ms = re.search(re.escape(surname), s, re.I)
        if ms:
            pos = ms.end()
    dot = s.find(". ", pos)
    if dot >= 0 and dot < 180:
        rest = s[dot + 2:].strip()
    else:
        # fallback: substring after first 30 chars
        rest = s[:260]
    segs = re.split(r"\.\s+(?=[A-Z])", rest)
    for seg in segs:
        if re.search(r"\b(?:18|19|20)\d{2}\b", seg) and len(seg) < 70:
            continue
        if re.match(r"^[A-Z][A-Za-z ]{0,35}\.\s*\d{4}", seg):
            continue
        if len(seg.split()) >= 4 and not re.search(r"^\d+\s*[,;]", seg):
            return seg.strip(" .\"“”")[:220]
    return rest[:120].strip(" .")


def match_ref_for_mention(m: dict, refs: list[dict]):
    """Return (matched_ref or None, reason_if_ambiguous)."""
    if m["kind"] == "bib_key":
        bk = str(m.get("bib_key") or "")
        hits = [r for r in refs if r.get("bib_key") == bk or (r.get("key") and r.get("key") == bk)]
        return (hits[0] if hits else None), ("bib_key_match" if hits else "bib_key_absent")
    if m["kind"] == "numeric":
        n = m["num"]
        explicit = [r for r in refs if r.get("explicit_number") is not None]
        if explicit:
            hits = [r for r in explicit if r["explicit_number"] == n]
            return (hits[0] if hits else None), ("explicit_number" if hits else "number_absent")
        # unnumbered author-year list cited numerically is rare; use positional only if within bounds
        if 1 <= n <= len(refs):
            return refs[n - 1], "positional_fallback"
        return None, "number_absent"

    sn, yr, suf = m["surname_norm"], m["year"], m.get("suffix", "")
    candidates = []
    for r in refs:
        # match against first author surname + year or bib_key
        key_hit = False
        if r.get("surname_norm") and r["surname_norm"] == sn and r.get("year_base") == yr:
            key_hit = True
        if not key_hit and r.get("bib_key"):
            bk = norm_surname(r["bib_key"])
            if sn in bk and yr in r["bib_key"]:
                key_hit = True
        if key_hit:
            candidates.append(r)
    if not candidates:
        return None, "author_year_absent"
    if suf:
        with_suf = [r for r in candidates if f"{yr}{suf}" in r["raw"] or (r.get("bib_key") and r["bib_key"].endswith(suf))]
        if with_suf:
            return with_suf[0], "exact_suffix"
    return candidates[0], "resolved"
