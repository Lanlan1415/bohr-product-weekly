---
name: apparatus-route-bind
description: >
  实验装置与技术路线图：部件/流向/步骤台账（每条绑原文 quote）→分层可编辑
  SVG+PNG/PDF；机检 部件⊂台账/流向画反/步骤错位/断头箭头/quote 幻觉。
  用于 实验装置/技术路线/流程图/材料流向/可编辑源文件。
---

# apparatus-route-bind

Challenge: `challenge-9034312d`（illustration-04｜实验装置与技术路线图）。
输入 /input/case.json；产出可追溯的装置/路线图。
**Sharp sub-problem**：台账→图机检——你只写 ledger.json；
figure_build.py 确定性出 SVG+PNG+PDF；apparatus_check.py 解析交付 SVG 字节：幽灵部件(A1)、漏画部件(A2)、流向画反(A3+A3b)、断头/漏连接/
孤件(A4)、步骤编号错位(A5)、quote 不命中或溯源丢失(A6)全部机检出局。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付 `/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入 `/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付 `/app/output/`**——`result.json`（镜像 /input/case.json 的 output_contract 全部字段 + case_id，诚实 status/sources/uncertainty/change_records）+ 题面要求的全部产物（图示类：分层可编辑 SVG 源 + PNG/PDF 导出件 + **真实渲染预览**）。工作区 `/app/work`。每步落盘：即使中途被截断，盘上已有当刻最优成品；partial 也是交付，空交付才是 0 分。


## Procedure

1. `cat /input/case.json`；PDF 先 `python3 -I $SKILL/scripts/extract_text.py
   --input <材料> --out /app/work/source.txt`。写 /app/work/ledger.json：
   `{title, canvas, parts[{id,label,pos?,source(≤120字quote),isolated?}],
   flows[{from,to,medium,label?,source}], steps[{no,label,source}]}`，
   medium∈material|energy|info；quote 一律原文切片。
2. 渲染（you only write ledger.json; the script builds the rest）：

```bash
python3 -I $SKILL/scripts/figure_build.py --ledger /app/work/ledger.json --source /app/work/source.txt --out /app/output/fig
```

   → fig.svg/fig.png/fig.pdf/fig_mapping.json；退出码 1＝export_unavailable（渲染器缺失）：SVG+台账保留，如实 partial，不伪造图。
3. 组装＋终检：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --input-root /input --ledger /app/work/ledger.json --source /app/work/source.txt --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
```

   validate exit 0＝交付许可。早落盘：步骤 2 后即有可交付图。
4. 台账改动＝重跑步骤 2 同命令再走 3；禁止手改 SVG（旧 manifest 必抓 A7d）。

## result.json

信封 case_id/status/status_reason/sources/uncertainty/change_records/limits
＋ editable_source{path=SVG,text_layered,sha256}、exports[{path,format,
sha256}]、ledger_summary{parts,flows,steps,media_used,ledger_sha256}、
apparatus_audit{all_pass,checks,errors,warnings}。status：success＝审计全绿
+三导出全验证；partial＝审计错/export_unavailable/缺映射；refused＝台账缺失。

## Gotchas

- 方向即事实：from/to 以正文叙述为准（"A 向 B 供汽"＝A→B）；画反被属性+几何双重抓，不许为布局翻转语义。
- quote 即溯源：每条必带原文逐字切片（≤120 字），SVG data-source 同步携带；
  跨行靠 CJK 断行桥接命中；编造 quote＝A6 出局。
- 可编辑性硬交付：SVG 保持 `<text>` 与图层命名；只交位图/转曲＝源文件缺失；
  介质编码 material=实线/energy=虚线/info=点线，图例覆盖所画介质。

## Example

`examples/minimal/`（EXAMPLE ONLY）。`python3 -I
$SKILL/scripts/run_example.py`：真渲染＋8 负向必被抓（画反/幽灵/
漏画/断头/错号/缺导出/幻觉/降级）。

## 受控范围（组织方修订）

Concrete source-bound drawing workorder: apparatus_and_technical_route；
Primary biological sources for figure03；actual source data for charts；
Original own16rubric unchanged；Real editable SVG/PNG/PDF and
source-preserving edit required（同命令重绘）；scientific judgement remains
native/LLM Judge——装置合理性归 Judge；不虚构缺失部件与连接。

Runtime contract：Skill→`/app/submission/SKILL.md`（$SKILL＝
/skills/weekly-skill）；结果→`/app/output`；工作目录 `/app/work`；预算
64 请求/900 秒/16k token；result.json 镜像 case 每个 output_contract 字段；
早落盘；核心链路纯标准库，matplotlib 可选；无网络。
