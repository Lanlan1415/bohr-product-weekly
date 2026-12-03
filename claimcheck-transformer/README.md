# 用「原子论断 + 逐字引文 + 机器审计」三步核查论文摘要里的强结论

一次真实实践：把《Attention Is All You Need》（arXiv:1706.03762v7）摘要里的 4 条强结论拆成 9 条原子子论断，逐条对照论文自己的证据（正文、Table 2、Table 4）给出四级判定，再用一个确定性检查器审计每条判定。实践发现了这篇著名论文里一处真实的正文/表格数字不一致，以及两处"结论强度超出数据支撑"的典型样本。

> **论文原文、AI 判定、我的判断三类内容在全文中明确区分**：论文原述一律加引号并给位置；AI 判定是 `practice/verdicts.json`（由工具审计）；本文的分析与结论是我的判断，单独标注。

---

## 1. 问题与方法

### 1.1 要解决的阅读问题

读论文时最贵的一个环节是**核查摘要里的强结论是否真的被正文支撑**。典型断裂有四种：

1. 结论强度超出数据（摘要说 "successfully"，正文表格里其实有一项没赢）；
2. 引文与所引句子错位（引用的文献并不支持那句话）；
3. 论文内部不一致（正文一个数、表格另一个数）；
4. 口径词被略读（"single-model state-of-the-art" 被读成全面 SOTA，其实 ensemble 更高）。

让 AI"通读并总结"发现不了这些断裂——因为总结会复述摘要的框架，而不去对照 Table 2 的每一个数。

### 1.2 方法：三个关键设计

**设计一：原子化拆解（为什么）。** 复合句是判定歧义的根源。摘要句 "improving over the existing best results, including ensembles, by over 2 BLEU" 实际包含两个可独立核真伪的原子论断：(a) EN-DE 达到 28.4 BLEU；(b) 相对含 ensemble 在内的既有最佳提升超过 2 BLEU。(a)(b) 的证据位置不同（表格行 vs 两行表格相减），必须分开判定。

**设计二：逐字引文锚点（怎么做）。** 每条判定必须绑定"逐字出现在来源段落里的引文 + 文档 ID + 段落 ID + 章节"。不允许转述、不允许"根据上下文大意"。这一步把幻觉在结构上变成不可能：引文若不是逐字存在，检查器直接报 `evidence.quote_not_in_source`。

**设计三：四级判定 + 七维审计（为什么不是"真/假"）。** 每条子论断给 `supported / partially_supported / contradicted / insufficient_evidence` 四级判定，并附七个维度的显式标注（polarity / comparator / modality / significance / scope / causality / endpoint）+ 理由。检查器按规则审计内部一致性，例如：

- 判 `supported` 要求 polarity=same、endpoint=exact、比较词未被丢弃、源文本无 hedge 而主张无 hedge；
- 判 `contradicted` 必须有极性相反或直接不显著的证据，"没找到证据"不算反证；
- 来源之间冲突时必须双侧引用（≥2 个位置 + conflict_note），且冲突存在时禁止判 `supported`。

**取舍：** 机器只做"可判定的"（引文是否逐字存在、数字是否出现、维度是否自洽），"是否真支撑"这个语义判断留给 AI+人。检查器把词面重合标记为 `retrieval_overlap` 并注明 "lexical candidate score only; not entailment"——**词面命中不是支撑**，这是整个方法里最重要的一条边界。

### 1.3 工作流五步

```
① 定位论断     摘要逐句挑出可检验的强结论（本例 4 条）
② 原子拆解     每条拆成 1-N 条原子子论断（复合句必须 ≥2 条）
③ 建证据快照   把论文正文/表格逐段录入 sources.json（每段带 section/table_id）
④ AI 判定     每条子论断给四级判定 + 七维标注 + 逐字引文锚点
⑤ 机器审计     verify_workorder.py 校验（引文真实性/数字一致/维度自洽/冲突双侧）
```

## 2. 真实案例与结果

### 2.1 案例材料

| 项 | 值 |
|---|---|
| 论文 | Attention Is All You Need（Vaswani et al., NIPS 2017） |
| 版本 | arXiv:1706.03762 **v7** |
| 获取方式 | 摘要：export.arxiv.org API（2026-12-03 拉取）；正文：ar5iv.labs.arxiv.org HTML 渲染 |
| 输入 | 摘要 4 条强结论（`practice/claims-to-verify.json`） |
| 证据快照 | `practice/sources.json`：摘要 A1、§6.1 三段、Table 2 五行、§6.3 + Table 4 六行 |
| 逐字引文 | `paper_excerpts/quotes.md`（每条引文带章节/表格定位与来源说明） |

数据归一化说明（如实声明）：ar5iv 的 HTML 会把 LaTeX 公式渲染成重复数字（如 "3.5 3.5 days on 8 8"），录入 `sources.json` 时收敛为单一数值（"3.5 days on 8"），表格行省略 FLOPs 列只保留 BLEU 两列。引文锚点校验针对的是归一化后的快照文本，所有数值均可在原文对应位置人工复核。

### 2.2 判定结果（AI 判定 + 机器审计通过）

工具最终输出：**status=success（exit 0），9 条子论断 = 8 supported + 1 partially_supported，0 findings**。完整机器输出在 `practice/out_real/result.json`。

| # | 摘要论断（原述） | 拆解 | 判定 | 关键证据（位置） |
|---|---|---|---|---|
| C1 | "achieves 28.4 BLEU ... improving over the existing best results, **including ensembles**, by over 2 BLEU" | C1.1 = 28.4 达成；C1.2 = 相对含 ensemble 提升超 2.0 | 均 supported | Table 2（28.4 / ConvS2S Ensemble 26.36）；§6.1 原句 |
| C2 | "establishes a new **single-model** state-of-the-art BLEU score of **41.8**" | C2.1 = 数字 41.8；C2.2 = 单模型口径下的新 SOTA | **partially_supported** / supported | Table 2（41.8；MoE 40.56；ConvS2S Ensemble 41.29）；§6.1 正文（**41.0**，见发现①） |
| C3 | "training for **3.5 days on eight GPUs**" | C3.1 | supported | §6.1："Training took 3.5 days on 8 P100 GPUs." |
| C4 | "generalizes **well** ... applying it **successfully** ... **both with large and limited** training data" | C4.1/C4.2 = 两个 regime 的分数；C4.3 = 论文自己让步句；C4.4 = 每 regime 都有前人更高 | 综合 **partially_supported**（由 4 条原子判定合成） | Table 4（91.3 vs 91.7；92.7 vs 93.0/93.3）；§6.3 让步句 |

### 2.3 三个真实发现（本次实践的核心产出）

**发现①（论文内部数字不一致，C2.1）。** 摘要与 Table 2 都写 EN-FR **41.8**，但论文 §6.1 正文写的是 **41.0**（原句逐字引文见 `paper_excerpts/quotes.md` Q10）。这是同一篇论文内部的 prose/table 不一致。判定处理：C2.1 判 `partially_supported`，冲突双侧引用（表格行 + 正文段），`conflict_note` 写明分歧，留人工裁决"以哪个工件为准"——工具按规则**禁止**在存在冲突时给 `supported`。

**发现②（"over 2 BLEU" 是真的，但余量只有 0.04，C1.2）。** 28.4 − 26.36（ConvS2S Ensemble，EN-DE）= **2.04**。摘要的 "by over 2 BLEU" 字面成立，但读者若把它理解为"大幅领先"就被误导了。这条进 reading note 的 caveat。

**发现③（"successfully/well" vs 论文自己的让步，C4）。** 摘要说 "successfully to English constituency parsing **both with large and limited** training data"；论文 §6.3 原句是 "yielding better results than all previously reported models **with the exception of** the Recurrent Neural Network Grammar"，且 Table 4 里两个 regime 都有前人更高（WSJ-only 91.3 < RNNG 91.7；semi-supervised 92.7 < 93.0/93.3）。结论：泛化性成立（结果强、无任务特调），但"successful"若被读成"赢过所有前人"就超出了数据支撑。**注意论文自己的措辞比摘要克制——这本身就是值得学的一点。**

### 2.4 我的核查（人类复核记录）

AI 判定之外，我做了第三道检查，记录在 `human_review.md`：
- 9 条引文逐条对照 ar5iv 原文确认逐字存在（其中 2 条做了归一化，已在 2.1 声明）；
- C2.1 冲突裁决：采信 Table 2（与摘要一致、是论文的结果工件），41.0 判定为正文陈旧笔误，但 reading note 必须同时披露两个数；
- C1.2 的 caveat（+0.04）与 C2.2 的 scope 提醒（ensemble 41.29 其实更高）写进最终阅读笔记；
- 局限：只核对了论文自身证据，未外部复核 2017 年 leaderboard；BLEU 无显著性检验数据，significance 维度全部 not_applicable。

### 2.5 局限（如实声明）

1. 本方法核查的是**论文内部一致性**（摘要 vs 自身证据）；外部事实（当时的 SOTA 排行）只依赖论文表格，未独立溯源。
2. ar5iv HTML 渲染做过归一化（见 2.1），如需零修改引文请对照 arXiv PDF 原文。
3. 检查器不处理语义蕴含：它保证"引文真实、判定自洽"，"引文是否真支撑结论"仍需 AI 判定 + 人审。
4. 单案例实践，未做多论文对照实验；"更可靠"的声称不做，只展示方法与一次真实结果。

## 3. 复现步骤与材料

### 3.1 环境

- Python ≥ 3.9（本实践实测 3.14），**仅标准库，零依赖**；
- Windows / Linux / macOS 均可。

### 3.2 步骤

```bash
# 1) 进入 practice/
cd claimcheck-transformer/practice

# 2) 跑机器审计（真实案例输入 + AI 判定 + 证据快照都已就位）
python -I tool/verify_workorder.py \
  --case case.json \
  --claims-to-verify claims-to-verify.json \
  --verdicts verdicts.json \
  --sources sources.json \
  --out out_repro

# 3) 检查结果
#    - 命令输出 JSON 里的 "status" 应为 "success"，exit code 0
#    - verdict_counts 应为 {"partially_supported": 1, "supported": 8, ...}
#    - out_repro/result.json 里 "audit_report" 应为空列表（0 findings）
python -c "import json;d=json.load(open('out_repro/result.json',encoding='utf-8'));print(d['status'], d['checked']['verdict_counts'], len(d['audit_report']))"
```

预期输出：`success {'supported': 8, 'partially_supported': 1, 'contradicted': 0, 'insufficient_evidence': 0} 0`

### 3.3 换一篇论文复用

1. `sources.json`：把目标论文的可引用段落（正文段、表格行）录入 documents，每段给 `paragraph_id` + `section`；
2. `claims-to-verify.json`：从摘要挑强结论，**逐字**摘录为 claim_text；
3. `verdicts.json`：按 `prompts/method.md` 的判定规则拆原子子论断、写七维标注、锚逐字引文；
4. 跑步骤 2 的命令；出现 findings 就按 `rule` 字段修判定（典型：引文不逐字、数字缺失、复合句未拆、冲突未双侧引用）。
5. 人工复核：机器 status=success 之后，人再通读一遍 evidence 是否真支撑（`retrieval_overlap` 高分但语义不支撑的案例要人工否决）。

### 3.4 材料索引

| 路径 | 内容 |
|---|---|
| `README.md` | 本分享正文 |
| `practice/case.json` | 案例描述与输出契约 |
| `practice/claims-to-verify.json` | 真实输入：摘要 4 条强结论（逐字） |
| `practice/sources.json` | 证据快照：论文正文/表格逐段（带定位） |
| `practice/verdicts.json` | AI 判定：9 条原子子论断 + 七维标注 + 逐字引文锚点 |
| `practice/out_real/result.json` | 本次实践的真实机器输出（status=success） |
| `practice/tool/` | 检查器脚本（verify_workorder.py + 两个依赖，纯标准库） |
| `prompts/method.md` | 判定规则与提示词清单（换论文复用直接照抄） |
| `paper_excerpts/quotes.md` | 全部逐字引文与论文定位、来源与归一化说明 |
| `human_review.md` | 人类复核记录（含裁决理由） |
| `提交说明.md` | （ZIP 根目录）作品链接、版本、正文入口、材料索引 |

## 4. 来源与个人贡献

| 内容 | 来源 | 本次贡献 |
|---|---|---|
| 检查器 `tool/verify_workorder.py`（含 `v2_common.py`、`units.py`） | 本人项目 [bohr-product-weekly/p106-claim-verify](https://github.com/Lanlan1415/bohr-product-weekly/tree/main/p106-claim-verify)（同一作者，本仓库已公开），纯标准库实现 | 本次从零准备案例输入、判定与快照，跑通真实审计，未改检查器代码 |
| 论文原文引文 | arXiv:1706.03762v7（arXiv Non-exclusive license 允许为评论/学术目的引用片段），每条引文附章节/表格定位 | 选段、录入与归一化说明 |
| 判定规则（四级判定/七维/冲突双侧） | 同上 p106-claim-verify 的 SKILL.md | `prompts/method.md` 是本次实践实际执行的规则清单 |
| 发现①②③、阅读笔记、全部分析与结论 | 本次实践产生 | 本人（AI 辅助 + 人工复核） |

模型与环境信息：判定由 GLM 系列模型辅助起草（平台：ZCode agent，具体计费版本号环境未提供，如实说明）；全部判定经确定性检查器与人工复核双重把关。本实践未使用论文全文 PDF，未上传任何受限材料。

## 5. 一句话总结

**摘要的强结论不是用来"读"的，是用来"对账"的**：原子化拆掉复合句、逐字引文锚死证据、机器审计挡住幻觉与自洽错误，剩下的语义判断交给 AI 起草 + 人工复核——本例连《Attention Is All You Need》这样的名作都能对出 41.0/41.8 的账，方法值得在你正在读的论文上跑一遍。
