# 判定规则与提示词清单（换论文可复用）

这是本次实践实际执行的规则清单。用法：把"任务提示"贴给任意模型，附上论文片段；模型产出 `verdicts.json` 后，用 `practice/tool/verify_workorder.py` 做机器审计；审计通过后再人工复核。

## 任务提示（贴给模型）

```
你是论文论断核查员。对给定 claim_text 完成：
1. 原子拆解：把复合句拆成可独立判真伪的原子子论断（subclaims），
   每条标 kind ∈ {fact, comparison, causal, scope}；
   含 and/but/because/while 等连接词的复合句必须拆出 ≥2 条。
2. 逐条判定 verdict ∈ {supported, partially_supported, contradicted, insufficient_evidence}，
   附 evidence_strength ∈ {strong, moderate, weak, insufficient}。
   - strong 只能给 supported 且至少两个独立来源文档都全文支撑；
   - insufficient_evidence 必须写 search_note 与 searched_sources，且不得附带支撑性引文。
3. 每条子论断给七维标注 support_analysis：
   polarity ∈ {same, opposite, mixed, unknown}
   comparator ∈ {aligned, missing, mismatch, not_applicable, unknown}
   modality ∈ {same, weaker, stronger, unknown}
   significance ∈ {aligned, not_significant, missing, not_applicable, unknown}
   scope ∈ {aligned, narrower, mismatch, unknown}
   causality ∈ {causal, associational, mismatch, not_applicable, unknown}
   endpoint ∈ {exact, alias, different, not_applicable, unknown}
   外加 rationale：一句话说明为什么这样判。
4. 每条判定锚定逐字引文 evidence：{source_id, paragraph_id, quote, section}。
   quote 必须逐字出现在 sources.json 对应段落里，禁止转述。
5. 维度与判定自洽性（机器会查，先自查）：
   - supported ⇒ polarity=same 且 endpoint=exact 且 scope=aligned；
     比较类主张 comparator 必须 aligned/not_applicable；
     源文本有 hedge 而主张没有 ⇒ 降级 partially_supported；
   - contradicted ⇒ 必须有极性相反/直接不显著的证据；"没找到"不算反证；
   - insufficient ⇒ polarity 不得是 opposite；
   - 来源冲突 ⇒ 列 conflicts（双侧 ≥2 个位置）+ conflict_note +
     cross_document_consistency=conflict，且 verdict 只能 partially_supported/insufficient_evidence。
6. statement 里不要写非数字含义的数字（如"Table 4"的 4 会被当数值校验）。
7. 所有 claim_text 必须逐字复制自工单，禁止改写。
输出：符合 verdicts.json 结构的 JSON。
```

## 常见 findings 与修法（本次实践真实遇到）

| 检查器 rule | 含义 | 修法 |
|---|---|---|
| `verify.subclaims_missing` | 判定没拆原子子论断 | 每条 claim 至少 1 条 subclaim，复合句 ≥2 |
| `verify.claim_text_changed` | 判定里的 claim_text 与工单不一致（复述漂移） | 逐字复制工单原文 |
| `verify.numeric_mismatch` | statement 里的数字在证据引文中找不到（本次 "Table 4" 的 4 被当数值） | 从 statement 删掉非数值数字，或给对应证据 |
| `evidence.quote_not_in_source` | 引文不逐字 | 回到原文逐字摘录 |
| `verify.conflict_unqualified_verdict` | 有冲突却判 supported/contradicted | 改 partially_supported，双侧引用 + conflict_note |
| `verify.strength_overstated` | strong 但来源不足 | 降 moderate 或补第二来源 |
| `verify.hedge_dropped` | 源文有 hedge，判定无条件全撑 | modality=weaker，降级 |

## 人工复核清单（机器 success 之后必做）

1. 抽查每条 evidence：引文是否真支撑 statement（防词面命中≠语义支撑）；
2. 冲突条目：两个位置都打开看，裁决"以哪个工件为准"并写理由；
3. caveat 是否进入最终阅读笔记（如"+0.04 BLEU 的 over 2"）；
4. 未完成/未验证的项保持 pending_review，不写成已完成。
