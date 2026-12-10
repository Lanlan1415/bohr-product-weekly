# p34-data-quality-v2 改进报告

## 范围与基线

- 源包保留在 `../p34-data-quality`，v2 为独立副本；未提交、未使用 git、未改动其他目录。
- 已读取 `challenge-a0e888fa/challenge.json` 与 `task.md`。该规范目录没有 `rubric.md`，
  也没有可读取的近期 pending/failed 提交日志；因此不虚构失败原因或平台分数。
- 依据 revision2 约束：处理已发表聚合表转录及注入的存储/编码故障；不推断总体统计、
  不填补缺失或无效源值；保留 case_id、全部 output_contract 字段、真实状态和不确定性。
- 个人最佳 68.3333 与公开约 230 submissions 仅作为用户提供的背景，不是本包实测结果。

## 实质改动

1. **真实数据清洗规则**
   - 重复检测改为在单位和日期归一之后比较；`S-1`/`s1`、`3.20 eV`/`3200 meV`、
     `2023/05/14`/`2023年5月14日` 可识别为同键同值。缺键行不再混入空键桶。
   - `<0.5 mg/L`、`>5 %` 归为 censored，原样保留，不当作精确数值或缺失。
   - 区间和 ± 误差单位换算后保留结构；等价单位（如 ug/L 与 µg/L）不重写精度。
   - 声明目标单位但缺源单位时拒绝猜测；越界值发出 `clean.out_of_range`，只标记不删改。
   - 非标量、NaN、Infinity 值命名拒绝，不 stringify 成看似合法的测量。
2. **异常留档**
   - 新增 `anomaly_archive`：每个声明单元格恰好一条，含原值、归一值、类型、动作、
     resolved/unresolved、imputed=false 和理由；正常测量也留档。
   - 新增 `anomaly_summary` 与 `anomaly_archive_complete`；2000 条诊断截断不影响留档和回滚。
3. **失败结果契约**
   - schema 升级为 `data-quality/v4`，成功/失败均保留 case_id、合同字段、partial、limits。
   - 失败不再覆盖已有成功 `result.json`：另写 `result-refused.json`；result.json 不可写时
     写 `result-error.json`。result.json 最后写入，作为成功提交标记。
   - 供给质量报告只接受非负整数，拒绝从 `"1 row"` 截取数字；支持严格逐列核对。
   - 回滚台账由真实前后差分生成，包含等价单位等净改写；undo 与 original.json 精确比较，
     台账漂移、截断或失配即拒绝，不宣称成功。

## 验证

本机 Python 3.14.2，使用 `python -I -B -X utf8`：

| 验证 | 结果 |
|---|---|
| `scripts/bench_dataquality.py` | 25/25 |
| `scripts/bench_contract.py` | 10/10 |
| `scripts/bench_v2.py` | 19/19 |
| `examples/spec.json` 端到端 | exit 3/review；合同字段齐全；对账一致；idempotent=true |
| 示例 undo CLI | exit 0；restored/original SHA-256 一致 |

19 个新增回归测试覆盖：归一后近似重复、区间/误差换算、等价单位精度、缺源单位、删失值、
越界留档、缺键、严格报告计数、逐列报告覆盖、全单元格留档、非标量/非有限值、大表截断、
失败保护成功结果、不可写回执、合同回填、台账漂移/截断拒绝、部分写入无成功标记。
测试运行产物写入系统临时目录 `p34-data-quality-v2-tests/`，提交包不含运行残留或二进制。

## 预期收益

- 减少单位/格式伪装造成的漏重和错误统计，提升清洗正确性与可核验性。
- 让 missing、censored、out_of_range、unit_refused 的处理边界可直接审计，降低误填/误删风险。
- 报告数字与结果表严格对账，失败有可检查回执，降低返工与静默失败概率。
- 完整逐格留档和差分回滚提升可复现性，支持增量复核与人工确认。

这些是机制与本地测试收益，**不是平台评分提升的证明**；尚未提交平台。

## 风险与限制

- 主键连字符折叠可能把个别语义上不同的编号判为同键；仍只报告、不自动删行，需工单确认。
- 单位模型只覆盖已实现的 7 基量纲及有限单位词表；未知单位继续拒绝，不猜换算。
- 日期仅支持文档列出的格式；删失数据处理、总体统计、插补、假设检验不在范围内。
- schema 从 v3 升到 v4；依赖旧字段形态的下游应读取 `output_contract_fields` 并适配新增回执。
- 本地 bench 是合成接口测试，不能替代三个固定正式案例或平台白板评估。
