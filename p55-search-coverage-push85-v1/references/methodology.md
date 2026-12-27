# 方法来源、开源调研与适用边界

本文件记录本包方法取舍的公开依据、本轮实际核对范围，以及哪些做法**刻意不采用**。

## 1. 参考集（qrels）与检索运行（run）分离：BEIR 分工思想

- 参考对象：BEIR（Benchmarking IR，`https://github.com/beir-cellar/beir`）。原包 `SKILL.md` 已核对其 `GenericDataLoader(...).load()` 分离 `corpus, queries, qrels` 以及 `EvaluateRetrieval.evaluate(qrels, results, k_values)` 的设计（本轮沿用原包已核结论，未重复抓取仓库代码；本包不下载 BEIR、不复现 BEIR 榜单分数）。
- 本包采用的原则：
  1. `reference_set/qrels`（参考相关性判定）与 `documents/queries`（候选检索运行与命中记录）在代码上分离加载，分母来自前者，**永不以检索结果自身反推分母**。
  2. `qrels` 支持 TREC 常见 `{qid: {doc_id: rel}}` 与三元组列表，只把正相关（`rel >= 1`）纳入已知相关集并跨查询去重（修复原包把 `qid` 当作品、把 `rel=0` 也纳入分母的问题）。
  3. `known_set_recall`（固定参考集上的召回/覆盖）与 `candidate_precision`（候选相关性判定）分开报告；候选标签不完整时 precision 为 `null`，不拿“命中参考集数 / 检索数”冒充标准 precision，也不把参考集外的判相关新文献错算成 precision 分母杂质。
- 不采用：不实现完整 IR 榜单评测（如 nDCG@K 排名指标），因为本题评分点是已知集覆盖、漏检归因与补检闭环，而非排序指标榜单。

## 2. PRISMA-S 检索报告透明性域（仅作报告要素启发，不作合规认证）

- 本轮网络核实情况（2026-12-27，网络调用控制次数）：
  - WebFetch `https://www.equator-network.org/reporting-guidelines/prisma-s/` **成功**：确认 PRISMA-S 是用于系统综述文献检索报告的 PRISMA 扩展（16 个条目），涵盖检索数据库与平台、完整检索式、检索日期、限制与过滤条件、去重、补充检索方法及检索策略同行评议（如 PRESS）；文献为 Rethlefsen et al., *Systematic Reviews* 2021;10:39（DOI `10.1186/s13643-020-01542-z`，PMID 33499930）。
  - EQUATOR 交互清单页 WebFetch 返回的静态 HTML 未包含逐条文本（JS 渲染），BMC 期刊全文页返回 HTTP 503，因此**未获取 16 条逐字官方条目文本**，本包也不声称逐字实现官方 16 条清单。
- 本包采用（落点为 `search_protocol.prisma_s_domain_facts` 与报告记录）：
  - 对每次声明的查询记录核对并计数是否提供：数据库/来源、检索平台、完整查询表达式、检索字段、日期窗口、实际检索日期、分页导出情况（`returned_ids` 是否导出与声明命中数）、去重方法说明（`candidate_deduplication_method`）以及补充检索来源记录。
  - 以上全部是**可复算的事实计数**（如 `queries_with_source`、`queries_with_date_searched`），不是 PRISMA-S 合规打分，也不会因为可选报告字段未填而给干净案例误报缺陷（仅在已有残余漏检且基线查询全部缺来源/字段/窗口时给一条 low `attribution_provenance_incomplete` 证据不足提示）。
- 不采用：不要求案例提供 PRESS 同行评议证明或正式系统综述纳排流程文件；不替代数据库订阅接入。

## 3. PRESS 风格的确定性检索式语法自查（自行实现的确定性规则，非官方认证）

`scripts/case_intake.py` 的 `check_query_syntax` 只做 4 种可机器判定的句法检查：圆括号数不配对、双引号未闭合、相邻布尔算符（`AND OR`）、首尾裸布尔算符（`AND xxx` / `xxx OR`）。发现语法问题时输出 low `norm_issue` 并给出 `query_id` 与原查询式。

刻意不做的事：
- 不判断某个检索式“学术上是否最优”（没有唯一标准，容易误报）；
- 不因查询式是受控词表（MeSH）表达就强行要求出现参考题名的自然语言词；题名判别词缺失始终标为 `lexical_clue_not_sole_cause`。

## 4. 漏检归因的证据分层（避免泛泛归因与伪因果）

任务书点名四类典型失效：以结果定义分母、把没找到当不相关、归因泛泛、补检空转。本包对应的机制：

1. 分母冻结独立：`reference_freeze.sha256` 由冻结参考关键字段计算；补检前后分母必须一致（`verify_coverage.py` 强制检查）。
2. 漏检不等于不相关：`coverage_matrix[].status` 只有 `covered / missed / awaiting_adjudication`，`missed_references` 是参考集成员而非被剔除文献；`unmatched_references` 与 `awaiting_adjudication` 分开计数。
3. 确定性分层：
   - `verified_from_declared_protocol`（时间窗排除、来源未检索、分页截断）：能指到 `query_id`、具体 `fields`、`date_from/date_to` 或 `result_count_declared` vs 导出数。
   - `verified_against_supplied_term_table`（同义词未覆盖）：只有调用方提供了术语表、参考文本命中组内某词而查询对应概念分支的词形未在参考文本出现时成立；未提供术语表时只给 UK/US 拼写变体或语种脚本差异的 `lexical_clue_not_sole_cause` 线索，绝不凭空编造“标准翻译”。
   - `verified_from_organizer_local_import_state`（本地未导入）：区分“远程库未收录”和“记录已在本地暂存文件但增量导入未完成”。
4. 补检闭环三件套：
   - 真实集合差账：`supplementary_search` 的 `before/after` 与 `marginal_gain` 按 ref_id 集合差计算，声明补充查询轮与非查询链接本地记录的贡献分开披露；轮次收益之和恒等于总增益（避免原包 `verify_coverage` 误报 `blocked` 的情况）。
   - 零增益确认边界：只有返回 ID 全部可在本地候选解析时才把 0 新增称为“确认的本地零新增”（`zero_gain_confirmed_in_local_pool`）；返回记录未导出的轮次不下“空转”结论。
   - 本地候选池模拟验证（`targeted_supplementary_plan.proposals[].local_pool_simulation`）：建议检索式在本地给定候选记录上用内置布尔求值器（支持 `AND/OR/NOT`、括号、引号短语、字段范围与日期窗口）真实求值，验证建议式本身是否能命中目标参考；`remote_search_executed: false`、`remote_expected_gain: "not_checked"` 明确标注未做远程实时检索。

## 5. 停止补检与闭环复核规则

- 停止条件（`supplementary_search.stop_rule` / `stop_rule_zh`）：实际执行的新来源/新术语/新字段/新窗口补检轮新增覆盖 ref_id 为 0 时停止同方向重复改写；若残余未覆盖参考均不在本地候选池中且目标来源未接入/未授权，也停止本地盲试并如实列出残余遗漏、已查范围与未核查（`not_checked`）边界。
- 闭环复核：命中判定规则固定写入 `coverage_metrics.scope_note` 与 `证据记录.核验方法`；分子分母、未命中分类和补检增益由 `verify_coverage.py` 从交付矩阵独立重算；相同输入在不同输出目录逐字节一致（`result.json` 不含墙钟时间戳、随机数或输出目录绝对路径）。
