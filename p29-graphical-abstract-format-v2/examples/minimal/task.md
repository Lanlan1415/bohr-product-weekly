# 任务说明（EXAMPLE ONLY，不冒充正式案例）

根据 `source.txt` 的研究摘要，产出单页 Graphical Abstract：

1. 通读 source.txt，写 `ga_workorder.json`：面板-要点映射（问题→方法→
   结果→结论，每面板 role/order/claim + 原文逐字 quote）、实体-空间关系
   台账（实体挂到面板）、数据编码（颜色↔数值↔图例）、图例。
2. `python3 -I $SKILL/scripts/ga_build.py --workorder ga_workorder.json
   --source source.txt --out fig` → SVG（单页可编辑源）+ PNG/PDF +
   fig_mapping.json。
3. `python3 -I $SKILL/scripts/ga_check.py --workorder ga_workorder.json
   --source source.txt --svg fig.svg --mapping fig_mapping.json` → 全绿才许交付。
4. 组装 result.json 并 validate（见 SKILL.md Procedure）。

示意输出：fig.svg / fig.png / fig.pdf / fig_mapping.json / result.json
（由 run_example.py 在临时目录真实渲染生成；本目录只保留输入与说明）。
