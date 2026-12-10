# Experiment plan (prospective, not executed)

- case_id: `demo-plan-generation-001`
- status: **clean**
- schema: `experiment-plan-generate/v2`

## Objective

示例：比较两种处理与两个温度下的相对产率，并形成可排期的前瞻性 2×2 方案；不是正式案例或实测结果。

Selected version: **P3 / v1.2 / P3-FF**.
Lifecycle: **planned_not_executed**; execution gate: **REVIEW_BEFORE_EXECUTION**.

## Hypotheses

- active 相对 control 改变相对产率，且温度可能修饰该效应 Primary outcome: yield_ratio; falsification: 处理主效应及交互的置信区间均覆盖预设无效区且技术复核无缺陷

## Variables and controls

- **treatment** (independent): 按 design_matrix 的 treatment 列分配; measurement: see design; unit: categorical
- **temperature** (independent): 反应器设定温度; measurement: 校准温度计每 5 min 记录; unit: C
- **yield_ratio** (dependent): active 与同批 control 的产率比; measurement: EQ-ASSAY 按示例 SOP 测定; unit: ratio
- **batch** (confounder): 独立培养批次编号; measurement: see design; unit: declared in data dictionary
- Control **negative**: treatment=control；其余条件一致; purpose: 估计无 active 时的基线产率; excludes: 基质与操作背景
- Control **process**: 每批插入同一过程参照样; purpose: 识别检测漂移; excludes: 仪器随时间漂移

## Finite parameter domains

- **treatment**: ['control', 'active'] categorical; source: SRC-PILOT; basis: see level provenance
- **temperature**: [20, 30] C; source: SRC-MANUAL; basis: see level provenance

## Sample size, replication and allocation

- Experimental unit: 独立培养批次
- Independent n per cell: 3; technical measurements per run: 2
- Design cells: 4; total independent runs: 12; total measurements: 24
- Basis: SRC-PILOT：资源约束的示例 pilot，每细胞 3 个独立批次；不声称验证性检验效能
- Randomization: {"method": "seeded_complete_run_order", "seed": 2026, "allocation": "12 个独立批次随机运行顺序", "run_order_generated": true}
- Blinding: {"status": "outcome_assessor", "procedure": "样本以 run_id 编码，检测者不见处理标签", "unblinding": "数据库锁定后由第二人解码"}

The full run-level randomized order is in `design_matrix.csv`; run_id links future observations back to this plan.

## Executable steps and schedule

- **S1** (30 min; depends_on=[]): 按 run_id 准备并编码 12 个独立培养批次 Acceptance: 标签、批次和 run_id 一一对应; on failure: 停止分配并重做编码核对; resolved parameters: []
- **S2** (120 min; depends_on=['S1']): 按 design_matrix.csv 分配 treatment 与 temperature 并执行反应 Acceptance: 温度记录 20/30 C 且无越界报警; on failure: 隔离该 run，记录偏差，按风险 R1 决定是否补做; resolved parameters: [{"name": "treatment", "value": ["control", "active"], "unit": null}, {"name": "temperature", "value": [20, 30], "unit": "C"}]
- **S3** (45 min; depends_on=['S2']): 盲法检测相对产率并保存原始读数 Acceptance: 过程参照在预设控制界限内且原始文件完整; on failure: 不重写原值；检测失效则同批重新测量并新增记录; resolved parameters: []

Per-run schedules: **12**; conservative per-run elapsed total: **39.0 h**. Conservative per-run earliest starts; shared preparation is repeated for each run and is not a resource-constrained queue schedule.


## Materials and equipment

- materials: **示例培养基质**; model/spec: 10 mL/批; state: present; source: SRC-PILOT
- materials: **示例检测试剂**; model/spec: 双技术复测用量; state: present; source: SRC-PILOT
- equipment: **示例温控反应器**; model/spec: DEMO-T100; state: present; source: SRC-MANUAL
- equipment: **示例产率检测仪**; model/spec: DEMO-A200; state: present; source: SRC-MANUAL

## Cost and time

- Cost: {"total": 152.0, "currency": "CNY", "items": [{"id": "P3-SETUP", "kind": "setup", "basis": "per_plan", "quantity": 1, "unit": "plan", "unit_cost": 80, "multiplier": 1, "currency": "CNY", "amount": 80.0, "source": "SRC-PILOT", "fixed_or_recurring": "fixed"}, {"id": "P3-ASSAY", "kind": "consumable", "basis": "per_run", "quantity": 1, "unit": "run", "unit_cost": 6, "multiplier": 12, "currency": "CNY", "amount": 72.0, "source": "SRC-PILOT", "fixed_or_recurring": "recurring"}], "formula": "sum(quantity * unit_cost * basis_multiplier); no unlike currencies added"}
- Schedule: {"steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "time_items": [{"id": "P3-PREP", "kind": "preparation", "basis": "per_plan", "hours": 2, "multiplier": 1, "probability": 1, "expected_hours": 2.0, "source": "SRC-PILOT"}, {"id": "P3-RUN", "kind": "execution", "basis": "per_run", "hours": 0.5, "multiplier": 12, "probability": 1, "expected_hours": 6.0, "source": "SRC-PILOT"}, {"id": "P3-QUEUE", "kind": "queue", "basis": "per_plan", "hours": 4, "multiplier": 1, "probability": 1, "expected_hours": 4.0, "source": "SRC-PILOT"}], "total_expected_hours": 12.0, "includes_preparation_queue_and_rework": true, "run_schedules": [{"run_id": "P3-D001-C01-R01", "run_order": 1, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D003-C03-R01", "run_order": 2, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D001-C01-R03", "run_order": 3, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D002-C02-R01", "run_order": 4, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D004-C04-R02", "run_order": 5, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D002-C02-R02", "run_order": 6, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D003-C03-R02", "run_order": 7, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D004-C04-R03", "run_order": 8, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D004-C04-R01", "run_order": 9, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D003-C03-R03", "run_order": 10, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D002-C02-R03", "run_order": 11, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}, {"run_id": "P3-D001-C01-R02", "run_order": 12, "steps": [{"step_id": "S1", "start_minute": 0, "end_minute": 30, "depends_on": []}, {"step_id": "S2", "start_minute": 30, "end_minute": 150, "depends_on": ["S1"]}, {"step_id": "S3", "start_minute": 150, "end_minute": 195, "depends_on": ["S2"]}], "elapsed_hours": 3.25, "scope": "per_run_earliest_start_includes_shared_steps_conservatively"}], "per_run_elapsed_hours_total": 39.0, "run_schedule_note": "Conservative per-run earliest starts; shared preparation is repeated for each run and is not a resource-constrained queue schedule."}

## Statistical plan and decision thresholds

- Statistical plan: {"primary_outcome": "yield_ratio", "test": "two-way ANOVA with treatment, temperature and interaction; batch blocking sensitivity analysis", "alpha": 0.05, "multiple_comparisons": "Tukey HSD for prespecified cell contrasts; report 95% CI and effect sizes", "missing_data": "保留缺失原因；完整案例主分析，缺失机制敏感性分析，不插补为零", "exclusion_criteria": "仅排除预先定义的技术失败；保留原记录并同时给出含/不含敏感性结果", "software": "分析时记录 Python/statsmodels 实际版本与命令；本生成器不执行统计分析"}
- yield_ratio >= 1.2 ratio; source: SRC-PILOT; if met: 进入扩大样本的确认性方案评审; if not: 检查温度/处理效应与不确定度，不宣称验证成功

## Risks, safety, ethics and fallback

- Trigger: 任一 run 温度越界超过 2 min; consequence: 该 run 与目标条件不一致; mitigation: 连续记录并设置报警; fallback: 保留偏差记录并在资源允许时新增同条件独立批次; stop: 超过 2 个 run 越界则暂停整批并检修设备
- Trigger: 过程参照超出控制界限; consequence: 检测批次不可直接比较; mitigation: 每批插入参照并盲法检测; fallback: 排查仪器后重测原样本并保留两版记录; stop: 连续两批失控则停止检测
- Safety: {"status": "example_reviewed_only", "source": "SRC-PILOT", "boundary": "仅演示字段；真实执行前须由实验室安全负责人审核"}
- Ethics: {"status": "not_required", "rationale": "示例不涉及人、动物或个人数据；真实课题须重新判定"}

## Optimization loop

{
  "method": "explicit finite full factorial (Cartesian product) -> hard gates -> declared weighted-sum normalisation -> prospective validation",
  "design_cells_per_plan": 4,
  "max_combinations": 16,
  "selection_is_prospective": true,
  "winner_stable_under_weight_probe": true,
  "next_iteration": {
    "required_input": "actual run-level observations linked by run_id",
    "actions": [
      "check preregistered thresholds",
      "estimate effects with uncertainty",
      "revise only recorded parameter domains",
      "create a new source_version and rerun"
    ],
    "actual_results_executed": false
  }
}

**No measured response is claimed. The next iteration requires actual observations linked by run_id.**

## Findings and limits

- LIMIT: The engine validates declared structure/arithmetic, not scientific adequacy or regulatory approval.
- LIMIT: No experiment was run; selection and predicted metrics are prospective.
- LIMIT: output_contract field 'nonexistent_attachment' was not derivable; returned null rather than inventing content
