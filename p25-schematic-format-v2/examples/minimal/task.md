# 示例任务（EXAMPLE ONLY — 非正式案例结果）

读 source.txt（配体-受体-激酶-核内转录的合成短文），抽出 7 个实体与 6 条
关系写成 ledger.json（每条实体/关系带来源逐字 quote），再写 layout.json
（4 个区室 panel + 7 个盒子坐标 + etype→颜色图例），然后用 make_figure.py
出 fig.svg（可编辑分层源文件）+ fig.png/fig.pdf 导出，最后 assemble+validate
得到全绿 result.json。

要求：R6（Drug X 抑制 Kinase D）必须是 inhib 箭头且箭头端点从 Drug X 指向
Kinase D；图例 7 项与 etype 一一对应。之后把 ledger.json 里任何一条改掉重跑
同一命令，验证图随台账再生（source-preserving edit）。链路见 ../USAGE.md。
