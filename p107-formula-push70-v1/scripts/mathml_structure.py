#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fail-closed MathML/LaTeX structural audit (standard library only).

The source catalog is an XML *catalog*, not a substring database.  A formula id
must exactly match a formula container and its id attribute.  Both Presentation
MathML and the small OpenMath/Content-MathML subset used by the example are
normalised into the same trees.  Only constructs whose semantics are covered
here can return ``pass``; unsupported or ambiguous input returns ``unknown``
and never ``pass``.  An unknown structure is a blocking audit finding.
"""
from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET

VERSION = "1.0.0"


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def text_key(value: str) -> str:
    """Unicode-aware whitespace normalisation; never case-folds variables."""
    value = unicodedata.normalize("NFC", value or "")
    value = value.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    value = value.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    value = value.replace("\u2061", "").replace("\u2062", "").replace("\u2063", "")
    return re.sub(r"\s+", " ", value).strip()


SYMBOLS = {
    "\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ",
    "\\epsilon": "ϵ", "\\varepsilon": "ε", "\\zeta": "ζ", "\\eta": "η",
    "\\theta": "θ", "\\vartheta": "ϑ", "\\iota": "ι", "\\kappa": "κ",
    "\\lambda": "λ", "\\mu": "μ", "\\nu": "ν", "\\xi": "ξ", "\\pi": "π",
    "\\rho": "ρ", "\\sigma": "σ", "\\tau": "τ", "\\upsilon": "υ",
    "\\phi": "ϕ", "\\varphi": "φ", "\\chi": "χ", "\\psi": "ψ", "\\omega": "ω",
    "\\Gamma": "Γ", "\\Delta": "Δ", "\\Theta": "Θ", "\\Lambda": "Λ",
    "\\Sigma": "Σ", "\\Phi": "Φ", "\\Psi": "Ψ", "\\Omega": "Ω",
    "\\pm": "±", "\\mp": "∓", "\\times": "×", "\\cdot": "⋅", "\\div": "÷",
    "\\le": "≤", "\\leq": "≤", "\\ge": "≥", "\\geq": "≥", "\\neq": "≠",
    "\\ne": "≠", "\\approx": "≈", "\\sim": "∼", "\\infty": "∞",
    "\\to": "→", "\\rightarrow": "→", "\\in": "∈", "\\notin": "∉",
    "\\partial": "∂", "\\nabla": "∇", "\\ldots": "…", "\\dots": "…",
    "\\%": "%", "\\&": "&", "\\_": "_", "\\{": "{", "\\}": "}",
}
MULTI = tuple(sorted((k for k in SYMBOLS if len(k) > 2), key=len, reverse=True))
OPEN_TO_CLOSE = {"{": "}", "(": ")", "[": "]"}
CLOSE_TO_OPEN = {v: k for k, v in OPEN_TO_CLOSE.items()}
GREEK_OPS = {"\\sum": "∑", "\\prod": "∏", "\\int": "∫", "\\oint": "∮"}
FUNCTIONS = {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos",
             "arctan", "sinh", "cosh", "tanh", "log", "ln", "exp", "lim",
             "max", "min", "sup", "inf", "det", "gcd"}
GREEK_NAMES = {"alpha", "beta", "gamma", "delta", "epsilon", "varepsilon",
               "zeta", "eta", "theta", "vartheta", "iota", "kappa", "lambda",
               "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon",
               "phi", "varphi", "chi", "psi", "omega", "Gamma", "Delta",
               "Theta", "Lambda", "Sigma", "Phi", "Psi", "Omega"}
KNOWN_LATEX = set(SYMBOLS) | set(GREEK_OPS) | {"\\frac", "\\dfrac", "\\tfrac", "\\sqrt",
                              "\\left", "\\right", "\\big", "\\Big", "\\bigl",
                              "\\bigr", "\\Bigl", "\\Bigr", "\\displaystyle",
                              "\\textstyle", "\\limits", "\\nolimits"}
for _name in ("mathrm", "textrm", "text", "operatorname", "mathit", "mathbf",
              "mathsf", "mathtt", "mbox", "textbf", "textit"):
    KNOWN_LATEX.add("\\" + _name)


class Unsupported(Exception):
    pass


class LatexReader:
    def __init__(self, source: str):
        self.s = unicodedata.normalize("NFC", source or "")
        self.i = 0

    def spaces(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def starts(self, token: str) -> bool:
        self.spaces()
        return self.s.startswith(token, self.i)

    def command(self) -> str:
        assert self.s[self.i] == "\\"
        m = re.match(r"\\(?:[A-Za-z]+|.)", self.s[self.i:], re.S)
        if not m:
            raise Unsupported("末尾孤立反斜杠")
        self.i += len(m.group(0))
        return m.group(0)

    def group(self):
        """Parse a body after the caller has consumed its opening brace."""
        return self.expression(CLOSE_TO_OPEN["}"], stop="}")

    def _wordish_body(self):
        """Read a command body, rejecting nested syntax rather than guessing."""
        self.spaces()
        if self.i >= len(self.s) or self.s[self.i] != "{":
            raise Unsupported("说明词命令缺花括号参数")
        self.i += 1
        start = self.i
        depth = 1
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch == "\\":
                self.i += 1
                if self.i >= len(self.s):
                    raise Unsupported("说明词内容末尾孤立反斜杠")
                self.i += 1
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            self.i += 1
        if self.i >= len(self.s) or depth != 0:
            raise Unsupported("说明词内容未闭合")
        word = self.s[start:self.i]
        self.i += 1
        return word

    def wordish(self, command: str) -> str:
        """Only a single Latin token in an upright wrapper is unambiguous."""
        if command == "\\operatorname":
            self.spaces()
            if self.i < len(self.s) and self.s[self.i] == "{":
                word = self._wordish_body()
            else:
                m = re.match(r"[A-Za-z]+", self.s[self.i:])
                if not m:
                    raise Unsupported("operatorname 缺名称")
                word = m.group(0)
                self.i += len(m.group(0))
        else:
            word = self._wordish_body()
        word = word.strip()
        # A one-token subscript is a symbol, not an upright word label.
        if len(word) == 1:
            return word
        compact = re.sub(r"\\(?:mathrm|textrm|text|mathit|mathbf|mathsf|mathtt)\{([A-Za-z])\}",
                         r"\1", word)
        if compact != word:
            word = compact
        if not re.fullmatch(r"[A-Za-z]+", word):
            raise Unsupported("说明词内容不是受支持的符号/单词")
        return "op:" + word

    def argument(self):
        self.spaces()
        if self.i >= len(self.s):
            raise Unsupported("命令缺参数")
        if self.s[self.i] == "{":
            self.i += 1
            return self.group()
        if self.s[self.i] == "\\":
            return self._parse_atom()
        if not self._is_symbol(self.s[self.i]):
            raise Unsupported("非符号单字符参数")
        self.i += 1
        return ("row", [("sym", self.s[self.i - 1])])

    @staticmethod
    def _is_symbol(ch: str) -> bool:
        return ch.isalpha() or ch in "0123456789+-=<>±×⋅÷≤≥≠≈∞∂∇∈∉"

    @staticmethod
    def _at_end(s: str, pos: int) -> bool:
        return pos >= len(s) or not (s[pos].isalnum() or s[pos] == "_")

    def _parse_atom(self):
        """Dispatch after a command token; keeps argument() one-token strict."""
        self.spaces()
        if self.i >= len(self.s):
            raise Unsupported("表达式意外结束")
        ch = self.s[self.i]
        if ch == "{":
            self.i += 1
            return ("row", self.group())
        if ch == "\\":
            cmd = self.command()
            if cmd in ("\\frac", "\\dfrac", "\\tfrac"):
                return ("frac", self.argument(), self.argument())
            if cmd == "\\sqrt":
                self.spaces()
                index = None
                if self.i < len(self.s) and self.s[self.i] == "[":
                    end = self.s.find("]", self.i + 1)
                    if end < 0:
                        raise Unsupported("根指数方括号未闭合")
                    index = LatexReader(self.s[self.i + 1:end]).complete()
                    self.i = end + 1
                return ("sqrt", index, self.argument())
            if cmd in ("\\left", "\\big", "\\Big", "\\bigl", "\\bigr", "\\Bigl", "\\Bigr"):
                self.spaces()
                if self.i >= len(self.s) or self.s[self.i] not in "([{|":
                    raise Unsupported("仅支持圆括号/方括号定界符")
                opener = self.s[self.i]
                self.i += 1
                body = self.expression(CLOSE_TO_OPEN[opener], stop=None)
                self.spaces()
                if self.i < len(self.s) and self.s[self.i] == "\\":
                    save = self.i
                    sizing = self.command()
                    if sizing not in ("\\right", "\\big", "\\Big", "\\bigr", "\\Bigr"):
                        self.i = save
                if self.i < len(self.s) and self.s.startswith("\\right", self.i) \
                        and self._at_end(self.s, self.i + 6):
                    self.i += 6
                self.spaces()
                if self.i >= len(self.s) or self.s[self.i] != CLOSE_TO_OPEN[opener]:
                    raise Unsupported("定界符不配对")
                self.i += 1
                return ("group", body)
            if cmd in ("\\displaystyle", "\\textstyle", "\\limits", "\\nolimits"):
                return self._parse_atom()
            if cmd in ("\\,", "\\;", "\\:", "\\!", "\\ ", "\\quad", "\\qquad"):
                self.spaces()
                return self._parse_atom()
            if cmd in SYMBOLS:
                return ("sym", SYMBOLS[cmd])
            if cmd in GREEK_OPS:
                return ("largeop", GREEK_OPS[cmd])
            if cmd[1:] in GREEK_NAMES:
                raise Unsupported("未知希腊命令")
            if cmd[1:] in FUNCTIONS:
                return ("op", cmd[1:])
            if cmd in ("\\mathrm", "\\textrm", "\\text", "\\operatorname", "\\mathit",
                       "\\mathbf", "\\mathsf", "\\mathtt", "\\mbox", "\\textbf", "\\textit"):
                return ("sym", self.wordish(cmd))
            raise Unsupported("未覆盖的 LaTeX 命令 %s" % cmd)
        if ch.isalpha() or ch.isdigit():
            self.i += 1
            return ("sym", ch)
        if ch in "+-*/=<>|!,;:":
            self.i += 1
            return ("sym", ch)
        if ch in "([":
            closer = CLOSE_TO_OPEN[ch]
            self.i += 1
            return ("group", self.expression(closer, stop=None))
        if ch in ")]}":
            raise Unsupported("多余闭符号 %s" % ch)
        if ch in "&$#":
            raise Unsupported("环境/对齐/转义字符不在受支持子集")
        raise Unsupported("未覆盖字符 %r" % ch)

    def atom(self):
        return self._parse_atom()

    def expression(self, closer: str, stop: str | None = None):

        rows = []
        row = []
        while True:
            self.spaces()
            if self.i >= len(self.s):
                if closer is not None:
                    raise Unsupported("表达式未闭合")
                break
            ch = self.s[self.i]
            if stop is not None and ch == stop:
                self.i += 1
                break
            if closer is not None and ch == closer:
                self.i += 1
                break
            if ch == "}":
                raise Unsupported("多余花括号闭符号")
            if ch in "_^":
                raise Unsupported("上下标缺主体")
            if ch == "\\":
                save = self.i
                cmd = self.command()
                if cmd in ("\\limits", "\\nolimits"):
                    # Explicit display-limit marker, not a separate operand.
                    self.spaces()
                    continue
                if cmd in ("\\right", "\\big", "\\Big", "\\bigr", "\\Bigr"):
                    if stop is None:
                        self.i = save
                        break
                    raise Unsupported("定界符提前关闭")
                self.i = save
            atom = self.atom()
            # Adjacent unlabelled factors are multiplication, not concatenation.
            if row:
                row.append(("sym", "*"))
            row.append(atom)
            self.spaces()
            if self.i < len(self.s) and self.s[self.i] in "_^":
                scripts = {}
                while self.i < len(self.s) and self.s[self.i] in "_^":
                    mark = self.s[self.i]
                    self.i += 1
                    if mark in scripts:
                        raise Unsupported("重复上下标")
                    self.spaces()
                    scripts[mark] = self.argument()
                    self.spaces()
                atom = ("script", atom, scripts.get("_"), scripts.get("^"))
                row[-1] = atom
        if row:
            rows.append(tuple(row))
        return ("row", rows)

    def complete(self):
        node = self.expression(None, stop=None)
        self.spaces()
        if self.i != len(self.s):
            raise Unsupported("LaTeX 尾部无法解析")
        return node


def parse_latex(latex: str):
    return _canon(LatexReader(latex).complete())


def _canon(node):
    """Grouping-only wrappers do not change mathematical structure."""
    if not isinstance(node, tuple):
        return node
    if node and node[0] == "row":
        rows = []
        for row in node[1]:
            items = []
            for child in row:
                child = _canon(child)
                if items and items[-1] == ("sym", "*") and child == ("sym", "*"):
                    continue
                items.append(child)
            rows.append(items[0] if len(items) == 1 else tuple(items))
        return rows[0] if len(rows) == 1 else ("row", tuple(rows))
    return tuple(_canon(x) for x in node)


def _mi_text(element: ET.Element):
    parts = [element.text or ""]
    for child in element:
        parts.append("".join(child.itertext()))
    return text_key("".join(parts))


def _presentation(node: ET.Element):
    tag = local(node.tag)
    kids = [c for c in node if local(c.tag) != "annotation"]
    if tag in ("math", "mathml", "mrow", "semantics"):
        if tag == "mathml":
            body = [c for c in node if local(c.tag) != "annotation"]
            if len(body) != 1:
                raise Unsupported("mathml 包装必须恰含一个数学主体")
            return _presentation(body[0])
        if tag in ("math", "semantics") and len(kids) == 1:
            return _presentation(kids[0])
        return _presentation_children(kids)
    if tag in ("mi", "mn", "mo", "mtext"):
        txt = _mi_text(node)
        if not txt:
            raise Unsupported("空 MathML token")
        if txt in ("−", "–", "—"):
            txt = "-"
        if txt in GREEK_OPS.values():
            return ("largeop", txt)
        if tag == "mo" and txt in SYMBOLS.values():
            return ("sym", txt)
        if len(txt) == 1:
            return ("sym", txt)
        if tag == "mi" and txt in FUNCTIONS:
            return ("op", txt)
        if tag == "mo":
            raise Unsupported("多字符 MathML 运算符 %r" % txt)
        raise Unsupported("多字符 MathML 符号 %r" % txt)
    if tag == "mfrac":
        if len(kids) != 2:
            raise Unsupported("mfrac 参数数不是 2")
        return ("frac", _presentation(kids[0]), _presentation(kids[1]))
    if tag == "msqrt":
        return ("sqrt", None, _presentation_children(kids))
    if tag == "mroot":
        if len(kids) != 2:
            raise Unsupported("mroot 参数数不是 2")
        return ("sqrt", _presentation(kids[1]), _presentation(kids[0]))
    if tag == "msubsup":
        if len(kids) != 3:
            raise Unsupported("msubsup 参数数不是 3")
        return ("script", _presentation(kids[0]), _presentation(kids[1]),
                _presentation(kids[2]))
    if tag in ("msub", "msup"):
        if len(kids) != 2:
            raise Unsupported("%s 参数数不是 2" % tag)
        if tag == "msub":
            return ("script", _presentation(kids[0]), _presentation(kids[1]), None)
        return ("script", _presentation(kids[0]), None, _presentation(kids[1]))
    if tag == "munderover":
        if len(kids) != 3:
            raise Unsupported("munderover 参数数不是 3")
        return ("script", _presentation(kids[0]), _presentation(kids[1]),
                _presentation(kids[2]))
    if tag in ("munder", "mover"):
        if len(kids) != 2:
            raise Unsupported("%s 参数数不是 2" % tag)
        if tag == "munder":
            return ("script", _presentation(kids[0]), _presentation(kids[1]), None)
        return ("script", _presentation(kids[0]), None, _presentation(kids[1]))
    if tag in ("mfenced",):
        opens = text_key(node.get("open", "(")) or "("
        closes = text_key(node.get("close", ")")) or ")"
        if opens not in ("(", "[", "{") or closes != CLOSE_TO_OPEN[opens]:
            raise Unsupported("不支持的 mfenced 定界符")
        return ("group", _presentation_children(kids))
    if tag in ("mtable", "mtr", "mlabeledtr", "mspace", "mpadding", "mphantom",
               "menclose", "maction"):
        raise Unsupported("未覆盖的 Presentation MathML 节点 %s" % tag)
    raise Unsupported("未知 MathML 节点 %s" % tag)


def _presentation_children(kids):
    row = []
    for child in kids:
        node = _presentation(child)
        if row:
            row.append(("sym", "*"))
        row.append(node)
    if not row:
        raise Unsupported("空 MathML 行")
    return ("row", [tuple(row)])


CONTENT_RELATIONS = {"eq", "equals", "divide", "times", "power", "root",
                     "subscript", "superscript", "subscriptsuperscript"}
CONTENT_OPS = {"plus", "minus", "abs", "and", "or", "not", "xor"}


def _content_children(element: ET.Element):
    return [c for c in element if local(c.tag) not in ("annotation", "annotation-xml")]


def _content_name(node: ET.Element):
    if local(node.tag) in ("csymbol", "ci"):
        return text_key(node.get("definitionURL", "") or node.text or "")
    return ""


def _content(node: ET.Element):
    tag = local(node.tag)
    kids = _content_children(node)
    if tag in ("apply", "math", "mathml"):
        # OpenMath-style <apply> wrappers are transparent.  An explicit
        # headless OpenMath OMS/OMA is handled below, not treated as a row.
        if tag == "apply" and not kids:
            raise Unsupported("空 apply")
        return _content_children_inline(kids)
    if tag == "oms":
        raise Unsupported("裸 OMS 不在受支持子集")
    if tag == "oma":
        if not kids:
            raise Unsupported("空 OMA")
        head = text_key(_mi_text(kids[0]))
        args = [_content(c) for c in kids[1:]]
        return _apply_head(head, args)


    if tag in ("cn", "ci"):
        txt = _mi_text(node)
        if tag == "cn":
            if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", txt):
                return ("sym", txt)
            if txt == "π":
                return ("sym", "π")
            raise Unsupported("非数值 cn %r" % txt)
        if txt in FUNCTIONS:
            return ("op", txt)
        if txt in GREEK_OPS.values():
            return ("largeop", txt)
        if len(txt) == 1 or txt in SYMBOLS.values():
            return ("sym", txt)
        raise Unsupported("多字符 ci %r 不在受支持子集" % txt)
    if tag in ("csymbol",):
        raise Unsupported("未覆盖 csymbol %r" % _content_name(node))
    if tag != "apply":
        raise Unsupported("未知 Content MathML 节点 %s" % tag)
    if not kids:
        raise Unsupported("空 apply")
    head = _content_name(kids[0])
    args = [_content(c) for c in kids[1:]]
    return _apply_head(head, args)


def _apply_head(head: str, args):
    if head in CONTENT_RELATIONS:
        if len(args) != 2:
            raise Unsupported("关系/二元 apply 参数数错误")
        if head in ("eq", "equals"):
            return ("sym", "=")
        if head == "divide":
            return ("frac", args[0], args[1])
        if head == "times":
            # Numeric coefficient * m * v^2 is the same infix product.
            return ("row", [tuple([args[0], ("sym", "*"), args[1]])])
        if head == "power":
            return ("script", args[0], None, args[1])
        if head == "root":
            if len(args) != 2:
                raise Unsupported("root 参数数错误")
            return ("sqrt", args[1], args[0])
        if head in ("subscript", "superscript", "subscriptsuperscript"):
            base = args[0]
            rest = args[1:]
            if head == "subscriptsuperscript" and len(rest) != 2:
                raise Unsupported("subscriptsuperscript 参数数错误")
            return ("script", base, rest[0] if head != "superscript" else None,
                    rest[-1] if head != "subscript" else None)
    if head in CONTENT_OPS:
        if head == "plus":
            return ("row", [tuple([args[0], ("sym", "+"), args[1]])])
        if head == "minus":
            return ("row", [tuple([args[0], ("sym", "-"), args[1]])])
        raise Unsupported("未覆盖内容运算符 %s" % head)
    if head in FUNCTIONS:
        return ("op", head) if not args else ("call", ("op", head), args)
    if head in ("sum", "product", "integral", "limit", "vector", "matrix", "interval"):
        raise Unsupported("未覆盖内容数学对象 %s" % head)
    raise Unsupported("未知 Content MathML apply 头 %r" % head)


def _content_children_inline(kids):
    row = []
    for child in kids:
        node = _content(child)
        if row:
            row.append(("sym", "*"))
        row.append(node)
    if not row:
        raise Unsupported("空 Content MathML 行")
    return ("row", [tuple(row)])


def parse_mathml(element: ET.Element):
    """Return a canonical tree, or raise Unsupported (never guess)."""
    has_presentation = any(local(c.tag) in {
        "mrow", "mi", "mn", "mo", "mfrac", "msqrt", "mroot", "msub", "msup",
        "msubsup", "munder", "mover", "munderover", "mfenced", "semantics",
    } for c in element.iter())
    if has_presentation:
        # A <math> with only <semantics>/<annotation> is not Presentation
        # MathML merely because an annotation happens to mention a token.
        root_tag = local(element.tag)
        direct = [c for c in element if local(c.tag) not in ("annotation", "annotation-xml")]
        if root_tag in ("math", "mathml") and direct and all(local(c.tag) == "semantics" for c in direct):
            for wrapped in direct:
                body = [c for c in wrapped if local(c.tag) != "annotation-xml"]
                if len(body) != 1:
                    raise Unsupported("semantics 必须恰含一个数学主体")
                element = body[0]
                break
        return _canon(_presentation(element))
    return _canon(_content(element))


class FormulaCatalog:
    """Exact formula-id index parsed once from source-formulas.xml."""

    def __init__(self, xml_text: str):
        self.nodes = {}
        self.duplicates = set()
        self.errors = []
        try:
            root = ET.fromstring(xml_text)
        except (ET.ParseError, ValueError) as exc:
            raise ValueError("source-formulas.xml 不是合法 XML: %s" % exc) from exc
        for element in root.iter():
            tag = local(element.tag)
            if tag not in ("formula", "disp-formula", "inline-formula"):
                continue
            sid = (element.get("id") or "").strip()
            if not sid:
                self.errors.append("formula 节点缺 id 属性")
                continue
            if sid in self.nodes:
                self.duplicates.add(sid)
                continue
            math_nodes = [c for c in element if local(c.tag) == "mathml"]
            if not math_nodes:
                math_nodes = [c for c in element.iter() if local(c.tag) == "math"]
            if len(math_nodes) != 1:
                self.errors.append("%s: formula 节点必须恰含一个 MathML/math" % sid)
                continue
            self.nodes[sid] = math_nodes[0]
        self.parse_error = None

    @classmethod
    def from_source_text(cls, xml_text: str):
        """Parse once without losing the raw text accepted by old callers."""
        try:
            return cls(xml_text), None
        except ValueError as exc:
            return None, str(exc)

    def compare(self, source_id: str, latex: str) -> dict:
        sid = (source_id or "").strip()
        result = {"source_id": sid, "status": "unknown", "structure_verdict": "unknown",
                  "reason": "", "scope": "mathml-latex-structural-v1"}
        if sid not in self.nodes:
            result["status"] = "mismatch"
            result["structure_verdict"] = "source_id_not_found"
            result["reason"] = "source_id %r 不是 source-formulas.xml 的 formula 节点 id 属性" % sid
            return result
        result["source_id_found"] = True
        try:
            source_tree = parse_mathml(self.nodes[sid])
            latex_tree = parse_latex(latex)
        except Unsupported as exc:
            result["reason"] = "结构核对无法可靠判定（unknown，禁止冒充 pass）: %s" % exc
            return result
        except Exception as exc:
            result["reason"] = "结构核对无法可靠判定（unknown）: %s: %s" % (type(exc).__name__, exc)
            return result
        if source_tree == latex_tree:
            result.update(status="match", structure_verdict="pass",
                          reason="MathML 与 LaTeX 规范化结构一致")
        else:
            result.update(status="mismatch", structure_verdict="fail",
                          reason="MathML 与 LaTeX 规范化结构不一致")
        return result
