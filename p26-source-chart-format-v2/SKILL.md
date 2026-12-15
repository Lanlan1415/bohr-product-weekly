---
name: chart-source-bind
description: >
  科研数据图表生成与编辑：源数据表+图型规格 → PNG(300dpi)/SVG(可编辑)/PDF
  三导出，图元经 mapping.json 回溯源数据列；机检图例-系列错配/数值漂移/
  缺导出/转曲；改数据同命令重绘。用于 图表生成/编辑/柱状图/图例校验/
  可编辑源文件。
---

# chart-source-bind — 数据到图元可审计绑定

Challenge: `challenge-1bd90d8a`（illustration-02｜科研数据图表生成与编辑）。
输入 `/input/case.json`；产出能进论文的图＋可复核映射。

**Sharp sub-problem**：数据→图元映射溯源审计——mapping 声称的图元事实
（系列→源数据列、点数、值域、x 标签）由 `chart_audit.py` 从源表现算重现：
图例-系列错配(A2)、柱高与源数据不符(A4)、缺导出(A8)、SVG 转曲(A8c)、
标注缺单位(A10)全部机检出局。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物（图示类：分层可编辑 SVG 源 + PNG/PDF 导出件 + **真实渲染预览**）。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. 读 `cat /input/case.json` 找材料与源数据；PDF 先跑 extract_text.py。写
   `/app/work/data.csv`（数值逐格照抄，不改写不舍入不补数）＋
   `/app/work/chart.json`：`{kind:bar|line|scatter|box, x, series[], title,
   xlabel, ylabel:"量 (单位)", legend, error_bars, error_meaning}`。
2. 渲染（you only write data.csv+chart.json; the script builds the rest）：

```bash
python3 -I $SKILL/scripts/chart_gen.py --data /app/work/data.csv --spec /app/work/chart.json --out /app/output/fig
```

   → 4 文件落 /app/output；退出码 1＝matplotlib 缺失(export_unavailable)：
   如实 partial，不伪造图。
3. 组装（内嵌 chart_audit 复检＋契约镜像）＋终检：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --data /app/work/data.csv --spec /app/work/chart.json --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
```

   validate exit 0＝交付许可。
4. 源数据改动＝重跑步骤 2 同命令再走 3（映射重绑）；禁止手改 SVG 数值
   （旧映射对新数据必抓 A4）。

## result.json

信封 `case_id/status/status_reason/sources/uncertainty/change_records/limits`
＋ `editable_source`、`exports[{path,magic_ok,sha256}]`、`mapping{series[
{column,points,value_range,color}]}`、`annotation_audit{legend_series,
error_bars,error_meaning}`、`chart_audit{checks,errors}`。status：
`success`=审计全绿+3 导出验证；`partial`=审计错/导出缺失/
export_unavailable；`refused`=源数据缺失。

## Gotchas

- 图例即映射：图例文字＝绘制列名，mapping.series 顺序＝spec.series；
  擅改图例或换系列名＝A2 出局。
- 标注带地板：ylabel 必须"量 (单位)"；error_bars 须为真实数据列且
  error_meaning 写明 SD/SEM/CI。
- 可编辑性硬交付：SVG 保留真实 `<text>`（svg.fonttype=none）；只交位图/
  转曲/目测补数＝源文件缺失；中文标注走 CJK 回退。

## Example

`examples/minimal/`（EXAMPLE ONLY）。`python3 -I
$SKILL/scripts/run_example.py`：真渲染＋4 负向必被抓（图例-系列错配/值域
漂移/缺导出/旧映射），export_unavailable 必落 partial。

## 受控范围（组织方修订）

Concrete source-bound drawing workorder: source_value_chart；Primary
biological sources for figure03；actual source data for charts；Original
own16rubric unchanged；Real editable SVG/PNG/PDF and source-preserving edit
required；scientific judgement remains native/LLM Judge。即只做数据绑定
绘图；显著性/生物学解释归 native/LLM Judge；不虚构缺失数据。

Runtime contract：Skill→`/app/submission/SKILL.md`（$SKILL＝
/skills/weekly-skill）；结果与渲染件→`/app/output`；工作目录 `/app/work`；
预算 64 请求/900 秒/16k token；result.json 镜像 case 每个 output_contract
字段；早落盘：步骤 2 后即有交付；核心链路纯标准库，matplotlib 可选；无网络。
