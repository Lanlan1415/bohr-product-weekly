# Submission — data-viz safe-v1

- 题目：`challenge-9562cc8d` 科研数据可视化。
- 基线：`p46-data-viz`（历史最佳 78.6667）。原包未修改。
- GitHub 链接见 `GITHUB_URL.txt`（主代理发布时统一填写并匿名核验）。

## 好任务

把真实数据表做成可编辑、可复跑、可逐元素核对的科研图件，并交付 PNG/PDF/SVG、图注、源行映射与审计结果。

## 好作品

本包只修一个已复现缺陷：`auto_spec` 将 `kind` 当作 encoding 通道，导致文档中的 `--auto --kind box` 命令必然失败。修复后 `kind` 只决定图型，其余显式通道覆盖保持不变；未知通道仍会被拒绝。

渲染器、字体、布局、审计严格度、状态/退出码、默认图组、SKILL.md、旧 bench 与旧示例均保持基线。没有引入自动统计、额外图、SQLite 或 caseflow 工作流。

## 好效果（本机实测）

- 原 `bench_chart.py` 29/29 通过，旧测试脚本字节未改。
- 新 `bench_auto_kind_safe.py` 6/6 通过：bar/box/line/scatter 的 kind 不进入 encoding，显式 x/y 覆盖保留，非法通道仍拒绝。
- 同输入原包/新包 A/B：均 exit 0、`clean`、0 findings，产物文件集合一致；此前失败的 auto box 现在能真实出图。
- 平台分数未验证；不承诺提分。
