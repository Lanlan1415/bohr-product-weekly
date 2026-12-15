# apparatus-route-bind — usage（illustration-04 实验装置与技术路线图）

## What it does
部件/流向/步骤台账（每条绑原文 quote）→ 分层可编辑 SVG + PNG(300dpi)/PDF
导出 + fig_mapping.json；apparatus_check 机检"图-台账-原文"逐项一致后落
/app/output/result.json。

## Commands（评测沙箱；$SKILL = 安装根 /skills/weekly-skill）
```bash
# 0) 材料为 PDF 时先取文本
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# 1) 你只写 /app/work/ledger.json（schema 见 SKILL.md；quote 全部原文切片）
# 2) 渲染三导出 + 映射
python3 -I $SKILL/scripts/figure_build.py --ledger /app/work/ledger.json --source /app/work/source.txt --out /app/output/fig
# 3) 组装（内嵌 apparatus_check 全量复检 + output_contract 镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --ledger /app/work/ledger.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
# 4) 终检（exit 0 = 交付许可）
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# 单独审计（调试部件/流向/步骤问题时）
python3 -I $SKILL/scripts/apparatus_check.py --ledger /app/work/ledger.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | 文本已写 | 无文本层/缺提取器 | 用法 |
| figure_build.py | SVG+PNG+PDF 齐 | 渲染器缺失(export_unavailable，SVG+台账+映射保留) | 用法/台账非法 |
| apparatus_check.py | 全过 | 错误清单（A1–A8） | 用法/文件缺 |
| assemble_result.py | result.json 已写 | — | case/args 不可读 |
| validate_result.py | ok | 违规清单 | 输入不可读 |
| run_example.py | 全绿含 8 负向 | 失败 | — |

## Audit checks（apparatus_check.py）
A1 幽灵部件（图中多画）；A2 台账部件漏画/重画/标签错；A3 流向方向（属性）
+A3b 几何（线段起止必须落在 from/to 框内，画反必抓）；A4 台账流向漏画/
断头箭头/幽灵连接/孤件；A5 步骤编号连续且与图上一致；A6 quote 逐字命中
（exact/ws/CJK 断行桥接；NFKC 漂移=警告）+SVG data-source 溯源在位；A7
导出存在+魔数+SVG 可编辑+manifest 与台账版本绑定；A8 画布越界+图例覆盖介质。

## Assumptions and limits
- matplotlib 是**可选**渲染依赖：缺失时 figure_build 退出码 1、mapping 带
  `export_unavailable`，SVG/台账/映射保留，assemble 落诚实 `partial`——SVG
  本身是纯标准库写的可编辑源，装回 matplotlib 重跑同命令即补 PNG/PDF。
- 布局：parts 建议给 pos=[x,y,w,h]；缺省用网格自动布（steps 固定画在底部
  路线条带）。自动布局不判遮挡（人工复核项），越界由 A8 抓。
- 中文字体回退：Noto Sans CJK → 微软雅黑 → SimHei → …（写入 mapping.cjk
  相关字段的环境里如实记录；SVG 文字始终原文保留，不转曲）。
- medium 只认 material/energy/info，未知值按 material 画并视为台账错误
  （A3 属性比对不通过）——先修台账再渲染。
- 科学合理性（装置搭得对不对、方案是否成立）归 native/LLM Judge；本工具
  链保证"图上每个元素能追到台账、台账每条能追到原文"。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
