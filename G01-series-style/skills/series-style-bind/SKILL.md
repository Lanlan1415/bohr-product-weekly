---
name: series-style-bind
description: >
  科研绘图｜G01 系列图的素材与风格统一：样式令牌库（palette/font/stroke/icons）
  为全系列唯一真源，SVG 确定性渲染 + 逐元素溯源戳，审计器解析交付 SVG 字节
  拒绝任何离令牌颜色/字体/字号、同对象跨图换样式、素材数量错配、科学内容
  被篡改；新增或替换图稿时沿用同一令牌库与素材映射继续出图。
  用于 系列图风格统一/素材复用/配色字体一致/图稿增补替换。
---

# series-style-bind — 令牌驱动的系列图风格统一

Challenge: `challenge-c6011c12`（科研绘图｜G01）。输入 /input/case.json +
task.md：已有图稿（或待增补图稿）、对象说明、可用素材、参考样式。产出风格
统一的系列图稿 + 可复用的素材对应关系与样式配置 + result.json。

**Sharp sub-problem**：**样式令牌库是全系列唯一真源**。`svg_series.py` 只从
令牌取色/字体/描边（spec 里写原始 hex 直接拒收），逐元素盖
data-figure/entity/asset/token 溯源戳；`style_audit.py` 解析交付 SVG **字节**
：A1 离令牌颜色/字体/字号、A2 同对象跨图换样式、A3 素材使用数 ≠ 台账
count_required、A4 源内容实体在成套图中消失——四类违规出厂前全部拦截。

## 运行时契约（双交付，缺一即 0 分主因）

评测任务是 Skill authoring，双交付缺一不可：① **主交付
`/app/submission/SKILL.md`**——以本文件为模板，改造为该任务的提交件写入
`/app/submission/SKILL.md`（保留合法 name/description frontmatter 与脚本链
骨架，按 /input 实际材料实例化；不得预制答案）；② **案例交付
`/app/output/`**——风格统一后的系列图稿（可编辑 SVG + PNG/PDF 预览）、
可复用的 `style_tokens.json` + `asset_map.json`、`result.json`（镜像
/input/case.json 的 output_contract 全部字段 + case_id，诚实
status/sources/uncertainty/change_records）。工作区 `/app/work`。每步落盘：
partial 也是交付，空交付才是 0 分。

## Procedure

1. **读题与盘点**：`cat /input/case.json /input/task.md`。盘点：系列中每张
   图的对象清单（对象 id + 科学含义 label，来自对象说明/源图解析）、可用素材
   及数量、参考样式规则。把对象清单写 `/app/work/source_inventory.json`：
   `{"entities":[{"id","label","meaning"}]}`——label 必须与源材料逐字一致；
   图稿为 SVG 可直接读文本，位图只登记尺寸并注明 pixel-only。
2. **定样式令牌库** `/app/work/style_tokens.json`（唯一真源，四段）：
   `palette`（全部允许颜色，键=角色）、`font`（family/size_label/
   size_annotation）、`stroke`（width/color/relation_color，色值必须是
   palette 键）、`icons`（每类对象：shape=round|rect、fill=palette 键）。
   来源优先级：案例明确样式要求 > 参考图取色 > 通用学术默认（见
   references/token-defaults.md）。**此后任何图稿不得出现令牌外的颜色或字
   体。**
3. **定素材映射** `/app/work/asset_map.json`：
   `{"assets":[{"asset_id":"A1","label","entity","count_required","source"}]}`
   ——count_required = 全系列应放置的总次数（从案例要求逐字抄）。
4. **写系列规格** `/app/work/figures.json`：每图 `{fig_id, title, width,
   height, panels[], entities[{id, token, label, x,y,w,h}], relations[{from,
   to, kind: activ|inhib|bind|flow, x1,y1,x2,y2, label}], asset_placements[
   {asset_id, x, y}], labels[]}`——label 从 source_inventory 逐字复制；同
   一对象跨图同 label 同 token；素材数量恰好等于 count_required。
5. **渲染**（you only write the three JSON files; the script builds the
   rest）：

```bash
python3 -I $SKILL/scripts/svg_series.py --tokens /app/work/style_tokens.json \
  --figures /app/work/figures.json --assets /app/work/asset_map.json \
  --out-dir /app/output
```

   → 每图 fig_<id>.svg（分层可编辑、文字真文本、逐元素溯源戳）+
   fig_mapping.json；退出码 2 = spec/令牌错误（按清单修 spec）。
6. **审计并修到全绿**（预算内最多 3 轮）：

```bash
python3 -I $SKILL/scripts/style_audit.py --out-dir /app/output \
  --tokens /app/work/style_tokens.json --assets /app/work/asset_map.json \
  --inventory /app/work/source_inventory.json --json /app/output/style_audit.json
```

   A1 → 删除离令牌值或补进令牌库；A2 → 统一同对象样式；A3 → 放置数对齐
   台账；A4 → 补回丢失对象。
7. **组装 + 终检**（exit 0 = 交付许可）：

```bash
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --out-dir /app/output --tokens /app/work/style_tokens.json \
  --assets /app/work/asset_map.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

   早落盘：第 5 步后即有可交付图；位图预览用环境渲染工具从 SVG 转出
   （PNG 300dpi），缺失时如实 export_unavailable（SVG 已可交付）。

## result.json

信封（case_id/status/status_reason/sources/uncertainty/change_records/
limits）+ figures[]（可编辑 SVG 清单）+ style_config + asset_mapping +
element_mapping + style_audit（机器判定）+ reusable（令牌库/素材表可复用
声明）。status：refused=无输入材料；partial=仍有违规或无图；success=审计
全绿且素材数量精确落实。

## Gotchas

- 同一对象跨图必须同 label 同 token：审计按 label 分组查 token 漂移
  （"Receptor X" 在图 2 被画成别的样式即抓）。
- 素材数量是硬约束：count_required 与实际放置数不等（多放/少放）都算错；
  素材必须用案例给的，不得凭空造新素材。
- 保留内容是底线：源图对象的 label/数量不得增删改写；新增对象只能来自
  案例的对象说明；"顶刊风"不是目标，一致性与忠实才是。
- 新增/替换图稿 = 沿用同一 tokens.json/asset_map.json 追加 figures.json
  条目重跑步骤 5-6——禁止手改 SVG（手改必离令牌被 A1 抓）。

## Example

`examples/minimal/`（EXAMPLE ONLY）：两图玩具系列 + 令牌库 + 素材表；
`python3 -I $SKILL/scripts/run_example.py` 证明正向全链绿，且离令牌颜色/
删对象/素材超额三类坏样本全 CAUGHT。

## GitHub 公开作品

本 Skill 的公开仓库见提交目录根 `GITHUB_URL.txt`（第一行即链接，第二行为
包内相对路径）。

Runtime contract: skill → /app/submission/SKILL.md（/skills/weekly-skill）；
输入 /input/case.json + task.md；工作 /app/work；交付 /app/output（含
result.json：镜像 output_contract 全字段+case_id）；64 请求/900 秒/16k
token；先落盘诚实 partial 再增量改进；无网络、纯标准库、勿预制答案。
