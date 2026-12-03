# 人类复核记录（机器审计之后）

时间：2026-12-03。复核人：本作品作者。
前提：`practice/out_real/result.json` 已 status=success（exit 0，0 findings，9 条子论断判定计数 8 supported + 1 partially_supported）。以下是机器通过之后我仍逐条做的人工检查与裁决。

## 1. 引文真实性抽查（9/9 通过）

对 verdicts.json 全部 evidence/conflicts 引文逐条对照 ar5iv v7 渲染文本：
- 7 条零加工逐字命中；
- 2 条属归一化快照（见 paper_excerpts/quotes.md 归一化说明）：Q4/Q5/Q10 的去重数字、Q6-Q9/Q12-Q16 的表格行归一。数值未改动。

## 2. 冲突裁决（C2.1）

机器按规则拒绝在有冲突时给 supported，正确。人工裁决：
- **采信 Table 2（41.8）为权威**：理由 (a) 它是论文的结果工件，摘要与其一致；(b) §6.1 的 41.0 更像前版遗留笔误（同段上下文 "outperforming all of the previously published single models" 与 40.56 的单模型最优也自洽，但与表格矛盾）。
- 但**阅读笔记必须同时披露 41.0**，读者对照 PDF 时不应被我们的裁决误导。
- 此裁决只对"如何读这篇论文"负责，不声称对论文作者的勘误意图作考证。

## 3. Caveat 是否入笔记（3 条全部进入）

1. C1.2：EN-DE "over 2 BLEU" 实际 +0.04 —— 已进 README §2.3 发现②；
2. C2.2：EN-FR 单模型口径下 41.8 为 SOTA，ensemble 41.29 更高 —— 已进 C2.2 rationale 与 README 表格注；
3. C4：两个 regime 都有前人更高（91.7 / 93.0 / 93.3）—— 已进 README §2.3 发现③。

## 4. 词面命中≠语义支撑（1 条人工否决记录）

C4.4 的证据行（93.0/93.3/91.7）与 statement 的 "reports a higher F1 than the Transformer" 属词面+数值双重命中，语义判断"比较对象同表同 regime"由我人工确认成立（同表相邻行，设置对齐：WSJ-only vs WSJ-only、semi-supervised vs semi-supervised；注意 Dyer 93.3 是 generative 设定、Luong 93.0 是 multi-task 设定，严格说与 Transformer 的 semi-supervised 判别式设定不完全同赛道——这正是"论文让步句只点名 RNNG"的原因之一）。此细微口径差异已写进 C4.4 rationale 与发现③的表述（"前人更高"而非"全部赛道被碾压"）。

## 5. pending_review 关闭情况

| id | 事项 | 裁决 |
|---|---|---|
| PR1 | 41.0/41.8 何者权威 | 关闭：采信 Table 2，披露双值（见 §2） |
| PR2 | "over 2" 的 +0.04 caveat | 关闭：进入阅读笔记（见 §3） |

## 6. 未验证事项（如实）

- 未外部核对 2017 年 WMT leaderboard（仅用论文自身表格）；
- BLEU/F1 无显著性检验数据，significance 维度全部 not_applicable；
- 未对论文全文（引言/方法其余部分）做全面核查，本次只针对摘要 4 条强结论。
