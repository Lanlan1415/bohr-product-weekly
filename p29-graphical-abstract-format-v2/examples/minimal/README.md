# examples/minimal（EXAMPLE ONLY）

玩具案例：Tf 偶联脂质体靶向递送 Dox 的图形摘要（4 面板 问题→方法→结果→
结论 / 6 实体 / 3 颜色编码 + 图例）。一键自检：

```bash
python3 -I $SKILL/scripts/run_example.py
```

证明：ga_build 真渲染单页 SVG+PNG(300dpi)+PDF 并落 manifest；assemble 内嵌
ga_check 全绿 → validate ok → status=success；负向测试全部 CAUGHT：面板越界、
quote 幻觉（重建后仍抓）、幽灵实体、图例-颜色错配、阅读顺序错乱、缺导出；
matplotlib 缺失时诚实降级为 partial（SVG+台账+manifest 保留，绝不伪造图）。
