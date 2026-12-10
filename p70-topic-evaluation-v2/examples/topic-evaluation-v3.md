# 科研选题与创新性评估报告（合成示例）

> 本文件由 v2 包内合成 spec/case 实际运行生成，仅用于接口演示，不是组织方固定案例、真实文献结论或正式分数。

> 本报告仅覆盖声明的数据库/来源、时间窗、检索式与所给已有工作集合；不构成全球首创、全球完备性或已完成实验的证明。

- case_id：synthetic-topic-contract-001
- 运行状态：clean
- 决策等级：**go_within_scope**
- 决策理由：创新碰撞、检索范围和全部关键资源前提均在声明边界内通过；不表示全球首创或实验已成功。

## 1. 可检验研究问题

| 要素 | 有界陈述 |
|-|-|
| statement | 在固定 500 条标注预算和同一公开数据集划分下，置信度校准伪标签是否比强监督基线提高宏平均 F1？ |
| object | 同一公开文本分类数据集的固定训练、验证和测试划分 |
| variables | ["校准伪标签策略","宏平均 F1","500 条标注预算"] |
| comparator | 同骨干网络、同训练步数和同数据划分的强监督 Transformer 基线 |
| outcome | 三次固定种子测试集宏平均 F1 及均值差；同时报告校准误差 |
| expected_conclusion | 若校准策略有效，宏平均 F1 改善且校准误差不升高；该预期不是既有实验结果 |
| falsification_condition | 若三次种子均值不高于强基线，或收益仅来自额外未标注数据/训练预算，则拒绝所述创新假设 |
| scope | 单数据集、固定预算的 prospective 方法评估，不外推到其他语言或真实部署 |

## 2. 多源检索与纳排边界

- 执行状态：fixed_corpus；时间边界：2019-01-01 至 2026-11-24
- 语言限制：["English","Chinese"]
- 纳入标准：["报告文本分类伪标签、校准或匹配强监督基线的方法与评价","有可定位的原始方法或结果段落"]
- 排除标准：["仅涉及图像分割且无文本分类实验","只有二手综述转述而无原文证据"]

前瞻性检索的 hit_count 始终为 undetermined，而不是 0；固定语料不冒充实时数据库命中。

| 来源 | 数据库/接口 | 检索式 | 字段 | 覆盖/日期 | 实际命中 |
|-|-|-|-|-|-|
| OpenAlex snapshot | ["OpenAlex","case-provided export"] | `TITLE_ABSTRACT:(pseudo label*) AND TITLE_ABSTRACT:(calibrat* OR confidence) AND YEAR:2019-2026` | ["title","abstract","publication_year"] | ["2019-2026 case snapshot","2026-11-24"] | undetermined |
| Semantic Scholar snapshot | ["Semantic Scholar","case-provided export"] | `("pseudo-labeling" OR "pseudo labels") AND (calibration OR "strong supervised baseline")` | ["title","abstract","fieldsOfStudy"] | ["same frozen corpus, source used for synonym and citation cross-check","2026-11-24"] | undetermined |
| Backward and forward citation set | ["case bibliography graph"," supplied references and citing records"] | `CITES:(W001 OR W002) AND (calibration OR pseudo-label*)` | ["reference","citation","full_text"] | ["all supplied links through snapshot date","2026-11-24"] | undetermined |

## 3. 相近工作逐项比较

完整原文 quote、页/段定位、纳排理由和 P/A/M/U 来源核验级别见 evidence_matrix.csv。

| 工作 | 最近工作及理由 | task | method | data | metric | conclusion | 可比性与不可比原因 |
|-|-|-|-|-|-|-|-|
| Synthetic Strong Supervised Transformer Baseline (W001) | [true,"同任务同骨干网络，但不含伪标签校准"] | 低资源文本分类 [W001:task] | 仅使用 500 条标注数据微调 Transformer，不使用伪标签 [W001:method] | 同一公开数据集固定划分，500 条标注训练样本 [W001:data] | 三次种子宏平均 F1 与标准差 [W001:metric] | 强监督训练是拟议方法必须超过的原始基线；示例不预设胜负 [W001:conclusion] | [true,{}] |
| Synthetic Confidence Pseudo-Labeling Study (W002) | [true,"包含置信度伪标签，但未做校准误差约束"] | 半监督文本分类 [W002:task] | 按固定置信度阈值生成伪标签，未校准置信度也未控制校准误差 [W002:method] | 500 条标注样本加同一未标注池，但测试集划分不同 [W002:data] | 准确率与单次运行结果，没有宏平均 F1 [W002:metric] | 固定阈值伪标签有效，但作者指出高置信错误标签仍是失败来源 [W002:conclusion] | [false,{"metric":"原文只报告准确率，不能与宏平均 F1 数值直接对齐；只比较方法设计和评价差异"}] |

## 4. 创新碰撞、差异证据与反证

直接先例、改名机制、代数/统计等价、常规适配、场景迁移、后续工作和强基线分别审计；资源条件不能抵消创新碰撞。

| 创新点 | 类型 | 计算结论 | 有界解释 | 差异证据 |
|-|-|-|-|-|
| 在同标注预算下，将置信度校准误差作为伪标签筛选的显式约束，并与同预算强监督基线比较 (I01) | method | not_covered_in_declared_scope | 在声明数据库、日期、检索式和已比较工作集合内未被直接覆盖；不等于全球无人研究。 | ["W002:method","W002:conclusion","W001:metric"] |
| ↳ 对照 W001 | strong_baseline | 同约束=True | 剩余差异：W001 不含伪标签；拟议增量是校准约束而不是更换骨干或增加预算；反证：[]；回应：undetermined | ["W001:method","W001:data","W001:metric"] |
| ↳ 对照 W002 | none | 同约束=False | 剩余差异：W002 使用固定阈值且无 ECE 约束；拟议差异仅限校准约束和同预算强基线，仍需检索后续同法工作；反证：[]；回应：undetermined | ["W002:method","W002:conclusion"] |

逐项机读碰撞与反证见 novelty_audit.csv。

## 5. 可行性、影响与失败回退

- 可行性计算状态：**feasible_within_declared_resources**

| 前提 | 类别 | 要求 | 状态 | 来源定位 / 假设 | 验证与失败影响 |
|-|-|-|-|-|-|
| P01 | data | 固定数据划分和未标注池可用于三次种子复跑 | verified / critical | ["case data inventory","inventory.csv rows 2-4",null] | [null,"不能归因于方法差异"] |
| P02 | compute | 六次微调总计不超过 24 GPU 小时 | verified / critical | ["local pilot resource log","pilot.log run 0, aggregate only",null] | [null,"缩短训练或换小骨干并重新界定问题"] |
| P03 | experiment | 可固定种子、训练步数并同时计算 Macro-F1 和 ECE | verified / critical | ["evaluation config","eval.yaml metrics and seeds",null] | [null,"主要终点不可检验"] |
| P04 | time | 基线复现、校准实现和三次种子评估可在两周内完成 | verified | ["project schedule","schedule.md weeks 1-2",null] | [null,"先完成单次种子预研究"] |
| P05 | personnel | 一名熟悉 PyTorch 和评价统计的研究者负责实现与复核 | verified / critical | ["team capability statement","team.md role R1",null] | [null,"需要外部代码复核"] |

| 步骤 | 输入 | 输出 | 成本 | 风险 | 回退 |
|-|-|-|-|-|-|
| R1 | 冻结数据划分、W001 配置与公开代码 | 通过预设容差的强监督基线复现表 | 2 人日；12 GPU 小时 | 基线复现偏差 | 使用作者检查点并公开偏差，禁止夸大胜负 |
| R2 | 通过复核的基线与未标注池 | 校准伪标签方法及三次种子 Macro-F1/ECE 对照 | 5 人日；12 GPU 小时 | 校准约束无收益或高置信错误仍存在 | 转为报告否定结果和失败边界，不改换弱基线 |

- 科学影响：检验校准误差约束是否解释伪标签质量，而非仅增加一个模块；否定结果同样界定适用条件
- 实际影响：若成立，可在固定标注预算下减少人工标注；未验证前不宣称部署收益

## 6. 不确定性、研究空白与限制

- scope：W002 的评价指标与划分不同，只能比较设计和证据，不能直接比较数值优劣。
- 研究空白/边界：固定阈值方法的高置信错误有原文直接证据，但校准约束是否在后续工作中已解决仍需持续引文检索。

## 7. 证据覆盖、契约与运行留档

- 证据覆盖：{"works_total":2,"included_works":2,"excluded_works":0,"undetermined_works":0,"evidence_rows":10,"substring_checked":10,"quote_mismatches":0,"not_checked_without_excerpt":0,"claim_count":1,"closest_works":2,"scope_limit":"counts describe supplied rows, not retrieval recall or global literature completeness"}；计数不代表检索召回率或全球文献完备性。
- 契约校验：valid=True；缺失=[]；未推导字段=[]。

## 8. 可复核产物

- comparison_matrix.csv：每篇相近工作的五维字段、证据指针与不可比原因。
- evidence_matrix.csv：逐字段原文 quote、精确 locator、来源、纳排理由与核验级别。
- novelty_audit.csv：创新点×最近工作碰撞、剩余差异、反证与回应。
- result.json：分级结论、所有证据表、原 case_id 与完整 output_contract 字段。
