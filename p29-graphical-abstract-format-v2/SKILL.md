---
name: ga-panel-bind
description: >
  Graphical Abstract：面板-要点映射（问题→方法→结果→结论，每面板绑原文 quote）+实体/编码/图例台账 → 单页可编辑 SVG+PNG/PDF；
  机检 顺序错乱/越界/幽灵实体/图例错配/quote 幻觉。用于 图形摘要/GA/单页叙事/多面板图/可编辑源文件。
---

# ga-panel-bind

Challenge: `graphical-abstract-7030fff2`（illustration-05｜Graphical
Abstract）。输入 /input/case.json；产出单页可复核图形摘要。

**Sharp sub-problem**：单页叙事面板机检——你只写 ga_workorder.json；
ga_build.py 确定性出 SVG+PNG+PDF；ga_check.py 解析交付 SVG 字节：
四角色顺序递增(A1)、箭头连通(A1b)、quote 命中(A2)、实体⊂台账且在声明面板内(A3)、颜色=图例=源数据(A4)、越界/重叠/层级(A5)出局。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物（图示类：分层可编辑 SVG 源 + PNG/PDF 导出件 + **真实渲染预览**）。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. `cat /input/case.json`；PDF 先 `python3 -I $SKILL/scripts/extract_text.py
   --input <材料> --out /app/work/source.txt`。写 /app/work/ga_workorder.json：
   `{title, canvas, panels[{id,role:problem|method|result|conclusion,order,
   title,claim,quote(≤120字),pos}], entities[{id,label,in,quote}],
   encodings[{panel,target,value,unit,color,quote}], legend[{color,text}]}`；
   quote 均原文切片。
2. 渲染（you only write ga_workorder.json; the script builds the rest）：

```bash
python3 -I $SKILL/scripts/ga_build.py --workorder /app/work/ga_workorder.json --source /app/work/source.txt --out /app/output/fig
```

   → fig.svg/fig.png/fig.pdf/fig_mapping.json；退出码 1＝export_unavailable：SVG+台账保留，如实 partial，不伪造图。
3. 组装＋终检：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --workorder /app/work/ga_workorder.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
```

   validate exit 0＝交付许可。早落盘：步骤 2 即有交付。
4. 台账改动＝重跑步骤 2 同命令再走 3；禁止手改 SVG（必抓 A6e）。

## result.json

信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
＋ editable_source{path=SVG,text_layered,sha256}、exports[{path,format,
sha256}]、panel_map{title,panels[{id,role,order,title,claim}],entities,encodings,workorder_sha256}、ga_audit{all_pass,checks,errors,warnings}。status：success＝审计全绿+三导出验证；partial＝审计错/
export_unavailable/缺映射；refused＝台账缺失。

## Gotchas

- 阅读顺序即叙事：role 四角色各一次，order 沿问题→方法→结果→结论严格递增；面板间必须有箭头连通（A1/A1b）。
- 颜色即数据：encoding.color 与图例同色、value 在源文逐字可查（A4）；编造数值/图例多色＝出局；quote 原文切片，跨行靠 CJK 桥接。
- 单页硬约束：出画布即抓（A5）；面板不重叠；字号 title>header>=body≥10px；SVG 保持 `<text>`/图层命名；只交位图或转曲＝源文件缺失。

## Example

`examples/minimal/`（EXAMPLE ONLY）。`python3 -I
$SKILL/scripts/run_example.py`：真渲染＋6 负向必被抓（越界/幻觉/幽灵/错配/错序/缺导出）＋降级 partial。

## 受控范围（组织方修订）

Concrete source-bound drawing workorder: graphical_abstract；Primary
biological sources for figure03；actual source data for charts；Original
own16rubric unchanged；Real editable SVG/PNG/PDF and source-preserving edit
required（同命令重绘）；scientific judgement remains native/LLM Judge；不虚构缺失数值与实体。

Runtime contract：Skill→`/app/submission/SKILL.md`（$SKILL＝
/skills/weekly-skill）；结果→`/app/output`；工作目录`/app/work`；预算
64 请求/900 秒/16k token；result.json 镜像 case 全部 output_contract 字段；早落盘；纯标准库；matplotlib 可选；无网络。
