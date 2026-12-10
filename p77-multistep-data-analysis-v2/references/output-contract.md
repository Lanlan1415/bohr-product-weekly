# 多步骤结果契约与失败语义

## 主结果

顶层必须保留 `case_id`、原 `output_contract`、真实 `status`。核心字段：

- `input_discovery`：实际来源、格式、大小、SHA-256、schema/表头、profile、快照。
- `analysis_plan`：冻结步骤、问题、类型、依赖、ready batches、停止条件。
- `stage_results`：逐步真实状态、行列、汇总、分析、独立复算与行文件。
- `stage_logs`：SQL、参数、真实 query plan、READ 表列、截断、失败/跳过原因。
- `evidence_matrix`：步骤—问题—依赖—来源—查询哈希—行哈希—复算—可主张事项。
- `synthesis`：完成/跳过/已验证/未验证步骤、high findings、可用性和因果边界。
- `execution`：只读事实、源前后哈希、阶段数、资源上限、耗时、是否验证。
- `findings`/`severity_counts`/`limits`：异常和未覆盖范围。
- `provenance`：引擎、Python/SQLite 版本、case/task 路径及哈希。

## 状态

clean(0)、review(3)、blocked(4)、refused(5)、undetermined(5)；argparse 用法错误为 2。
clean 不表示科学真理，只表示声明的阶段/检查无 finding。review 可交付但必须保留限制。
blocked/refused/undetermined 不提供成功结果冒充；未执行阶段为 skipped，执行未完成时行数为 null。

## 独立复算声明

`evidence_rows` 是原始观察或独立金标准，不是本 SQL 的输出。
`group_summary` 用 `evidence_columns` 投影后按 `group_by` 重算 n/mean；
`relationship/trend` 用 `evidence_pair` 重算关联；其他步骤用 `evidence_expectations`
明确独立数值/文本期望。未声明时状态必须是 `not_requested`，不能写 passed。

## 路由边界

- 单条 SQL 需求：本包也能执行，但不会把它包装成多步骤科学分析。
- 复杂模型、任意脚本、联网、PDF/XLSX：拒绝或 undetermined，转有能力工具。
- 大表：在 SQL 中有明确口径地聚合；不得对截断抽取做全表结论。
