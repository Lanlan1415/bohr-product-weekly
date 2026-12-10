---
name: research-data-quality
description: >
  Dictionary-driven scientific table cleaning with explicit missing/zero/censored
  semantics, dimensional unit conversion, normalized duplicate keys, anomaly archives,
  strict report reconciliation, complete reversible logs and structured failure receipts.
  Emits per-expectation validation results and result.json preserving case_id plus every
  output_contract field. Use for published aggregate CSV/TSV/inline tables with a data
  dictionary and cleaning workorder. Do NOT use to impute source values, infer population
  statistics, run hypothesis tests, or design experiments.
---

# research-data-quality（科研数据清洗与处理）

把“看起来干净了”变成可逐格证明：输入原值仍在、每个声明单元格都有留档、最终表上的
quality gate 可以重算，台账能实际回滚。**缺失只标记、不填补；异常只标记、不擅自删改；
删失值不当精确数值；重复记录与重复实验不混为一谈。**

## 本题边界与运行时

- 固定案例是已发表聚合表的转录及注入的存储/编码故障，附数据字典、逐指标单位/QC
  规则和清洗工单，不是原始实验。按案例自己的工单执行，不套别的数据集范围。
- **不得推断总体统计，不得填补缺失或无效源值。** `ND`、`<LOQ`、`-999`、空白不是 0。
  运行时没有承诺的 `quality-gold.md`，不要等待、引用或伪造该文件。
- 原始输入在 `/input/case.json` 与 `task.md`。先读实际文件、字典和工单，再构造 spec；
  不按文件名猜科学内容。中间文件放 `/app/work`，最终交付放 `/app/output`。
- 执行预算：64 次模型请求、900 秒、单次响应 16384 tokens。Skill 资源最多 50 个 UTF-8
  文本文件、单文件 500KB、总计 2MB、无符号链接。先保存诚实的部分结果，再改进。

## 六步调用

0. 从 `case.json` 逐字段记录 `case_id` 与 `output_contract`；确定工单要求的动作。
1. 定位真实表和字典。内联记录放 `rows`，CSV/TSV 放 `table_path`；声明各列 `semantic`、
   `target_unit`、`plausible`，真实键放 `key_columns`，重复判值列放 `value_columns`。
2. 把案例自有缺失记号加入 `missing_tokens`。不要把未检测、低于检出限、录入缺失改写为
   数值 0；不要均值/中位数/模型填补。
3. 工单若有旧质量报告，放 `quality_report`。总数必须是非负整数，逐列报告用
   `per_column: [{"column": "x", "missing": 1, ...}]`；格式错误也会留档，不会默认为匹配。
4. 运行：

   ```bash
   python scripts/dataquality.py \
     --spec /app/work/spec.json --case /input/case.json --out /app/output
   ```

   退出码：`0=clean`、`3=review`、`4=blocked`、`5=undetermined`。非 0 也可能已有合法、
   完整的结构化结果；查看 findings 和 limits，不把异常吞掉。
5. 核对 `cleaned.csv`、`validation_results.json`、`anomaly_archive`、`before_after` 和
   `change_ledger`。修复输入或规则后换输出目录重跑。同一输入写同目录会被
   `clean.already_cleaned` 拒绝并保留首次 `result.json`，拒绝详情另存 `result-refused.json`。
6. 确认 `result.json` 的 `case_id` 和 `output_contract_fields` 完整，`idempotent=true`，
   `report_reconciliation.all_match=true`。不可推导的合同字段必须是 `null` 且 limits
   给出原因，不得编造。失败时优先查看 `result-refused.json`；若 `result.json` 本身不可写，
   失败回执写入 `result-error.json`。

## spec 最小示例

`examples/spec.json` 是可运行的脱敏示例，不冒充正式案例。核心形状：

```json
{
  "case_id": "demo-case-340",
  "rows": [
    {"sample_id": "S1", "bandgap": "3.20 eV", "measured_on": "2023/05/14"},
    {"sample_id": "s1", "bandgap": "3200 meV", "measured_on": "2023年5月14日"},
    {"sample_id": "S2", "bandgap": "not reported", "measured_on": "14.06.2023"}
  ],
  "columns": [
    {"name": "sample_id", "semantic": "id"},
    {"name": "bandgap", "semantic": "numeric", "target_unit": "eV", "plausible": [0, 6]},
    {"name": "measured_on", "semantic": "date"}
  ],
  "key_columns": ["sample_id"],
  "output_contract": {
    "cleaned_table": "清洗表", "quality_report": "质量报告",
    "change_ledger": "变更台账", "anomaly_notes": "异常说明"
  },
  "anomaly_notes": "S2 未报告：保留为 missing，不是 0。"
}
```

```bash
python scripts/dataquality.py --spec examples/spec.json --out /app/work/demo-clean
```

示例实跑为 `review`（exit 3）：一个单位换算、三个日期归一、一个命名缺失和一组归一后
的同键同值记录进入台账；S2 的 `not reported` 原样保留。这里的数值只是脱敏接口示例，
不是正式评分答案。示例输出只写调用者指定的工作/输出目录，不进入提交包。

## 规则与字段语义

| 规则 | 实际行为 | 证据 |
|---|---|---|
| R01 空白 | 去首尾空白；分类值折叠内部空白 | row/column/original/new |
| R02 缺失 | 内建及案例声明的 token 归为 missing，真 0 保持测量值 | missing 计数、行定位；不填补 |
| R03 类型 | 数值、误差、区间和文本解析；非标量/非有限值命名拒绝 | unparsed 计数、异常留档 |
| R04 单位 | 7 基量纲模型，先换算再查范围；缺源单位/未知/异量纲拒绝 | 原单位、目标单位、公式、因子 |
| R05 范围 | 只查字典声明的 `plausible=[lo,hi]`；越界保留待确认，不盖帽、不删除 | 值、范围、`clean.out_of_range` |
| R06/R07 重复 | 键大小写/空白/连字符归一；先按单位和日期归一再比较 | 记录副本、键冲突、缺键行、行号 |
| R08 日期 | 支持 ISO、slash、dot、中文日期和月精度；输出 ISO 8601 | 原格式、粒度、原值、新值 |
| R09 报告 | 供给报告与表算报告严格逐字段/逐列比较 | claimed/computed；修报告而非造数据 |

`semantic` 可为 numeric、date、categorical、text 或 id。字典与表先做对齐检查：声明列缺失、
真实键缺失、行级列漂移、未声明列都会分别报告。未声明列原样通过，不静默清洗。

v2 额外语义：

- `<0.5 mg/L`、`>5 %` 等是 **censored**，原样保留并进入 `clean.censored_values`；
  不转成 0.5 或 5，也不与命名缺失混为一谈。
- 区间 `1-2 eV` 和误差 `0.5 ± 0.1 eV` 换算后仍是区间/误差，不塌缩成点估计。
- `ug/L` 与 `µg/L` 等等价单位不重写原值，避免无意义丢失 `1.2300` 的精度。
- 声明目标单位但源值没有单位时，不猜单位；该单元保留并计为 `unit_refused`。
- 主键为空的记录不会全部落进同一个空键桶；缺键行数单独报告。

CSV/TSV 还检查重复表名、空表头、超宽行。编码按声明值或 BOM/UTF-8/GB18030 顺序严格
解码，实际编码、分隔符、字节数与文件 SHA-256 写入 `input_metadata`。无法解码、权限不足、
目录冒充文件都是结构化拒绝，不使用 `errors=replace` 悄悄制造乱码。

## 异常留档、expectation 与可逆台账

### `anomaly_archive`

每个声明单元格恰好一条留档，包含 `row`、`column`、`kind`、`original`、`normalized`、
`action`、`disposition`、`imputed`、`why`。类型包括 missing、unparsed、unit_refused、
censored、out_of_range、unit_conversion、date_conversion、equivalent_unit、measurement。
`disposition` 区分 resolved/unresolved；`imputed` 始终为 false。正常测量也留档，便于
逐格核对，而不只保留问题行。`anomaly_summary` 由该数组实算，`anomaly_archive_complete`
核对条数是否等于行数×声明列数。2000 条上限只截断诊断 `changes`，不截断异常留档或回滚台账。

### `validation_results`

借鉴 Great Expectations 的 completeness/validity/uniqueness/schema 工作流及 validation
result 思路，但**实现不依赖该包**。每个 expectation 都记录：

- `dimension`、`column`、`parameters`：检查对象与声明阈值；
- `observed_count`、`before_failed`、`after_failed`、`success`、`success_rate`：真实计数；
- `failing_rows`、`evidence`：可回指的行和原因；未声明主键时 uniqueness 明写
  `not_evaluated`，不假装通过。

覆盖 schema、非缺失完整性、声明类型、删失值、声明范围、目标单位一致性、记录副本唯一性
和键冲突。`coverage.column_profile` 的缺失计数来自质量报告，不再把正常字符串当作整列。
`validation_summary` 分别汇总 before/after 失败数；`success` 只评价真实最终表。

### `before_after` 与 `report_reconciliation`

`before_after` 给出清洗前后的行、列、单元格、缺失、未解析、单位拒绝、删失、越界、重写、
重复计数及差分；`changed_cells` 直接比较前后单元格，包含等价单位改写和 R01+R04 净修改。
当前规则不自动删行、不填补，对应计数应为真实 0，而不是文档假定。

`report_reconciliation` 另用一次直接 row/cell 遍历核对最终表的 rows/columns/cells/
missing_cells；任何不一致产生 `clean.report_table_mismatch` 高严重度 finding。

### 真实回滚

`reversible_log` 由前后实际差分生成，包含所有真正改写的单元格（R01/R04/R08 及其净改写），
不受 2000 条诊断上限影响；R02/R03/R05 从不伪称撤销对象。
`scripts/undo_cleaning.py` 使用该台账恢复原值，并与 `original.json` 精确比较：

```bash
python scripts/undo_cleaning.py \
  --result /app/output/result.json --out /app/work/restored
```

写出 `restored.json`、`restored.csv` 和 `restoration.json`。只有与 `original.json` 完全
一致才退出 0；无原快照可验证退出 3；台账漂移、截断或失配退出 5，且不宣称恢复成功。

## `result.json` 输出契约

| 组 | 字段/文件 |
|---|---|
| 运行状态 | `schema_version=data-quality/v4`、`case_id`、`status`、`partial`、`findings`、`severity_counts`、`limits`、`uncertainty` |
| 主结果 | `cleaned_table`、`cleaned.csv`、`original.json`、`input_metadata`、`sources` |
| 质量结果 | `quality_report`、`validation_results`、`validation_summary`、`before_after`、`report_reconciliation` |
| 证据 | `rules_applied`、`changes`/`change_ledger`、`changes_total`、`changes_truncated`、`reversible_log`、`original_sha256`、`idempotent`、`data_dictionary` |
| 异常 | `anomaly_archive`、`anomaly_archive_complete`、`anomaly_summary`、missing/unparsed/unit_refused/censored/out_of_range/duplicate findings |
| 合同 | `output_contract_fields` 以及合同原字段：已算保留、案例自带值直通、未知为 null+limits |

**失败结果契约。** 可读取的 spec/case 提供 `case_id` 和合同字段时，即使坏表、无行、文件
读取失败、输出写入失败或内部拒绝，仍保留全部合同键；不可推导产物为 `null` 并写 limits。
没有可读 case 元数据时 `case_id=null`，不虚构标识。`partial=true` 表示未完成，不把拒绝
伪装成空表成功。已有 `result.json` 时，新的失败只写 `result-refused.json`；`result.json`
不可写时写 `result-error.json`。`result.json` 最后写入，作为成功提交标记。

## 题面评分点映射

| Rubric | 可运行落点 |
|---|---|
| 缺失/异常/重复/格式转换/质量报告 | R01-R09、归一后主键分组、量纲模型、删失/越界留档、逐 expectation 结果 |
| 结果正确与完整 | 字典对齐、缺失≠0≠删失、区间/误差不塌缩、只读原值和真实前后差分 |
| 可复核与复跑 | original.json、SHA-256、逐格异常留档、完整差分回滚台账、直接重计数、幂等检查 |
| 稳定性与异常 | 编码/表头/权限/空表/缺单位/缺键/重复运行/输出失败全为命名状态与回执 |
| 可复用生态 | spec 即数据字典模板、纯标准库、脱敏示例、三套 bench、系统临时目录测试输出 |

## 失败处置

| 症状 | 行动 |
|---|---|
| `clean.refused` / exit 5 | 修 spec、表路径、编码、表头或权限后重跑；查看回执、合同字段和 limits |
| `clean.output_write_failed` | 检查目录权限/磁盘；无成功 `result.json`，查看 `result-error.json` 或 refused 回执 |
| `clean.missing_values` | 保持缺口；下游需要数值时记录人工决策，不由本 Skill 填补 |
| `clean.censored_values` | 保留 `<`/`>` 限定；不得当下游精确数值，人工决定是否另做删失数据处理 |
| `clean.out_of_range` | 核对字典、单位和原报告；本包不自动盖帽或删除 |
| `clean.unparsed_values` / unit_refused | 修原值或补充字典映射；不猜单位、不删行 |
| `clean.duplicate_records` | 审查记录副本；本包不自动删除，工单决定去留 |
| `clean.duplicate_experiments` / `clean.missing_keys` | 同键不同值是独立测量或键冲突；缺键行不参与分组；不平均、不合并 |
| `clean.report_inconsistent` | 修供给报告，不能倒改表让数字“对上” |
| `clean.not_idempotent` / report_table_mismatch | 停止交付，修规则和报告一致性后换目录重跑 |
| `clean.already_cleaned` / exit 4 | 使用新输出目录；首次结果未被覆盖 |

## 机器可读规则索引

- 输入/结构：`clean.refused`、`clean.dictionary_refused`、`clean.column_missing`、
  `clean.column_undeclared`、`clean.key_column_missing`、`clean.ragged_rows`、`clean.empty_rows`。
- 值与单位：`clean.missing_values`、`clean.unparsed_values`、`clean.unit_refused`、
  `clean.censored_values`、`clean.out_of_range`、`clean.mixed_units`。
- 重复：`clean.duplicate_records`、`clean.duplicate_experiments`、`clean.missing_keys`。
- 一致性/恢复：`clean.report_inconsistent`、`clean.report_table_mismatch`、
  `clean.not_idempotent`、`clean.already_cleaned`、`clean.undo_refused`、`clean.output_write_failed`。
- Gate 命名：`schema.columns_present`、`validity.declared_type`、`validity.not_censored`、
  `validity.declared_range`、`consistency.target_unit`、`uniqueness.no_record_copies`。

## 验证与参考落地

```bash
python scripts/bench_dataquality.py  # 25 个规则/FP 场景
python scripts/bench_contract.py     # 10 个合同、拒绝、编码、回滚场景
python scripts/bench_v2.py           # 19 个 v2 回归测试
```

本机 Python 3.14.2 实测 **25/25 + 10/10 + 19/19**。测试输出写入系统临时目录
`p34-data-quality-v2-tests/`，提交包不包含运行残留、缓存或二进制。示例端到端实跑：
exit 3/review、合同字段齐全、报告对账一致、幂等为 true，undo exit 0 且原表哈希一致。
这些仅是本地合成验收证据，不是正式案例答案或平台分数。

参考项目：**Great Expectations 数据质量工作流**（completeness、validity、uniqueness、
schema 与 validation results）。落地是上述逐 expectation 对象、前后失败数、行级证据和
直接重计数，而非只附链接。项目地址：https://github.com/great-expectations/great_expectations 。

## v2 升级注记

相对保留的 v1 包，v2 修复了“近似重复在单位/日期归一前判断”“越界只写台账不发 finding”
“报告数字从字符串中截取”“删失值当解析失败”“区间/误差换算丢结构”“失败覆盖成功结果”
“回滚台账受诊断上限截断”等缺口。新增全单元格异常留档、严格逐列报告对账、非有限/非标量
值拒绝、输出失败回执和 19 个回归测试。未进行平台提交，不声称分数提升。

## Requirements / Limits

Python 3.10+（本机 3.14 实测），纯标准库。日期仅覆盖已声明格式；数值引用和聚合统计
不属于本清洗题；不做总体推断、缺失插补、因果解释、图表美化、数据库运维或实验设计。
未知单位不猜；自动去重/删行/盖帽不在本包职责内。测试使用合成数据，不包含正式案例答案。
