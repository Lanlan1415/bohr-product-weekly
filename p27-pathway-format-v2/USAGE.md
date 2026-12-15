# pathway-semantics — usage（illustration-03 生物机制图与通路图）

## What it does
机制材料 → 通路台账（实体带区室、关系带生物学 verb、每条带来源逐字 quote）
→ 分层 SVG（可编辑源，data-source/data-verb 溯源）→ PNG(300dpi)/PDF 导出；
pathway_check.py 机检 verb→箭头语义、方向几何、区室定位、同义名归一、图例
一致性后落 /app/output/result.json。

## Commands（评测沙箱；$SKILL = 安装根 /skills/weekly-skill）
```bash
# 0) 材料为 PDF 时先取文本（quote 逐字比对以文本层为准）
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/source.txt
# 1) 你只写 /app/work/ledger.json 与 /app/work/layout.json（schema 见 SKILL.md）
# 2) 出图：SVG 可编辑源 + PNG/PDF 导出 + inventory
python3 -I $SKILL/scripts/make_figure.py --ledger /app/work/ledger.json --layout /app/work/layout.json --out /app/output/fig
# 3) 组装（内嵌 pathway_check 全量复检 + output_contract 镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json --ledger /app/work/ledger.json --layout /app/work/layout.json --figure-base /app/output/fig --source /app/work/source.txt --work /app/work --output /app/output/result.json
# 4) 终检（exit 0 = 交付许可）
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json --contract $SKILL/resources/output_contract.json --case /input/case.json
# 单独审计（调试图/台账问题时）
python3 -I $SKILL/scripts/pathway_check.py --ledger /app/work/ledger.json --layout /app/work/layout.json --svg /app/output/fig.svg --source /app/work/source.txt --exports /app/output/fig.png,/app/output/fig.pdf,/app/output/fig.svg
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | 文本已写 | 无文本层/无提取工具 | 用法 |
| make_figure.py | SVG+导出齐 | 导出缺失/export_unavailable（SVG+台账保留） | 用法/构建错误（未知 verb、实体缺 compartment、区室无 panel、端点不在台账、etype 无图例项） |
| pathway_check.py | 全过 | 错误清单 | 用法/文件缺 |
| assemble_result.py | result.json 已写 | — | case/args 不可读 |
| validate_result.py | ok | 违规清单 | 输入不可读 |
| run_example.py | 全绿含 6 负向 | 失败 | — |

## Assumptions and limits
- matplotlib 是**可选**渲染依赖（评测环境 scientific-python 已声明；这里只
  用于 PNG/PDF 预览导出）：缺失时 make_figure 退出码 1、inventory 记
  export_unavailable，SVG+ledger 保留，assemble 落诚实 partial——不伪造
  导出，装回 matplotlib 重跑同命令即补齐。
- 箭头语义表在 scripts/semantics.py（促进/激活/磷酸化→activ；抑制/阻断/
  降解/泛素化→inhib；结合/募集→bind；转运/易位/释放→flow，含英文等价词）。
  台账只存 verb；未登录 verb＝make_figure 退出码 2 拒绝瞎猜——确需新 verb
  时显式在 semantics.py 登记并在 change_records 说明。
- 区室词表：extracellular/membrane/cytosol/nucleus；其他区室（如
  mitochondria）由 layout.panels.compartment 声明后即可用。审计按
  "节点中心落在其 compartment 的 panel 内"判定，像素级亚区定位不做。
- SVG 是权威可编辑源：文字保持 `<text>` 不转曲、图层为命名 group。编辑必须
  改 ledger/layout 重跑 make_figure；手改 SVG 会被审计按实际几何重算抓出。
- 基因/蛋白书写区分（斜体基因 vs 蛋白）属排版细节，本包以 canonical 名为
  地板；quote 比对逐字（空白归一）子串，PDF 断词按 source.txt 实际文本抄写。
- 布局美观（避让/对齐）由 agent 在 layout.json 控制；科学判断归
  native/LLM Judge，本包只锁机器可查的一致性地板。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
