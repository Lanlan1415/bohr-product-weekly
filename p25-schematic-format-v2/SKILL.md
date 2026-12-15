---
name: er-source-bind
description: >
  科研示意图生成与编辑：材料→实体-关系台账（带来源逐字 quote）→分层 SVG
  可编辑源+PNG/PDF 导出；svg_audit.py 机检图↔台账双向回溯，幻觉实体/漏画/
  语义反箭头/方向颠倒/图例错配出局。用于 示意图/机制图/实体关系/可编辑源
  文件/来源标注。
---

# er-source-bind — 实体-关系台账驱动的可审计示意图

Challenge: `challenge-98e5a474`（illustration-01｜科研示意图生成与编辑）。
输入 `/input/case.json`（科研材料）；产出图稿+导出件+来源与修改记录。

**Sharp sub-problem**：图↔台账双向回溯——SVG 每个实体/箭头回溯到台账、
台账每条已画出且 quote 逐字命中；箭头 kind 与方向按 SVG 实际几何重算核验。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物（图示类：分层可编辑 SVG 源 + PNG/PDF 导出件 + **真实渲染预览**）。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. 读 `cat /input/case.json`；PDF 先跑 extract_text.py 得 source.txt。写
   `/app/work/ledger.json`：entities[{id,label,etype,source,quote}]+
   relations[{id,from,to,kind,verb,source,quote}]。quote＝来源逐字子串；
   kind 只许 activ|inhib|bind|flow，方向没写就标 uncertainty。
2. 写 `/app/work/layout.json`：entities{id:{x,y,w,h}}+panels[
   {x,y,w,h,title}]+legend[{color,text=etype}]（text 枚举全部 etype）。
3. 出图（you only write ledger.json+layout.json; the script builds the rest）：

```bash
python3 -I $SKILL/scripts/make_figure.py --ledger /app/work/ledger.json --layout /app/work/layout.json --out /app/output/fig
```

   → fig.svg（可编辑源，data-source 溯源）+fig.png/fig.pdf+inventory；退出
   码 1＝渲染器缺失（export_unavailable）：如实 partial，保留 SVG。
4. 组装（内嵌 svg_audit 复检＋契约镜像）＋终检：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --ledger /app/work/ledger.json --layout /app/work/layout.json --figure-base /app/output/fig --source /app/work/source.txt --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
```

5. 改图＝改 ledger/layout 重跑步骤 3 同命令再走 4（source-preserving edit）；
   禁止手改 SVG（审计按实际几何重算，手改必抓）。

## result.json

信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
＋editable_source{path=SVG,text_layered,sha256}、exports[{path,magic_ok,
sha256}]、ledger{entities,relations,relation_kinds}、figure_audit{checks,
errors}。success＝审计全绿+3 导出；partial＝审计错/缺图/export_unavailable
（缺口进 uncertainty）；refused＝来源材料缺失。

## Gotchas

- 台账即图：材料没有的名字画上＝A3 出局；台账写了没画＝A4；quote 不逐字＝A1。
- 箭头双查：data-arrow＝台账 kind；几何起点在 from 盒终点在 to 盒，画反＝A4。
- 图例即映射：legend.text 枚举全部 etype，legend.color＝节点实际填充色且互
  异；手改 SVG 色块＝A5 出局，须改 layout 重绘。

## Example

`examples/minimal/`（EXAMPLE ONLY）。`python3 -I
$SKILL/scripts/run_example.py`：真渲染 PNG 预览＋5 负向必被抓＋
export_unavailable 落 partial。

## 受控范围（修订）

Concrete source-bound drawing workorder: editable_relationship_schematic;
Primary biological sources for figure03; actual source data for charts;
Original own16rubric unchanged; Real editable SVG/PNG/PDF and
source-preserving edit required; scientific judgement remains native/LLM
Judge。即只做材料绑定的实体-关系示意图与可编辑导出链路；生物学解释归
native/LLM Judge；不虚构缺失实体或数值。

Runtime contract：Skill→`/app/submission/SKILL.md`（$SKILL＝
/skills/weekly-skill）；结果与渲染件→`/app/output`；工作目录 `/app/work`；
64 请求/900 秒/16k token；result.json 镜像 case 全部 output_contract 字段；
早落盘：步骤 3 后即有 SVG 交付；核心链路纯标准库，matplotlib 可选；无网络。
