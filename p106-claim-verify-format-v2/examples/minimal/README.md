# examples/minimal

2 份玩具源文 + 4 条论断（复合/部分支持/冲突/不充分各一）。
一键自检（包根或任意目录）：

```bash
python3 -I ../../scripts/run_example.py
```

证明：正向全链绿（assemble status=success，8 条子判断 quote 全逐字命中、
立场一致），且 6 个负向全部 CAUGHT——"不支持"写成 supported（立场违规）、
"部分支持"升格 supported、虚构 quote、复合论断漏拆、冲突来源写 supported、
输入论断整条遗漏。EXAMPLE ONLY。
