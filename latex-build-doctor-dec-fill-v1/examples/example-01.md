# 示例 01 · LaTeX 编译体检演示（合成示例，非正式案例结果）

> 以下工程、case 和输出都是自写合成夹具，不是官方案例或答案。它只演示统一入口如何
> 保留真实源码、定位错误、镜像契约并诚实降级。环境有 TeX 时可实际编译，没有则必须注明未编译。

## 1. 合成工程 `main.tex`

```latex
\documentclass{article}
\begin{document}
See Figure~\ref{fig:demo} and Eq $x^2$ plus $y_1 math.
\begin{itemize}
\item a
\end{enumerate}
\begin{tabular}{ll}
a & b & c \\
d & e \\
\end{tabular}
\end{document}
```

## 2. 合成 `case.json`

```json
{
  "case_id": "synthetic-example-only",
  "output_contract": {
    "case_id": "identifier",
    "status": "honest status",
    "deliverable": "editable source and artifacts",
    "pdf": "actual PDF if built",
    "build_report": "build_report.json",
    "source_files": "source manifest",
    "changes": "source edit records",
    "review_note": "unknown value must remain null"
  }
}
```

## 3. 统一调用

```bash
S=/skills/weekly-skill/scripts
mkdir -p /app/work/build /app/output
cp demo.tex /app/work/build/main.tex
python -I -B "$S/texcase.py" \
  --case case.json --project /app/work/build --main main.tex \
  --out /app/output --static-only
```

预期：exit 3、`status=partial`、`compilation_attempted=false`、`pdf_generated=false`，
`main.tex` 与 `src/main.tex` 仍可编辑；`review_note=null` 且在 limits 中说明。
`static_report.json` 应定位到 `ref_undefined`、`math_dollar_unbalanced` 和 `env_mismatch`，
表格列数属于启发式 warning。行号归因以检查器实际输出为准，不伪造精确编译行号。

## 4. 修复后真实编译

修正引用、数学定界符、环境和表格后，登记真实 changes，再运行：

```bash
python -I -B "$S/texcase.py" \
  --case case.json --project /app/work/build --main main.tex \
  --out /app/output --changes changes.json --engine pdflatex --max-rounds 6
```

只有真实最后一轮严格收敛且 PDF 存在时才返回 exit 0 / `status=success`。若本机无 TeX，
返回 partial 并保留可编辑源码，不得把示例输出写成编译成功。

## 5. 最小回归

```bash
python -I -B "$S/selftest.py"
python -I -B "$S/bench_texcase.py"
python -I -B "$S/bench_texcase.py" --real   # 仅有真实 TeX 环境时
```
