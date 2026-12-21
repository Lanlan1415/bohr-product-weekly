# p47 统计分析与结果解读：计算—文字一致性最小优化

Challenge: `challenge-c0e1e220`（统计分析与结果解读）
Status: candidate only；未提交、未执行 Git、未访问隐藏案例、未预计算官方案例答案、未伪造分数。

## 基线与范围

- 唯一基线：`github_export/p47-stats-interpretation-content-v2`；三个原包均未修改。
- 本包只新增 `p3work/stage/p47-stats-interpretation-opt-v1`，保留 `stats-interp/v4` 输出合同、旧 CLI、退出码、清洗/重复策略和真实统计计算。
- 历史参考：12 月最佳 68、公开 leader 80 均由任务提供；本包没有据此宣称新分数。

## 最小改动

1. 每条 `analysis_results`/`correlations` 记录新增 `calculation_provenance`，明确设计、清洗后分析表、重复策略、可用 n、效应量、CI、p 和多重比较字段来自同一真实计算。
2. 新增 `computation_prose_audit`：逐字段检查文字中的统计量、效应量、CI、p、显著性决策和 undetermined 状态；矛盾写 `stats.computation_prose_mismatch`。它只审计，不改写数值来迁就文字。
3. 新增 `multiplicity_ledger_audit`：复核声明后比较集合、家族大小、调整 p/reject 和 CI 范围；遗漏或不一致写 `stats.multiple_comparison`。
4. 修复确定性缺口：相关家族因混合方法/alpha 无法校正，或多个声明中仅一条可计算时，调整决策保持 undetermined，文字不再误写“未按阈值拒绝”；所有多条声明均进入家族账本并产生 finding。
5. Welch、配对 t、配对秩、独立秩、ANOVA、Kruskal–Wallis 的结果文字明确前瞻样本量规划 undetermined；不可定义的 p、CI、效应量仍为 null/undetermined，不补造。

## 真实本地验证（2026-12-21）

全部使用包内脚本和临时合成数据/随包示例，未读取官方案例材料或隐藏测试。

| 验证 | 真实结果 |
|---|---|
| `python -I -B -X utf8 scripts/bench_stats.py` | 33/33 通过 |
| `python -I -B -X utf8 scripts/bench_statscore.py` | 25/25 通过 |
| `python -I -B -X utf8 scripts/bench_opt_examples.py` | 9/9 EXAMPLE ONLY 通过 |
| 旧回归合计 | 58/58 通过 |

新增 9 个 EXAMPLE ONLY 场景覆盖：Welch 字段溯源、效应量/p/决策/CI 数值—文字矛盾检测、调整后决策矛盾、后比较遗漏、混合校正方法拒绝、单条可算部分族登记、秩检验 CI undetermined 与重复守卫、output_contract/CLI 保留、确定性与 JSON 安全。

报告文件：`report_stats.json`、`report_statscore.json`、`report_opt_examples.json`。这些是本地回归证据，不是平台评分。

## 资源与发布检查

- 最终包须通过 `playground/audit_skill_package.py`：`valid=true`、无 `__pycache__`/`.pyc`、无数据库/运行产物、UTF-8 文本、单一根 `SKILL.md`、50 文件/2 MB/单文件 500 KB 限制内。
- `GITHUB_URL.txt` 指向同仓库候选目录；该新目录尚未由本次操作发布或匿名访问验证，不能把链接存在当作已公开证据。
- 测试产生的 SQLite 和运行目录均在系统临时目录；提交包内不保留缓存或运行产物。

## 剩余风险

- 一致性审计是确定性字段/词法守卫，不是通用自然语言理解器；复杂人工改写、模糊方向词和实际科学意义仍需人工复核。
- 部分相关族按旧契约保留“可计算子集”的调整数值，但明确 `adjusted_values_computed=false`；不可计算项不会被当作 p=0/1。混合方法/alpha 和单条可算多条声明则完全扣留调整决策。
- 本包不做因果识别、混合模型、Shapiro–Wilk、Hodges–Lehmann 区间或前瞻样本量规划。
- 尚未提交平台，因此没有 12 月新分数；本地 58/58 + 9/9 不构成隐藏案例或 leaderboard 分数预测。
