# examples/minimal

玩具出版商 XML + source-formulas.xml.txt（EQ-3/EQ-4）+ 2 条公式：1 条 restored
（完整变量表+复算链）+ 1 条 not_available（真实缺失分支）。
一键自检（包根或任意目录）：

```bash
python3 -I ../../scripts/run_example.py
```

证明：正向全链绿（审计 0 错误，restored 公式平衡、变量逐字回锚、复算在容差
内；not_available 诚实走 uncertainty，status=partial），且 5 个负向全部
CAUGHT——括号不平衡、变量定义 quote 虚构、复算数量级错误、无
--formulas-source 时声明 restored（不得反推）、source_id 假回指。
EXAMPLE ONLY。
