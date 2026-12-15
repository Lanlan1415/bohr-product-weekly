# er-source-bind — usage（illustration-01 科研示意图生成与编辑）

## What it does
材料 → 实体-关系台账（每条带来源逐字 quote）→ 分层 SVG（可编辑源，元素带
data-source 溯源）→ PNG(300dpi)/PDF 导出；svg_audit.py 机检图↔台账双向
回溯（幻觉实体/漏画/箭头语义与方向/图例一致性）后落 /app/output/result.json。

## Commands（评测沙箱；$SKILL = 安装根 /skills/weekly-skill）
```bash
# 0) 材料为 PDF 时先取文本（quote 逐字比对以文本层为准）
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# 1) 你只写 /app/work/ledger.json 与 /app/work/layout.json（schema 见 SKILL.md）
# 2) 出图：SVG 可编辑源 + PNG/PDF 导出 + inventory
python3 -I $SKILL/scripts/make_figure.py --ledger /app/work/ledger.json --layout /app/work/layout.json --out /app/output/fig
# 3) 组装（内嵌 svg_audit 全量复检 + output_contract 镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --ledger /app/work/ledger.json --layout /app/work/layout.json --figure-base /app/output/fig --source /app/work/source.txt --work /app/work --output /app/output/result.json
# 4) 终检（exit 0 = 交付许可）
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# 单独审计（调试图/台账问题时）
python3 -I $SKILL/scripts/svg_audit.py --ledger /app/work/ledger.json --layout /app/work/layout.json --svg /app/output/fig.svg --source /app/work/source.txt --exports /app/output/fig.png,/app/output/fig.pdf,/app/output/fig.svg
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | 文本已写 | 无文本层/无提取工具 | 用法 |
| make_figure.py | SVG+导出齐 | 导出缺失/export_unavailable（SVG+台账保留） | 用法/构建错误（未知 id、未知 kind、端点不在台账、etype 无图例项） |
| svg_audit.py | 全过 | 错误清单 | 用法/文件缺 |
| assemble_result.py | result.json 已写 | — | case/args 不可读 |
| validate_result.py | ok | 违规清单 | 输入不可读 |
| run_example.py | 全绿含 5 负向 | 失败 | — |

## Assumptions and limits
- matplotlib 是**可选**渲染依赖（评测环境 scientific-python 已声明；这里只
  用于 PNG/PDF 预览导出）：缺失时 make_figure 退出码 1、inventory 记
  export_unavailable，SVG+ledger 保留，assemble 落诚实 partial——不伪造
  导出，装回 matplotlib 重跑同命令即补齐。
- SVG 是权威可编辑源：文字保持 `<text>` 不转曲、图层为命名 group、每个元素
  带 data-source/data-entity/data-rel。编辑必须通过改 ledger/layout 重跑
  make_figure（source-preserving edit）；手改 SVG 会被审计按实际几何重算抓出。
- quote 比对是逐字（空白归一后）子串匹配；PDF 换行导致的断词需按 source.txt
  实际文本抄写 quote，抄不中＝A1 错误（诚实暴露，不得放宽）。
- 布局美观（重叠/避让/字号）由 agent 在 layout.json 控制，审计不做像素级
  美观判定——科学判断留给 native/LLM Judge。
- 审计容差：箭头端点 vs 盒子几何 10px；多关系同盒对允许（逐一独立核对）。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
