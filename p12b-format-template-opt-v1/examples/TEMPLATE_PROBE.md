# EXAMPLE ONLY 合成模板证据

本目录只含合成 DOCX/TeX 模板烟测，不是官方案例、隐藏案例或预计算答案。

运行：

```bash
python -I examples/bench_template_probe.py
python -I scripts/template_probe.py --template /path/template.docx \
  --before /path/before.docx --after /path/after.docx --out /path/evidence.json
```

覆盖 9 项断言：DOCX 六项实测、TeX 六项源码实测、旧 apply 与契约不变、正文及九类
单元身份守恒、数量相等但表格身份替换可检出、正文数值变更可检出、CLI 确定性、目录
域缺失和页码域缺失如实报告。所有 DOCX/TeX 在临时目录生成并清理。

探针只记录证据，不改变 `formatfit.py` 的状态、退出码、规则、输入输出契约或历史回归。
TeX 最终导出格式、真实渲染、分页、字体嵌入和视觉检查不在源码探针能力内。
