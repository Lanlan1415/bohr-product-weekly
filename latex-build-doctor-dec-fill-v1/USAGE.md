# LaTeX Build Doctor — 使用与方法说明（2026-12 回补版）

真实读取并修改 LaTeX 工程，按固定轮次编译到收敛；全量错误/警告分类定位到文件与行号；
交付可编辑源码、真实 PDF/预览和可复现记录。无 TeX 时只做静态核验并明确未编译。

- 输入：`/input/case.json`、`task.md`、实际 `.tex/.bib/.cls/.sty/.bst` 与图片。
- 输出：`/app/output/result.json`、`main.tex`、`src/`、真实构建报告和可用时的 PDF/PNG。
- 运行环境：Python ≥ 3.10，纯标准库；可选 pdflatex/latexmk/xelatex/lualatex/tectonic。
- 本版恢复 11 月历史最佳前的稳定 `build_loop.py`，不引入后来的回归性改动。

## 一、推荐调用：统一入口

先把真实工程复制到 `/app/work/build`，按 `task.md` 修改源码，并把真实改动登记为
`/app/work/changes.json`（数组，元素含 file/line/before/after/reason）。然后执行：

```bash
S=/skills/weekly-skill/scripts
python -I -B "$S/texcase.py" \
  --case /input/case.json --project /app/work/build --main main.tex \
  --out /app/output --changes /app/work/changes.json \
  --engine auto --max-rounds 6 --time-budget 180
```

主文件不能确定时省略 `--main`，脚本只接受唯一含 `\documentclass` 的文件或多个候选中的
`main.tex/paper.tex/manuscript.tex`；歧义仍存在则结构化拒绝。需要固定引擎时用
`--engine pdflatex|xelatex|lualatex|latexmk|tectonic`。显式偏好不可用时报告失败，不静默换引擎。

退出码：

| 退出码 | 含义 |
|---|---|
| 0 | 本轮真实编译严格收敛、PDF 实际交付、静态/log 错误为 0 |
| 3 | partial：显式静态模式、无 TeX 或证据不足 |
| 4 | 源码/编译错误；可继续编辑的部分产物已落盘 |
| 5 | 坏 JSON、工程缺失、主文件越界/歧义或参数非法等结构化拒绝 |

`compilation_attempted`、`pdf_generated`、`build.converged` 必须分别判读。
静态模式不会解析旧 `.log` 或交付旧 PDF。`--static-only` 只用于明确需要静态证据的场景。

## 二、分步接口（需要人工控制时）

| 步骤 | 命令 | 输出 |
|---|---|---|
| 探测 | `python -I -B "$S/detect_tex.py" --out tex_env.json` | 真实工具/版本；exit 3=无引擎 |
| 静态 | `python -I -B "$S/static_check.py" --dir "$WORK/build" --out static_report.json` | 文件/行号/类别/fix_hint |
| 编译 | `python -I -B "$S/build_loop.py" main.tex --dir "$WORK/build" --engine auto --max-rounds 6 --time-budget 180 --report build_report.json --keep-logs round_logs --make-preview "$OUT/preview"` | 真实轮次与收敛 |
| 诊断 | `python -I -B "$S/parse_log.py" main.log --blg auto --out log_report.json` | 全量错误与警告 |
| 复现 | `python -I -B "$S/repro_record.py" --main main.tex --log main.log --rounds build_report.json --workdir "$WORK/build" --output repro_record.json` | 工具/包/字体/命令/哈希 |

统一入口会自动执行静态检查、编译、最终日志诊断、源码复制、复现记录和预览收集。

## 三、轮次协议与判定

- 有 latexmk：每次 `latexmk -pdf -interaction=nonstopmode -file-line-error` 为一次引擎轮次。
- 无 latexmk：pass 1 → bibtex/biber（有 bibliography 数据时）→ pass 2 → pass 3；
  仅在标签或 rerun 状态提示需要时增加轮次，最多 `--max-rounds`。
- 严格收敛：最后两个**引擎**轮次均 exit 0；aux 标签哈希相同；最终 log 无 rerun 标记。
  统一入口还要求本轮真实 PDF、静态 error=0、最终 log error=0。
- BibTeX 轮夹在两个引擎轮次中间时，不得把它误当第二遍成功编译。
- 收敛不等于科学内容、模板视觉或所有 overfull 警告均正确，仍需人工检查 PDF。

## 四、产物与 result.json

| 文件 | 内容 |
|---|---|
| `result.json` | case_id、全部 output_contract 字段、诚实状态、证据与限制 |
| `main.tex`, `src/` | 本轮可编辑主源码及按原相对结构复制的依赖 |
| `build_report.json`, `round_logs/` | 实际命令、退出码、标签哈希、预算与停止原因 |
| `environment.json` | 实际工具探测；network_install=false |
| `static_report.json`, `log_report.json` | 源文件级问题与最终真实日志的全量定位 |
| `repro_record.json` | 模板、包/字体、命令、输入与 PDF 哈希 |
| `main.pdf`, `preview/*.png` | 仅本轮实际生成/栅格化的产物 |

`output_contract` 为 dict 时，每个顶层键逐字出现在结果中；嵌套对象保留嵌套键，未知标量
置 null、未知数组置 []，并在 limits 说明。case 自带的同名字段原样直通。不得填造
官方案例内容、科学数据、软件状态或分数。

## 五、失败恢复

1. 先读 `build_report.json` 的 `stop_reason`、`time_budget_exceeded` 和各轮退出码。
2. 从 `round_logs/` 找最后一轮引擎日志；用 `parse_log.py` 获取全部错误，而非只看首个报错。
3. 按 error-playbook 修复 `/app/work/build` 中的真实源码；不得修改 `/input`。
4. 在 `changes.json` 记录每处真实修改，重新运行统一入口。
5. 重复执行会清理已知旧产物，不删除输出目录中的无关文件；构建开始时也会移除构建目录
   旧 `main.pdf`，避免失败运行复用陈旧 PDF。
6. 编译期间不要并发修改源码；复现记录会检测源码漂移并使结果保持 partial。

## 六、限制

- 静态检查是启发式，不能替代真实编译；复杂宏、动态内容和外部 TEXMF 需人工复核。
- 默认不联网、不安装宏包/字体，不启用 shell-escape；缺依赖时如实登记。
- 缺模板类不得静默换成 article 后仍称指定模板；替代必须由题目允许且记录版式差异。
- PNG 依赖 pdftoppm/ImageMagick/Ghostscript/mutool；无工具时只交付 PDF 并注明。
- 同输入静态结果可确定性复跑；真实 TeX 路径、版本、耗时和 PDF 元数据随环境变化。

## 七、公开回归与最小示例

```bash
python -I -B "$S/selftest.py"
python -I -B "$S/bench_texcase.py"          # 无 TeX 也运行
python -I -B "$S/bench_texcase.py" --real   # 有 TeX 时实际编译、报错定位、修复重编译
```

`examples/example-01.md` 是合成接口示例，不是官方案例答案。`scripts/report_texcase.json`
仅记录作者侧最近一次回归结果，不是平台评分。
