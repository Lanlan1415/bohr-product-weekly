---
name: claim-verdict-auditor
description: >
  论断拆解+四级支持度机检：复合论断拆成事实/比较/因果/范围子判断，每条
  verdict ∈ {supported, partially_supported, contradicted,
  insufficient_evidence} 绑定逐字 quote 与源文件，立场词机检三违规即抓。
  用于 文献证据溯源/事实核验/论断-段落匹配/引用核验/冲突标注（拆得开/找得到/判得准/说得清）。
---

# 论断拆解+四级支持度机检

Challenge: `challenge-e5e3be30`（reading-06｜文献证据溯源与事实核验）。
输入：/input/case.json + /input/claims-to-verify.json + 论文源材料；claims 是待核验问题非权威事实；按修订 v2 对照完整源上下文判定。

Sharp sub-problem：**verdict_check.py 逐字 quote + 立场词双审计**——quote
须逐字命中所标源（命中别的源=定位错源）；源句立场词与 verdict 冲突即抓：否定标记写 supported、部分标记写 supported、冲突来源写 supported
（无限定判定）→ 硬错误。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure
1. 读边界：`cat /input/case.json`；`cat /input/claims-to-verify.json`。PDF 材料转文本：`python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/<id>.txt`
2. 你只写 /app/work/claims.json，其余由脚本构建。每条论断：{claim_id,
   claim_text, subclaims:[{sub_id, kind: fact|comparison|causal|scope,
   statement, verdict, quote, source_id, search_note, conflicts:
   [{source_id, quote}]}]}。quote 逐字 ≤80 字符复制不手打；复合论断（and/but/because/than/相比…）
   至少拆 2 条；比较器/否定/显著性/条件
   原样保留；insufficient_evidence 必填 search_note。
3. 审计修复到全绿：
```bash
python3 -I $SKILL/scripts/verdict_check.py --input /input/claims-to-verify.json \
  --claims /app/work/claims.json --source S1=/app/work/a.txt S2=/app/work/b.txt \
  --json /app/work/verdict_check.json
```
   未命中→复制原文切片；立场冲突→改 verdict/换 quote；遗漏→补拆。
4. 组装（嵌入审计+坐标+镜像）：
```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --claims /app/work/claims.json \
  --input-claims /input/claims-to-verify.json \
  --source S1=/app/work/a.txt S2=/app/work/b.txt \
  --work /app/work --output /app/output/result.json
```
5. 出厂许可：`python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json`

## result.json
信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
+ claims[]、evidence_ledger[]（quote 坐标）、verdict_audit、
limitations。status：refused=源文本/claims 缺失；partial=审计错误未清；
success=全部子判断 quote 逐字命中且立场一致。insufficient_evidence 与冲突限定判定是诚实交付，走 uncertainty 不降 status。

## Gotchas
- "不支持"≠"主题相关"：源句 did not observe/无显著/并未… → 只能
  contradicted 或 insufficient_evidence；写 supported 即被抓，禁改 quote 绕检。
- 部分支持带边界：源句 in part/仅在…条件下 → partially_supported，statement
  保留条件原文；"部分支持"升格 supported 是硬错误。
- 外推≠被证伪：没做的 extrapolation 写 insufficient_evidence+search_note，
  禁写 contradicted；冲突须双方原话+source_id 并列后再限定判定。

## Example
examples/minimal/：2 玩具源文+4 论断（复合/部分/冲突/不充分）；
`python3 -I $SKILL/scripts/run_example.py` 证明全链绿且 6 负向（立场违规×2/
坏 quote/漏拆/冲突无判定/整条遗漏）全 CAUGHT。EXAMPLE ONLY。

Runtime contract: skill → /app/submission/SKILL.md（/skills/weekly-skill）；
结果 → /app/output/result.json（镜像 case output_contract 全字段+case_id）；
工作目录 /app/work；64 请求/900 秒/16k token 每响应；先落盘诚实 partial 再增量改进；无 Office/图示交付；禁网络、纯标准库、勿预制答案。
