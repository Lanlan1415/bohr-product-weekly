# build-protocol — 稳定编译轮次协议与收敛判定

版本 `2026.12-dec-fill-v1`。本版恢复 11 月历史最佳前的 `build_loop.py` 轮次协议，
保留显式引擎偏好；不默认引入改变自动引擎选择或收敛语义的后续改动。

## 1. 轮次协议

```text
latexmk 可用 → latexmk -pdf -interaction=nonstopmode -file-line-error <main.tex>
               latexmk 自动调度 bibtex/biber 与多轮编译
否则手动轮次 → 第1轮 pdflatex/xelatex/lualatex
               第2步 bibtex 或 biber（有 bibliography 数据时，不是引擎轮次）
               第3轮 引擎
               第4轮 引擎
仅在标签/rerun 状态仍提示需要时增加引擎轮次。
```

- `--max-rounds`（默认 6）封顶**引擎**轮次；`--time-budget`（默认 900 秒）封顶总时长。
- 每轮记录 index、kind(engine|bib)、tool、args、exit_code、seconds、timed_out。
- 每轮真实 `.log` 快照存 `--keep-logs`；最终引擎日志供 `parse_log.py` 全量解析。
- 显式 `--engine pdflatex|xelatex|lualatex|latexmk|tectonic` 不可用时不静默换引擎。
- 默认 `--miktex-installer none`，不联网安装；中文/Unicode 工程按任务要求显式选 XeLaTeX/LuaLaTeX。

## 2. 严格收敛

三个条件同时成立：

1. 最后两个**引擎**轮次 exit_code 都为 0（不能把中间 bibtex 的 rc=0 当第二遍编译）；
2. 从 aux 树提取的 `\newlabel` 集合哈希在最后两个引擎轮次相同；
3. 最终真实 log 无 rerun 标记（`Rerun to get`、`Label(s) may have changed` 等）。

统一入口 `texcase.py` 进一步要求：本轮真实 PDF 已交付、静态 error=0、最终 log error=0，
且编译期间源码未漂移。PDF 文件存在本身不是收敛证据。未证明严格收敛时结果保持 partial。

`build_report.json` 的 `stop_reason` 区分 strict_convergence、time_budget_exceeded、
consecutive_engine_failures 和 max_rounds_reached，便于失败恢复。

## 3. 失败恢复与陈旧产物

- 每次新构建开始删除构建目录旧 `main.pdf`；本轮失败不得复用旧 PDF。
- 静态模式不读取旧 `.log`，不产生 PDF 声明。
- 重新运行统一入口会清理已知旧输出（result/main/src/reports/preview/round_logs），
  不删除输出目录中的无关文件。
- 修复必须落在工作副本的真实 `.tex/.bib`；记录 changes 后重新运行，不能引用前一次成功结果。

## 4. 解析与复现

- `parse_log.py` 对最终引擎日志和可用 `.blg` 做全量分类，不停止在第一条错误。
- `repro_record.py` 记录实际工具版本、log 中的包/字体、命令序列、输入哈希和 PDF 哈希。
- aux 标签稳定不能证明 bibliography/BBL/TOC 全部稳定；仍有 rerun、未解析引用或日志错误时，
  必须继续修复/重跑并保留未收敛状态。
- 静态检查是启发式；真实编译和人工版面复核不可省略。
