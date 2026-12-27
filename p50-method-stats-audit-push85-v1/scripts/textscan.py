"""Deterministic scan of a manuscript text for review candidates.

Everything here is text-bound and reproducible: a candidate always carries the
exact sentence it came from, its line number and the nearest section heading.
The scan never invents a verdict.  It classifies numeric statements that can be
recomputed exactly (test statistic + df versus a reported p value; a reported
p equal to zero) and it indexes sentences by review facet so a reviewer does not
have to re-read the whole paper to find the sample-size or blinding statement.

Standard library only. SciPy is used for the noncentral chi-square/F tails when
importable; otherwise those candidates are marked not_comparable instead of
being guessed.
"""
from __future__ import annotations

import math
import re
import unicodedata

# ---------------------------------------------------------------------------
# Facet vocabulary (the task statement's five review facets and six review
# aspects).  Ids are the contract between review.jsonl, the engine and the report.
# ---------------------------------------------------------------------------
FIVE_FACETS = (
    ("research_design", "研究设计"),
    ("variable_definition", "变量定义"),
    ("statistical_method", "统计方法"),
    ("sample_size_power", "样本量与检验效能"),
    ("result_reporting", "结果报告"),
)
SIX_FACETS = (
    ("fact_check", "事实核验"),
    ("citation_support", "引用支持"),
    ("method_design", "方法设计"),
    ("statistical_reporting", "统计报告"),
    ("argument_chain", "论证链"),
    ("academic_norms", "学术规范"),
)
FACETS = dict(FIVE_FACETS)
FACETS.update(dict(SIX_FACETS))
LABEL_TO_ID = {zh: fid for fid, zh in FACETS.items()}
LABEL_TO_ID.update({fid: fid for fid in FACETS})
LABEL_TO_ID.update({"样本量": "sample_size_power", "检验效能": "sample_size_power"})

TYPES = (("factual_error", "事实错误"), ("insufficient_evidence", "证据不足"),
         ("norm_issue", "规范问题"), ("suggestion", "建议"))
TYPE_ZH = dict(TYPES)
TYPE_ID = {zh: tid for tid, zh in TYPES}
TYPE_ID.update({tid: tid for tid, _ in TYPES})

# facet -> engine dimensions that supply structured evidence for it
FACET_DIMENSIONS = {
    "research_design": ("design_question_match", "independent_units", "randomization_blinding"),
    "variable_definition": ("model_choice",),
    "statistical_method": ("model_choice", "multiplicity", "distributions_variance", "missing_data", "outliers"),
    "sample_size_power": ("sample_size_power", "independent_units"),
    "result_reporting": ("effect_size_ci", "p_value_interpretation", "correlation_causation", "sensitivity_robustness"),
    "fact_check": ("effect_size_ci",),
    "citation_support": ("reproducibility",),
    "method_design": ("design_question_match", "randomization_blinding", "independent_units"),
    "statistical_reporting": ("effect_size_ci", "multiplicity", "p_value_interpretation"),
    "argument_chain": ("correlation_causation", "p_value_interpretation"),
    "academic_norms": ("reproducibility", "randomization_blinding"),
}
# default review aspects implied by a review facet
FACET_REVIEW_DEFAULT = {
    "research_design": ("method_design",), "variable_definition": ("method_design",),
    "statistical_method": ("method_design", "statistical_reporting"),
    "sample_size_power": ("method_design", "statistical_reporting"),
    "result_reporting": ("statistical_reporting", "fact_check"),
    "fact_check": ("fact_check",), "citation_support": ("citation_support",),
    "method_design": ("method_design",), "statistical_reporting": ("statistical_reporting",),
    "argument_chain": ("argument_chain",), "academic_norms": ("academic_norms",),
}

# ---------------------------------------------------------------------------
# Text normalisation used for matching and display
# ---------------------------------------------------------------------------
_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_QUOTES = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ", "\u2009": " ",
           "\u202f": " ", "\u00ad": "", "\u200b": ""}


def clean(text):
    """Display form: NFKC (ligatures, full-width), joined hyphenated line breaks, ASCII quotes/dashes."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    for a, b in _QUOTES.items():
        t = t.replace(a, b)
    for d in _DASHES:
        t = t.replace(d, "-")
    # a word broken at a line end: "signifi-\ncant" -> "significant" (letters only, lowercase continuation)
    t = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", t)
    return t


_DROP = set(" \t\r\n\f\v,;:(){}[]\"'*|/\\<>?!^~+=_&#@$%°")


def _canon_chars(text, index_map):
    """Lower-cased punctuation-free form, recording the source offset of every kept char."""
    out = []
    prev_digit = False
    for i, ch in enumerate(text):
        if ch in _DROP:
            prev_digit = ch.isdigit()
            continue
        if ch == ".":
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if not (prev_digit and nxt.isdigit()):
                prev_digit = False
                continue
        prev_digit = ch.isdigit()
        out.append(ch.lower())
        index_map.append(i)
    return "".join(out)


class Text:
    """A manuscript text with line numbers, section headings and sentence units."""

    FILE_HEAD = re.compile(r"^---\s*FILE:\s*(?P<name>.+?)\s*---$")

    def __init__(self, raw):
        self.raw = clean(raw)
        self.lines = self.raw.split("\n")
        self.headings = self._headings()
        self.file_heads = [(i, m.group("name")) for i, line in enumerate(self.lines, 1)
                           for m in [self.FILE_HEAD.match(line.strip())] if m]
        self.index_map = []
        self.canon = _canon_chars(self.raw, self.index_map)

    def _headings(self):
        known = re.compile(r"^(abstract|summary|keywords|introduction|background|methods?|materials and methods|"
                           r"patients(?: and methods)?|results?|discussion|conclusions?|limitations|declarations?|"
                           r"acknowledg(e)?ments?|references|supplementary (?:material|methods|data)|funding|"
                           r"authors'? contributions?|conflicts? of interest|competing interests?|data availability|"
                           r"ethics (?:approval|statement)(?: and consent to participate)?|摘要|引言|前言|方法|对象与方法|"
                           r"结果|讨论|结论|参考文献)(\b|.*)$", re.I)
        numbered = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+[A-Z\u4e00-\u9fff][^\n]{0,70}$")
        caption = re.compile(r"^(table|figure|fig\.|supplementary (?:table|figure))\s+s?\d+[a-z]?(?:\.|:|\s+|$)", re.I)
        heads = []
        for i, line in enumerate(self.lines, 1):
            s = line.strip()
            if self.FILE_HEAD.match(s):
                continue
            if not s or len(s) > 90 or s.count(" ") > 12 and not caption.match(s) and not numbered.match(s):
                continue
            if numbered.match(s) or caption.match(s) or (known.match(s) and len(s) <= 60):
                heads.append((i, s))
        return heads

    def file_at(self, line_no):
        name = None
        for ln, fn in self.file_heads:
            if ln <= line_no:
                name = fn
            else:
                break
        return name

    def section_at(self, line_no):
        label = ""
        for ln, s in self.headings:
            if ln <= line_no:
                label = s
            else:
                break
        return label

    def locate(self, offset):
        """Original-text offset -> (line number, section label)."""
        line_no = self.raw.count("\n", 0, offset) + 1
        return line_no, self.section_at(line_no)

    def verify(self, quote):
        """Tolerant quote verification. Returns (verified, line, section)."""
        q = str(quote or "")
        if not q.strip():
            return False, None, ""
        qmap = []
        cq = _canon_chars(clean(q), qmap)
        if len(cq) < 4:
            return False, None, ""
        pos = self.canon.find(cq)
        if pos < 0:
            return False, None, ""
        line, section = self.locate(self.index_map[pos])
        return True, line, section

    def sentences(self):
        """Yield (text, line_no, section) units.

        Wrapped prose lines (PDF line breaks inside a sentence) are rejoined into
        paragraphs using the exact raw slice (newlines preserved inside a sentence),
        then split on Chinese (。！？) and English (.!? + space) sentence terminators.
        Table rows and bracketed reference entries stay whole lines.
        """
        heads = {ln for ln, _ in self.headings}
        abbrev = re.compile(r"\b(et al|Fig|Figs|No|vs|approx|e\.g|i\.e|cf|Sec|Suppl|Dr|Mr|Ms|Prof|St|ca|resp)\.$")
        offsets = []
        pos = 0
        for line in self.lines:
            offsets.append(pos)
            pos += len(line) + 1

        def emit_para(a, b):
            para = self.raw[a:b]
            parts, buf = [], ""
            for piece in re.split(r"(?<=[。！？])|(?<=[.!?])\s+(?=[A-Z(\"'（(0-9])", para):
                buf = (buf + piece) if buf else piece
                if abbrev.search(buf.strip()):
                    continue
                if buf.strip():
                    parts.append(buf.strip())
                buf = ""
            if buf.strip():
                parts.append(buf.strip())
            cursor = a
            out = []
            for p in parts:
                idx = self.raw.find(p, cursor)
                if idx < 0:
                    idx = max(a, cursor - 1)
                cursor = idx + len(p)
                ln = self.raw.count("\n", 0, idx) + 1
                out.append((p, ln, self.section_at(ln)))
            return out

        para_start = None
        for i, line in enumerate(self.lines, 1):
            s = line.strip()
            is_break = (not s or i in heads or self.FILE_HEAD.match(s)
                        or " | " in s or s.count("\t") >= 2 or bool(re.match(r"^\[\d+\]", s)))
            if para_start is not None and is_break:
                for u in emit_para(para_start, offsets[i - 1]):
                    yield u
                para_start = None
            if not s or self.FILE_HEAD.match(s):
                continue
            if i in heads or " | " in s or s.count("\t") >= 2 or re.match(r"^\[\d+\]", s):
                yield s, i, self.section_at(i)
            elif para_start is None:
                para_start = offsets[i - 1]
        if para_start is not None:
            for u in emit_para(para_start, len(self.raw)):
                yield u


# ---------------------------------------------------------------------------
# Numeric statement patterns
# ---------------------------------------------------------------------------
_NUM = r"(-?\d+(?:\.\d+)?|\.?\d+)"
P_DEC = r"(?:\d+\.\d+|\.\d+|\d+)(?:[eE][-+]?\d+)?"
P_VAL = re.compile(
    r"(?P<adj>(?:(?:[A-Za-z]+-)?(?:adjusted|adj\.?)|校正后|调整后|多重校正后)\s*)?"
    r"(?<![A-Za-z0-9_.])[pP](?:\s*值|\s*[-\s]?value)?\s*(?P<op>=|<|>|≤|≥|:|为|是)\s*(?P<v>" + P_DEC + r")",
    re.I)


def _norm_p_op(op):
    return "=" if op in (":", "为", "是") else op


T_STAT = re.compile(r"(?<![A-Za-z0-9_.])[tT]\s*(?:值)?\s*(?:[（(]\s*(?P<df>\d+(?:\.\d+)?)\s*[）)]\s*)?(?:(?P<op>[=:])\s*|为\s*)(?P<v>-?(?:\d+\.\d+|\.\d+|\d+))")
R_STAT = re.compile(r"(?<![A-Za-z])[rR]\s*\(\s*(?P<df>\d+)\s*\)\s*=\s*(?P<v>-?\d*\.\d+)")
F_STAT = re.compile(r"(?<![A-Za-z])[Ff]\s*\(\s*(?P<d1>\d+)\s*,\s*(?P<d2>\d+)\s*\)\s*=\s*(?P<v>\d+(?:\.\d+)?)")
CHI_STAT = re.compile(r"(?:(?:χ2|χ²|chi-square|chi2|chi squared)\s*\(\s*(?P<df>\d+)\s*\)|χ2\s*\(?(?P<df2>\d+)\)?)\s*=\s*(?P<v>\d+(?:\.\d+)?)", re.I)
Z_STAT = re.compile(r"(?<![A-Za-z0-9_.])[zZ]\s*=\s*(?P<v>-?(?:\d+\.\d+|\.\d+|\d+))")
# Backward-compatible simple CI regex (kept for callers that reference CI by name).
CI = re.compile(r"(?P<lvl>9[0589]|99)\s*%\s*(?:CI|confidence interval|confidence limits|_credibility interval)\s*[,:(]?\s*(?:\[)?\s*(?P<lo>-?\d+(?:\.\d+)?)\s*(?:to|,|-)\s*(?P<hi>-?\d+(?:\.\d+)?)")
N_STMT = re.compile(r"(?<![A-Za-z])[nN]\s*=\s*(?P<v>\d+)")
PCT = re.compile(r"(?<![\d.])(?P<n>\d+)\s*\((?P<pct>\d+(?:\.\d+)?)\s*%\)")
MEAN_SD = re.compile(r"(?P<m>-?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*(?P<sd>\d+(?:\.\d+)?)")
NUM_CITE = re.compile(r"(?<!\[)\[(\d+(?:\s*[,–\-]\s*\d+)*)\](?!\()")
AUTHOR_YEAR = re.compile(r"\(([A-Z][^()]{2,80}?\d{4}[a-z]?(?:\s*[,;]\s*\d{4}[a-z]?)*)\)")
XREF = re.compile(r"\b(?P<kind>supplementary\s+(?:table|fig(?:ure)?)|table|fig(?:ure)?\.?)\s*(?P<n>s?\d+[a-z]?)\b", re.I)
CAPTION = re.compile(r"^(?P<kind>supplementary\s+(?:table|fig(?:ure)?)|table|fig(?:ure)?)\.?\s*(?P<n>s?\d+[a-z]?)(?=\.|:|\s|$)", re.I)
REF_ENTRY = re.compile(r"^\[(\d+)\]\s")

# Explicit df declarations outside t(df) parentheses: df = 89.9, df=89.9, df 89.9,
# 自由度 89.9, 自由度为89.9, df: 90, degrees of freedom = 42, df值为90.
DF_DECL = re.compile(
    r"(?:(?<![A-Za-z0-9_.])(?:d\.f\.|df)(?![A-Za-z_])(?:\s*值)?|自由度|degrees?\s+of\s+freedom)"
    r"\s*(?:[=:]\s*|为\s*|是\s*)?(?P<df>\d+(?:\.\d+)?)",
    re.I)
DF_TOKEN = re.compile(r"(?:(?<![A-Za-z0-9_.])(?:d\.f\.|df)(?![A-Za-z])|自由度|degrees?\s+of\s+freedom)", re.I)
ALPHA_DECL = re.compile(r"(?:\balpha\b|(?<![A-Za-z])α(?![A-Za-z])|显著性水平|检验水准)\s*(?:[=:]\s*|为\s*|是\s*)?(?P<a>\d*\.\d+)", re.I)

_RN_UNSIGNED = r"(?:\d+\.\d+|\.\d+|\d+)"
_RN_SIGNED = r"-?" + _RN_UNSIGNED
_CI_HEAD = re.compile(
    r"(?<![\d.])(?P<lvl_a>\d{2}(?:\.\d)?)\s*%\s*(?:CI(?![A-Za-z])|confidence\s+intervals?|confidence\s+limits?|置信区间|可信区间)"
    r"|(?:置信区间|可信区间)\s*[（(]?\s*(?P<lvl_b>\d{2}(?:\.\d)?)\s*%\s*[）)]?"
    r"|(?<![A-Za-z])(?P<bare_name>CI|confidence\s+interval|可信区间|置信区间)(?![A-Za-z])",
    re.I)
_CI_PREFIX = re.compile(r"^\s*[:=]?\s*(?:[（(]\s*(?P<plvl>\d{2}(?:\.\d)?)\s*%\s*[）)]\s*)?[\[（(]?\s*")
_PCT_NEAR = re.compile(r"(?<![\d.])(\d{2}(?:\.\d)?)\s*%")
_LO_RE = re.compile(r"^\s*(?P<lo>" + _RN_SIGNED + r")")
_SEP_WORD_RE = re.compile(r"^\s*(?:to\b|and\b|至|到|,|;|~)\s*(?P<hi>" + _RN_SIGNED + r")", re.I)
_SEP_SPACED_DASH_RE = re.compile(r"^\s+-\s+(?P<hi>" + _RN_SIGNED + r")")
_SEP_TIGHT_DASH_RE = re.compile(r"^\s*-(?P<hi>" + _RN_SIGNED + r")")
_AMBIG_DASH_RE = re.compile(r"^\s+-\d")


def _match_ci_range(seg):
    """Parse 'lo SEP hi' at the start of seg on clean() text.

    Handles negative bounds around dashes without eating the hi sign:
    - '至/to/,/~/,' explicit separators take hi's own sign;
    - ' - -0.30' (spaces around dash) consumes separator dash only;
    - '--0.30' (en-dash + minus after clean, no spaces) consumes one '-' as separator,
      leaving '-0.30' as hi;
    - ' -0.30' (space then '-' immediately followed by digit) is genuinely ambiguous
      and returns an ambiguity reason instead of guessing.
    Returns (lo, hi, lo_str, hi_str, consumed_chars, reason).
    """
    m_lo = _LO_RE.match(seg)
    if not m_lo:
        return None, None, "", "", 0, "no leading numeric bound"
    lo = float(m_lo.group("lo"))
    rest = seg[m_lo.end():]
    for rx in (_SEP_WORD_RE, _SEP_SPACED_DASH_RE):
        m = rx.match(rest)
        if m:
            hi_str = m.group("hi")
            hi = float(hi_str)
            consumed = m_lo.end() + m.end()
            if lo < hi:
                return lo, hi, m_lo.group("lo"), hi_str, consumed, None
            return None, None, "", "", 0, f"lo ({lo:g}) is not smaller than hi ({hi:g})"
    if _AMBIG_DASH_RE.match(rest):
        return None, None, "", "", 0, "space followed by single hyphen and digit is ambiguous between separator and minus sign"
    m = _SEP_TIGHT_DASH_RE.match(rest)
    if m:
        hi_str = m.group("hi")
        hi = float(hi_str)
        consumed = m_lo.end() + m.end()
        if lo < hi:
            return lo, hi, m_lo.group("lo"), hi_str, consumed, None
        return None, None, "", "", 0, f"lo ({lo:g}) is not smaller than hi ({hi:g})"
    return None, None, "", "", 0, "no recognizable interval separator after first bound"


def _fmt_num(v):
    return int(v) if float(v).is_integer() else round(float(v), 4)


def extract_cis(text, default_levels=()):
    """Extract CI intervals with Chinese/English labels and explicit separators.

    Returns (intervals, unresolved_mentions).  An unresolved mention is only
    recorded when digits appear soon after a CI label yet no unambiguous lo < hi
    interval can be read (never guesses endpoints).
    """
    intervals, unresolved = [], []
    for m in _CI_HEAD.finditer(text):
        lvl_raw = m.group("lvl_a") or m.group("lvl_b")
        prefix = _CI_PREFIX.match(text[m.end():m.end() + 80])
        p_end = m.end() + (prefix.end() if prefix else 0)
        plvl = prefix.group("plvl") if prefix else None
        seg = text[p_end:p_end + 90]
        lo, hi, lo_s, hi_s, consumed, why = _match_ci_range(seg)
        if lo is None:
            near = text[m.end():m.end() + 40]
            if re.search(r"\d", near):
                unresolved.append({"span": (m.start(), p_end), "detail": why,
                                   "quote": text[m.start():min(len(text), p_end + 60)],
                                   "reason": f"找到置信区间标签（{text[m.start():m.end()].strip()}）但紧随片段未解析出唯一确定的区间（{why}）；未猜测端点、未据此判错，请人工核对原文。"})
            continue
        lvl = float(lvl_raw or plvl) if (lvl_raw or plvl) else None
        from_ctx = False
        if lvl is None:
            ctx = text[max(0, m.start() - 45):min(len(text), p_end + 45)]
            pm = _PCT_NEAR.search(ctx)
            if pm:
                lvl = float(pm.group(1))
                from_ctx = True
            elif len(default_levels) == 1:
                lvl = float(next(iter(default_levels)))
                from_ctx = True
        if lvl is not None and not (50.0 <= lvl < 100.0):
            unresolved.append({"span": (m.start(), p_end), "detail": "implausible confidence level",
                               "quote": text[m.start():min(len(text), p_end + consumed + 10)],
                               "reason": f"置信区间标签读出的置信水平 {lvl:g}% 不在常规范围，未用于区间核对。"})
            continue
        end = p_end + consumed
        intervals.append({"low": lo, "high": hi, "lo_str": lo_s, "hi_str": hi_s,
                          "level": _fmt_num(lvl) if lvl is not None else None,
                          "start": m.start(), "end": end, "level_from_context": from_ctx,
                          "span_text": text[m.start():end]})
    return intervals, unresolved


def _xref_key(kind, number):
    k = re.sub(r"\s+", " ", kind.lower().replace(".", ""))
    if k.startswith("supplementary"):
        k = "supp " + ("table" if "table" in k else "figure")
    elif k.startswith("fig"):
        k = "figure"
    return f"{k} {number.lower()}"

RATIO_WORD = re.compile(r"(\bOR\b|\bodds\s+ratio\b|\bRR\b|\brisk\s+ratio\b|\bHR\b|\bhazard\s+ratio\b|\bratio\b|\bIRR\b|比值比|优势比|风险比|危险比)", re.I)
DIFF_WORD = re.compile(r"(\bdifference\b|\bdiffered\b|\bmean\b|\bmd\b|\bsmd\b|\bslope\b|\bbeta\b|\bb\s*=|\bchange\b|\bcontrast\b|均数差|均值差|平均差|均差|差值|均数之差|均数|均值)", re.I)


def _half_ulp(v_str):
    """Half of the last printed decimal unit of a number as printed (e.g. '0.015' -> 0.0005, '2.5' -> 0.05)."""
    s = v_str.strip().lstrip("+-")
    if "." in s:
        return 0.5 * 10 ** (-len(s.split(".")[1]))
    return 0.5


def _f_sf(stat, d1, d2):
    try:
        from scipy.stats import f as fdist
        return float(fdist.sf(stat, d1, d2))
    except Exception:
        return None


def _chi2_sf(stat, df):
    try:
        from scipy.stats import chi2
        return float(chi2.sf(stat, df))
    except Exception:
        from statscore import chi2_sf
        return chi2_sf(stat, df)


def _t_two_sided(t, df):
    try:
        from scipy.stats import t as tdist
        return float(2.0 * tdist.sf(abs(t), df))
    except Exception:
        from statscore import t_sf_two
        return t_sf_two(t, df)


def _t_one_sided(t, df):
    # t is symmetric about 0: exact tail probability without 1-cdf cancellation.
    return 0.5 * _t_two_sided(abs(t), df)


def _z_two_sided(z):
    return math.erfc(abs(z) / math.sqrt(2.0))


def _decimals(v_str):
    s = v_str.strip().lstrip("+-")
    return len(s.split(".")[1]) if "." in s else 0


def stat_p_verdict(stat_kind, stat_value, df, p_reported, p_op, stat_half_ulp):
    """Compare a reported p with the p implied by a test statistic.

    Returns a dict with computed two-sided/one-sided p and a verdict:
    consistent | one_sided_consistent | inconsistent | not_comparable.
    Rounding of both the statistic and the reported p is respected through
    interval intersection; one-sided bounds are also accepted before any
    inconsistency is declared, so a pre-specified one-sided test is not misread.
    """
    p_half = _half_ulp(p_reported)
    p_rep = float(p_reported)

    def pvals(v):
        if stat_kind == "t":
            return _t_two_sided(v, df), _t_one_sided(v, df)
        if stat_kind == "z":
            return _z_two_sided(v), 0.5 * _z_two_sided(v)
        if stat_kind == "F":
            p = _f_sf(v, df[0], df[1])
            return (p, p) if p is not None else (None, None)
        if stat_kind == "chi2":
            p = _chi2_sf(v, df)
            return p, p
        return None, None

    lo_v, hi_v = stat_value - stat_half_ulp, stat_value + stat_half_ulp
    if stat_kind in ("t", "z"):
        lo_v = max(abs(stat_value) - stat_half_ulp, 0.0)
        hi_v = abs(stat_value) + stat_half_ulp
    a_lo, a_hi = pvals(lo_v), pvals(hi_v)
    if a_lo[0] is None or a_hi[0] is None:
        return {"verdict": "not_comparable", "reason": "tail probability library unavailable", "p_two_sided": None}
    p2_all = [a_lo[0], a_hi[0], pvals(stat_value)[0]]
    p1_all = [a_lo[1], a_hi[1], pvals(stat_value)[1]]
    out = {"p_two_sided": pvals(stat_value)[0], "p_one_sided": pvals(stat_value)[1],
           "p_two_sided_range": [min(p2_all), max(p2_all)],
           "p_one_sided_range": [min(p1_all), max(p1_all)]}
    eps = 1e-12
    if p_op == "=":
        r_lo, r_hi = p_rep - p_half, p_rep + p_half
        if r_lo <= out["p_two_sided_range"][1] + eps and r_hi >= out["p_two_sided_range"][0] - eps:
            out["verdict"] = "consistent"
        elif r_lo <= out["p_one_sided_range"][1] + eps and r_hi >= out["p_one_sided_range"][0] - eps:
            out["verdict"] = "one_sided_consistent"
        else:
            out["verdict"] = "inconsistent"
    else:
        lower = p_op in ("<", "≤")
        strict = p_op in ("<", ">")
        def meets(rng):
            if lower:
                return rng[0] < p_rep - eps if strict else rng[0] <= p_rep + eps
            return rng[1] > p_rep + eps if strict else rng[1] >= p_rep - eps
        if meets(out["p_two_sided_range"]):
            out["verdict"] = "consistent"
        elif meets(out["p_one_sided_range"]):
            out["verdict"] = "one_sided_consistent"
        else:
            out["verdict"] = "inconsistent"
    return out


def _ci_excl_state(lo, hi, h_lo, h_hi, null):
    """Definite exclusion/inclusion of null over endpoint rounding, else None (boundary)."""
    excl = (lo - h_lo > null + 1e-12) or (hi + h_hi < null - 1e-12)
    incl = (lo + h_lo <= null + 1e-12) and (hi - h_hi >= null - 1e-12)
    if excl:
        return True
    if incl:
        return False
    return None


def eval_ci_p(text, ci, p_items, ctx, single_ci=True):
    """Evaluate one parsed CI against sentence p values.

    Returns (action, info) with action in {'auto', 'candidate', 'none'}.
    Auto requires: single CI + single raw p in sentence, exact '=' p, definite
    CI and p interval decisions (not rounding-boundary), manuscript-declared alpha
    matching the CI confidence level, and not a one-sided-only declared paper.
    All other conflicts go to candidate (or 'none' when consistent/not evaluable).
    """
    if not p_items or ci.get("level") is None:
        return "none", None
    level = float(ci["level"])
    alpha_ci = round(1.0 - level / 100.0, 6)
    lo, hi = ci["low"], ci["high"]
    h_lo, h_hi = _half_ulp(ci.get("lo_str") or str(lo)), _half_ulp(ci.get("hi_str") or str(hi))
    if len(p_items) == 1:
        pm = p_items[0]
        pairing_note = "同句唯一 CI 与唯一原始 p"
    else:
        def gap(p):
            if p["end"] < ci["start"]:
                return ci["start"] - p["end"]
            if p["start"] > ci["end"]:
                return p["start"] - ci["end"]
            return 0
        ordered = sorted(p_items, key=lambda p: (gap(p), p["start"]))
        if len(ordered) >= 2 and (gap(ordered[0]) == gap(ordered[1]) or gap(ordered[0]) > 80):
            return "none", None
        pm = ordered[0]
        pairing_note = "同句存在多个原始 p，取距该 CI 最近且唯一最近的 p 作候选参考"
    p_val, p_s, op = pm["v"], pm["s"], pm["op"]
    p_h = _half_ulp(p_s)
    if op == "=":
        p_sig = True if p_val + p_h < alpha_ci - 1e-12 else (False if p_val - p_h >= alpha_ci - 1e-12 else None)
    elif op in ("<", "≤"):
        p_sig = True if (p_val + p_h < alpha_ci - 1e-12 or (op == "<" and p_val <= alpha_ci and p_val - p_h < alpha_ci)) else None
    else:
        p_sig = False if p_val - p_h >= alpha_ci - 1e-12 else None

    ratio_hit = bool(RATIO_WORD.search(text))
    diff_hit = bool(DIFF_WORD.search(text))
    null, null_note = None, ""
    if ratio_hit and not diff_hit:
        null, null_note = 1.0, "句中有比值类指标词，原假设值取 1"
    elif diff_hit and not ratio_hit:
        null, null_note = 0.0, "句中有均数差/差值类指标词，原假设值取 0"
    ci_states = {0.0: _ci_excl_state(lo, hi, h_lo, h_hi, 0.0), 1.0: _ci_excl_state(lo, hi, h_lo, h_hi, 1.0)}
    if null is None:
        s0, s1 = ci_states[0.0], ci_states[1.0]
        if s0 is not None and s0 == s1:
            null = 0.0 if diff_hit else (1.0 if ratio_hit else 0.0)
            ci_excl = s0
            null_note = "区间对原假设值 0 与 1 的排除关系一致，无需区分差值或比值尺度"
        else:
            p_pt = p_val < alpha_ci if op in ("=", "<", "≤") else False
            if (not (lo <= 0.0 <= hi) != p_pt) and (not (lo <= 1.0 <= hi) != p_pt) and p_sig is not None:
                return "candidate", {"kind": "p_ci_decision_conflict", "null": None, "p": p_val,
                                     "reason": f"{level:g}% CI [{lo:g}, {hi:g}] 无论按原假设 0 还是 1 理解，其区间决策都与报告的 p={p_val:g}（α≈{alpha_ci:g}）不一致（{pairing_note}）；原假设尺度未明确，列待复核而不自动判错。"}
            return "none", None
    else:
        ci_excl = ci_states[null]

    if ci_excl is None or p_sig is None:
        ci_pt = not (lo <= null <= hi)
        if ci_pt != (p_val < alpha_ci):
            return "candidate", {"kind": "p_ci_decision_conflict", "null": null, "p": p_val,
                                 "reason": f"{level:g}% CI [{lo:g}, {hi:g}] 端点或 p={p_val:g} 的舍入区间触及原假设值 {null:g}/α={alpha_ci:g} 边界，点估计看似冲突但可能源于四舍五入；列为待复核而不自动判错。"}
        return "none", None
    if ci_excl == p_sig:
        return "none", {"consistent": True, "null": null, "p": p_val, "level": level,
                        "ci_excludes_null": ci_excl, "p_below_alpha": p_sig}

    alpha_vals = ctx.get("alphas") or ()
    alpha_match = any(abs(a - alpha_ci) <= 1e-6 for a in alpha_vals)
    blockers = []
    if not single_ci:
        blockers.append("同句含多个置信区间，CI 与 p 的对应关系需确认")
    if len(p_items) != 1:
        blockers.append("同句含多个原始 p，CI 与 p 的对应关系需确认")
    if op != "=":
        blockers.append(f"p 以不等式 {op} {p_val:g} 报告，按审慎规则不自动判冲突")
    if not alpha_vals:
        blockers.append("全文未检索到显式 α 声明，无法确认 α 与 CI 置信水平对应")
    elif not alpha_match:
        blockers.append(f"全文声明的 α 值 {sorted(alpha_vals)} 与 {level:g}% CI 对应的 α={alpha_ci:g} 不一致")
    if ctx.get("one_sided_only"):
        blockers.append("全文为单侧检验口径声明，不直接套用双侧 α 与 CI 对应关系")

    rel = "排除（不包含）" if ci_excl else "包含"
    base_msg = f"{level:g}% CI [{lo:g}, {hi:g}] {rel}原假设值 {null:g}，而报告的 p {op} {p_val:g}（按 α={alpha_ci:g}）的显著性判断与之相反"
    info = {"kind": "p_ci_decision_conflict", "null": null, "p": p_val, "level": level,
            "ci_excludes_null": ci_excl, "p_below_alpha": p_sig, "consistent": False}
    if not blockers:
        info["rule"] = "msv.p_ci_decision_conflict"
        info["reason"] = base_msg + "。"
        info["finding"] = f"CI 与 p 值决策冲突：{level:g}% CI [{lo:g}, {hi:g}] {rel}原假设值 {null:g}，但报告 p = {p_val:g}（全文声明双侧 α = {alpha_ci:g}，与 CI 置信水平对应），两者给出相反的显著性结论。"
        info["basis"] = (f"计入区间端点报告舍入（lo∈[{lo - h_lo:g},{lo + h_lo:g}]，hi∈[{hi - h_hi:g},{hi + h_hi:g}]）后 CI 仍明确"
                         f"{'排除' if ci_excl else '包含'}原假设值 {null:g}（{null_note}）；报告 p={p_s} 的舍入区间 "
                         f"[{p_val - p_h:g}, {p_val + p_h:g}] 明确{'低于' if p_sig else '不低于'} α={alpha_ci:g}（全文显式声明 α 与该置信水平对应，未声明纯单侧口径）。{pairing_note}。")
        info["suggestion"] = "核对同一估计量的 CI 与精确 p 是否来自同一模型、置信水平与检验口径；按统计软件原始输出更正不一致的一项。"
        return "auto", info
    info["reason"] = base_msg + "；但" + "；".join(blockers) + f"（{pairing_note}），故列为待复核候选而不直接判为事实错误。"
    return "candidate", info


# ---------------------------------------------------------------------------
# Facet keyword index
# ---------------------------------------------------------------------------
FACET_PATTERNS = {
    "research_design": r"\b(randomi[sz]|allocat|conceal|mask|blind|open-label|placebo|sham|control group|comparison group|parallel|crossover|cross-over|cluster|single-arm|single arm|superiority|non-?inferiority|primary outcome|primary endpoint|secondary outcome|protocol|registration|registered|design|trial|cohort|case-control|cross-sectional|observational)\w*|随机|分组|分配|盲|对照|设计|注册|主要终点|主要结局",
    "variable_definition": r"\b(defin\w+|measured (?:with|by|using)|assess\w* with|score[ds]?|coded|coding|cut-?off|threshold|grade[ds]?|scale|questionnaire|instrument|assay|units?\b|diagnos\w+ (?:according|based)|criteri\w+|inclusion|exclusion|operationali[sz]\w+|validated|adapted|version)\b|定义为|定义为|测量|评分|量表|切点|截断|编码|纳入|排除标准",
    "statistical_method": r"\b(t[- ]test|t test|anova|ancova|manova|regression|mixed|generalis?ed estimating|\bGEE\b|model|chi-?square|mann-?whitney|wilcoxon|kruskal|adjust\w* for|covariat\w+|multiplicity|multiple comparis\w+|bonferroni|holm|tukey|sidak|false discovery|\bFDR\b|hochberg|shapiro|levene|kolmogorov|residual|transform\w+|non-?parametric|robust|bootstrap|bayesian|imputation|complete[- ]case|paired|repeated measures|interaction|logistic|poisson|cox|hazard)\b|检验|回归|模型|协变量|多重比较|校正|缺失|插补",
    "sample_size_power": r"\b(sample size|power|effect size|g\*power|alpha|significance level|recruit\w*|enrol\w*|randomi[sz]ed \d+|lost to follow|attrition|withdr\w+|drop-?out|excluded|analysed|analyzed|participant flow)\b|样本量|把握度|检验效能|效应量|失访|脱落|入组|剔除",
    "result_reporting": r"(\bp\s*[=<≤>≥]|\bCI\b|confidence interval|mean|median|SD|standard deviation|interquartile|IQR|effect size|Cohen|\bd\s*=|\bOR\b|\bRR\b|\bHR\b|table|figure)\b|均数|均值|标准差|置信区间|可信区间|效应量",
    "argument_chain": r"\b(therefore|thus|hence|because|due to|leads? to|led to|caus\w+|demonstrat\w+|prov\w+|confirm\w+|establish\w+|shows? that|suggest\w*|indicat\w+|consistent with|in line with|support\w* (?:the|our)|limitation\w*|limited|caveat|generalisa\w+|generaliza\w+|warrant\w*|further (?:studies|research|work)|should be interpreted)\b|因此|由于|导致|证明|表明|提示|支持|局限|外推|有待",
    # review aspects: the method-design and statistical-reporting indexes mirror the
    # design and statistics vocabulary; the fact-check index lists every numeric claim
    "method_design": r"\b(randomi[sz]|allocat|conceal|mask|blind|open-label|placebo|sham|control|comparator|parallel|crossover|cluster|single-arm|superiority|non-?inferiority|primary outcome|primary endpoint|protocol|registration|registered|design|prospective|retrospective|recruit\w*|inclusion|exclusion)\w*|随机|分组|分配|盲|对照|设计|注册|主要终点|主要结局|纳入|排除",
    "statistical_reporting": r"(\bp\s*[=<≤>≥]|\bCI\b|confidence interval|\bt\s*\(|\bF\s*\(|χ|chi-square|mean|median|SD|standard deviation|IQR|effect size|Cohen|\bd\s*=|\bOR\b|\bRR\b|\bHR\b|adjusted|Holm|Bonferroni|significan\w+|Table\s*\d|Figure\s*\d)\b|均数|均值|标准差|置信区间|可信区间|效应量|显著|校正|表\s*\d|图\s*\d",
    "academic_norms": r"\b(ethic\w*|informed consent|institutional review|\bIRB\b|approved by|approv\w*|registered|registration|data availability|availability of data|funding|funded|conflict of interest|competing interest\w*|author contribution\w*|acknowledg\w+|declar\w+|consent to participate|consent for publication|clinical trial registration)\b|伦理|知情同意|注册|数据可用|基金|资助|利益冲突|作者贡献|致谢",
}
CITATION_PATTERNS = {"citation_support": r"(\[\d|\(\s*[A-Z][a-z]+(?:\s+(?:et al\.?|and|&))?[^\n]{0,60}\d{4})"}


def _facet_hits(sentence):
    hits = []
    low = sentence
    for facet, pat in FACET_PATTERNS.items():
        if re.search(pat, low, re.I):
            hits.append(facet)
    return hits


# ---------------------------------------------------------------------------
# Main scan
# ---------------------------------------------------------------------------
def scan(raw_text, max_per_facet=12):
    """Return the candidate dictionary for one manuscript text."""
    tx = Text(raw_text)
    units = list(tx.sentences())
    out = {"lines": len(tx.lines), "chars": len(tx.raw), "sentences": len(units),
           "sections": [{"line": ln, "heading": s} for ln, s in tx.headings],
           "p_values": [], "test_statistics": [], "confidence_intervals": [], "n_statements": [],
           "mean_sd": [], "percentages": [], "citations": {}, "cross_references": {},
           "facet_index": {fid: [] for fid in FACETS}, "assertions": [], "pending": []}
    # Whole-manuscript alpha and tail declarations for strict CI/p auto-judgement gates.
    raw_clean = tx.raw
    alpha_vals = sorted({round(float(m.group("a")), 6) for m in ALPHA_DECL.finditer(raw_clean)
                         if 0 < float(m.group("a")) < 1})
    ts_clean = re.sub(r"(?:未|不|没有)\s*(?:使用|采用|进行)?\s*单侧(?:检验)?|(?:未|不)\s*(?:使用|采用)?\s*one[- ]sided(?:\s+test)?",
                      "", raw_clean, flags=re.I)
    one_sided_present = bool(re.search(r"单侧|单尾|one-sided|one-tailed", ts_clean, re.I))
    two_sided_present = bool(re.search(r"双侧|双尾|two-sided|two-tailed", raw_clean, re.I))
    ctx_info = {"alphas": alpha_vals, "one_sided_only": one_sided_present and not two_sided_present}
    default_levels = {float(m.group("lvl_a") or m.group("lvl_b")) for m in _CI_HEAD.finditer(raw_clean)
                      if (m.group("lvl_a") or m.group("lvl_b"))}
    default_levels = {x for x in default_levels if 50.0 <= x < 100.0}
    line_offsets = [0]
    for line in tx.lines:
        line_offsets.append(line_offsets[-1] + len(line) + 1)

    # locate reference section
    ref_start = next((ln for ln, s in tx.headings if re.match(r"^(references|reference list|bibliography|参考文献)", s, re.I)), None)
    ref_end = next((ln for ln, s in tx.headings if ref_start is not None and ln > ref_start), None)
    if ref_start is not None and ref_end is None:
        ref_end = len(tx.lines) + 1
    for text, ln, section in units:
        in_refs = ref_start is not None and ref_start < ln < ref_end
        for m in P_VAL.finditer(text):
            op_norm = _norm_p_op(m.group("op"))
            rec = {"value": float(m.group("v")), "op": op_norm, "adjusted": bool(m.group("adj")),
                   "quote": text[:220], "line": ln, "section": section}
            out["p_values"].append(rec)
            if op_norm == "=" and rec["value"] == 0.0 and not rec["adjusted"] and not in_refs:
                shown = m.group(0).strip()
                out["pending"].append({"facet": "statistical_reporting", "kind": "p_reported_as_zero", "quote": text[:220],
                                       "line": ln, "section": section, "reported": shown, "severity_hint": "low",
                                       "reason": f"p value written as exact zero ({shown}); p < 0.001 常在小数舍入后写成 0.000。仅作低优先级规范候选供核对原始输出，不作为自动判错。"})
        if in_refs:
            continue
        raw_p_items = [{"v": float(m.group("v")), "s": m.group("v"),
                        "op": _norm_p_op(m.group("op")),
                        "start": m.start(), "end": m.end()}
                       for m in P_VAL.finditer(text) if not m.group("adj")]
        # Sentence-level explicit df declarations used to complete t = ... lacking inline t(df).
        df_decl_vals = sorted({round(float(m.group("df")), 6) for m in DF_DECL.finditer(text)
                               if float(m.group("df")) > 0})
        single_sentence_df = df_decl_vals[0] if len(df_decl_vals) == 1 else None
        start_off = line_offsets[ln - 1] if 0 < ln <= len(line_offsets) else 0
        ctx_window = raw_clean[max(0, start_off - 260):min(len(raw_clean), start_off + len(text) + 260)]
        df_token_nearby = bool(DF_TOKEN.search(text) or DF_TOKEN.search(ctx_window))

        stats = []
        for m in T_STAT.finditer(text):
            inline_df = float(m.group("df")) if m.group("df") else None
            df_val = inline_df if inline_df is not None else single_sentence_df
            stats.append({"kind": "t", "value": float(m.group("v")), "df": df_val,
                          "df_reported": df_val is not None,
                          "df_source": "inline_t_paren" if inline_df is not None else ("sentence_df_decl" if df_val is not None else None),
                          "half": _half_ulp(m.group("v")), "start": m.start(), "end": m.end()})
        for m in Z_STAT.finditer(text):
            stats.append({"kind": "z", "value": float(m.group("v")), "df": None, "df_reported": False,
                          "half": _half_ulp(m.group("v")), "start": m.start(), "end": m.end()})
        for m in R_STAT.finditer(text):
            r = float(m.group("v")); df = int(m.group("df"))
            if abs(r) < 1 and df > 0:
                h = _half_ulp(m.group("v"))
                t_of = lambda rr: abs(rr) * math.sqrt(df / (1 - rr * rr))
                stats.append({"kind": "t", "value": math.copysign(t_of(r), r), "df": df, "df_reported": True,
                              "half": (t_of(min(abs(r) + h, 0.9999)) - t_of(max(abs(r) - h, 0.0))) / 2, "derived_from_r": r,
                              "start": m.start(), "end": m.end()})
        for m in F_STAT.finditer(text):
            stats.append({"kind": "F", "value": float(m.group("v")), "df": (int(m.group("d1")), int(m.group("d2"))), "df_reported": True, "half": _half_ulp(m.group("v")), "start": m.start(), "end": m.end()})
        for m in CHI_STAT.finditer(text):
            df = m.group("df") or m.group("df2")
            stats.append({"kind": "chi2", "value": float(m.group("v")), "df": float(df), "df_reported": True, "half": _half_ulp(m.group("v")), "start": m.start(), "end": m.end()})

        for st in stats:
            rec = {"test": st["kind"], "statistic": st["value"], "df": st["df"], "quote": text[:220], "line": ln, "section": section}
            if st.get("df_source"):
                rec["df_source"] = st["df_source"]
            if st["kind"] != "z" and (st["df"] is None or not st.get("df_reported", True)):
                rec["verdict"] = "df_not_reported"
                if not df_token_nearby:
                    out["pending"].append({"facet": "statistical_reporting", "kind": "test_without_df", "quote": rec["quote"],
                                           "line": ln, "section": section, "severity": "low", "severity_hint": "low",
                                           "reason": "低优先级报告完整性提示（非方法错误）：该 t 统计量句内及前后相邻段落/表注中均未检索到自由度数值或 df/自由度 说明。若自由度在补充材料或未提取表体中已给出，请直接排除本候选。"})
                else:
                    rec["df_note"] = "附近存在 df/自由度 字样但未能唯一归属到该统计量；按不冤枉原则不生成漏报 df 候选。"
            elif len(stats) == 1 and len(raw_p_items) == 1 and st["kind"] in ("t", "F", "chi2", "z"):
                rp = raw_p_items[0]
                rec.update(stat_p_verdict(st["kind"], st["value"], st["df"], rp["s"], rp["op"], st["half"]))
                rec["reported_p"] = rp["v"]; rec["reported_p_op"] = rp["op"]
                if rec["verdict"] == "inconsistent":
                    df_txt = (f"df {st['df'][0]:g}, {st['df'][1]:g}" if isinstance(st["df"], (tuple, list))
                              else f"df {st['df']:g}" if st["df"] is not None else "normal z")
                    item = {"rule": "msv.test_statistic_p_inconsistent", "quote": text[:220], "line": ln, "section": section,
                            "test": st["kind"], "statistic": st["value"], "df": st["df"], "reported_p": rec["reported_p"],
                            "p_two_sided": rec["p_two_sided"], "p_two_sided_range": rec["p_two_sided_range"],
                            "basis": f"由同句明确检验统计量 {st['kind']}={st['value']:g}（{df_txt}）按精确分布重算并计入统计量与 p 的报告位数舍入区间：双侧 p 舍入区间为 [{rec['p_two_sided_range'][0]:.5g}, {rec['p_two_sided_range'][1]:.5g}]，单侧 p 舍入区间为 [{rec['p_one_sided_range'][0]:.5g}, {rec['p_one_sided_range'][1]:.5g}]，两者均与报告 p {rp['op']} {rp['v']:g} 不相交（已识别 df 来源：{st.get('df_source') or '显式统计量括号'}）。",
                            "suggestion": "核对统计软件原始输出中的检验统计量、自由度与精确 p 值，确认检验类型、组顺序与单双侧设定后更正报告。",
                            "finding": f"Reported {st['kind']} statistic ({st['value']:g}, {df_txt}) implies a two-sided p of about {rec['p_two_sided']:.4g} (rounding range {rec['p_two_sided_range'][0]:.4g} to {rec['p_two_sided_range'][1]:.4g}), incompatible with both two-sided and one-sided readings of the reported p {rp['op']} {rec['reported_p']:g}."}
                    out["assertions"].append(item)
                    rec["asserted"] = True
                elif rec["verdict"] == "one_sided_consistent":
                    out["pending"].append({"facet": "statistical_reporting", "kind": "possible_one_sided_test", "quote": text[:220], "line": ln, "section": section,
                                           "severity_hint": "low",
                                           "reason": f"报告 p ({rec['reported_p']:g}) 与单侧检验 p 区间吻合而与双侧不吻合；请确认是否预设单侧假设（待复核候选，不判错）。", "p_two_sided": rec["p_two_sided"], "p_one_sided": rec["p_one_sided"]})
            elif len(stats) > 1 or len(raw_p_items) > 1:
                rec["verdict"] = "ambiguous_pairing"
            else:
                rec["verdict"] = "p_not_in_same_sentence"
                try:
                    rec["p_two_sided"] = stat_p_verdict(st["kind"], st["value"], st["df"], "0.5", "=", st["half"])["p_two_sided"]
                except Exception:
                    pass
            out["test_statistics"].append(rec)

        # Multi-statistic / multi-p sentence: mutual-nearest pairing as CANDIDATE ONLY (never auto-asserts).
        if (len(stats) > 1 or len(raw_p_items) > 1) and stats and raw_p_items:
            def s_gap(st, pm):
                if st["end"] <= pm["start"]:
                    return pm["start"] - st["end"]
                if pm["end"] <= st["start"]:
                    return st["start"] - pm["end"]
                return 0
            for st in stats:
                if st["kind"] not in ("t", "F", "chi2", "z") or (st["kind"] != "z" and st.get("df") is None):
                    continue
                p_ord = sorted(raw_p_items, key=lambda pm: (s_gap(st, pm), pm["start"]))
                bp = p_ord[0]
                if s_gap(st, bp) > 60:
                    continue
                s_ord = sorted([x for x in stats if x["kind"] == "z" or x.get("df") is not None],
                               key=lambda x: (s_gap(x, bp), x["start"]))
                if not s_ord or s_ord[0] is not st:
                    continue
                try:
                    v = stat_p_verdict(st["kind"], st["value"], st["df"], bp["s"], bp["op"], st["half"])
                except Exception:
                    continue
                if v.get("verdict") == "inconsistent":
                    out["pending"].append({"facet": "statistical_reporting", "kind": "ambiguous_pairing_stat_p",
                                           "severity_hint": "low", "quote": text[:220], "line": ln, "section": section,
                                           "reason": f"同句含多个统计量或多个 p；按位置就近互配（{st['kind']}={st['value']:g}, df={st['df']:g}, p {bp['op']} {bp['v']:g}）时舍入区间不相交，但配对可能跨指标，列待复核而不自动判错。"})

        cis, unresolved_cis = extract_cis(text, default_levels)
        for un in unresolved_cis:
            out["pending"].append({"facet": "fact_check", "kind": "ci_parse_unresolved", "quote": text[:220],
                                   "line": ln, "section": section, "severity_hint": "low", "reason": un["reason"]})
        for ci in cis:
            rec = {"level": ci["level"], "low": ci["low"], "high": ci["high"], "quote": text[:220],
                   "line": ln, "section": section, "level_from_context": ci.get("level_from_context", False)}
            act, info = eval_ci_p(text, ci, raw_p_items, ctx_info, single_ci=(len(cis) == 1))
            if info and info.get("p") is not None:
                rec["p_ci_check"] = {"null_value": info.get("null"), "p": info["p"],
                                     "ci_excludes_null": info.get("ci_excludes_null"),
                                     "p_below_alpha": info.get("p_below_alpha"),
                                     "consistent": bool(info.get("consistent"))}
            if act == "auto" and info:
                item = {"rule": "msv.p_ci_decision_conflict", "quote": text[:220], "line": ln, "section": section,
                        "low": ci["low"], "high": ci["high"], "level": ci["level"], "null": info.get("null"),
                        "reported_p": info["p"], "basis": info["basis"], "suggestion": info["suggestion"],
                        "finding": info["finding"]}
                out["assertions"].append(item)
                rec["auto_asserted"] = True
            elif act == "candidate" and info:
                out["pending"].append({"facet": "fact_check", "kind": "p_ci_decision_conflict",
                                       "quote": text[:220], "line": ln, "section": section,
                                       "reason": info["reason"], "severity_hint": "medium"})
            out["confidence_intervals"].append(rec)
        for m in N_STMT.finditer(text):
            out["n_statements"].append({"value": int(m.group("v")), "quote": text[:160], "line": ln, "section": section})
        for m in MEAN_SD.finditer(text):
            out["mean_sd"].append({"mean": float(m.group("m")), "sd": float(m.group("sd")), "quote": text[:200], "line": ln, "section": section})
        for m in PCT.finditer(text):
            rec = {"count": int(m.group("n")), "percent": float(m.group("pct")), "quote": text[:200], "line": ln, "section": section}
            dens = [int(x) for x in re.findall(r"(?:\b[nN]\s*=\s*|\bof\s+(?:the\s+)?)(\d+)", text)]
            if len(dens) == 1:
                rec["denominator"] = dens[0]
                expected = rec["count"] / dens[0] * 100.0
                rec["percent_recomputed"] = expected
                rec["consistent"] = abs(expected - rec["percent"]) <= _half_ulp(m.group("pct")) + 1e-9
                if not rec["consistent"]:
                    out["pending"].append({"facet": "fact_check", "kind": "percentage_count_mismatch", "quote": rec["quote"], "line": ln, "section": section,
                                           "reason": f"{rec['count']} of {dens[0]} is {expected:.1f}%, not the reported {rec['percent']:g}%; confirm the denominator before treating this as an error."})
            out["percentages"].append(rec)
        numeric = bool(stats or raw_p_items or cis or unresolved_cis or PCT.search(text) or N_STMT.search(text) or MEAN_SD.search(text))
        if numeric and not in_refs and len(out["facet_index"]["fact_check"]) < max_per_facet * 4:
            out["facet_index"]["fact_check"].append({"line": ln, "section": section, "quote": text[:200]})
        if not in_refs:
            for m in NUM_CITE.finditer(text):
                raw_grp = m.group(1)
                for part in re.split(r"[,，;；]", raw_grp):
                    part = part.strip()
                    rng = re.match(r"^(\d+)\s*[–\-]\s*(\d+)$", part)
                    if rng:
                        a, b = int(rng.group(1)), int(rng.group(2))
                        if 0 < a <= b and b - a <= 200:
                            out["citations"].setdefault("numeric_cited", []).extend(range(a, b + 1))
                    elif part.isdigit():
                        out["citations"].setdefault("numeric_cited", []).append(int(part))
            for m in AUTHOR_YEAR.finditer(text):
                out["citations"].setdefault("author_year_cited", []).append(m.group(1)[:80])
            for m in XREF.finditer(text):
                out["cross_references"].setdefault("mentioned", []).append(_xref_key(m.group("kind"), m.group("n")))
            for fid in _facet_hits(text):
                bucket = out["facet_index"][fid]
                if len(bucket) < max_per_facet * 4:
                    bucket.append({"line": ln, "section": section, "quote": text[:200]})
            if re.search(CITATION_PATTERNS["citation_support"], text):
                b = out["facet_index"]["citation_support"]
                if len(b) < max_per_facet * 4:
                    b.append({"line": ln, "section": section, "quote": text[:200]})
    # reference list and captions
    ref_lines = tx.lines[ref_start:ref_end - 1] if ref_start else []
    refs = sorted({int(m.group(1)) for line in ref_lines for m in [REF_ENTRY.match(line.strip())] if m})
    caps = sorted({_xref_key(m.group("kind"), m.group("n")) for line in tx.lines for m in [CAPTION.match(line.strip())] if m})
    out["citations"]["numeric_listed"] = refs
    out["cross_references"]["captions"] = caps
    cited = sorted(set(out["citations"].get("numeric_cited", [])))
    dangling = [c for c in cited if refs and c not in refs]
    uncited = [r for r in refs if cited and r not in cited]
    out["citations"]["numeric_dangling"] = dangling
    out["citations"]["numeric_uncited"] = uncited
    mentioned = sorted(set(out["cross_references"].get("mentioned", [])))
    out["cross_references"]["dangling"] = [m for m in mentioned if caps and m not in caps]
    if refs and not cited:
        out["citations"]["note"] = "numeric reference list found but no bracketed numeric citations in the body; the text may use author-year citations"
    # Keep section-diverse index entries per facet: one hit per distinct section
    # first (so Abstract alone never crowds out Methods and Results), then fill
    # remaining slots in document order.
    for fid, bucket in out["facet_index"].items():
        picked, used_sections = [], set()
        for item in bucket:
            key = item.get("section") or item["line"] // 40
            if key not in used_sections:
                used_sections.add(key)
                picked.append(item)
            if len(picked) >= max_per_facet:
                break
        chosen_ids = {id(x) for x in picked}
        for item in bucket:
            if len(picked) >= max_per_facet:
                break
            if id(item) not in chosen_ids:
                picked.append(item)
        out["facet_index"][fid] = sorted(picked, key=lambda x: x["line"])
    out["norm_statements"] = _norm_statements(tx.lines)
    out["cjk_chars"] = len(re.findall(r"[\u4e00-\u9fff]", tx.raw))
    return out


def _norm_statements(lines):
    """Presence of the standard declaration statements (academic-norms facet)."""
    joined = "\n".join(lines)
    checks = {
        "ethics_approval": r"ethic\w* (?:approv\w*|committee|review)|(?:approved|approval) by (?:the )?[^\n]{0,60}(?:ethic|review board|institutional review)|伦理(?:委员会)?(?:审查|批准)",
        "informed_consent": r"informed consent|written consent|知情同意",
        "trial_or_study_registration": r"\bregistered\b|registration|trial registr|注册",
        "data_availability": r"data availability|availability of (?:the )?data|data and (?:materials|code) are (?:available|deposited)|数据(?:可用|共享)",
        "funding": r"\bfunding\b|\bfunded\b|financial support|基金|资助",
        "conflict_of_interest": r"conflict(?:s)? of interest|competing interest|利益冲突",
        "author_contributions": r"authors?' contributions?|作者贡献",
        "limitations": r"\blimitations?\b|局限",
    }
    found = {}
    for key, pat in checks.items():
        m = re.search(pat, joined, re.I)
        found[key] = bool(m)
    return found


def candidate_summary(cands):
    """Compact counts for stdout and the skeleton."""
    return {"lines": cands["lines"], "sentences": cands["sentences"], "sections": len(cands["sections"]),
            "p_values": len(cands["p_values"]), "test_statistics": len(cands["test_statistics"]),
            "confidence_intervals": len(cands["confidence_intervals"]), "n_statements": len(cands["n_statements"]),
            "assertions": [a["rule"] for a in cands["assertions"]], "pending_candidates": len(cands["pending"]),
            "dangling_numeric_citations": cands["citations"].get("numeric_dangling", []),
            "dangling_cross_references": cands["cross_references"].get("dangling", []),
            "norm_statements_found": [k for k, v in cands["norm_statements"].items() if v],
            "norm_statements_not_found": [k for k, v in cands["norm_statements"].items() if not v]}
