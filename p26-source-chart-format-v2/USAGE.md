# chart-source-bind — usage（illustration-02 科研数据图表生成与编辑）

## What it does
源数据表 + 图型规格 → PNG(300dpi)/SVG(可编辑)/PDF 三导出 + mapping.json
（系列→源数据列溯源），chart_audit 机检映射/标注/导出后落
/app/output/result.json。

## Commands（评测沙箱；$SKILL = 安装根 /skills/weekly-skill）
```bash
# 0) 材料为 PDF 时先取文本（表格仍以原文数值为准逐格照抄）
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# 1) 你只写 /app/work/data.csv 与 /app/work/chart.json（schema 见 SKILL.md）
# 2) 渲染三导出 + 映射
python3 -I $SKILL/scripts/chart_gen.py --data /app/work/data.csv --spec /app/work/chart.json --out /app/output/fig
# 3) 组装（内嵌 chart_audit 全量复检 + output_contract 镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --data /app/work/data.csv --spec /app/work/chart.json --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
# 4) 终检（exit 0 = 交付许可）
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# 单独审计（调试映射/导出问题时）
python3 -I $SKILL/scripts/chart_audit.py --data /app/work/data.csv --spec /app/work/chart.json --mapping /app/output/fig_mapping.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | 文本已写 | 无文本层 | 用法 |
| chart_gen.py | 三导出齐 | 导出缺失/export_unavailable（数据+映射保留） | 用法 |
| chart_audit.py | 全过 | 错误清单 | 用法/文件缺 |
| assemble_result.py | result.json 已写 | — | case/args 不可读 |
| validate_result.py | ok | 违规清单 | 输入不可读 |
| run_example.py | 全绿含 4 负向 | 失败 | — |

## Assumptions and limits
- matplotlib 是**可选**渲染依赖（评测环境 scientific-python 已声明）：缺失时
  chart_gen 退出码 1、mapping 带 `export_unavailable`，数据/规格/映射保留，
  assemble 落诚实 `partial`——不伪造图，装回 matplotlib 重跑同命令即补导出。
- 中文字体回退：chart_gen 按 Noto Sans CJK → 微软雅黑 → SimHei → … 顺序取
  第一个可用字体写入 mapping.cjk_font；全程无可用 CJK 字体时标注仍是原文，
  渲染方框属环境字体问题，记 uncertainty，不改写标签。
- SVG 用 `svg.fonttype=none` 导出，文字保持 `<text>` 可再编辑；不要在
  SVG 编辑器里把文字转曲。
- spec.series 为空时默认取前 4 个非 x 列；error_bars 列含非数值时跳过误差
  线并记 warning（不静默画 0）。
- 数据缺列/空值/量级异常由 A1–A7 抓；标签过长导致遮挡由 matplotlib
  tight_layout 缓解，遮挡检查属人工复核项（A10 不做像素检测）。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
