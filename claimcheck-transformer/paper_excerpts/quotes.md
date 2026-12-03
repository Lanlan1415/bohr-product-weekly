# 逐字引文与论文定位

论文：**Attention Is All You Need**，Vaswani et al., NIPS 2017，arXiv:1706.03762 **v7**。
来源与获取：摘要取自 export.arxiv.org API（2026-12-03）；正文取自 ar5iv.labs.arxiv.org 的 v7 HTML 渲染。
引文均为逐字摘录（Q9、Q10 见下方"归一化说明"的 2 处例外），每条注明章节/表格位置，读者可对照 arXiv PDF 原文复核。

## 摘要（Abstract）

- **Q1**（C1 原句）："Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU."
- **Q2**（C2 原句）："On the WMT 2014 English-to-French translation task, our model establishes a new single-model state-of-the-art BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training costs of the best models from the literature."
- **Q3**（C4 原句）："We show that the Transformer generalizes well to other tasks by applying it successfully to English constituency parsing both with large and limited training data."

## §6.1 Machine Translation（正文）

- **Q4**："On the WMT 2014 English-to-German translation task, the big transformer model (Transformer (big) in Table 2) outperforms the best previously reported models (including ensembles) by more than 2.0 BLEU, establishing a new state-of-the-art BLEU score of 28.4."
- **Q5**："Training took 3.5 days on 8 P100 GPUs."
- **Q10**（冲突证据，C2.1）："On the WMT 2014 English-to-French translation task, our big model achieves a BLEU score of **41.0**, outperforming all of the previously published single models, at less than 1/4 the training cost of the previous state-of-the-art model." ← 注意 41.0 与摘要/Table 2 的 41.8 不一致（发现①）。

## Table 2（WMT 2014 BLEU，与判定相关的行）

- **Q6**："ConvS2S Ensemble [9] 26.36 41.29"（EN-DE, EN-FR）
- **Q7**："GNMT + RL Ensemble [38] 26.30 41.16"（EN-DE, EN-FR）
- **Q8**："MoE [32] 26.03 40.56"（EN-DE, EN-FR，最高单模型基线）
- **Q9**："Transformer (big) 28.4 41.8"（EN-DE, EN-FR）
- 单模型其余行（同表）：Deep-Att + PosUnk 39.2、GNMT + RL 39.92、ConvS2S 40.46（EN-FR 列）。

## §6.3 English Constituency Parsing（正文）与 Table 4

- **Q11**（让步句，C4.3）："Our results in Table 4 show that despite the lack of task-specific tuning our model performs surprisingly well, yielding better results than all previously reported models with the exception of the Recurrent Neural Network Grammar [8]."
- **Q12**："Transformer (4 layers) WSJ only, discriminative 91.3"（Table 4）
- **Q13**："Dyer et al. (2016) [8] WSJ only, discriminative 91.7"（Table 4，RNNG）
- **Q14**："Transformer (4 layers) semi-supervised 92.7"（Table 4）
- **Q15**："Luong et al. (2015) [23] multi-task 93.0"（Table 4）
- **Q16**："Dyer et al. (2016) [8] generative 93.3"（Table 4，RNNG generative）

## 归一化说明（2 处，如实声明）

1. ar5iv HTML 会把 LaTeX 数值渲染为重复（如 "3.5 3.5 days on 8 8 P100 GPUs"）。录入 `practice/sources.json` 的快照文本收敛为单一数值（Q4、Q5、Q10 按此归一）；数值本身未改动。
2. Table 2/Table 4 行快照省略 FLOPs 列（Q6-Q9）与 F1 列以外的格式（Q12-Q16 按 "System Setting F1" 归一）；数值与行名与 ar5iv 渲染一致。

读者如需零加工引文，请以 arXiv PDF（v7）为准：https://arxiv.org/abs/1706.03762
