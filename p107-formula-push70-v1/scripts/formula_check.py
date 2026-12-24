#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""formula_check.py -- 公式还原 + 变量表 + 代入复算三链机检（reading-07，纯标准库）。

reading-07 的锋利地板（认得准/讲得清/算得回）：

1. LaTeX 平衡审计（认得准）：{} 花括号配平（含 \\{ \\} 转义豁免）、
   \\left/\\right 配对、\\begin{env}/\\end{env} 匹配、\\frac/\\dfrac/\\tfrac
   必须带两个花括号参数、悬空的 _/^（上下标无主体）与连续 __/^^。
2. 变量表绑定（讲得清）：还原 latex 的每个符号（剥除 \\text{}/\\mathrm{} 等
   说明词与 ≥2 字母的下标标签后，剩余拉丁字母 + 希腊字母命令）必须在 vars[]
   有条目；provenance ∈ {defined_in_source, inferred_context,
   common_knowledge}——defined_in_source 的 definition_quote 必须逐字命中
   源文本（复制不手打），推断/常识必须给 note（区分三档来源）；unit 缺失
   仅警告（原文确实未给单位时在 note 说明）。
3. 代入复算链（算得回）：recheck.expr 限定四则/幂/括号（AST 白名单求值，
   禁函数调用与未知名字）；values[] 每个代入值必须绑定逐字 quote（数值出自
   源文）；reported_result 与脚本复算的相对差超 tolerance（默认 1e-6）即抓
   符号/单位/数量级错误。可计算公式（源文提供全部必要数值）缺 recheck 是硬
   错误；仅不可计算公式可缺 recheck，但必须给 availability_note 说明缺口。
4. 来源与结构（认得准）：XML parser 按 formula 节点的 id 属性精确提取真实
   MathML；与 LaTeX 规范化核对分式、上下标、根式、上下限与基本运算结构。
   仅支持子集可判 match/mismatch；不支持的构造一律 unknown（硬错误），
   绝不因无法判定而给 pass。无 --formulas-source 时 restored 为硬错误；
   not_available 必填 availability_note（缺什么/哪里断的）。

输入（agent 写 /app/work/formulas.json）：
  {"formulas": [{
      "formula_id": "F1", "status": "restored|not_available",
      "source_id": "EQ-3（source-formulas.xml 的公式节点 ID）",
      "latex": "E_{\\mathrm{k}} = \\frac{1}{2}mv^{2}",
      "availability_note": "not_available 必填：缺什么/哪里断的",
      "vars": [{"symbol": "m", "definition_quote": "逐字切片<=80字符",
                "unit": "kg", "provenance": "defined_in_source", "note": ""}],
      "recheck": {"expr": "0.5*m*v**2",
                  "values": [{"symbol": "m", "value": 2, "quote": "逐字出处"}],
                  "reported_result": 9, "tolerance": 1e-6}}]}

用法：
    python -I formula_check.py --formulas /app/work/formulas.json \\
        --source /app/work/paper.txt --source /input/artifacts/publisher-source.xml \\
        [--formulas-source /input/artifacts/source-formulas.xml] [--json out.json]

退出码：0 = 全绿（警告允许）；1 = 检出错误；2 = 用法错误。不修改输入文件。
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import operator
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from note_check import Source, find_quote, read_text
from mathml_structure import FormulaCatalog, VERSION as STRUCTURE_VERSION

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

__version__ = "1.1.0"
STRUCTURE_VERSION = STRUCTURE_VERSION
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def _source_has_number(sources, value) -> bool:
    """Conservative availability probe: a quoted source number may be usable."""
    if not sources or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(float(value)):
        return False
    value = float(value)
    forms = {format(value, ".15g"), format(value, "g"), str(int(value)) if value.is_integer() else ""}
    forms.discard("")
    pattern = re.compile(r"(?<![\w.])(" + "|".join(re.escape(x) for x in sorted(forms, key=len, reverse=True))
                         + r")(?![\w.])")
    return any(pattern.search(src.text) for src in sources)


def _numeric_values_available(sources, bound, recheck) -> bool:
    """Only positive evidence counts as computable; no values means unknown."""
    rc = recheck if isinstance(recheck, dict) else {}
    supplied = rc.get("values")
    if isinstance(supplied, list) and supplied:
        found = {}
        for item in supplied:
            if isinstance(item, dict) and str(item.get("symbol") or "").strip() in bound:
                val = item.get("value")
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    found[str(item.get("symbol")).strip()] = val
        if found and all(_source_has_number(sources, found[s]) for s in found):
            return True
    # A published numeric RHS (e.g. E=9 J) is direct evidence that the run is
    # computable, but it does NOT excuse inventing substitute variable values.
    tree_evidence = re.findall(r"(?:=|\\approx|\\simeq)\s*(" + NUMBER + r")", str(bound.get("_latex") or ""))
    return any(_source_has_number(sources, float(x)) for x in tree_evidence)

MAX_QUOTE = 80
STATUS_SET = ("restored", "not_available")
PROVENANCE = ("defined_in_source", "inferred_context", "common_knowledge")
DEFAULT_TOL = 1e-6

GREEK = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu "
         "nu xi omicron pi rho sigma tau upsilon phi chi psi omega varphi "
         "vartheta varepsilon Gamma Delta Theta Lambda Sigma Phi Psi Omega"
         ).split()
WORDISH = ("text", "mathrm", "operatorname", "textrm", "textbf", "textit",
           "mbox", "mathsf")
BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Div: operator.truediv, ast.Pow: operator.pow,
          ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}


# ---------------------------------------------------------------- LaTeX 审计

def _match_group(s: str, pos: int):
    """返回 (end_index_after_closing, ) 或 None；pos 处须为 '{'。"""
    i = pos
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s) or s[i] != "{":
        return None
    depth = 0
    for j in range(i, len(s)):
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return None


def check_latex_balance(latex: str) -> list:
    errs = []
    s = latex.replace("\\{", "\x00").replace("\\}", "\x01")
    depth = 0
    for i, ch in enumerate(s):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                errs.append("花括号在第 %d 字符处多闭合" % i)
                depth = 0
    if depth != 0:
        errs.append("花括号不平衡：深度 %d 未归零" % depth)
    nl, nr = s.count("\\left"), s.count("\\right")
    if nl != nr:
        errs.append("\\left(%d)/\\right(%d) 不配对" % (nl, nr))
    begins = re.findall(r"\\begin\s*\{([^}]*)\}", s)
    ends = re.findall(r"\\end\s*\{([^}]*)\}", s)
    if sorted(begins) != sorted(ends):
        errs.append("\\begin/\\end 环境不匹配: %s vs %s"
                    % (begins or "[]", ends or "[]"))
    for m in re.finditer(r"\\[dt]?frac\b", s):
        rest = s[m.end():]
        first = _match_group(rest, 0)
        if first is None:
            errs.append("\\frac 缺第一个花括号参数（位置 %d）" % m.start())
            continue
        if _match_group(rest, first) is None:
            errs.append("\\frac 缺第二个花括号参数（位置 %d）" % m.start())
    for m in re.finditer(r"[_^](?!\s*[\w{\\])", s):
        errs.append("上下标在位置 %d 悬空（无主体，如 'm^ '）" % m.start())
    if re.search(r"__|\^\^", s):
        errs.append("连续上下标 __/^^（须用花括号分组）")
    return errs


def extract_symbols(latex: str) -> list:
    """剥除说明词与标签后，返回 latex 中的符号候选（拉丁单字母 + 希腊命令）。"""
    s = latex
    for g in GREEK:
        s = s.replace("\\" + g, " @@%s@@ " % g)
    for cmd in WORDISH:
        s = re.sub(r"\\" + cmd + r"\s*\{[^{}]*\}", " ", s)
    s = re.sub(r"\\[A-Za-z]+\s*", " ", s)          # 剩余控制序列（\frac \left …）
    s = re.sub(r"[_^]\s*\{[A-Za-z]{2,}\}", " ", s)  # ≥2 字母下标标签（max/min…）
    cands = []
    for tok in re.findall(r"@@[A-Za-z]+@@|[A-Za-z]+", s):
        if tok.startswith("@@"):
            cands.append("\\" + tok[2:-2])
        else:
            cands.extend(list(tok))
    out, seen = [], set()
    for c in cands:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


# ---------------------------------------------------------------- 复算求值

def safe_eval(expr: str, env: dict) -> float:
    """AST 白名单求值：数字/加减乘除/幂/取模/一元正负/括号/env 中名字。"""

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in BINOPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1e4:
                raise ValueError("幂指数过大: %r" % right)
            return BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            val = ev(node.operand)
            return val if isinstance(node.op, ast.UAdd) else -val
        if isinstance(node, ast.Name) and node.id in env:
            return float(env[node.id])
        raise ValueError("不允许的表达式节点/未知名字: %s"
                         % type(node).__name__)

    return ev(ast.parse(expr, mode="eval"))


# ---------------------------------------------------------------- 主审计

def load_formulas(path: Path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        for key in ("formulas", "items"):
            if isinstance(data.get(key), list):
                items = data[key]
                break
        else:
            items = []
    else:
        items = []
    return [it for it in items if isinstance(it, dict)]


def audit_formulas(formulas, sources, formulas_source_text) -> dict:
    errors, warnings, entries = [], [], []
    counts = {"formulas_total": len(formulas), "restored": 0,
              "not_available": 0, "vars_checked": 0, "rechecks": 0,
              "quotes_checked": 0, "structure_checks": 0,
              "structure_pass": 0, "structure_fail": 0,
              "structure_unknown": 0}
    seen_ids = set()
    catalog, catalog_error = FormulaCatalog.from_source_text(formulas_source_text) \
        if formulas_source_text is not None else (None, None)
    if catalog is not None:
        for problem in catalog.errors:
            errors.append("source-formulas.xml: %s" % problem)
        for sid in sorted(catalog.duplicates):
            errors.append("source-formulas.xml: formula id %r 重复（不可回指）" % sid)
    elif catalog_error:
        errors.append(catalog_error)
    if not formulas:
        errors.append("formulas 为空——至少为每条声明公式建条目"
                      "（无公式源材料时全部标 not_available）")
        return {"errors": errors, "warnings": warnings, "entries": entries,
                **counts}
    for f in formulas:
        fid = str(f.get("formula_id") or "F#%d" % len(entries))
        if fid in seen_ids:
            errors.append("%s: 重复 formula_id" % fid)
        seen_ids.add(fid)
        status = str(f.get("status") or "").strip().lower()
        if status not in STATUS_SET:
            errors.append("%s: status %r 必须是 restored|not_available"
                          % (fid, f.get("status")))
            continue
        entry = {"formula_id": fid, "status": status,
                 "source_id": f.get("source_id", ""), "anchors": []}
        if status == "not_available":
            counts["not_available"] += 1
            note = str(f.get("availability_note") or "").strip()
            if not note:
                errors.append("%s: not_available 需要 availability_note"
                              "（缺什么/哪里断的——诚实缺口）" % fid)
            else:
                entry["availability_note"] = note
            entries.append(entry)
            continue
        counts["restored"] += 1
        # —— 缺失分支：无公式源材料不得反推公式
        if formulas_source_text is None:
            errors.append("%s: 无公式源材料（--formulas-source 缺失，C02 型缺失"
                          "分支）却声明 restored——不得反推公式，改标 "
                          "not_available（受控范围）" % fid)
        else:
            sid = str(f.get("source_id") or "").strip()
            if not sid:
                errors.append("%s: restored 缺 source_id（须回指 "
                              "source-formulas.xml 的 formula 节点 id）" % fid)
            elif catalog is None:
                entry["source_id_found"] = False
                entry["structure_check"] = {
                    "source_id": sid, "status": "unknown",
                    "structure_verdict": "unknown",
                    "reason": "source-formulas.xml 无法解析，不能判定 source_id 或公式结构"}
            else:
                # Balance is still useful, but a balanced LaTeX is not a pass.
                latex = str(f.get("latex") or "").strip()
                structure = catalog.compare(sid, latex)
                entry["structure_check"] = structure
                counts["structure_checks"] += 1
                verdict = structure["structure_verdict"]
                if verdict == "pass":
                    counts["structure_pass"] += 1
                elif verdict == "fail":
                    counts["structure_fail"] += 1
                else:
                    counts["structure_unknown"] += 1
                if structure.get("source_id_found"):
                    entry["source_id_found"] = True
                if structure["status"] == "mismatch":
                    errors.append("%s: %s（%s）" % (fid, structure["reason"], sid))
                elif structure["status"] == "unknown":
                    errors.append("%s: %s（source_id=%s）"
                                  % (fid, structure["reason"], sid))
        latex = str(f.get("latex") or "").strip()
        if not latex:
            errors.append("%s: restored 缺 latex（结构化还原——认得准）" % fid)
        else:
            for e in check_latex_balance(latex):
                errors.append("%s: latex %s" % (fid, e))
            entry["latex_symbols"] = extract_symbols(latex)
        # —— 变量表（讲得清）
        bound = {}
        vars_list = f.get("vars")
        if not isinstance(vars_list, list) or not vars_list:
            errors.append("%s: 缺 vars[]——每个符号绑定定义 quote 与单位"
                          "（讲得清）" % fid)
            vars_list = []
        for v in vars_list:
            if not isinstance(v, dict):
                errors.append("%s: vars 条目不是对象" % fid)
                continue
            sym = str(v.get("symbol") or "").strip()
            if not sym:
                errors.append("%s: vars 条目缺 symbol" % fid)
                continue
            if sym in bound:
                errors.append("%s: 变量 %r 重复条目" % (fid, sym))
            bound[sym] = v
            prov = str(v.get("provenance") or "").strip().lower()
            if prov not in PROVENANCE:
                errors.append("%s: 变量 %s provenance %r 必须是 %s"
                              % (fid, sym, v.get("provenance"), "|".join(PROVENANCE)))
            quote = str(v.get("definition_quote") or "").strip()
            note = str(v.get("note") or "").strip()
            if prov == "defined_in_source":
                if not quote:
                    errors.append("%s: 变量 %s provenance=defined_in_source 但缺 "
                                  "definition_quote（须指回原文定义）" % (fid, sym))
                else:
                    _verify(entry, "var", sym, quote, sources, errors, warnings, counts)
            else:
                if not note:
                    errors.append("%s: 变量 %s provenance=%s 必须给 note"
                                  "（推断/常识须与原文定义区分）" % (fid, sym, prov))
                if quote:
                    _verify(entry, "var", sym, quote, sources, errors, warnings, counts)
            if not str(v.get("unit") or "").strip():
                warnings.append("%s: 变量 %s 无 unit（原文确实未给时在 note 说明）"
                                % (fid, sym))
            counts["vars_checked"] += 1
        missing = [s for s in entry.get("latex_symbols", []) if s not in bound]
        if latex and missing:
            errors.append("%s: latex 符号 %s 未在 vars 绑定定义（讲得清——每个"
                          "符号可指回原文）" % (fid, "、".join(missing)))
        extra = [s for s in bound if s not in entry.get("latex_symbols", [])]
        if latex and extra:
            warnings.append("%s: vars 符号 %s 不在该 latex 中（共享变量表？确认）"
                            % (fid, "、".join(extra)))
        # —— 代入复算（算得回）
        rc = f.get("recheck")
        availability_note = str(f.get("availability_note") or "").strip()
        computable = _numeric_values_available(sources, {**bound, "_latex": latex}, rc)
        entry["computability"] = "computable" if computable else "unknown"
        if rc is None:
            if computable:
                errors.append("%s: 可计算公式缺 recheck——必须代入源文数值复算"
                              "（算得回）；不可计算时也必须在 availability_note "
                              "说明缺口" % fid)
            elif not availability_note:
                errors.append("%s: 不可计算公式缺 recheck 时必须提供 "
                              "availability_note（说明哪些数值/条件缺失）" % fid)
            else:
                entry["availability_note"] = availability_note
                warnings.append("%s: 未证明可计算，缺 recheck 已记录 availability_note；"
                                "该公式不得视为通过数值核验" % fid)
        elif isinstance(rc, dict):
            counts["rechecks"] += 1
            _audit_recheck(fid, entry, rc, sources, errors, warnings, counts)
        else:
            errors.append("%s: recheck 不是对象" % fid)
        entries.append(entry)
    return {"errors": errors, "warnings": warnings, "entries": entries, **counts}


def _verify(entry, kind, owner, quote, sources, errors, warnings, counts):
    if len(quote) > MAX_QUOTE:
        errors.append("%s: %s %s 的 quote %d 字符 > %d——截为完整短句"
                      % (entry["formula_id"], kind, owner, len(quote), MAX_QUOTE))
    hit, hit_src = None, None
    for src in sources:
        hit = find_quote(src, quote)
        if hit is not None:
            hit_src = src
            break
    if hit is None:
        errors.append("%s: %s %s 的 quote 未在任何源逐字命中（复制原文切片，"
                      "禁手打）" % (entry["formula_id"], kind, owner))
        return
    counts["quotes_checked"] += 1
    entry["anchors"].append({
        "kind": kind, "owner": owner, "quote": quote[:100],
        "found": True, "level": hit["level"],
        "source": hit_src.path,
        "line": hit_src.text.count("\n", 0, hit["start"]) + 1,
        "char_start": hit["start"], "char_end": hit["end"]})
    if hit["level"] == "nfc":
        warnings.append("%s: %s %s 的 quote 仅 NFKC 级命中（全角/半角漂移）——"
                        "回原文修正" % (entry["formula_id"], kind, owner))


def _audit_recheck(fid, entry, rc, sources, errors, warnings, counts):
    expr = str(rc.get("expr") or "").strip()
    values = rc.get("values")
    if not expr:
        errors.append("%s: recheck 缺 expr（如 0.5*m*v**2）" % fid)
        return
    if not isinstance(values, list) or not values:
        errors.append("%s: recheck 缺 values[]——每个代入值绑定源文数值 quote"
                      % fid)
        return
    env = {}
    for v in values:
        if not isinstance(v, dict):
            errors.append("%s: recheck values 条目不是对象" % fid)
            continue
        sym = str(v.get("symbol") or "").strip()
        if not sym:
            errors.append("%s: recheck values 条目缺 symbol" % fid)
            continue
        val = v.get("value")
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            errors.append("%s: 代入值 %s.value %r 必须是数字" % (fid, sym, val))
            continue
        quote = str(v.get("quote") or "").strip()
        if not quote:
            errors.append("%s: 代入值 %s 缺 quote（数值必须出自源文）" % (fid, sym))
        else:
            _verify(entry, "value", sym, quote, sources, errors, warnings, counts)
        env[sym] = float(val)
    try:
        recomputed = safe_eval(expr, env)
    except Exception as exc:
        errors.append("%s: expr 求值失败（%s）——expr 仅允许四则/幂/括号与 "
                      "values 中的名字" % (fid, exc))
        return
    if not math.isfinite(recomputed):
        errors.append("%s: 复算结果非有限数（除零/溢出）" % fid)
        return
    reported = rc.get("reported_result")
    if isinstance(reported, bool) or not isinstance(reported, (int, float)):
        errors.append("%s: recheck.reported_result %r 必须是数字" % (fid, reported))
        return
    tol = rc.get("tolerance", DEFAULT_TOL)
    if not isinstance(tol, (int, float)) or tol <= 0:
        errors.append("%s: tolerance %r 必须为正数（禁改 tolerance 掩盖偏差）"
                      % (fid, tol))
        return
    rel = abs(reported - recomputed) / max(abs(reported), abs(recomputed), 1e-12)
    entry["recheck"] = {"expr": expr, "recomputed": recomputed,
                        "reported": reported, "rel_diff": rel,
                        "tolerance": tol, "pass": rel <= tol}
    if rel > tol:
        errors.append("%s: 复算不匹配：reported=%r 脚本复算=%r 相对差 %.3g > "
                      "tolerance %g——查符号/单位/数量级（算得回）"
                      % (fid, reported, recomputed, rel, tol))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="公式还原+变量表+代入复算三链机检")
    ap.add_argument("--formulas", required=True, help="agent 写的 formulas.json")
    ap.add_argument("--source", action="append", nargs="+", default=[],
                    metavar="PATH", help="源文本（可多次；quote 检索全源）")
    ap.add_argument("--formulas-source", dest="formulas_source", default="",
                    help="source-formulas.xml（缺失=真实缺失分支，禁 restored）")
    ap.add_argument("--json", dest="out", default="", help="报告输出路径")
    args = ap.parse_args(argv)

    sources = []
    for p in [s for group in args.source for s in group]:
        if not Path(p).is_file():
            print("[formula_check] 源文件不存在：%s" % p, file=sys.stderr)
            return 1
        sources.append(Source(str(Path(p).resolve()), read_text(Path(p))[0]))
    if not sources:
        print("[formula_check] 至少提供一个 --source PATH", file=sys.stderr)
        return 2
    formulas_source_text = None
    if args.formulas_source:
        fp = Path(args.formulas_source)
        if not fp.is_file():
            print("[formula_check] --formulas-source 不存在：%s" % fp,
                  file=sys.stderr)
            return 1
        formulas_source_text = read_text(fp)[0]
    try:
        formulas = load_formulas(Path(args.formulas))
    except (OSError, ValueError) as exc:
        print("[formula_check] formulas.json 不可读：%s" % exc, file=sys.stderr)
        return 1

    report = audit_formulas(formulas, sources, formulas_source_text)
    report.update({"tool": "formula_check.py", "version": __version__,
                   "structure_version": STRUCTURE_VERSION,
                   "formulas_source": args.formulas_source or None,
                   "missing_branch": formulas_source_text is None,
                   "all_pass": not report["errors"]})
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    for e in report["errors"]:
        print("ERROR %s" % e)
    for w in report["warnings"]:
        print("WARN %s" % w)
    print("summary: formulas=%d restored=%d not_available=%d vars=%d "
          "rechecks=%d quotes=%d structure=%d/%d/%d errors=%d warnings=%d all_pass=%s"
          % (report["formulas_total"], report["restored"],
             report["not_available"], report["vars_checked"],
             report["rechecks"], report["quotes_checked"],
             report["structure_pass"], report["structure_fail"],
             report["structure_unknown"],
             len(report["errors"]), len(report["warnings"]),
             report["all_pass"]))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
