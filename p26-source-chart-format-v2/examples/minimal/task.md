# 示例任务（EXAMPLE ONLY — 非正式案例结果）

从 data.csv（5 种植物提取物在两个浓度下的生长抑制率）画一张分组柱状图：
x=extract，两系列 inh_1uM / inh_10uM，图例与系列一一对应，y 轴带单位
(%)，导出 PNG(300dpi)+SVG(可编辑)+PDF，并产出 mapping.json 让每根柱子
可回溯到源数据列。之后改动 data.csv 中一个数值重跑同一命令，验证图随
数据再生（source-preserving edit）。链路见 ../USAGE.md。
