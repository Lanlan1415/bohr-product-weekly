---
name: common-field-comparison-matrix
description: >
  多文档比较与整合：多篇论文落成统一 schema 对照矩阵，每格取值逐字回锚到
  source_document_id+paragraph_id，单位/指标/数据集口径随值，同字段不同值必给
  归因条目。Use for 多文档比较/论文对比表/方法矩阵/证据卡片/结论冲突提示/
  共同字段抽取 (对得齐/填得准/说得清/查得回)。
---

# 统一 schema 对照矩阵（quote 回锚 + 冲突归因机检）

Challenge: `challenge-95061011`（reading-03｜多文档比较与整合）。输入
/input/case.json + /input/comparison-workorder.json 与语料文档；交付可逐格
对照、可复算的比较矩阵，不是单篇总结。

Sharp sub-problem：**同号不同值=冲突，必须带归因条目**。`matrix_check.py`
锁定 schema（doc/field 必须注册）、逐格核验 value_quote 命中该 doc 源文本、
数值格强制口径（unit）随值；同一 field_id 有不同归一值而 conflicts 无归因
条目覆盖 → 拒绝出厂。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. 读 `cat /input/case.json` 与 `cat /input/comparison-workorder.json`；PDF
   语料先逐篇转文本（一篇一文件）：
   `python3 -I $SKILL/scripts/extract_text.py --input <doc> --out /app/work/<doc_id>.txt`
2. 你只写 `/app/work/matrix.json`（schema 见 USAGE.md；其余脚本构建）：
   documents[](doc_id+source_file) field_defs[](field_id+definition+value_rule)
   cells[](doc_id×field_id 恰一格: value+value_quote 逐字≤80+paragraph_id+
   unit/metric/dataset_ref+conditions[]+comparable)
   conflicts[](direction+attribution+attribution_quotes+explanation)；
   quote 从源文本复制，绝不手打。
3. 审计并修复至绿：
```bash
python3 -I $SKILL/scripts/matrix_check.py --matrix /app/work/matrix.json \
  --sources /app/work /input --json /app/work/matrix_audit.json
```
   "逐字命中"失败 → 回原文复制切片；"无归因条目" → 补 conflict 并归因；
   "口径缺失" → 数值格补 unit。
4. 组装（审计+quote 行/字符坐标+镜像 output_contract 全字段）：
```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --sources /app/work /input --matrix /app/work/matrix.json \
  --work /app/work --output /app/output/result.json
```
5. 校验——exit 0 是出厂许可：
```bash
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## result.json

信封 case_id/status/status_reason/sources/uncertainty/change_records/limits +
documents/field_defs/cells/conflicts/matrix_audit/evidence_ledger（quote 坐标）。
status：refused=语料缺失；partial=审计错误未清；success=全部回锚且冲突全归因。
not_reported 与 comparable=false 是完整发现随 uncertainty 交付，不降级 status。

## Gotchas

- 口径是值的一半：写 "92%" 不写 unit/对照设置等于没填；单位、数据集版本、
  指标名随值记录；查得回靠 paragraph_id+坐标，不靠记忆。
- 先测可比再综合：task/metric/units/material/pollutant/budget 任一口径不同就
  comparable=false+注明差异；不同数据集/不同染料的数字禁止池化成一条结论。
- 同字段不同值必须归因到 sample/method/condition/metric/dataset 之一并附两侧
  quote；无法归因就 attribution=unknown 写明原因——删掉不一致值或只写"结果不同"
  都算违规。

## Example

`examples/minimal/`（EXAMPLE ONLY）：两篇玩具论文+工作单+矩阵草稿；
`python3 -I $SKILL/scripts/run_example.py` 证明全链绿；坏 quote/缺归因/缺口径
三种坏样本都被 CAUGHT。非正式案例结果。

Runtime contract：Skill 交付 /app/submission/SKILL.md（安装于 /skills/weekly-skill）；
结果写 /app/output/result.json（镜像 case output_contract 全字段+case_id）；工作区
/app/work；预算 64 请求/900 秒/每响应 16k token；先落盘诚实 partial 再增量改进。
