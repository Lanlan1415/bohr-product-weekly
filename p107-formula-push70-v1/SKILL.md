---
name: formula-triple-audit
description: >
  公式还原+变量表+代入复算三链机检：LaTeX 平衡审计；每符号绑定原文定义
  quote 与单位，provenance 三档区分；源文数值代入复算比对，数量级/符号
  错误即抓。用于 公式转LaTeX/变量表/符号一致性/数值核验（认得准/讲得清/
  推得顺/算得回）。
---

# 公式三链核验

Challenge: `challenge-7c37626c`（reading-07｜公式解析与数学推理）。受控范围：
C01/C03 有 artifacts/publisher-source.xml（出版商 XML
原样副本）与 artifacts/source-formulas.xml（公式节点 MathML 子集，含来源
ID，非线性化答案）；C02 原快照无公式表示/逐条预测/可复算数据——保留真实
缺失分支：需要缺失对象的推导/复算报告 partial 或 insufficient_evidence，
不得反推公式或把未知填 0。

Sharp：**formula_check.py 三链审计**——①XML parser 按 formula 节点 id 属性精确提取真实 MathML，与 LaTeX 规范化核对分式、上下标、根式、上下限和基本运算；支持子集外一律 unknown 硬错误，绝不冒充 pass；②变量表：每符号绑定逐字 definition quote+unit；③复算：expr 限四则/幂，代入值绑源文 quote，reported 与脚本复算超容差即抓数量级错；可计算公式缺 recheck 直接判错，不可计算必须 availability_note；无 artifacts 时 restored=硬错误。


## 交付先行与预算护栏（最高优先级）

- **第 2 步写完 formulas.json 后立即跑 assemble 产出 result.json 骨架**（哪怕审计还没过）——此后每次修复都重跑 assemble 刷新。任何时刻被截断，/app/output 都有当刻最完整的交付。
- **预算记账**：64 请求总预算。审计-修复循环最多 3 轮；若剩余请求 <15 或剩余时间 <250 秒，停止修复，立即用当前 formulas.json 跑 assemble+validate 收尾交付——诚实的 partial 远好于超时零交付。结构核对 unknown 时保留 unknown 并交付 partial，不得为了 success 删除或改写源结构。
- 材料缺失/工具缺失不是停机理由：按降级表如实标注后**继续组装完整 result.json**（全部 output_contract 字段镜像到位）。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure
1. 读边界：`cat /input/case.json`；`ls /input/artifacts/`。PDF 转文本：
   `python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/paper.txt`
2. 你只写 /app/work/formulas.json（字段明细见 output_contract.json）。
   每条公式：{formula_id, status: restored|not_available, source_id,
   latex, vars:[{symbol, definition_quote 逐字≤80, unit, provenance:
   defined_in_source|inferred_context|common_knowledge, note}], recheck:
   {expr, values:[{symbol, value, quote}], reported_result, tolerance}}；
   not_available 必填 availability_note；restored 缺 recheck 时仅不可计算
   公式可带 availability_note 保留缺口，可计算公式直接判错。其余由脚本构建。
3. 审计+组装（无 artifacts 就去掉 --formulas-source）：
```bash
A=/input/artifacts; F=/app/work/formulas.json
python3 -I $SKILL/scripts/formula_check.py --formulas $F --source /app/work/paper.txt \
  --source $A/publisher-source.xml --formulas-source $A/source-formulas.xml
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --formulas $F --source /app/work/paper.txt --source $A/publisher-source.xml \
  --formulas-source $A/source-formulas.xml \
  --work /app/work --output /app/output/result.json
```
   处置：结构 fail→对照 source_id 的真实 MathML 修分式/上下标/根式/上下限；
   unknown→不要硬改 pass，记录缺口或保守标注；quote 未命中→复制原文切片；
   复算不符→查符号·单位·数量级；缺 recheck→可计算公式必须补，不可计算须说明；
   无 artifacts 全改 not_available。
4. 出厂许可：`python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json`

## result.json
信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
+ formulas[]、evidence_ledger[]、formula_audit、limitations。status：
refused=case/材料缺失；partial=审计错误未清或存在 not_available（缺口进
uncertainty）；success=全部 restored 通过 MathML/LaTeX 结构核对、变量回锚、
复算在容差内，且无 structure_unknown/fail。

## Gotchas
- 缺失分支禁伪造：C02 无公式表示时不得反推、未知禁填 0、禁 not_available
  硬写 restored——无 --formulas-source 时 restored=硬错误。
- 词形下标写 \mathrm{max}：剥除说明词后数符号；latex 每个剩余字母/希腊
  符号都须在 vars，漏一个即错。
- 代入值必须出自源文数字（quote 逐字命中）；reported 与复算差超 tolerance
  =符号/单位/数量级错误，禁改大 tolerance 掩盖。

## Example
examples/minimal/：玩具 XML 内容以受支持的 `.txt` 文件随包提供；运行时仍读取题面 artifacts 中的原始 `.xml`。
玩具 XML + formulas.json（1 restored+1 not_available）。
run_example.py 全链绿，10 个负向（不平衡/坏 quote/数量级错/缺 artifacts
反推/假 source_id/分式结构错/可计算公式缺 recheck/unsupported unknown/
不可计算缺说明/纯文本伪装 source_id）全 CAUGHT；另有 18 个结构正负例。
EXAMPLE ONLY，不是官方案例结果或分数。

Runtime contract: skill → /app/submission/SKILL.md（/skills/weekly-skill）；
结果 → /app/output/result.json（镜像 output_contract 全字段+case_id）；工
作目录 /app/work；64 请求/900 秒/16k token/响应；先落盘诚实 partial 再增
量改进；禁网络、纯标准库、勿预制答案。
