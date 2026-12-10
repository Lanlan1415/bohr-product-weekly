# 研究前沿与趋势分析报告

> 本报告只覆盖声明的固定语料、检索协议与年份口径；不构成全球完备性、因果关系或全局新颖性证明。

- case_id：trend-worked-001
- 研究问题：在固定的多孔涂层与图方法语料中,年度产出、方法主题和跨尺度未决问题如何变化?
- 运行状态：clean
- 独立复算：reconciliation.json（由序列化 CSV 复算年度/主题表并检查证据定位）

## 1. 检索范围、年份口径与系统筛选

- 来源：[{"name":"synthetic-fixed-index","version":"demo-v1"}]
- 检索式：["(\"porous coating\" AND graph) OR \"graph neural network\""]
- 时间窗：2018–2024；完整年份截至 2024
- 主年份口径：publication；预印本/在线/见刊不混池

| identified | included | excluded | undetermined | duplicates | time_counted |
|-|-|-|-|-|-|
| 10 | 9 | 1 | 0 | 0 | 9 |

逐条纳排理由、去重指向和缺失字段见 evidence_matrix.csv。

## 2. 时间趋势：年度分布与拐点证据

| 年份 | 纳入计数 | 同比增量 | 同比增长率 | 三年滑动均值 |
|-|-|-|-|-|
| 2018 | 2 |  |  | 2 |
| 2019 | 2 |  |  | 2 |
| 2020 | 2 |  |  | 2 |
| 2021 | 2 |  |  | 2 |
| 2022 | 1 | -1 | -0.5 | 1.666667 |
| 2023 | 0 | -1 | -1.0 | 1 |
| 2024 | 0 |  |  | 0.333333 |

拐点方法：two-sided permutation on segment mean count difference；min_segment=2；alpha=0.05；Bonferroni 校正所有候选年份。

| 候选年 | 左均值 | 右均值 | 差值 | 原始 p | 校正 p | 判定 |
|-|-|-|-|-|-|-|
| 2020 | 2.0 | 1.0 | -1.0 | 0.428571 | 1 | 波动/未决 |
| 2021 | 2.0 | 0.75 | -1.25 | 0.142857 | 0.571429 | 波动/未决 |
| 2022 | 2.0 | 0.333333 | -1.666667 | 0.0285714 | 0.114286 | 波动/未决 |
| 2023 | 1.8 | 0.0 | -1.8 | 0.047619 | 0.190476 | 波动/未决 |

- [fact] 在 2018–2024 的既定口径内，纳入计数由 2 变为 0；净变化 -2，CAGR 为 -1.0。 证据：annual_counts.csv#year=2018; annual_counts.csv#year=2024
- [inference] 没有候选拐点经 Bonferroni 校正后达到声明阈值；年度变化保留为波动候选，不写成确定性衰退或爆发。 证据：annual_counts.csv#year=2018; annual_counts.csv#year=2019; annual_counts.csv#year=2020; annual_counts.csv#year=2021; annual_counts.csv#year=2022; annual_counts.csv#year=2023; annual_counts.csv#year=2024

### 年份口径敏感性

| 备选口径 | 有该年份的记录 | 支持的拐点 | 与主口径是否不同 |
|-|-|-|-|
| online | 9 | [] | False |

## 3. 主题演化、术语漂移与同名歧义

主题为多标签；分母是当年全部纳入趋势的记录，因此主题占比不要求合计为 100%。

| 主题 | 总指派 | 本语料首次出现 | 最后出现 | 峰值年份 |
|-|-|-|-|-|
| graph kernels | 1 | 2018 | 2018 | [2018] |
| graph neural networks | 6 | 2019 | 2022 | [2019,2020] |
| graph transformers | 1 | 2021 | 2021 | [2021] |
| porous coating | 9 | 2018 | 2022 | [2018,2019,2020,2021] |

完整主题×年份计数与占比见 topic_year_matrix.csv；别名首次/末次出现及记录清单见 result.json 的 terminology。

### 显式演化事件

- [inference] merge / 2021 / graph neural networks、porous coating：两篇记录的方法段同时出现图结构与涂层描述符;这是本语料内共现合并证据,不是因果机制。 证据：R005 @ Sec. 2, p.4; R007 @ Sec. 2, p.3

## 4. 各阶段代表性工作

代表作按阶段内 method-first、贡献类型、可定位证据和阶段内被引分位加权；被引不是唯一或跨期绝对排序。

| 阶段 | 文献 | 年份 | 得分 | 入选理由 | 精确定位 |
|-|-|-|-|-|-|
| observed_window | Graph transformer for coating structure（R007） | 2021 | 8.611 | method-first flag preserved even for a low-citation/long-tail work;contribution type declared: method;exact source locator available;within-phase citation percentile 0.611, only a weighted component | Sec. 2, p.3;p.3 |
| observed_window | A first GNN for porous coating fingerprints（R003） | 2019 | 8.167 | method-first flag preserved even for a low-citation/long-tail work;contribution type declared: method;exact source locator available;within-phase citation percentile 0.167, only a weighted component | Sec. 1, p.4;p.4 |

## 5. 研究空白：正向证据与解决性排除

只有直接未解决/失效/冲突证据与可复跑的解决性检索同时存在，才输出 supported_bounded_gap；未检索到本身永远不够。

| 候选 | 类型 | 计算状态 | 正向证据 | 排除检索 | 边界结论 |
|-|-|-|-|-|-|
| 图模型向不同多孔介质尺度迁移仍缺少可复核解决方案 | repeated_unresolved | supported_bounded_gap | R005 @ Sec. 5, p.8; R008 @ Sec. 4, p.6 | synthetic-fixed-index / (graph OR GNN) AND (cross-scale OR transfer) AND (resolved OR validated) / [2018, 2024] / not_found | 图模型向不同多孔介质尺度迁移仍缺少可复核解决方案;仅限已声明文献、年份、对象与解决性检索范围,不主张全局新颖性。 |

## 6. 不确定性、冲突与可复核文件

- declared：合成示例不用于证明真实领域的新颖性或实际产出趋势
- boundary：fixed-corpus results do not establish global novelty, completeness or causality

- 独立复算结果见 reconciliation.json 与 result.json 的 reconciliation 字段。
- evidence_matrix.csv：逐篇来源、纳排、年份口径、比较字段和定位。
- annual_counts.csv：年度计数、增长和可复算来源单元。
- topic_year_matrix.csv：主题层级、年度计数、占比与分母。
- result.json：完整机器可读结果、检索协议、代表作权重、空白证据和运行状态。
