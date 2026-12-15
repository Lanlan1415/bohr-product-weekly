---
name: pathway-semantics
description: >
  生物机制图与通路图：材料→通路台账（实体带区室、关系带 verb、逐字
  quote）→分层 SVG 源+PNG/PDF 导出；pathway_check.py 机检 verb→箭头语义/
  方向/区室/同义名/图例，画反即抓。用于 机制图/通路图/信号通路/相互作用/
  可编辑源文件。
---

# pathway-semantics — verb 语义驱动的可审计通路图

Challenge: `challenge-83d4f050`（illustration-03｜生物机制图与通路图）。
输入 `/input/case.json`；产出图稿+导出件+来源与修改记录。

**Sharp sub-problem**：箭头语义与通路方向机器核验——台账只存来源句 verb，
箭头类型由 semantics.py 派生、`pathway_check.py` 按 SVG 实际几何重算：语义
反箭头、方向颠倒、跨膜受体画进胞质、同义名漂移、图例错配全出局。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物（图示类：分层可编辑 SVG 源 + PNG/PDF 导出件 + **真实渲染预览**）。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. 读 `cat /input/case.json`；PDF 先跑 extract_text.py 得 source.txt。写
   `/app/work/ledger.json`：entities[{id,label,etype,compartment,source,
   quote}]+relations[{id,from,to,verb,source,quote}]+synonyms{alias:
   canonical}。compartment ∈ extracellular/membrane/cytosol/nucleus（或
   panel 声明值）；verb 照抄来源句；quote＝逐字子串。
2. 写 `/app/work/layout.json`：entities{id:{x,y,w,h}}+panels[{x,y,w,h,title,
   compartment}]+legend[{color,text=etype}]。
3. 出图（you only write ledger.json+layout.json; the script builds the rest）：

```bash
python3 -I $SKILL/scripts/make_figure.py --ledger /app/work/ledger.json --layout /app/work/layout.json --out /app/output/fig
```

   → fig.svg（可编辑源+溯源）+fig.png/fig.pdf；退出
   码 2＝未知 verb/缺区室/端点不在台账；退出码 1＝渲染器缺失
   （export_unavailable）：如实 partial，保留 SVG。
4. 组装（内嵌 pathway_check＋契约镜像）＋终检：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --ledger /app/work/ledger.json --layout /app/work/layout.json --figure-base /app/output/fig --source /app/work/source.txt --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
```

5. 改图＝改 ledger/layout 重跑步骤 3 同命令再走 4（source-preserving edit）；
   禁止手改 SVG（几何重算必抓）。

## result.json

信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
＋editable_source{path,text_layered,sha256}、exports[{path,magic_ok,
sha256}]、ledger{entities,relations,verbs,compartments,synonyms}、
pathway_audit{checks,errors}、semantics{verb_kind_map}。success＝审计全绿+
3 导出；partial＝审计错/缺图/降级；refused＝材料缺失。

## Gotchas

- verb 即语义：箭头类型只能由 verb 派生，未登录 verb＝P3 拒画。
- 位置即论断：compartment 决定 panel（受体在膜、转录因子在核），画错区室＝
  P8；台账写了没画/材料没有的名字＝P4/P5。
- 命名归一：节点只许 canonical 名，别名＝P9；quote 不逐字＝P1；手改 SVG＝
  P6/P7 必抓。

## Example

`examples/minimal/`（EXAMPLE ONLY）跑 `python3 -I
$SKILL/scripts/run_example.py`：真渲染 PNG＋6 负向必被抓＋降级必 partial。

## 受控范围（修订）

Concrete source-bound drawing workorder: biological_mechanism_pathway;
Primary biological sources for figure03; actual source data for charts;
Original own16rubric unchanged; Real editable SVG/PNG/PDF and
source-preserving edit required; scientific judgement remains native/LLM
Judge。只做材料绑定的机制/通路图链路；生物学解释归 native/LLM Judge；不
虚构缺失实体。

Runtime contract：Skill→/app/submission/SKILL.md（$SKILL＝
/skills/weekly-skill）；结果→/app/output；工作目录 /app/work；64 请求/900
秒/16k token；result.json 镜像 case 全部 output_contract 字段；步骤 3 后即
早落盘；核心链路纯标准库，matplotlib 可选；无网络。
