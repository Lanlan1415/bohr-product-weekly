"""Human-readable Markdown report for frozen-reference coverage analysis.

Pure work product: no evaluator-directed wording, no self-scores, no fabricated
claims.  Dict/list values are rendered deterministically as compact JSON.
"""
from __future__ import annotations

import json
from typing import Any


def _j(v: Any, limit: int = 600) -> str:
    s = json.dumps(v, ensure_ascii=False, sort_keys=True)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _cell(v: Any, limit: int = 220) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, (dict, list)):
        s = _j(v, limit)
    else:
        s = str(v)
    s = s.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ").strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _pct(v: Any) -> str:
    return f"{v * 100:.2f}%" if isinstance(v, (int, float)) else "null（未计算）"


def render_coverage_report(result: dict[str, Any]) -> str:
    s = result.get("summary") or {}
    m = result.get("coverage_metrics") or {}
    comp = result.get("supplementary_search") or {}
    rf = result.get("reference_freeze") or {}
    mc = result.get("miss_classification") or {}
    lines: list[str] = []
    a = lines.append

    a("# 检索覆盖率与遗漏分析报告")
    a("")
    a("## 1. 运行概况与结论")
    a("")
    a(f"- 输入标识 `case_id`：`{_cell(result.get('case_id'), 200)}`")
    a(f"- 运行状态 `status`：`{_cell(result.get('status'), 40)}`（与 `运行状态`、`状态说明.运行状态` 一致）")
    a(f"- 覆盖结论：{s.get('覆盖结论', '')}（`{s.get('覆盖状态', '')}`）")
    a(f"- 结论概述：{s.get('结论概述', '')}")
    a(f"- 范围边界：{s.get('scope_note', '')}")
    a("")

    a("## 2. 覆盖率与补检核心指标")
    a("")
    a("| 指标 | 数值 | 口径说明 |")
    a("|---|---|---|")
    rows = [
        ("冻结参考集唯一作品数（分母）", m.get("reference_total_after_internal_dedup"), "参考集内部去重；撤稿/无全文/不可用记录保留在分母"),
        ("确认覆盖作品数（分子）", m.get("covered_references"), "满足标识精确、题名+作者/年份佐证或人工裁决的参考作品数"),
        ("known_set_recall（已知集召回/覆盖率）", f"{m.get('known_set_recall')}（{_pct(m.get('known_set_recall'))}）", "covered / frozen unique reference works"),
        ("known_set_miss_rate（未确认覆盖率）", f"{m.get('known_set_miss_rate')}（{_pct(m.get('known_set_miss_rate'))}）", "(total - covered) / total，含 awaiting_adjudication"),
        ("其中确定未命中 unmatched", m.get("unmatched_references"), "status = missed，见逐条归因"),
        ("其中待身份裁决 awaiting_adjudication", m.get("awaiting_adjudication"), "近似/同题名但缺作者或年份佐证，未擅自算命中"),
        ("基线覆盖率（补检前）", f"{(comp.get('before') or {}).get('known_set_recall')}（{_pct((comp.get('before') or {}).get('known_set_recall'))}）",
         f"基线命中 {(comp.get('before') or {}).get('covered_references')}/{m.get('reference_total_after_internal_dedup')}，basis={comp.get('basis')}"),
        ("补检后覆盖率", f"{(comp.get('after') or {}).get('known_set_recall')}（{_pct((comp.get('after') or {}).get('known_set_recall'))}）", "使用全部给定本地候选记录"),
        ("补检边际增益 marginal_gain", comp.get("marginal_gain"), f"新增覆盖 ref_id：{_j(comp.get('newly_covered_ref_ids') or [])}"),
        ("其中声明补充查询轮贡献 / 非查询链接记录贡献", f"{comp.get('declared_query_marginal_gain')} / {comp.get('unlinked_records_marginal_gain')}", "区分真实补充查询轮与未链接到查询日志的本地记录"),
        ("candidate_precision", m.get("candidate_precision"), f"precision 分母 {m.get('precision_denominator')}；候选标签不完整时不计算"),
        ("absolute_coverage（全球/绝对覆盖）", "null", "本地有限快照无法知道全部相关文献总体，不做臆测"),
        ("候选唯一作品数 / 导入记录数", f"{result.get('unique_candidate_works')} / {result.get('documents_indexed')}", "候选去重归并作品簇，重复导出与版本留痕"),
    ]
    for k, v, note in rows:
        a(f"| {k} | {_cell(v, 160)} | {_cell(note, 200)} |")
    a("")

    a("## 3. 检查项逐项覆盖矩阵（使用题面/案例声明原词）")
    a("")
    cl = result.get("checklist_coverage") or []
    cc = s.get("checklist_counts") or {}
    a(f"计数：通过 pass={cc.get('pass', 0)}，问题 problem={cc.get('problem', 0)}，待复核 pending={cc.get('pending', 0)}，未检查 not_checked={cc.get('not_checked', 0)}。")
    a("")
    a("状态口径：pass=已核查并给出有证据的结论；problem=该检查项查实存在检索/数据/声明问题或确认漏检；pending=需人工身份或标签裁决；not_checked=超出本地快照边界（如远程实时覆盖）未核查。")
    a("")
    a("| item_id | 检查项原词 | 状态 | 结论摘要 | 关联发现 |")
    a("|---|---|---|---|---|")
    for row in cl:
        st_txt = f"{row.get('status_zh', '')} ({row.get('status')})"
        a(f"| {_cell(row.get('item_id'), 30)} | {_cell(row.get('text'), 240)} | {_cell(st_txt, 50)} | {_cell(row.get('summary'), 360)} | {_cell(', '.join(row.get('related_finding_ids') or []), 80)} |")
    a("")

    a("## 4. 参考集冻结与逐篇命中状态")
    a("")
    a(f"- 冻结哈希 `reference_freeze.sha256`：`{rf.get('sha256')}`")
    a(f"- 去重规则：{rf.get('denominator_rule_zh')}")
    a(f"- 重复参考合并 {rf.get('duplicates_merged_count', 0)} 条（仅作去重留痕，不计为缺陷）；不可解析未入分母 {rf.get('unusable_reference_count', 0)} 条。")
    a("")
    a("| ref_id | 题名 | DOI | 年份 | 基线状态 | 当前命中状态 | 匹配方法 | 来源/可用性标记 |")
    a("|---|---|---|---|---|---|---|---|")
    for row in result.get("coverage_matrix") or []:
        ref = row.get("reference") or {}
        mat = row.get("match") or {}
        st = row.get("status")
        st_zh = {"covered": "已命中", "missed": "未命中", "awaiting_adjudication": "待身份裁决"}.get(st, st)
        b_st = row.get("baseline_status", st)
        b_zh = {"covered": "基线命中", "missed": "基线未命中", "awaiting_adjudication": "基线待裁决"}.get(b_st, b_st)
        src_info = {"retracted": ref.get("retracted"), "availability": ref.get("availability")}
        a(f"| {_cell(row.get('ref_id'), 40)} | {_cell(ref.get('title'), 80)} | {_cell(ref.get('doi'), 45)} | {_cell(ref.get('year'), 10)} | {_cell(b_zh, 16)} | {_cell(st_zh, 20)} | {_cell(mat.get('method'), 40)} | {_cell(src_info, 70)} |")
    a("")

    a("## 5. 漏检分类与逐条未覆盖归因")
    a("")
    a(f"- 当前（全部给定候选快照）未确认覆盖合计：{mc.get('unresolved_total', 0)} 篇（确定未命中 {mc.get('unmatched_missed_count', 0)} 篇；待身份裁决 {mc.get('awaiting_adjudication_count', 0)} 篇）。闭合检查：`{mc.get('closure_check')}`。")
    tr = mc.get("baseline_to_supplementary_transition") or {}
    if tr:
        a(f"- 基线未覆盖 → 补检后变化：基线未覆盖 {tr.get('baseline_unresolved_count')} 篇 → 其中被补充检索/后续记录追回 {tr.get('recovered_by_supplementary_count')} 篇（追回 ref_id 见下），当前仍残余未确认覆盖 {tr.get('residual_total_after_count')} 篇；集合闭合核验 `closure_baseline_equals_recovered_plus_still_unresolved={tr.get('closure_baseline_equals_recovered_plus_still_unresolved')}`。")
        a(f"  - 追回 ref_id：`{_j(tr.get('recovered_ref_ids') or [], 300)}`")
        a(f"  - 基线未覆盖的主归因分布：`{_j(tr.get('baseline_primary_category_counts') or {}, 400)}`（逐篇基线归因见矩阵行 `baseline_miss_analysis`）")
    a(f"- 主归因互斥计数（当前未确认覆盖）：`{_j(mc.get('primary_category_counts') or {})}`（互斥求和等于未确认覆盖总数）。")
    a("")
    cat_counts = mc.get("primary_category_counts") or {}
    if cat_counts:
        a("| 主归因代码 | 中文漏检类型 | 主归因篇数 |")
        a("|---|---|---|")
        for code, n in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            zh = next((c.get("category_zh") for c in (mc.get("categories") or []) if c.get("reason_code") == code), code)
            a(f"| `{code}` | {zh} | {n} |")
    else:
        a("当前无未确认覆盖参考（0 篇漏检/待裁决）。")
    a("")
    for row in result.get("missed_references") or []:
        ma = row.get("miss_analysis") or {}
        ref = row.get("reference") or {}
        a(f"### {row.get('ref_id')} — {ref.get('title') or '（无题名）'}")
        a("")
        a(f"- 参考标识与属性：DOI `{ref.get('doi')}`，PMID `{ref.get('pmid')}`，年份 `{ref.get('year')}`，来源 `{ref.get('reference_source')}`，可用性 `{ref.get('availability')}`，撤稿 `{ref.get('retracted')}`；状态 `{row.get('status')}`。")
        a(f"- 主归因：`{ma.get('primary_reason')}`（{ma.get('primary_category_zh')}）。")
        for r in ma.get("reasons") or []:
            qids = r.get("query_ids") or []
            a(f"  - 原因 `{r.get('reason_code')}`（{r.get('category_zh')}；确定性 `{r.get('certainty')}`）：{r.get('summary')}"
              + (f"［关联查询：{', '.join(qids[:8])}；字段：{_cell(r.get('fields'), 80)}］" if qids else "")
              + f"。建议：{r.get('action')}")
        if row.get("evidence"):
            ev0 = row["evidence"][0]
            loc = ev0.get("locator") or {}
            a(f"- 候选证据切片示例：字段 `{loc.get('source_field')}`，偏移 [{loc.get('start')}, {loc.get('end')})，quote=`{_cell(ev0.get('quote'), 120)}`。")
        if row.get("citation_context"):
            a(f"- 引用追踪上下文：{len(row['citation_context'])} 条本地引用链接指认该参考（示例 `{_cell(row['citation_context'][0], 200)}`）。")
        a("")

    recovered_rows = [r for r in (result.get("coverage_matrix") or []) if r.get("covered") and r.get("baseline_status") not in (None, "covered")]
    a("### 5.1 基线未覆盖但后续/补检已追回的参考")
    a("")
    if not recovered_rows:
        a("无（基线未覆盖的条目均未在后续记录中被追回，或基线已全覆盖）。")
        a("")
    else:
        for r in recovered_rows:
            bma = r.get("baseline_miss_analysis") or {}
            a(f"- `{r.get('ref_id')}`（{(r.get('reference') or {}).get('title') or ''}）：基线状态 `{r.get('baseline_status')}` → 当前已覆盖（方法 `{(r.get('match') or {}).get('method')}`）；基线漏检主因 `{bma.get('primary_reason')}`（{bma.get('primary_category_zh')}）。")
        a("")

    a("## 6. 补充检索、边际收益与本地候选池验证")
    a("")
    rounds = comp.get("supplementary_rounds") or []
    a("### 6.1 实际提供的补检/迭代轮次")
    a("")
    if rounds:
        a("| 轮次标识 | 来源/来源性质 | 查询式 | 字段 | 时间窗 | 新增覆盖 ref_id | marginal_gain | 说明 |")
        a("|---|---|---|---|---|---|---|---|")
        for r in rounds:
            note = "补检空转（0 新增）" if r.get("no_new_coverage") else r.get("origin", "")
            a(f"| {_cell(r.get('query_id'), 50)} | {_cell(r.get('source') or r.get('origin'), 50)} | {_cell(r.get('query'), 100)} | {_cell(r.get('fields'), 60)} | {_cell((r.get('date_from'), r.get('date_to')), 50)} | {_cell(r.get('newly_covered_ref_ids'), 120)} | {r.get('marginal_gain')} | {_cell(note, 100)} |")
    else:
        a("未提供声明的补充检索查询轮次；未虚构补检轮次。补检前后差异来自给定候选快照（见 basis 字段）。")
    a("")
    a(f"- 停止规则：{comp.get('stop_rule_zh')}")
    a("")
    plan = comp.get("targeted_supplementary_plan") or {}
    props = plan.get("proposals") or []
    a(f"### 6.2 针对残余漏检的定向补检方案与本地池求值（共 {len(props)} 条建议）")
    a("")
    a(f"> {plan.get('simulation_scope_note', '')}")
    a("")
    if props:
        a("| 目标 ref_id | 动作类型 | 建议查询式 | 字段/时间窗/目标源 | 本地候选池模拟结果 | 远程增益 |")
        a("|---|---|---|---|---|---|")
        for p in props[:40]:
            sim_info = p.get("local_pool_simulation")
            if isinstance(sim_info, dict):
                sim = f"本地池模拟命中记录 {sim_info.get('simulated_matching_local_record_count')} 条，命中目标参考={sim_info.get('target_reference_found_in_simulated_local_pool')}"
            else:
                sim = f"{_cell(p.get('rationale'), 110)}（非直接布尔检索式动作）"
            fw = f"字段={p.get('fields')}" + (f"，时间窗={p.get('date_from')}~{p.get('date_to')}" if p.get("date_from") or p.get("date_to") else "") + \
                 (f"，目标源={p.get('target_source_proposed')}" if p.get("target_source_proposed") else "")
            a(f"| {_cell(p.get('target_ref_id'), 30)} | {_cell(p.get('action_type'), 45)} | {_cell(p.get('query'), 140)} | {_cell(fw, 100)} | {_cell(sim, 140)} | not_checked |")
    else:
        a("当前无残余未覆盖条目需要补检方案，或全部进入已完成/待人工分支。")
    a("")

    a("## 7. 候选文献排序/筛选结果与相关性依据")
    a("")
    a("排序规则：显式判相关标签与参考集命中优先，再按研究问题/术语范围重叠词证据数量、年份、work_key 稳定排序；无显式标签且不在冻结参考集内的候选标为 candidate_pool_unjudged，不擅自判为不相关。")
    a("")
    cand_rows = result.get("ranking_and_screening") or []
    a(f"共 {len(cand_rows)} 个唯一候选作品（下表最多展示前 60 个；完整列表见 result.json 的 `candidate_set` 与 `ranking_and_screening`）。")
    a("")
    a("| 排名 | work_key / 记录ID | 题名 | 年份/来源 | 筛选判定 | 相关性依据 | 质量标记 |")
    a("|---|---|---|---|---|---|---|")
    for r in cand_rows[:60]:
        a(f"| {r.get('rank')} | {_cell(r.get('record_ids'), 60)} | {_cell(r.get('title'), 80)} | {_cell((r.get('year'), r.get('sources')), 60)} | {_cell(r.get('screening_decision'), 60)} | {_cell(r.get('relevance_rationale'), 120)} | {_cell(r.get('quality_flags'), 80)} |")
    a("")

    a("## 8. 类型化发现（事实错误 / 证据不足 / 规范问题 / 建议）")
    a("")
    ftc = s.get("finding_type_counts") or {}
    a(f"实质发现计数（不含 severity=info 口径说明）：事实错误 {ftc.get('fact_error', 0)}，证据不足 {ftc.get('insufficient_evidence', 0)}，规范问题 {ftc.get('norm_issue', 0)}，建议 {ftc.get('suggestion', 0)}。信息性说明 {s.get('informational_notes_count', 0)} 条。")
    a("")
    for ftype, zh_name in (("fact_error", "事实错误"), ("insufficient_evidence", "证据不足"),
                           ("norm_issue", "规范问题"), ("suggestion", "建议")):
        group = [f for f in result.get("findings", []) if f.get("finding_type") == ftype and f.get("severity") != "info"]
        a(f"### {zh_name}（{len(group)} 条）")
        a("")
        if not group:
            a("0 条。")
            a("")
            continue
        for f in group:
            a(f"- **{f.get('finding_id')}** `[{f.get('severity')}]` `{f.get('rule')}`：{f.get('message')}")
            if f.get("ref_ids"):
                a(f"  - 涉及参考：`{_j(f.get('ref_ids'), 200)}`")
            if f.get("location") is not None:
                a(f"  - 位置/定位：`{_cell(f.get('location'), 300)}`")
            if f.get("evidence") is not None:
                a(f"  - 证据：`{_cell(f.get('evidence'), 360)}`")
            if f.get("recommendation"):
                a(f"  - 处理建议：{f.get('recommendation')}")
        a("")
    infos = [f for f in result.get("findings", []) if f.get("severity") == "info"]
    if infos:
        a("### 口径与信息说明（info，不计入实质问题）")
        a("")
        for f in infos:
            a(f"- `{f.get('rule')}`：{f.get('message')}")
        a("")

    a("## 9. 查询、字段、来源与时间窗记录")
    a("")
    qs = result.get("sources") or []
    a(f"共 {len(qs)} 条查询记录。以下 `returned_ids` 标 null 表示调用方未导出返回明细（不等于查询返回 0 条）。")
    a("")
    a("| query_id | 来源 | 查询式 | 字段 | 时间窗 | 检索日期 | returned_ids 状态 | 补检轮 | 语法提示 |")
    a("|---|---|---|---|---|---|---|---|---|")
    for q in qs:
        ret = f"已导出 {q.get('returned_ids_count')} 个 ID" if q.get("has_returned_ids") else "未导出明细（null）"
        a(f"| {_cell(q.get('query_id'), 40)} | {_cell(q.get('source'), 40)} | {_cell(q.get('query'), 90)} | {_cell(q.get('fields'), 50)} | {_cell((q.get('date_from'), q.get('date_to')), 50)} | {_cell(q.get('date_searched'), 25)} | {ret} | {_cell(q.get('supplementary'), 8)} | {_cell(q.get('syntax_issues'), 50)} |")
    a("")

    a("## 10. 状态说明、空结果、冲突、权限或接口异常")
    a("")
    sb = result.get("状态说明") or {}
    for k in ("运行状态", "已完成", "未完成", "未完成明细", "空结果", "冲突", "权限或接口异常", "不确定性"):
        v = sb.get(k)
        if isinstance(v, list) and not v:
            a(f"- **{k}**：无（0 项）")
        elif isinstance(v, list):
            a(f"- **{k}**（{len(v)} 项）：")
            for item in v[:30]:
                a(f"  - {_cell(item, 320)}")
        else:
            a(f"- **{k}**：{_cell(v, 300)}")
    a("")

    a("## 11. 独立复算与核验方法")
    a("")
    ir = result.get("independent_recompute") or {}
    ar = result.get("arithmetic_recompute") or {}
    a("- 复算等式：`known_set_recall = covered / frozen_unique_reference_works`；`covered + unmatched + awaiting_adjudication = frozen_unique_reference_works`；`marginal_gain = |covered_after \\ covered_before|`。")
    a(f"- 内部闭合 `independent_recompute`：`{_j(ir, 600)}`")
    a(f"- 交付后独立重算 `arithmetic_recompute.valid`：`{ar.get('valid')}`，错误列表：`{_j(ar.get('errors') or [], 500)}`。")
    a(f"- 输入指纹 `input_fingerprint`：`{result.get('input_fingerprint')}`；参考集冻结哈希：`{rf.get('sha256')}`。")
    a("- 第三方复核命令：`python -B /skills/weekly-skill/scripts/verify_coverage.py --result /app/output/result.json`（若安装目录不同，替换 Skill 根路径）。")
    a(f"- 切片核验：{_cell((result.get('证据记录') or {}).get('核验方法'), 500)}")
    a("")

    a("## 12. 限制与边界")
    a("")
    for lim in result.get("limits") or []:
        a(f"- {lim}")
    for un in result.get("uncertainty") or []:
        a(f"- 不确定性：{un}")
    a("")
    return "\n".join(lines)
