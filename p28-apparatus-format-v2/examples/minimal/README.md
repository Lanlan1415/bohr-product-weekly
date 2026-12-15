# examples/minimal（EXAMPLE ONLY）

玩具案例：水蒸气蒸馏装置（5 部件 / 4 流向：3 物料 + 1 能量 / 4 步技术路线）。
一键自检（在包根或任意目录）：

```bash
python3 -I $SKILL/scripts/run_example.py
```

证明：figure_build 真渲染 SVG+PNG(300dpi)+PDF 并落 mapping；assemble 内嵌
apparatus_check 全绿 → validate ok → status=success；负向测试全部 CAUGHT：
流向画反（属性+几何双重抓）、幽灵部件、台账部件漏画、断头流向、步骤编号
错位、导出缺失、台账 quote 幻觉（重建后仍被抓）；matplotlib 缺失时诚实
降级为 partial（SVG+台账+mapping 保留，绝不伪造图）。
