# Submission — methods writing frozen safe-v1

- 题目：`product-arena-05-64faa4a2` 方法与实验章节写作。
- 基线：`p09-methods-writing-dec-fill-v2`，代码、SKILL.md、旧测试、示例与当前 ARM 布局全部原样冻结。历史最佳 59（多个历史 attempt）；本地没有可证明与最佳 attempt 字节一致的原始包。
- GitHub 链接见 `GITHUB_URL.txt`（主代理发布时统一填写并匿名核验）。

## 好任务

从真实配置、日志、代码与实验协议中提取方法要素，写成可执行、可复现的方法与实验章节；每个参数和步骤保留来源，缺口交由作者确认，不为段落顺畅补造数值。

## 好作品

本安全包不改变算法或运行路径。保留七步交付优先流程：读取 case → 定位证据 → 写真实章节 → 可选范围声明 → 提取与审计 → 修复章节而非证据 → 验证后交付。保留 `/app/work/methods.md`、`/app/output/result.json`、全部 `case_id`/`output_contract` 字段、诚实 partial、异常结构化降级，以及显式 skill manifest。

不恢复旧 `outputs/submission/SKILL.md` 布局，避免在内容之外再引入布局变量。

## 好效果（本机实测）

- `scripts/bench_methodflow.py` 19/19 通过。
- 冷启动主命令可生成章节与契约结果；缺失/畸形输入按既有结构化路径降级，不 traceback。
- 12 月 attempt 173902 为 `RuntimeError`、`scoreIsFinal=false`，不是有效零分；失败日志无堆栈，不能归因于本包代码。
- 平台复测分数未验证；提交前仍须实时确认题目开放。
