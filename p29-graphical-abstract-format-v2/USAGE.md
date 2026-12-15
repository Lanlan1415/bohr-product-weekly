# ga-panel-bind — usage（illustration-05 Graphical Abstract）

## What it does
面板-要点映射（问题→方法→结果→结论）+ 实体台账 + 颜色编码/图例（每条绑
原文 quote）→ 单页分层可编辑 SVG + PNG(300dpi)/PDF 导出 + fig_mapping.json；
ga_check 机检"页面-台账-原文"逐项一致后落 /app/output/result.json。

## Commands（评测沙箱；$SKILL = 安装根 /skills/weekly-skill）
```bash
# 0) 材料为 PDF 时先取文本
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# 1) 你只写 /app/work/ga_workorder.json（schema 见 SKILL.md；quote 全部原文切片）
# 2) 渲染三导出 + 映射
python3 -I $SKILL/scripts/ga_build.py --workorder /app/work/ga_workorder.json --source /app/work/source.txt --out /app/output/fig
# 3) 组装（内嵌 ga_check 全量复检 + output_contract 镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --workorder /app/work/ga_workorder.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
# 4) 终检（exit 0 = 交付许可）
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# 单独审计（调试面板/实体/编码问题时）
python3 -I $SKILL/scripts/ga_check.py --workorder /app/work/ga_workorder.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | 文本已写 | 无文本层/缺提取器 | 用法 |
| ga_build.py | SVG+PNG+PDF 齐 | 渲染器缺失(export_unavailable，SVG+台账+映射保留) | 用法/台账非法 |
| ga_check.py | 全过 | 错误清单（A1–A6） | 用法/文件缺 |
| assemble_result.py | result.json 已写 | — | case/args 不可读 |
| validate_result.py | ok | 违规清单 | 输入不可读 |
| run_example.py | 全绿含 6 负向 | 失败 | — |

## Audit checks（ga_check.py）
A1 四角色各一次且阅读顺序严格递增 + A1b 叙事箭头按序连通；A2 全部 quote
逐字命中（exact/ws/CJK 断行桥接；NFKC 漂移=警告）；A3 实体=台账（无幽灵/
无漏画/标签一致）且 chip 几何落在所声明面板内；A4 编码色块=声明色且在
面板内、色块集=编码集、图例色=编码色、target 入图例、value 在源文逐字
可查；A5 画布越界/面板重叠/字号层级 title>header>=body>=10px；A6 导出
存在+魔数+SVG 可编辑+manifest 与台账 sha 绑定。

## Assumptions and limits
- matplotlib 是**可选**渲染依赖：缺失时 ga_build 退出码 1、manifest 带
  `export_unavailable`，SVG/workorder/映射保留，assemble 落诚实 `partial`
  ——SVG 本身是纯标准库写的单页可编辑源，装回 matplotlib 重跑同命令即补。
- 面板 pos 由 agent 给出（单页版式控制权在台账）；实体 chip/编码色块在
  面板内自动排布；面板重叠与越界由 A5 抓，面板内部遮挡属人工复核项。
- claim 长文自动按面板宽折行（BODY_SIZE≈12px/字符），过长 claim 会被
  截到面板外——写 claim 时控制在面板可容纳行数内（A5 会抓出界）。
- 中文字体回退：Noto Sans CJK → 微软雅黑 → SimHei → …；SVG 文字始终
  原文保留，不转曲。
- 科学解释（机制是否成立、结论是否过强）归 native/LLM Judge；本工具链
  保证"页面每个元素能追到台账、台账每条能追到原文"。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
