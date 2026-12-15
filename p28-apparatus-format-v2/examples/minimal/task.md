# 任务说明（EXAMPLE ONLY，不冒充正式案例）

根据 `source.txt` 的装置与操作记录，产出"实验装置与技术路线图"：

1. 通读 source.txt，抽出台账：部件（每部件带原文逐字 quote）、连接/流向
   （from/to/介质 material|energy|info/方向）、技术路线步骤（编号+quote），
   写入 `ledger.json`。
2. `python3 -I $SKILL/scripts/figure_build.py --ledger ledger.json --source
   source.txt --out fig` → SVG（可编辑源）+ PNG/PDF + fig_mapping.json。
3. `python3 -I $SKILL/scripts/apparatus_check.py --ledger ledger.json
   --source source.txt --svg fig.svg --mapping fig_mapping.json` → 全绿才许交付。
4. 组装 result.json 并 validate（见 SKILL.md Procedure）。

示意输出：fig.svg / fig.png / fig.pdf / fig_mapping.json / result.json
（由 run_example.py 在临时目录真实渲染生成；本目录只保留输入与说明）。
