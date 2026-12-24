#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract_text.py —— 论文材料 → 纯文本（source.txt + manifest），工作流 P1（纯标准库）。

规则（确定性提取，不脑补内容）：
  .txt/.md/.markdown/.text —— 直接读取复制（探测 utf-8 → gbk → latin-1）；
  .pdf                     —— 先尝试系统 pdftotext（poppler），失败再尝试 PyMuPDF(fitz)；
                              两者都不可用或输出为空（扫描版无文本层）→ 检出错误。
页边界：PDF 文本页之间写入分页符 \\x0c；纯文本按原样保留（无分页则整文件视为第 1 页）。
产物：<out> 与 <out>.manifest.json（extract_tool/pages/chars/sha256/warnings）。

用法：
    python -I extract_text.py --input <材料或目录> --out /app/work/source.txt

退出码：0 = 成功；1 = 检出错误（输入缺失/不可读/类型不支持/无 PDF 提取软件或
        无文本层——stderr 写明缺什么、人工接管路径）；2 = 命令行用法错误。
绝不联网，不修改被读文件；manifest 是 P1 产物登记与 uncertainty 的依据。
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True

__version__ = "1.0.0"

TEXT_EXTS = (".txt", ".md", ".markdown", ".text")
PDF_EXTS = (".pdf",)


def utf8_stdout():
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except Exception:
        pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_bytes(raw):
    warnings = []
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc), enc, warnings
        except UnicodeDecodeError:
            continue
    for enc in ("gbk", "latin-1"):
        try:
            warnings.append("utf-8 解码失败，已降级用 %s 解码（可能有少量乱码）" % enc)
            return raw.decode(enc), enc, warnings
        except UnicodeDecodeError:
            continue
    warnings.append("所有编码尝试失败，已用 utf-8+replace 容错解码")
    return raw.decode("utf-8", "replace"), "utf-8(replace)", warnings


def pdf_via_pdftotext(path):
    exe = shutil.which("pdftotext")
    if not exe:
        return None, "pdftotext 不可用（未安装 poppler-utils）"
    try:
        proc = subprocess.run([exe, "-enc", "UTF-8", path, "-"],
                              capture_output=True, timeout=120)
    except Exception as exc:
        return None, "pdftotext 执行失败：%s" % exc
    if proc.returncode != 0:
        return None, "pdftotext 退出码 %d：%s" % (
            proc.returncode, proc.stderr.decode("utf-8", "replace")[:200])
    text = proc.stdout.decode("utf-8", "replace")
    if not text.strip():
        return None, "pdftotext 输出为空（可能是扫描版 PDF，无文本层）"
    return text, None


def pdf_via_fitz(path):
    try:
        import fitz  # PyMuPDF（可选依赖，缺失走降级）
    except ImportError:
        return None, "PyMuPDF(fitz) 未安装"
    try:
        doc = fitz.open(path)
    except Exception as exc:
        return None, "PyMuPDF 打开失败：%s" % exc
    parts = []
    npages = 0
    for page in doc:
        parts.append(page.get_text("text"))
        parts.append("\x0c")
        npages += 1
    doc.close()
    text = "".join(parts).rstrip("\x0c")
    if not text.strip():
        return None, "PyMuPDF 提取文本为空（可能是扫描版 PDF，无文本层）"
    return text, None


def resolve_input(input_path):
    """目录输入时自动找唯一候选材料文件。返回 (real_path, error)。"""
    if os.path.isfile(input_path):
        return input_path, None
    if os.path.isdir(input_path):
        cands = []
        for root, _dirs, files in os.walk(input_path):
            for name in sorted(files):
                if name.lower().endswith(TEXT_EXTS + PDF_EXTS):
                    cands.append(os.path.join(root, name))
        if not cands:
            return None, "目录中未找到 .pdf/.txt/.md 材料文件：%s" % input_path
        if len(cands) > 1:
            return None, ("目录中有多个候选材料文件，请用 --input 指定具体文件：\n  "
                          + "\n  ".join(sorted(cands)))
        return cands[0], None
    return None, "输入路径不存在：%s" % input_path


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="论文材料（txt/md/pdf）→ source.txt + manifest（纯标准库）")
    ap.add_argument("--input", required=True, help="材料文件或目录")
    ap.add_argument("--out", required=True, help="输出文本路径，如 /app/work/source.txt")
    args = ap.parse_args(argv)

    utf8_stdout()
    real, err = resolve_input(args.input)
    if err:
        print("[extract] 检出错误：%s" % err, file=sys.stderr)
        return 1
    ext = os.path.splitext(real)[1].lower()

    warnings = []
    if ext in TEXT_EXTS:
        try:
            with open(real, "rb") as f:
                text, enc, w = decode_bytes(f.read())
        except OSError as exc:
            print("[extract] 检出错误：文件不可读：%s" % exc, file=sys.stderr)
            return 1
        warnings.extend(w)
        tool = "copy(%s)" % enc
    elif ext in PDF_EXTS:
        text, why = pdf_via_pdftotext(real)
        if text is None:
            warnings.append("pdftotext 失败：%s" % why)
            text, why2 = pdf_via_fitz(real)
            if text is None:
                warnings.append("PyMuPDF 失败：%s" % why2)
                print("[extract] 检出错误：无法提取 PDF 文本层。缺什么/怎么办：\n"
                      "  1) 安装 poppler-utils（提供 pdftotext），或\n"
                      "  2) pip install pymupdf，或\n"
                      "  3) 若为扫描版无文本层：由 Agent 把关键页转录为文本后重跑，\n"
                      "     在 manifest 注明 tool=model_read 并登记 human_review_items。\n"
                      "  已尝试：%s" % "; ".join(warnings), file=sys.stderr)
                return 1
            tool = "pymupdf"
        else:
            tool = "pdftotext"
    else:
        print("[extract] 检出错误：不支持的文件类型 %s（支持 .pdf/.txt/.md）" % real,
              file=sys.stderr)
        return 1
    if not text.strip():
        print("[extract] 检出错误：提取结果为空：%s" % real, file=sys.stderr)
        return 1

    parent = os.path.dirname(os.path.abspath(args.out))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    pages = (text.count("\x0c") + 1) if "\x0c" in text else 1
    manifest = {
        "tool": "extract_text.py", "version": __version__,
        "input": os.path.abspath(real),
        "output": os.path.abspath(args.out),
        "extract_tool": tool,
        "bytes_in": os.path.getsize(real),
        "chars_out": len(text),
        "pages": pages,
        "sha256_output": sha256_of(args.out),
        "warnings": warnings,
    }
    with open(args.out + ".manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("[extract] %s | %s" % (args.out, json.dumps(
        {k: manifest[k] for k in ("extract_tool", "pages", "chars_out", "warnings")},
        ensure_ascii=False)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
