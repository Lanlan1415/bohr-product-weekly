# SUBMISSION — 检索覆盖率与遗漏分析（search-coverage，push85-v1）

> 说明：本文件只记录真实本地验证结果与可复跑命令。本包未提交 Harbor 平台评测，改进后的平台分数**未验证**；下文所有对比数字均为本机对原包（`p55-search-coverage-v2`）与本包在 **EXAMPLE ONLY 合成案例**上实际运行 CLI 的结果，不是组织方固定案例分数或白板对比。

## 1. 好任务：解决什么真实问题，为什么值得做

文献检索中，“返回很多条”不等于“关键文献都找到了”。研究者和系统综述作者真正需要的是：

1. **分母可信**：覆盖率的分子分母必须来自独立冻结的已知相关参考集（综述、指南、专家清单或 qrels），不能用检索命中结果反推分母；重复参考、撤稿、无全文/访问受限记录要被识别并妥善处理，不能悄悄从分母里抹掉。
2. **漏检可定位**：每一条未命中的已知文献，都能指认出是哪一次查询、哪个检索字段、哪个来源库、哪个时间窗、分页截断、术语同义词未覆盖，还是**组织方本地增量导入尚未完成**（organizer-local import state），并给出原文切片证据；同时区分“已证实事实”与“词面线索”，不把没找到当不相关。
3. **补检看真增量**：补充检索前后在同一参考集上对比，收益用新增覆盖的 `ref_id` 集合差衡量；能识别“只是换了同义词重跑、返回集没有新增却声称漏检下降”的补检空转，明确何时停止补检、残余遗漏如何解释。
4. **有限快照诚实交付**：在离线、组织方本地来源快照条件下，不伪造实时远程库覆盖、全球新颖性、未提供的全文内容或精确率（precision）；覆盖良好的检索要如实报告通过，不硬报缺陷。

本题材料为真实 Crossref/EuropePMC/publisher 响应、真实引用图和具体查询/参考/迭代/质量工作流，通用 Agent 容易在字段别名、响应信封、分页与导入状态、契约字段和证据可复核性上失手；本 Skill 把这些易错环节固化成可独立复算的一条命令工作流。

## 2. 好作品：方案怎么用、关键流程、输入输出和适用条件

### 2.1 最小调用（1 步主路径，1 步可选人工覆盖层）

评测环境标准命令（安装目录为 `/skills/weekly-skill`）：

```bash
python -B -X utf8 /skills/weekly-skill/scripts/coverage_cli.py \
  --case /input/case.json --out /app/output --work /app/work
```

- 无需 Agent 手写庞大 JSON：脚本自动读取 `case.json`、同目录 `task.md`（也支持 `--task-md`）、内联记录、`*_path` 路径、`materials` 条目与本地材料目录，直接读取文本型 PDF（保留页码与自动提取 DOI）、Crossref `message.items`、Europe PMC `resultList.result`、TREC `qrels`。
- 落盘顺序符合“Save honest partial deliverables early”：读完 `case.json` 立即原子写入诚实 partial `result.json` 与 `coverage_report.md`，随后完成分析再原子替换为最终完整结果。
- 可选第 2 步（非必做，最多一次）：Agent 人工核对后写一个小型 `/app/work/manual.json`（只含 `manual_adjudications` 与 `synonyms` 等字段），加 `--manual /app/work/manual.json` 重跑同一命令。引擎对人工裁决做目标候选存在性校验：指向不存在候选或缺 `candidate_id` 的裁决不执行，绝不凭空造候选。

### 2.2 输出物（`/app/output`）

- `result.json`：包含 `case_id` 与 `output_contract` 全部同名字段。键顺序顶部为 `case_id / status / 运行状态 / summary / arithmetic_recompute / coverage_metrics`，即使只读前若干 KB 也能拿到结论、四态检查项计数、四类发现计数与最严重发现。
  - `summary`：结论概述、覆盖状态（`complete_coverage` / `residual_omissions_present` / `identity_adjudication_pending`）、基线与补检后覆盖、边际增益、`checklist_counts`、`finding_type_counts`（事实错误 `fact_error` / 证据不足 `insufficient_evidence` / 规范问题 `norm_issue` / 建议 `suggestion`）、`severity_counts`、前 5 条最严重发现与状态语义说明。
  - `coverage_matrix`：逐参考作品行，含 `ref_id`、`covered`、`status`（`covered` / `missed` / `awaiting_adjudication`）、`baseline_status` 与 `baseline_miss_analysis`（基线未命中但后续追回的也有归因）、命中方法、`evidence`（原文精确偏移切片）、`miss_analysis.reasons`（按 `reason_code` 聚合、带 `category_zh` 与 `certainty`）、引用追踪上下文 `citation_context`。
  - `miss_classification` 与 `missed_references`：逐条覆盖所有未确认覆盖参考；`baseline_to_supplementary_transition` 给出基线未覆盖 → 追回 → 残余的互斥闭合账。
  - `supplementary_search`：补检前后同参考集指标、每轮 `newly_covered_ref_ids` 与 `marginal_gain`、`zero_gain_confirmed_in_local_pool`、声明补充查询贡献与未链接本地记录贡献分解、停止规则，以及 `targeted_supplementary_plan`（针对漏检原因的具体补检式/本地导入/分页/引文回溯方案 + 本地候选池布尔模拟验证结果，远程增益明确 `not_checked`）。
  - 中文三段键 `检索结果`、`证据记录`、`状态说明`（含 `运行状态/已完成/未完成/空结果/冲突/权限或接口异常/不确定性`）及英文可机读字段；`output_contract` 原样回显，`status` 不被 case 占位值冒充。
- 人类可读报告 `coverage_report.md`（同内容另存 `review_report.md`）与逐行可核对的 `coverage_matrix.jsonl`、`supplementary_search.json`、`search_protocol.json`、`miss_classification.json`、`reference_freeze.json`。所有输出文件只含工作成果，不含面向评审的话术。

### 2.3 适用条件与依赖

- **适用**：围绕给定参考集做“算覆盖—列漏检—做补检/本地导入对照—复核”的科研检索任务；支持内联 JSON、JSON/JSONL/CSV/XML/TXT 文件、Crossref/EuropePMC/PubMed 响应、qrels、引用图、本地增量导入状态（`import_state/imported/import_batches`）和文本层 PDF。
- **依赖**：核心只用 Python 3.9+ 标准库；离线、无 API Key 可用（已在禁用 socket 的条件下测试）。PDF 抽取按 `pymupdf/fitz → pypdf → pdftotext` 顺序惰性尝试（评测环境预装 `pdf-text-tool`/scientific-python 时可用）；扫描件无文本层或依赖缺失时记 `limits` 并标 `not_checked`，提示可用环境 OCR 工具先转文本再跑。
- **关键边界**：`absolute_coverage` 永远为 `null`（不臆测全球总体）；不做实时远程数据库覆盖、全球新颖性、正式系统综述纳排或全文质量裁决；`qrels` 与引用图只按声明的角色使用，绝不把参考集文件混进候选池自我命中。

## 3. 好效果：本地验证与原始方案对照（真实运行数字）

### 3.1 测试规模与全部通过情况

所有包测试均以 `python -B` 运行，测试产物写入系统临时目录，包目录无 `__pycache__`/`.pyc`：

| 套件 | 结果 | 覆盖内容 |
|---|---|---|
| `scripts/bench_coverage.py` | 8/8 通过 | 原包通用布尔检索与 CLI 基线回归（断言未改） |
| `scripts/bench_coverage_analysis.py` | 12/12 通过 | 原包专项召回/补检/证据切片/契约/幂等回归（断言未改） |
| `scripts/probe_coverage.py` | 15/15 通过 | 原包敌意输入、契约形态、退出码、人工裁决、冷路径字节一致（断言未改） |
| `scripts/bench_coverage_push85.py` | 33/33 通过 | 新增：干净零误报、断网运行、UK/EPMC 原生字段、qrels 两种形状、内联查询记录、补检不闭合修复、零新增确认 vs 未导出区分、四类发现、补检声明证伪、漏检切片核验、人工裁决防伪造、DOI 冲突、引用图、本地导入状态与批次推进、检查项映射与题面原词、契约优先级、PDF 页码切片、部分材料损坏降级、候选排序与 precision 边界、纯 DOI 文本参考清单、300×320 性能守卫 |
| `scripts/probe_coverage_push85.py` | 20/20 通过 | 新增：缺 case/坏编码/数组/超长路径退出码与报告落盘、畸形 query/参考/契约类型、深层错误 manual 类型、指向不存在候选的人工裁决不生效、空白无文本层 PDF 不伪造、内部异常无 traceback 且契约齐全、8 个输出文件字节级幂等、同目录旧 `out/` 不被当候选等 |

### 3.2 原包（p55-search-coverage-v2） vs 本包：同一批 EXAMPLE ONLY 合成案例本地对照

下表为在本机同一 Python 3.14 环境分别运行两包 `scripts/coverage_cli.py` 的真实结果（每个案例独立临时目录，均为虚构 DOI 的合成数据）：

| 场景（合成数据 EXAMPLE ONLY） | 原包实测 | 本包实测 | 改进点说明 |
|---|---|---|---|
| S1 良好覆盖：4 个唯一参考全命中（含 1 重复参考、撤稿与无全文记录保留），声明 4 个检查项 | `rc=3`，`status=review`；召回 1.0 却有 **4 条 medium 发现**（重复参考 `reference_records_skipped` + 3 个契约字段缺失）；无 `coverage_report.md` | `rc=0`，`status=clean`；召回 1.0（4/4），**实质发现 0 条**（仅 1 条 `info` 标签不全口径说明），检查项 **4/4 `pass`**，有 `coverage_report.md` | 重复合并不再当缺陷；契约常见字段有引擎值；检查项映射原词；良好覆盖零误报 |
| S2 TREC `qrels` 字典 `{qid:{doc_id:rel}}`（2 个相关作品、1 个 `rel=0` 干扰项） | 把 query ID 当成参考作品，分母 `total=1`、召回 `0.0`（错） | 分母 `total=2`（正确排除 `rel=0`）、召回 `1.0`（2/2） | qrels 分母与过滤修正，从候选池补全题录 |
| S3 有补检新增文档但无 `iterations` | `rc=4`，`status=blocked`，出现 high `coverage.arithmetic_mismatch`（而 `运行状态` 却是 `clean`），轮次收益 0 与总增益 1 自相矛盾 | `rc=0`，`status=clean`，召回 0.75、边际增益 `1`，轮次增益和 = 总增益，独立 `verify_coverage.py` 复核通过，`status`/`运行状态`/`状态说明` 一致 | 轮次增量按互斥集合差核算，未链接记录单列来源，杜绝伪 `blocked` |
| S4 候选只内联在 `queries[].results`（无顶层 `documents`） | `rc=5`，`status=undetermined`（`coverage.no_candidates`），无法出结果 | `rc=0`，正确载入查询内联题录并保留 `query_id` 出处，召回 `1.0`（2/2） | 支持查询内联记录与出处追踪 |
| S5 轮次包装 `{round, queries:[...]}` 迭代结构 | `rc=4` `blocked`（轮次包装被当空返回查询，基线/补检账不闭合） | `rc=0` `clean`（识别第 2 轮为补检，召回 0.75、增益 1、算术复核通过） | 轮次包装展开与轮次语义识别 |
| S6 植入多类漏检 + 补检声明 `claimed_marginal_gain=5` 实际为 0 + 待裁决项 | 无 `field_restriction_too_narrow`、`result_limit_or_pagination_cutoff`、`fact_error` 声明纠偏与四类发现；无报告文件 | 检出字段限制、分页截断、时间窗（已追回）、来源未检索、词面线索与待身份裁决；抓到 `fact_error`（声明 5 实际 0，high）；四类发现齐全（各 ≥1）；矩阵切片核验通过 | 可操作漏检分类更全、补检空转/夸大增益可证伪、证据可切片复核 |
| S7 本地增量导入状态：3 篇参考各对应 1 条本地记录，其中 2 条标 `pending / not_imported` | 把 3 篇全部判 `covered`、召回报成 **`1.0`**，未区分本地未导入暂存状态 | 当前已导入索引覆盖 **`1/3`（0.3333）**，2 篇归因 `record_not_imported_locally`（含暂存候选 ID），`staging_only_recoverable_count=2`，并给出完成本地导入后的对照召回 `1.0`（可复算） | 不把未入库暂存文件冒充已检索命中，归因落到组织方本地导入状态 |
| S8 候选 Crossref `reference` 数组引用了未命中的已知参考 | 漏检归因无引用链定位证据 | 在引用图汇总与漏检行给出 `missed_refs_with_inbound_citation_evidence=['m1']` 及精确 `reference` 数组下标定位，并生成引文回溯补检建议（远程收益 `not_checked`） | 利用真实保留的引用关系做定向补检归因 |
| S9 本地材料为真实文本层 PDF 候选 + 一个损坏 JSON 材料 | `rc=5` `undetermined`（不支持 `.pdf` 材料直接拒跑） | `rc=0` `clean`，PDF 抽取 DOI 并精确命中参考（召回 `1.0`），损坏 JSON 记入 `limits` 与 `权限或接口异常` 不影响整体分析 | PDF 自动抽取与单材料容错降级 |
| S10 声明检查项 `review_facets`（3 项）在良好覆盖案例上 | 无检查项覆盖矩阵（`checklist` 数为 0），且因契约缺字段判 `review` | `checklist_coverage` 3 项全部 `pass`，`text` 保留声明原词，`status=clean` | case 声明检查项成为一等公民 |

此外本地实测：在关闭 Python `socket.socket`（禁止联网）条件下运行，结果完全一致；相同输入在两个不同冷输出目录运行，`result.json`、`coverage_matrix.jsonl`、`coverage_report.md`、`supplementary_search.json` 等全部 8 个输出文件**逐字节相同**；300 参考 × 320 候选规模单次 `analyze` 实测 **1.55 s**（300/300 命中，低于测试守卫 20 s 上限）；1000 参考 × 2000 候选全 CLI 端到端实测 **11.56 s** 完成且因题名数字守卫零误配（1000/1000 真实命中）。模拟安装到 `skills/weekly-skill` 目录并在无关工作目录用 `python -I -B -X utf8` 运行退出码 0；脚本内设置 `sys.dont_write_bytecode = True`，即使不带 `-B` 运行也不会在包目录生成 `__pycache__`。

## 4. 异常处理与限制

- **诚实降级**：坏 JSON、非对象 case、参考集缺失、候选缺失、显式声明路径不存在均写出 `result.json` 与 `coverage_report.md` 并以对应非零退出码返回（见 `SKILL.md` 第 1 节退出码表），不输出 traceback。部分材料损坏/权限受限/远程 URL 未抓取则降级为 `limits` 和 `状态说明` 记录，继续完成可做的分析。
- **不删除原包能力**：原通用布尔检索 `scripts/search.py` 与 `scripts/search_cli.py` 原样保留并通过原 `bench_coverage.py` 8/8 回归；主路径为 `coverage_cli.py`。
- **复用与生态**：输入参考集模板（`reference_freeze.json`）、命中矩阵（`coverage_matrix.jsonl` 与 JSON 内矩阵）、漏检分类表（`miss_classification.json` 与固定 `reason_code` 词表）、补检记录与独立复算脚本 `scripts/verify_coverage.py` 均可直接迁移到新主题；方法依据与调研取舍见 `references/methodology.md`。
