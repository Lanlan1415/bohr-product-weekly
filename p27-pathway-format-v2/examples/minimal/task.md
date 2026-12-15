# 示例任务（EXAMPLE ONLY — 非正式案例结果）

读 source.txt（EGF/EGFR→Ras→MAPK→c-Fos 合成机制短文），抽出 11 个实体
（带区室 extracellular/membrane/cytosol/nucleus）与 10 条关系（verb 用
促进/抑制/磷酸化/结合/募集/易位），写成 ledger.json（每条带来源逐字
quote，含同义名表 MEK1/2→MEK、ERK1/2→ERK），再写 layout.json（4 个区室
panel + 坐标 + etype→颜色图例），用 make_figure.py 出 fig.svg（可编辑源）
+ fig.png/fig.pdf 导出，assemble+validate 得全绿 result.json。

要求：U0126→MEK 必须是抑制（bar 端）箭头；受体 EGFR 必须画在膜 panel 内；
ERK→ELK1 是易位（flow）；图例 8 项与 etype 一一对应。之后改动 ledger 中
任何一条重跑同一命令验证图随台账再生。链路见 ../USAGE.md。
