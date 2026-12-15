# examples/minimal（EXAMPLE ONLY — 非正式案例结果）

两篇玩具论文（paper_D1/paper_D2，同一研究问题：TiO2 可见光降解亚甲基蓝）+
工作单 workorder.json + 对照矩阵草稿 matrix.json。链路自检：

```bash
python3 -I ../../scripts/run_example.py
```

证明：干净草稿 assemble→validate 全绿（12 格逐字回锚、2 条冲突带归因）；
负向——坏 quote（虚构引文）、同字段不同值删归因条目、数值格缺口径，
三种坏样本都被 CAUGHT。真实案例流程：extract_text → 写 matrix.json →
matrix_check 修到绿 → assemble → validate。见 ../../USAGE.md。
