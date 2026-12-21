"""Direct statistical analyses with assumptions, effects, intervals and corrections.

All values are calculated from the supplied rows. Undefined quantities remain
null with an explicit reason. The module is stdlib-only; Student/F probabilities
come from statsinterp's independently anchored incomplete-beta implementation.
"""
from __future__ import annotations

import itertools
import math
from collections import Counter
from functools import lru_cache

import statsinterp as S

ALPHA = 0.05
Z975 = 1.959963984540054


def _finite_values(rows, column):
    out = []
    for value in S.column_values(rows, column):
        if math.isfinite(value):
            out.append(float(value))
    return out


def _quantile(values, p):
    values = sorted(values)
    if not values:
        return None
    idx = (len(values) - 1) * p
    lo = int(math.floor(idx))
    hi = min(lo + 1, len(values) - 1)
    frac = idx - lo
    return values[lo] * (1 - frac) + values[hi] * frac


def _describe(values, total_rows=None):
    n = len(values)
    rec = {"n": n, "n_excluded": None if total_rows is None else total_rows - n,
           "mean": None, "sd": None, "median": _quantile(values, 0.5),
           "q1": _quantile(values, 0.25), "q3": _quantile(values, 0.75),
           "min": min(values) if values else None, "max": max(values) if values else None}
    if values:
        rec["mean"] = sum(values) / n
        variance = S._variance(values)
        rec["sd"] = math.sqrt(variance) if variance is not None else None
        rec.update(S._moments(values))
    return rec


def jarque_bera(values):
    """Asymptotic JB normality diagnostic; not a proof of normality."""
    n = len(values)
    if n < 8 or S._variance(values) in (None, 0):
        return {"statistic": None, "df": 2, "p": None, "status": "undetermined",
                "reason": "JB requires n>=8 and non-zero variance; normality is not established"}
    moments = S._moments(values)
    jb = n / 6.0 * (moments["skew"] ** 2 + moments["excess_kurtosis"] ** 2 / 4.0)
    return {"statistic": jb, "df": 2, "p": math.exp(-jb / 2.0),
            "status": "computed", "method": "Jarque-Bera asymptotic chi-square(df=2)",
            "caution": "failure to reject does not prove normality"}


def _anova(groups):
    usable = {str(k): v for k, v in groups.items() if len(v) >= 1}
    k, n = len(usable), sum(len(v) for v in usable.values())
    if k < 2 or n <= k:
        return None
    grand = sum(x for v in usable.values() for x in v) / n
    ssb = sum(len(v) * (sum(v) / len(v) - grand) ** 2 for v in usable.values())
    ssw = sum((x - sum(v) / len(v)) ** 2 for v in usable.values() for x in v)
    if ssw <= 0 or not math.isfinite(ssw):
        return None
    msw = ssw / (n - k)
    f = (ssb / (k - 1)) / msw
    sst = ssb + ssw
    eta = ssb / sst if sst > 0 else None
    omega = (ssb - (k - 1) * msw) / (sst + msw) if sst + msw > 0 else None
    return {"F": f, "df1": k - 1, "df2": n - k, "p": S.f_sf(f, k - 1, n - k),
            "eta_squared": eta, "omega_squared": omega,
            "cohen_f": math.sqrt(eta / (1 - eta)) if eta is not None and 0 <= eta < 1 else None,
            "n": n, "k_groups": k, "ss_between": ssb, "ss_within": ssw}


def brown_forsythe(groups):
    """Brown-Forsythe/Levene-centred-at-median variance diagnostic."""
    deviations = {}
    for name, values in groups.items():
        if len(values) < 2:
            return {"F": None, "p": None, "status": "undetermined",
                    "reason": "each group needs at least two values"}
        median = _quantile(values, 0.5)
        deviations[name] = [abs(x - median) for x in values]
    result = _anova(deviations)
    if result is None:
        return {"F": None, "p": None, "status": "undetermined",
                "reason": "absolute deviations have zero residual variance"}
    return {"F": result["F"], "df1": result["df1"], "df2": result["df2"],
            "p": result["p"], "status": "computed",
            "method": "Brown-Forsythe (one-way ANOVA of absolute deviations from group medians)",
            "caution": "Welch does not require equal variances; classical ANOVA does"}


def _ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    pos = 0
    while pos < len(order):
        end = pos + 1
        while end < len(order) and values[order[end]] == values[order[pos]]:
            end += 1
        rank = (pos + 1 + end) / 2.0
        for j in order[pos:end]:
            ranks[j] = rank
        pos = end
    return ranks


def _normal_two_sided(z):
    return min(1.0, math.erfc(abs(z) / math.sqrt(2.0)))


def _mann_whitney_exact(n1, n2, observed):
    @lru_cache(maxsize=None)
    def count(a, b, u):
        if u < 0 or u > a * b:
            return 0
        if a == 0 or b == 0:
            return 1 if u == 0 else 0
        return count(a - 1, b, u - b) + count(a, b - 1, u)
    total = math.comb(n1 + n2, n1)
    u = int(round(observed))
    lower = sum(count(n1, n2, j) for j in range(u + 1)) / total
    upper = sum(count(n1, n2, j) for j in range(u, n1 * n2 + 1)) / total
    return min(1.0, 2.0 * min(lower, upper))


def mann_whitney(a, b):
    """Independent rank test, positive effect means b tends to exceed a."""
    na, nb = len(a), len(b)
    if na < 1 or nb < 1:
        return None
    combined = a + b
    ranks = _ranks(combined)
    rank_b = sum(ranks[na:])
    u_b = rank_b - nb * (nb + 1) / 2.0
    effect = 2.0 * u_b / (na * nb) - 1.0
    counts = Counter(combined)
    tied = any(v > 1 for v in counts.values())
    if not tied and na * nb <= 100 and max(na, nb) <= 50:
        p = _mann_whitney_exact(na, nb, u_b)
        method = "exact conditional U distribution (no ties)"
        z = None
    else:
        n = na + nb
        tie_sum = sum(t ** 3 - t for t in counts.values())
        variance = na * nb / 12.0 * ((n + 1) - tie_sum / (n * (n - 1)))
        if variance <= 0:
            return {"test": "mann_whitney", "status": "undetermined", "U": u_b,
                    "p": None, "rank_biserial": effect,
                    "reason": "all values are tied; rank-test variance is zero"}
        delta = u_b - na * nb / 2.0
        z = (delta - math.copysign(0.5, delta)) / math.sqrt(variance) if delta else 0.0
        p = _normal_two_sided(z)
        method = "normal approximation with tie and continuity correction"
    return {"test": "mann_whitney", "status": "computed", "U": u_b, "z": z,
            "p": p, "p_method": method, "rank_biserial": effect,
            "effect_orientation": "positive means group_b tends to exceed group_a",
            "ci95": {"low": None, "high": None, "status": "undetermined",
                     "reason": "no distribution-free mean-difference CI is claimed for a rank test"}}


def _welch(a, b, alpha=ALPHA):
    result = S.welch_test(a, b)
    if result is None:
        return None
    na, nb = len(a), len(b)
    va, vb = S._variance(a), S._variance(b)
    diff = sum(b) / nb - sum(a) / na
    se = math.sqrt(va / na + vb / nb)
    critical = S.t_two_sided_critical(alpha, result["df"])
    d = S.cohens_d(a, b)
    correction = 1 - 3 / (4 * (na + nb) - 9)
    result.update({"test": "welch", "status": "computed", "mean_difference": diff,
                   "difference_orientation": "group_b minus group_a",
                   "ci95": {"low": diff - critical * se, "high": diff + critical * se,
                            "confidence": 1 - alpha, "alpha": alpha, "parameter": "difference of means"},
                   "cohen_d": d, "hedges_g": d * correction if d is not None else None})
    return result


def _gammainc_q(a, x):
    """Regularised upper incomplete gamma Q(a,x), Numerical Recipes method."""
    if x < 0 or a <= 0:
        return None
    if x == 0:
        return 1.0
    gln = math.lgamma(a)
    if x < a + 1.0:
        term, total = 1.0 / a, 1.0 / a
        for n in range(1, 1000):
            term *= x / (a + n)
            total += term
            if abs(term) <= abs(total) * 3e-15:
                break
        return max(0.0, min(1.0, 1.0 - total * math.exp(-x + a * math.log(x) - gln)))
    b, c = x + 1.0 - a, 1e300
    d, h = 1.0 / b, 1.0 / b
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-300:
            d = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-15:
            break
    return max(0.0, min(1.0, math.exp(-x + a * math.log(x) - gln) * h))


def chi_square_sf(x, df):
    if not isinstance(df, int) or df < 1 or x < 0 or not math.isfinite(x):
        return None
    return _gammainc_q(df / 2.0, x / 2.0)


def _kruskal(groups):
    names = list(groups)
    n = sum(len(groups[g]) for g in names)
    k = len(names)
    if k < 3 or any(len(groups[g]) < 1 for g in names):
        return None
    all_values = [x for g in names for x in groups[g]]
    ranks = _ranks(all_values)
    rank_sums, start = {}, 0
    for g in names:
        rank_sums[g] = sum(ranks[start:start + len(groups[g])])
        start += len(groups[g])
    h = 12.0 / (n * (n + 1)) * sum(rank_sums[g] ** 2 / len(groups[g]) for g in names) - 3 * (n + 1)
    counts = Counter(all_values)
    correction = 1.0 - sum(t ** 3 - t for t in counts.values()) / (n ** 3 - n)
    if correction <= 0:
        return {"test": "kruskal_wallis", "status": "undetermined", "H": None, "p": None,
                "reason": "all values tied; tie correction is zero"}
    h /= correction
    return {"test": "kruskal_wallis", "status": "computed", "H": h, "df": k - 1,
            "p": chi_square_sf(h, k - 1), "epsilon_squared": (h - k + 1) / (n - k),
            "tie_correction": correction, "n": n, "k_groups": k,
            "ci95": {"low": None, "high": None, "status": "undetermined",
                     "reason": "an omnibus rank test has no single mean-difference CI"}}


def _paired(rows, metric, group_col, group_a, group_b, pair_col, requested, alpha):
    if not pair_col:
        return {"status": "undetermined", "test": None,
                "reason": "paired design requires pair_id; treating paired rows as independent is forbidden"}
    pairs = {}
    for i, row in enumerate(rows):
        if str(row.get(group_col, "")).strip() not in (str(group_a), str(group_b)):
            continue
        key = str(row.get(pair_col, "")).strip()
        if key:
            pairs.setdefault(key, []).append((i, row))
    diffs, excluded = [], []
    for key, entries in pairs.items():
        arows = [r for _, r in entries if str(r.get(group_col, "")).strip() == str(group_a)]
        brows = [r for _, r in entries if str(r.get(group_col, "")).strip() == str(group_b)]
        va, vb = _finite_values(arows, metric), _finite_values(brows, metric)
        if len(arows) != 1 or len(brows) != 1 or len(va) != 1 or len(vb) != 1:
            excluded.append(key)
            continue
        diffs.append(vb[0] - va[0])
    base = {"design": "paired", "pair_id": pair_col, "n_pairs": len(diffs),
            "excluded_pair_ids": sorted(excluded), "differences": _describe(diffs),
            "assumptions": {"differences_normality": jarque_bera(diffs)}}
    if len(diffs) < 2:
        return {**base, "status": "undetermined", "test": None, "p": None,
                "reason": "fewer than two complete pairs"}
    normality = base["assumptions"]["differences_normality"]
    test = requested
    if test == "auto":
        test = "wilcoxon" if len(diffs) < 8 or (normality.get("p") is not None and normality["p"] < alpha) else "paired_t"
    base["test"] = test
    if test == "paired_t":
        mean = sum(diffs) / len(diffs)
        sd = math.sqrt(S._variance(diffs))
        if sd <= 0:
            return {**base, "status": "undetermined", "p": None,
                    "reason": "paired differences have zero variance; t is undefined"}
        df = len(diffs) - 1
        se = sd / math.sqrt(len(diffs))
        t = mean / se
        p = S.t_two_sided_p(t, df)
        critical = S.t_two_sided_critical(alpha, df)
        return {**base, "status": "computed", "t": t, "df": df, "p": p,
                "mean_difference": mean, "cohen_dz": mean / sd,
                "ci95": {"low": mean - critical * se, "high": mean + critical * se,
                         "confidence": 1 - alpha, "alpha": alpha,
                         "parameter": "mean paired difference (b-a)"}}
    if test != "wilcoxon":
        return {**base, "status": "undetermined", "p": None,
                "reason": "paired design supports paired_t, wilcoxon or auto"}
    nonzero = [d for d in diffs if d != 0]
    base["n_zero_differences"] = len(diffs) - len(nonzero)
    base["n_ranked_pairs"] = len(nonzero)
    if not nonzero:
        return {**base, "status": "undetermined", "p": None,
                "reason": "all paired differences are zero"}
    absvals = [abs(d) for d in nonzero]
    ranks = _ranks(absvals)
    wplus = sum(r for r, d in zip(ranks, nonzero) if d > 0)
    wminus = sum(r for r, d in zip(ranks, nonzero) if d < 0)
    total = sum(ranks)
    tied = len(set(absvals)) != len(absvals)
    if not tied and len(nonzero) <= 25:
        distribution = [1] + [0] * int(total)
        for rank in range(1, len(nonzero) + 1):
            for value in range(int(total), rank - 1, -1):
                distribution[value] += distribution[value - rank]
        count = sum(distribution)
        w = int(round(wplus))
        lower = sum(distribution[:w + 1]) / count
        upper = sum(distribution[w:]) / count
        p = min(1.0, 2 * min(lower, upper))
        method, z = "exact signed-rank distribution (no ties, zeros removed)", None
    else:
        variance = sum(r * r for r in ranks) / 4.0
        if variance <= 0:
            return {**base, "status": "undetermined", "p": None,
                    "reason": "signed-rank variance is zero"}
        delta = wplus - total / 2.0
        z = (delta - math.copysign(0.5, delta)) / math.sqrt(variance) if delta else 0.0
        p, method = _normal_two_sided(z), "normal approximation with tie/continuity correction"
    return {**base, "status": "computed", "W_plus": wplus, "W_minus": wminus, "z": z,
            "p": p, "p_method": method, "matched_rank_biserial": (wplus - wminus) / total,
            "ci95": {"low": None, "high": None, "status": "undetermined",
                     "reason": "no unrequested Walsh/Hodges-Lehmann interval is invented"}}


def adjust_pvalues(pvalues, method="holm", alpha=ALPHA):
    """Statsmodels-style adjusted p values and reject decisions in input order."""
    method = str(method or "holm").lower()
    aliases = {"bonf": "bonferroni", "holm-bonferroni": "holm", "bh": "fdr_bh",
               "fdr": "fdr_bh", "none": "none", "unadjusted": "none"}
    method = aliases.get(method, method)
    if method not in ("bonferroni", "holm", "fdr_bh", "none"):
        raise ValueError("correction must be bonferroni, holm, fdr_bh or none")
    if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not 0 < alpha < 1:
        raise ValueError("alpha must be numeric and between zero and one")
    if any(isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1
           for p in pvalues):
        raise ValueError("every p value must be finite and in [0,1]")
    m = len(pvalues)
    if not m:
        return []
    adjusted = [None] * m
    if method == "none":
        adjusted = list(pvalues)
    elif method == "bonferroni":
        adjusted = [min(1.0, p * m) for p in pvalues]
    elif method == "holm":
        running = 0.0
        for rank, (p, index) in enumerate(sorted((p, i) for i, p in enumerate(pvalues))):
            running = max(running, (m - rank) * p)
            adjusted[index] = min(1.0, running)
    else:
        running = 1.0
        ordered = sorted((p, i) for i, p in enumerate(pvalues))
        for rank in range(m, 0, -1):
            p, index = ordered[rank - 1]
            running = min(running, p * m / rank)
            adjusted[index] = min(1.0, running)
    return [{"index": i, "p_raw": p, "p_adjusted": adjusted[i],
             "reject": adjusted[i] <= alpha, "method": method, "alpha": alpha, "m": m}
            for i, p in enumerate(pvalues)]


def _power_limit(n_values):
    return {"status": "undetermined", "observed_n": n_values,
            "post_hoc_power_computed": False,
            "reason": "prospective effect size, target power, allocation and design assumptions were not supplied",
            "interpretation": "p>=alpha does not establish equivalence; observed post-hoc power adds no independent evidence",
            "scope": "sample-size planning is outside this task; report the usable n and this limitation"}


def _format_p(p):
    if p is None:
        return "undetermined"
    return "<1e-12" if p < 1e-12 else f"{p:.6g}"


def _numeric_prose_values(value):
    """Collect statistic values, nested n/df/CI fields and fixed confidence levels."""
    known = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("result_text", "reason", "method", "p_method", "caution",
                       "selection_reason", "interpretation", "scope"):
                continue
            if key == "alpha" and isinstance(item, (int, float)):
                known.add(f"{item:.6g}")
            if key == "confidence" and isinstance(item, (int, float)):
                for percentage in (item * 100, (1 - item) * 100):
                    known.add(f"{percentage:.6g}")
                    known.add(f"{percentage:g}")
                    known.add(str(float(f"{percentage:g}")))
            known.update(_numeric_prose_values(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            known.update(_numeric_prose_values(item))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value):
            for formatted in (f"{value:.6g}", f"{value:.4g}", str(value)):
                try:
                    known.add(str(float(formatted)))
                except ValueError:
                    pass
    return known


def audit_prose_numbers(recs, prose: str):
    """Check numerals against nested computed values, allowing rounded citations."""
    import re
    known = {"95", "1", "2"}  # confidence=95%, df=2 and test conventions are metadata
    for rec in recs:
        known.update(_numeric_prose_values(rec))
        if isinstance(rec.get("ci95"), dict) and rec["ci95"].get("confidence") == 0.95:
            known.add("95")
        for pair in rec.get("pairwise_comparisons") or []:
            known.update(_numeric_prose_values(pair))
    findings = []
    for m in re.finditer(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", prose):
        token = m.group(0)
        try:
            canonical = str(float(token))
        except ValueError:
            continue
        if canonical not in known:
            findings.append({"number": token, "issue": "not_in_computed_values",
                             "context": prose[max(0, m.start() - 30):m.end() + 20]})
    return findings


def _result_text(rec):
    if rec.get("status") != "computed":
        return "统计结果 undetermined：" + str(rec.get("reason") or "输入不足或检验退化")
    p = rec.get("p")
    p_text = _format_p(p)
    decision = ("p 未确定" if p is None else
                f"p {'<=' if p <= rec.get('alpha', ALPHA) else '>'} alpha={rec.get('alpha', ALPHA):g}，"
                + ("按预先指定的阈值拒绝原假设" if p <= rec.get("alpha", ALPHA)
                   else "未按该阈值拒绝原假设；不等于证明等效或无效"))
    n = rec.get("n_pairs") or sum((rec.get("n_by_group") or {}).values())
    if rec.get("test") == "welch":
        ci = rec["ci95"]
        confidence = ci.get("confidence", 0.95) * 100
        return (f"{rec['group_b']} 相对 {rec['group_a']} 的均值差（b-a）={rec['mean_difference']:.6g}，"
                f"{confidence:g}% CI [{ci['low']:.6g}, {ci['high']:.6g}]；Welch t({rec['df']:.6g})="
                f"{rec['t']:.6g}，p={p_text}，Hedges g={rec['hedges_g']:.6g}。n(a/b)="
                f"{rec['n_by_group'][rec['group_a']]}/{rec['n_by_group'][rec['group_b']]}；{decision}。"
                "CI 是均值差的参数区间，不是个体范围或效应量区间；显著不等于实际重要；比较不证明因果。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("test") == "paired_t":
        ci = rec["ci95"]
        confidence = ci.get("confidence", 0.95) * 100
        return (f"配对差值（b-a）均值={rec['mean_difference']:.6g}，{confidence:g}% CI "
                f"[{ci['low']:.6g}, {ci['high']:.6g}]；paired t({rec['df']})={rec['t']:.6g}，"
                f"p={p_text}，Cohen dz={rec['cohen_dz']:.6g}。n={rec['n_pairs']} 个完整配对；{decision}。"
                "CI 是配对差值均值的参数区间，不是个体范围或 dz 的区间。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("test") == "mann_whitney":
        return (f"Mann–Whitney U={rec['U']:.6g}，p={p_text}（{rec['p_method']}），"
                f"rank-biserial={rec['rank_biserial']:.6g}（正值表示 b 倾向更高），n(a/b)="
                f"{rec['n_by_group'][rec['group_a']]}/{rec['n_by_group'][rec['group_b']]}；{decision}。"
                "该秩检验不默认等同均值差检验；未给出分布自由的均值差 CI；组间关联不自动等于因果。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("test") == "wilcoxon":
        return (f"Wilcoxon W+={rec['W_plus']:.6g}，p={p_text}（{rec['p_method']}），"
                f"matched rank-biserial={rec['matched_rank_biserial']:.6g}；"
                f"完整配对 n={rec['n_pairs']}，零差剔除 n={rec['n_zero_differences']}；{decision}。"
                "未编造 Walsh/Hodges-Lehmann 区间。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("test") == "anova":
        posthoc = ""
        if rec.get("multiple_testing"):
            posthoc = (f"两两比较采用 {rec['correction']} 校正（m={rec['multiple_testing']['m']}），"
                       "须结合各比较调整后 p 与未校正 CI 阅读；")
        return (f"单因素 ANOVA：F({rec['df1']},{rec['df2']})={rec['F']:.6g}，p={p_text}，"
                f"eta²={rec['eta_squared']:.6g}，omega²={rec['omega_squared']:.6g}，n={n}。{decision}。"
                + posthoc + "整体关联不指定某一组，也不证明因果。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("test") == "kruskal_wallis":
        return (f"Kruskal–Wallis H({rec['df']})={rec['H']:.6g}，p={p_text}，"
                f"epsilon²={rec['epsilon_squared']:.6g}，n={n}；{decision}。"
                f"两两比较采用 {rec.get('correction')} 校正；整体秩差异不指定某一组，也不证明因果。"
                + "前瞻样本量规划 undetermined：" + rec["power_and_sample_size"]["reason"] + "。")
    if rec.get("r") is not None:
        ci, alpha = rec["ci95"], rec.get("alpha", ALPHA)
        interval = (f"[{ci['low']:.6g}, {ci['high']:.6g}]"
                    if ci.get("status") == "computed" else "undetermined")
        return (f"{rec['method']} r={rec['r']:.6g}，n={rec['n']}，df={rec['df']}，p={p_text}，"
                f"{(1 - alpha) * 100:g}% CI {interval}。{decision}。"
                "相关不等于因果，区间是相关参数的区间而非个体预测范围。")
    return "p=" + p_text + "；统计关联不自动等于因果。"


def _independent(rows, request, alpha):
    metric = str(request.get("metric") or "").strip()
    group_col = str(request.get("group_col") or "group").strip()
    if not metric or not group_col:
        return {"status": "undetermined", "reason": "metric and group_col are required"}
    labels = sorted({str(r.get(group_col, "")).strip() for r in rows
                     if str(r.get(group_col, "")).strip()})
    if request.get("groups") is not None:
        if not isinstance(request["groups"], list) or not all(isinstance(g, (str, int, float)) for g in request["groups"]):
            return {"status": "undetermined", "reason": "groups must be a list of scalar labels"}
        selected = [str(g).strip() for g in request["groups"]]
        labels = [g for g in labels if g in selected]
    if len(labels) < 2:
        return {"status": "undetermined", "reason": "fewer than two non-empty groups", "groups_seen": labels}
    grouped_rows = {g: [r for r in rows if str(r.get(group_col, "")).strip() == g] for g in labels}
    groups = {g: _finite_values(grouped_rows[g], metric) for g in labels}
    base = {"design": "independent", "metric": metric, "group_col": group_col,
            "group_a": labels[0], "group_b": labels[1] if len(labels) == 2 else None,
            "groups_seen": labels, "n_by_group": {g: len(groups[g]) for g in labels},
            "excluded_by_group": {g: len(grouped_rows[g]) - len(groups[g]) for g in labels},
            "descriptives_by_group": {g: _describe(groups[g], len(grouped_rows[g])) for g in labels},
            "duplicates_removed": False,
            "missing_policy": "available values only; named missing/unparsed/non-finite cells excluded and counted"}
    if any(len(groups[g]) < 2 for g in labels):
        return {**base, "status": "undetermined", "p": None,
                "reason": "each group needs at least two usable finite values"}
    normality = {g: jarque_bera(groups[g]) for g in labels}
    variance = brown_forsythe(groups)
    base["assumptions"] = {"normality_jarque_bera": normality, "variance_brown_forsythe": variance}
    requested = str(request.get("test") or ("welch" if len(labels) == 2 else "anova")).lower().replace("-", "_")
    aliases = {"t": "welch", "t_test": "welch", "welch_t": "welch", "mw": "mann_whitney",
               "mann_whitney_u": "mann_whitney", "one_way_anova": "anova",
               "kruskal": "kruskal_wallis", "kruskalwallis": "kruskal_wallis"}
    requested = aliases.get(requested, requested)
    nonnormal = any(j.get("p") is not None and j["p"] < alpha for j in normality.values())
    small = any(len(groups[g]) < 8 for g in labels)
    if requested == "auto":
        requested = ("mann_whitney" if len(labels) == 2 else "kruskal_wallis") if (nonnormal or small) else ("welch" if len(labels) == 2 else "anova")
        base["selection_reason"] = f"auto: small_sample={small}, JB_nonnormal={nonnormal}"
    base["requested_test"] = str(request.get("test") or ("welch" if len(labels) == 2 else "anova"))
    if len(labels) == 2:
        a, b = groups[labels[0]], groups[labels[1]]
        if requested == "welch":
            rec = _welch(a, b, alpha)
            if rec is None:
                return {**base, "status": "undetermined", "test": "welch", "p": None,
                        "reason": "Welch test is undefined (zero variance or insufficient residual df)"}
            return {**base, **rec}
        if requested == "mann_whitney":
            return {**base, **mann_whitney(a, b)}
        return {**base, "status": "undetermined", "test": requested, "p": None,
                "reason": "two independent groups support welch, mann_whitney or auto"}
    if requested == "anova":
        rec = _anova(groups)
        if rec is None:
            return {**base, "status": "undetermined", "test": "anova", "p": None,
                    "reason": "ANOVA is undefined because within-group variance is zero"}
        rec["test"] = "anova"
        rec["status"] = "computed"
    elif requested == "kruskal_wallis":
        rec = _kruskal(groups)
        if rec.get("status") != "computed":
            return {**base, **rec}
    else:
        return {**base, "status": "undetermined", "test": requested, "p": None,
                "reason": "three or more independent groups support anova, kruskal_wallis or auto"}
    correction = str(request.get("correction") or "holm").lower()
    correction = {"bonf": "bonferroni", "bh": "fdr_bh", "fdr": "fdr_bh",
                  "unadjusted": "none"}.get(correction, correction)
    pairs = []
    for ga, gb in itertools.combinations(labels, 2):
        pair = (_welch(groups[ga], groups[gb], alpha) if rec["test"] == "anova"
                else mann_whitney(groups[ga], groups[gb])) or {"status": "undetermined",
                "reason": "pairwise test undefined because of zero variance or insufficient df"}
        pair_rec = {"group_a": ga, "group_b": gb, "test": pair.get("test"),
                    "status": pair.get("status"), "p": pair.get("p"),
                    "p_raw": pair.get("p"), "reason": pair.get("reason"),
                    "mean_difference": pair.get("mean_difference"),
                    "ci95": pair.get("ci95"), "effect_size":
                        pair.get("hedges_g") if rec["test"] == "anova" else pair.get("rank_biserial")}
        if pair.get("ci95", {}).get("status") == "computed":
            pair_rec["ci_interpretation"] = "unadjusted pointwise interval; multiplicity adjustment applies to p decisions, not these bounds"
        if pair.get("status") != "computed":
            pair_rec.update({"p_adjusted": None, "reject": None,
                             "correction_status": "undetermined",
                             "correction_reason": pair.get("reason")})
        pairs.append(pair_rec)
    try:
        adjusted = adjust_pvalues([p["p"] for p in pairs if p["p"] is not None], correction, alpha)
    except ValueError as exc:
        return {**base, "status": "undetermined", "test": rec["test"], "reason": str(exc),
                "error_code": "invalid_correction"}
    valid_pairs = [pair for pair in pairs if pair["p"] is not None]
    for pair, adj in zip(valid_pairs, adjusted):
        pair.update(adj)
        pair["correction_status"] = "computed"
    rec["pairwise_comparisons"] = pairs
    rec["correction"] = correction
    rec["multiple_testing"] = {"method": correction, "m": len(valid_pairs), "alpha": alpha,
                               "n_pairs_declared": len(pairs), "n_pairs_undetermined": len(pairs) - len(valid_pairs),
                               "family": f"{metric} across {len(labels)} groups",
                               "adjusted_values_computed": all(p["status"] == "computed" for p in pairs),
                               "ci_scope": "pairwise CIs remain pointwise/unadjusted; adjusted p values control the stated p-decision family"}
    return {**base, **rec}


def _correction_method(request, spec):
    """Resolve one declared correction method; mixed families are refused, not pooled."""
    method = str(request.get("_declared_correction") or request.get("correction")
                 or spec.get("correlation_correction")
                 or spec.get("multiple_correction") or "holm").lower()
    method = {"bonf": "bonferroni", "holm-bonferroni": "holm", "bh": "fdr_bh",
              "fdr": "fdr_bh", "unadjusted": "none"}.get(method, method)
    return method


def _correlation_result_text(rec):
    if rec.get("status") != "computed":
        return "相关结果 undetermined：" + str(rec.get("reason") or "无法计算")
    ci = rec["ci95"]
    interval = (f"[{ci['low']:.6g}, {ci['high']:.6g}]"
                if ci.get("status") == "computed" else "undetermined")
    method = rec.get("multiple_testing", {}).get("method") or rec.get("correction") or "none"
    m = rec.get("multiple_testing", {}).get("m") or rec.get("m")
    rec["correction"] = method
    if rec.get("correction_status") == "not_applicable":
        decision = (f"单项请求未作多重校正；原始 p {'<=' if rec.get('reject') else '>'} "
                    f"alpha={rec['alpha']:g}；"
                    + ("按该阈值拒绝零相关原假设" if rec.get("reject")
                       else "未按该阈值拒绝零相关原假设；不等于证明等效或无效"))
    else:
        p_text = _format_p(rec.get("p_adjusted"))
        decision = f"按 {method} 校正（m={m}）后，"
        if rec.get("p_adjusted") is None:
            decision += "调整 p 未确定；校正决策 undetermined，不作显著性判断"
            if rec.get("correction_reason"):
                decision += "（" + str(rec["correction_reason"]) + "）"
            decision += "；不等于证明等效或无效"
        else:
            decision += f"调整 p {'<=' if rec.get('reject') else '>'} alpha={rec['alpha']:g}；"
            decision += ("按该阈值拒绝零相关原假设" if rec.get("reject")
                         else "未按该阈值拒绝零相关原假设；不等于证明等效或无效")
    adjusted = ("不适用" if rec.get("correction_status") == "not_applicable"
                else _format_p(rec.get("p_adjusted")))
    return (f"{rec['method']} r={rec['r']:.6g}，n={rec['n']}，df={rec['df']}，"
            f"原始 p={_format_p(rec['p'])}，调整 p={adjusted}，"
            f"{(1 - rec['alpha']) * 100:g}% CI {interval}。{decision}。"
            "CI 仍是逐项未校正的相关参数 Fisher z 区间，不是同时区间；"
            "相关不等于因果，显著不等于实际重要。")


def _apply_correlation_multiplicity(correlations, spec):
    """Correct an explicitly requested same-alpha correlation family.

    ``correlation_correction``/``multiple_correction`` on the spec, or ``correction``
    on each request, selects bonferroni/holm/fdr_bh/none. Holm is the labelled
    engine default. Mixed methods/alphas are refused rather than silently pooled.
    """
    valid = [(i, rec) for i, rec in enumerate(correlations)
             if rec.get("status") == "computed"]
    declared = [rec for rec in correlations if "_declared_correction" in rec]
    methods = {_correction_method(rec, spec) for rec in (declared or correlations)
               if isinstance(rec, dict)}
    alphas = {rec["alpha"] for _, rec in valid}
    allowed = {"bonferroni", "holm", "fdr_bh", "none"}
    reason = None
    if not methods <= allowed:
        reason = "correlation correction must be bonferroni, holm, fdr_bh or none"
    elif len(methods) > 1:
        reason = "mixed correlation correction methods are not pooled; split into explicit families"
    elif len(alphas) > 1:
        reason = "mixed alpha levels in one correlation family are not pooled; split into explicit families"
    if not reason and len(valid) == 1 and len(correlations) > 1:
        reason = "only one of multiple declared correlations is computable; family correction is undetermined"
    family = {"family": "explicit correlations request", "alpha": next(iter(alphas)) if len(alphas) == 1 else None,
              "n_declared": len(correlations), "n_computable": len(valid),
              "n_undetermined": len(correlations) - len(valid),
              "adjusted_values_computed": False,
              "ci_scope": "pointwise unadjusted Fisher z intervals; adjustment applies to p decisions only"}
    if reason:
        for _, rec in valid:
            rec.update({"p_adjusted": None, "reject": None,
                        "correction_status": "undetermined",
                        "correction_reason": reason,
                        "multiple_testing": family})
        family.update({"method": None, "m": 0, "status": "undetermined", "reason": reason})
        for _, rec in valid:
            rec["result_text"] = _correlation_result_text(rec)
        return family
    if len(valid) < 2:
        if len(valid) == 1:
            # Only a truly single declared request is non-inferential with respect
            # to multiplicity; a partial family still needs its correction status.
            only = valid[0][1]
            if only.get("request_index") == 0 and len(correlations) == 1:
                for _, rec in valid:
                    rec.update({"p_adjusted": rec["p"], "reject": rec["p"] <= rec["alpha"],
                                "correction_status": "not_applicable",
                                "correction_reason": "single correlation request; no multiplicity adjustment",
                                "multiple_testing": family})
                family.update({"method": "none", "m": 1, "status": "not_applicable",
                               "reason": "single correlation request; no multiplicity adjustment"})
                for _, rec in valid:
                    rec["result_text"] = _correlation_result_text(rec)
                return family
        for _, rec in valid:
            rec.update({"p_adjusted": None, "reject": None,
                        "correction_status": "undetermined",
                        "correction_reason": "fewer than two computable correlation tests",
                        "multiple_testing": family})
        family.update({"method": None, "m": 0, "status": "undetermined",
                       "reason": "fewer than two computable correlation tests"})
        for _, rec in valid:
            rec["result_text"] = _correlation_result_text(rec)
        return family
    method = next(iter(methods))
    family.update({"method": method, "m": len(valid), "status": "computed",
                   "engine_default_holm": method == "holm"})
    try:
        adjusted = adjust_pvalues([rec["p"] for _, rec in valid], method,
                                  next(iter(alphas)))
    except ValueError as exc:
        for _, rec in valid:
            rec.update({"p_adjusted": None, "reject": None,
                        "correction_status": "undetermined",
                        "correction_reason": str(exc)})
            rec["result_text"] = _correlation_result_text(rec)
        family.update({"status": "undetermined", "reason": str(exc)})
        return family
    for (_, rec), adj in zip(valid, adjusted):
        rec.update(adj)
        # ``adjust_pvalues`` uses method for the correction name; correlation
        # records must keep method=pearson|spearman for their statistical test.
        rec["method"] = str(rec.get("_correlation_method") or rec["method"]).lower()
        rec["correction"] = adj["method"]
        rec.update({"correction_status": "computed", "multiple_testing": family,
                    "result_text": _correlation_result_text(rec)})
    family["adjusted_values_computed"] = all(rec["status"] == "computed" for rec in correlations)
    return family


def correlation(rows, request, alpha=ALPHA):
    if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not 0 < alpha < 1:
        return {"status": "undetermined", "reason": "alpha must be numeric and between zero and one"}
    xcol, ycol = request.get("x"), request.get("y")
    if not isinstance(xcol, str) or not isinstance(ycol, str) or not xcol or not ycol:
        return {"status": "undetermined", "reason": "correlation requires string x and y columns"}
    pairs = []
    for row in rows:
        x, y = _finite_values([row], xcol), _finite_values([row], ycol)
        if len(x) == len(y) == 1:
            pairs.append((x[0], y[0]))
    n = len(pairs)
    method = str(request.get("method") or "pearson").lower()
    if n < 3:
        return {"status": "undetermined", "x": xcol, "y": ycol, "n": n,
                "reason": "fewer than three complete finite pairs"}
    xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
    if method == "spearman":
        xs, ys = _ranks(xs), _ranks(ys)
    elif method != "pearson":
        return {"status": "undetermined", "reason": "method must be pearson or spearman"}
    vx, vy = S._variance(xs), S._variance(ys)
    if not vx or not vy:
        return {"status": "undetermined", "x": xcol, "y": ycol, "n": n,
                "reason": "correlation undefined for a zero-variance column"}
    mx, my = sum(xs) / n, sum(ys) / n
    r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy) / (n - 1)
    r = max(-1.0, min(1.0, r))
    # For |r|=1 the exact t statistic is infinite and df=n-2. The p value tends
    # to zero; retain the infinite t honestly instead of an invented finite value.
    t = math.copysign(math.inf, r) if abs(r) == 1 else r * math.sqrt((n - 2) / (1 - r * r))
    p = S.t_two_sided_p(t, n - 2) if math.isfinite(t) else 0.0
    t_status = "infinite" if not math.isfinite(t) else "finite"
    t_output = None if not math.isfinite(t) else t
    ci = {"low": None, "high": None, "status": "undetermined",
          "reason": "Fisher z interval is undefined at |r|=1"}
    if abs(r) < 1:
        critical = S.t_two_sided_critical(alpha, n - 3) if alpha != ALPHA else Z975
        if critical is not None:
            z = math.atanh(r)
            half = critical / math.sqrt(n - 3)
            ci = {"low": math.tanh(z - half), "high": math.tanh(z + half),
                  "status": "computed", "confidence": 1 - alpha, "method": "Fisher z"}
        else:
            ci["reason"] = "Fisher z critical value could not be computed"
    rec = {"status": "computed", "x": xcol, "y": ycol, "method": method, "n": n,
           "n_excluded_pairwise": len(rows) - n, "r": r, "t": t_output, "t_status": t_status,
           "df": n - 2, "p": p,
           "alpha": alpha, "ci95": ci, "causation_established": False,
           "ci_interpretation": "interval for the correlation parameter, not individual values",
           "caution": "correlation does not establish causation; Spearman p/CI use the common large-sample approximation"}
    confidence = (1 - alpha) * 100
    decision = (f"p {'<=' if p <= alpha else '>'} alpha={alpha:g}；"
                + ("按阈值拒绝零相关原假设" if p <= alpha else "未按阈值拒绝零相关原假设"))
    rec["result_text"] = (f"{method} r={r:.6g}，n={n}，df={n - 2}，p={_format_p(p)}，"
                          f"{confidence:g}% CI "
                          + (f"[{ci['low']:.6g}, {ci['high']:.6g}]" if ci["status"] == "computed" else "undetermined")
                          + f"。{decision}。相关不等于因果，区间是相关参数的区间而非个体预测范围。")
    return rec


def audit_computation_prose(rec, prose: str):
    """Deterministic, EXAMPLE-ONLY-safe consistency audit of generated result prose.

    Checks the fields the renderer can claim, their rounded representations and
    sign/decision/undetermined semantics. It never repairs or regenerates prose.
    """
    import re
    findings = []
    tokens = {}
    for match in re.finditer(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", prose):
        try:
            tokens.setdefault(str(float(match.group(0))), []).append(match.group(0))
        except ValueError:
            pass

    def present(value, label):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return
        wanted = str(float(value))
        if not any(wanted == token or token in {f"{value:.6g}", f"{value:.4g}"} for token in tokens):
            findings.append({"field": label, "value": value,
                             "issue": "computed_number_missing_from_text"})

    def absent(value, label):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return
        if str(float(value)) in tokens:
            findings.append({"field": label, "value": value,
                             "issue": "undetermined_number_claimed_in_text"})

    def interval(ci, label):
        if not isinstance(ci, dict):
            findings.append({"field": label, "issue": "interval_metadata_missing"})
            return
        if ci.get("status") == "computed":
            confidence_text = f"{ci.get('confidence', 0) * 100:g}%"
            if confidence_text not in prose:
                present(ci.get("confidence"), label + ".confidence")
            if not math.isclose(ci.get("confidence", -1) * 100, (1 - rec.get("alpha", ALPHA)) * 100,
                                rel_tol=0, abs_tol=1e-9):
                findings.append({"field": label, "issue": "interval_alpha_mismatch"})
        else:
            absent(ci.get("low"), label + ".low")
            absent(ci.get("high"), label + ".high")
            if "undetermined" not in prose:
                findings.append({"field": label, "issue": "undetermined_interval_not_labelled"})

    if rec.get("status") != "computed":
        if "undetermined" not in prose:
            findings.append({"field": "status", "issue": "undetermined_status_not_labelled"})
        return findings
    test = rec.get("test") or ("correlation" if rec.get("r") is not None else None)
    for key in ("n", "df", "n_pairs", "n_zero_differences", "n_ranked_pairs"):
        present(rec.get(key), key)
    if test == "correlation" and "alpha=" in prose:
        present(rec.get("alpha"), "alpha")
    for group, desc in (rec.get("n_by_group") or {}).items():
        present(desc, "n_by_group." + str(group))
    interval(rec.get("ci95"), "ci95")
    if "CI [" in prose:
        match = re.search(r"CI \[([^\],]+),\s*([^\]]+)\]", prose)
        if match:
            ci = rec.get("ci95") or {}
            try:
                low_ok = math.isclose(float(match.group(1)), ci["low"], rel_tol=0, abs_tol=5e-7)
                high_ok = math.isclose(float(match.group(2)), ci["high"], rel_tol=0, abs_tol=5e-6)
            except (KeyError, TypeError, ValueError):
                low_ok = high_ok = False
            if not (low_ok and high_ok):
                findings.append({"field": "ci95", "issue": "interval_text_value_mismatch",
                                 "actual": [match.group(1).strip(), match.group(2).strip()],
                                 "expected": [ci.get("low"), ci.get("high")]})
    if "p=" in prose or "p " in prose:
        present(rec.get("p"), "p")
    if rec.get("p_adjusted") is not None:
        present(rec.get("p_adjusted"), "p_adjusted")
    for key in ("mean_difference", "cohen_d", "hedges_g", "cohen_dz", "rank_biserial",
                "matched_rank_biserial", "eta_squared", "omega_squared", "cohen_f",
                "epsilon_squared", "r", "F", "H", "U", "W_plus", "W_minus"):
        label = {"mean_difference": "均值差", "cohen_d": "Cohen d", "hedges_g": "Hedges g",
                 "cohen_dz": "Cohen dz", "rank_biserial": "rank-biserial",
                 "matched_rank_biserial": "matched rank-biserial", "eta_squared": "eta²",
                 "omega_squared": "omega²", "cohen_f": "Cohen f", "epsilon_squared": "epsilon²",
                 "r": "r=", "F": "F(", "H": "H(", "U": "U=", "W_plus": "W+=", "W_minus": "W-="}[key]
        if test == "correlation":
            continue
        if label in prose and not (key == "mean_difference" and test not in ("welch", "paired_t")):
            value = rec.get(key)
            if not isinstance(value, (int, float)) or not any(str(float(value)) == token or token in {f"{value:.6g}", f"{value:.4g}"} for token in tokens):
                findings.append({"field": key, "issue": "effect_or_statistic_text_value_mismatch"})
    if test != "correlation" and rec.get("t_status") != "infinite":
        if "t(" in prose and not any(str(float(rec.get("t"))) == token or token in {f"{rec['t']:.6g}", f"{rec['t']:.4g}"} for token in tokens):
            findings.append({"field": "t", "issue": "test_statistic_text_value_mismatch"})

    # Significance wording must use the same p/decision as the numerical record.
    if test == "correlation" and rec.get("correction_status") == "not_applicable":
        decision_value, decision_reject = rec.get("p"), rec.get("reject")
    elif test == "correlation":
        decision_value = rec.get("p_adjusted")
        decision_reject = rec.get("reject")
    else:
        decision_value, decision_reject = rec.get("p"), None
    if decision_value is None:
        if test == "correlation" and ("按该阈值拒绝" in prose or "未按该阈值拒绝" in prose):
            findings.append({"field": "decision", "issue": "undetermined_correction_has_significance_text"})
        elif "校正决策 undetermined" not in prose and test != "correlation":
            findings.append({"field": "decision", "issue": "undetermined_p_has_decision"})
    else:
        reject = decision_reject if decision_reject is not None else decision_value <= rec.get("alpha", ALPHA)
        if reject and ("未按该阈值拒绝原假设" in prose or "未按该阈值拒绝零相关原假设" in prose):
            findings.append({"field": "decision", "issue": "reject_text_contradicts_adjusted_decision"})
        if not reject:
            rejection_phrases = [phrase for phrase in ("按该阈值拒绝", "按预先指定的阈值拒绝") if phrase in prose]
            if rejection_phrases and not any("未" + phrase in prose for phrase in rejection_phrases):
                findings.append({"field": "decision", "issue": "nonreject_text_claims_rejection"})

    if test == "correlation":
        # r/n/df/raw p/adjusted p/CI are rendered; t is retained numerically but
        # is not an independent prose claim in this correlation renderer.
        present(rec.get("n"), "n")
        present(rec.get("df"), "df")
        present(rec.get("r"), "r")
        interval(rec.get("ci95"), "ci95")
        if "原始 p=" in prose:
            present(rec.get("p"), "p_raw")
        if "调整 p=" in prose and rec.get("p_adjusted") is not None:
            match = re.search(r"调整 p=([^\s，。]+)", prose)
            if match and match.group(1) != _format_p(rec["p_adjusted"]):
                findings.append({"field": "p_adjusted", "issue": "adjusted_p_text_value_mismatch"})
        if "原始 p=" not in prose or "调整 p=" not in prose or "CI" not in prose:
            findings.append({"field": "correlation_fields", "issue": "r_p_ci_fields_missing_from_text"})
            if rec.get("n_excluded_pairwise", 0) and "n_excluded_pairwise=" + str(rec["n_excluded_pairwise"]) not in prose:
                findings.append({"field": "n_excluded_pairwise", "issue": "excluded_pair_count_not_in_text"})
        status = rec.get("correction_status")
        if status == "computed":
            family = rec.get("multiple_testing") or {}
            present(family.get("m"), "multiple_testing.m")
            present(family.get("alpha"), "multiple_testing.alpha")
            if rec.get("p_adjusted") is None or rec.get("reject") is None:
                findings.append({"field": "multiple_testing", "issue": "computed_correction_missing_decision"})
            if "调整 p=" not in prose or "调整 p 未确定" in prose or "调整 p undetermined" in prose:
                findings.append({"field": "multiple_testing", "issue": "adjusted_p_missing_from_text"})
            if rec.get("p_adjusted") is not None and "调整 p=" + _format_p(rec["p_adjusted"]) not in prose:
                findings.append({"field": "multiple_testing", "issue": "adjusted_p_text_value_mismatch"})
        elif status == "not_applicable":
            if "单项请求未作多重校正" not in prose:
                findings.append({"field": "multiple_testing", "issue": "single_test_scope_missing"})
        else:
            if rec.get("p_adjusted") is not None or rec.get("reject") is not None:
                findings.append({"field": "multiple_testing", "issue": "undetermined_correction_has_decision"})
            if "校正决策 undetermined" not in prose:
                findings.append({"field": "multiple_testing", "issue": "undetermined_correction_not_labelled"})

    if test != "correlation" and rec.get("power_and_sample_size"):
        power = rec["power_and_sample_size"]
        if power.get("status") == "undetermined" and power.get("reason") and power["reason"] not in prose:
            findings.append({"field": "power_and_sample_size", "issue": "undetermined_power_scope_not_labelled"})
    if test != "correlation" and rec.get("multiple_testing"):
        family = rec["multiple_testing"]
        present(family.get("m"), "multiple_testing.m")
        present(family.get("n_pairs_undetermined"), "multiple_testing.n_pairs_undetermined")
        if "未校正" not in prose and "pointwise" not in prose:
            findings.append({"field": "ci_scope", "issue": "pointwise_ci_scope_missing"})
    return findings


def _calculation_provenance(rec, kind):
    """Name the actual input/field path behind every reported quantity."""
    common = {
        "analysis_table": "analysis_population.analysis_table after cleaning, unit conversion and declared duplicate policy",
        "alpha": "request.alpha or spec.alpha",
        "sample_size": "usable group n or complete-pair count",
        "design": rec.get("design", "correlation"),
        "mean_difference": "mean(group_b)-mean(group_a) or mean(paired differences)",
        "effect_size": "mean_difference/cohen_d/hedges_g/cohen_dz/rank_biserial/matched_rank_biserial/eta_squared/omega_squared/cohen_f/epsilon_squared from the same analysis table",
        "hedges_g": "cohen_d times small-sample correction from the same group n and pooled SD",
        "request_index": "request_index",
        "result_text": "renderer(rec); same record, no independent numeric claims",
        "power_and_sample_size": "observed usable n + explicit undetermined planning limit",
    }
    if kind == "correlation":
        common["sample_size"] = "n complete finite pairs"
        common.update({"test": "correlations[request_index].method", "p": "r, n, df via Student t",
                       "effect_size": "r", "ci95": "Fisher z from r/n/alpha",
                       "multiplicity": "multiple_testing_families" if len(rec.get("multiple_testing") or {}) else None})
    else:
        common.update({"test": "requested_test/design/test", "p": rec.get("test"),
        "effect_size": "mean_difference/cohen_d/hedges_g/cohen_dz/rank_biserial/matched_rank_biserial/eta_squared/omega_squared/cohen_f/epsilon_squared from the same analysis table",
                       "ci95": "ci95.low/high from the same estimate and alpha",
                       "multiplicity": "pairwise_comparisons + multiple_testing"})
    return {key: value for key, value in common.items() if value is not None}


def audit_multiplicity_ledger(recs, families=None):
    """Recompute/check declared post-hoc families; EXAMPLE ONLY test helper."""
    findings = []
    for rec in recs:
        if rec.get("status") != "computed":
            continue
        pairs = rec.get("pairwise_comparisons")
        if pairs is None:
            continue
        groups = rec.get("groups_seen") or []
        expected = {tuple(sorted((str(a), str(b)))) for a, b in itertools.combinations(groups, 2)}
        seen = [tuple(sorted((str(p.get("group_a")), str(p.get("group_b"))))) for p in pairs]
        if len(seen) != len(set(seen)) or set(seen) != expected:
            findings.append({"request_index": rec.get("request_index"),
                             "issue": "posthoc_pair_missing_or_duplicated", "expected": sorted(expected), "seen": seen})
        valid = [p for p in pairs if p.get("p") is not None]
        family = rec.get("multiple_testing") or {}
        if family.get("m") != len(valid) or family.get("n_pairs_undetermined") != len(pairs) - len(valid):
            findings.append({"request_index": rec.get("request_index"), "issue": "posthoc_family_count_mismatch"})
        try:
            adjusted = adjust_pvalues([p["p"] for p in valid], family.get("method", "holm"), family.get("alpha", rec.get("alpha", ALPHA)))
        except (ValueError, TypeError) as exc:
            findings.append({"request_index": rec.get("request_index"), "issue": "posthoc_recompute_refused", "error": str(exc)})
            continue
        for pair, want in zip(valid, adjusted):
            if pair.get("p_adjusted") is None or pair.get("reject") is None:
                findings.append({"request_index": rec.get("request_index"), "issue": "posthoc_adjustment_omitted",
                                 "comparison": [pair.get("group_a"), pair.get("group_b")]})
                continue
            if not math.isclose(pair["p_adjusted"], want["p_adjusted"], rel_tol=0, abs_tol=1e-12) \
                    or pair["reject"] is not want["reject"] or pair.get("correction_status") != "computed":
                findings.append({"request_index": rec.get("request_index"), "issue": "posthoc_adjustment_mismatch",
                                 "comparison": [pair.get("group_a"), pair.get("group_b")]})
            if pair.get("ci95", {}).get("status") == "computed" and "unadjusted" not in str(pair.get("ci_interpretation")):
                findings.append({"request_index": rec.get("request_index"), "issue": "posthoc_ci_scope_missing"})
    if families is not None:
        for rec in recs:
            if rec.get("status") != "computed":
                continue
            family = rec.get("multiple_testing") or {}
            if (rec.get("r") is not None or rec.get("correction_status")) and not any(
                    all(item.get(key) == value for key, value in family.items()) for item in families):
                findings.append({"request_index": rec.get("request_index"), "issue": "correlation_family_not_registered"})
    return findings


def run_statistical(rows, spec):
    """Run explicitly requested direct analyses and correlations."""
    requests = spec.get("analyses")
    if requests is None and isinstance(spec.get("analysis"), dict):
        requests = [spec["analysis"]]
    if requests is None and spec.get("metrics") and spec.get("group_col"):
        requests = [{"metric": m, "group_col": spec["group_col"],
                     "test": spec.get("test", "auto"),
                     "correction": spec.get("multiple_correction", "holm")}
                    for m in spec["metrics"] if isinstance(m, str)]
    if requests is None:
        requests = []
    if not isinstance(requests, list):
        return {"analyses": [], "correlations": [], "multiple_testing_families": [],
                "findings": [{"rule": "stats.analysis_malformed", "severity": "high",
                              "message": "analyses must be a list of request objects"}],
                "limitations": []}
    findings, analyses, families = [], [], []
    for i, request in enumerate(requests):
        if not isinstance(request, dict):
            analyses.append({"request_index": i, "status": "undetermined", "reason": "request is not an object"})
            continue
        alpha = request.get("alpha", spec.get("alpha", ALPHA))
        if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not 0 < alpha < 1:
            rec = {"status": "undetermined", "reason": "alpha must be numeric and between zero and one"}
        else:
            try:
                restriction = spec.get("_analysis_restriction")
                if restriction:
                    rec = {"status": "undetermined", "test": None,
                           "reason": str(restriction), "duplicates_unresolved": True}
                else:
                    design = str(request.get("design") or "independent").lower()
                    if design == "paired" or request.get("pair_id"):
                        labels = request.get("groups") or []
                        ga = request.get("group_a") or (labels[0] if len(labels) > 0 else None)
                        gb = request.get("group_b") or (labels[1] if len(labels) > 1 else None)
                        if ga is None or gb is None:
                            rec = {"status": "undetermined", "reason": "paired analysis requires group_a and group_b"}
                        else:
                            rec = _paired(rows, str(request.get("metric") or ""),
                                          str(request.get("group_col") or spec.get("group_col") or "group"),
                                          str(ga), str(gb), request.get("pair_id"),
                                          str(request.get("test") or "paired_t").lower().replace("-", "_"), alpha)
                    else:
                        rec = _independent(rows, request, alpha)
            except Exception as exc:
                rec = {"status": "undetermined", "reason": f"analysis refused: {exc}"}
        rec["request_index"] = i
        rec["alpha"] = alpha if isinstance(alpha, (int, float)) and not isinstance(alpha, bool) else None
        rec["power_and_sample_size"] = _power_limit(rec.get("n_pairs") or sum((rec.get("n_by_group") or {}).values()))
        rec["calculation_provenance"] = _calculation_provenance(rec, "analysis")
        rec["result_text"] = _result_text(rec)
        analyses.append(rec)
        if rec.get("status") != "computed":
            findings.append({"rule": "stats.analysis_undetermined", "severity": "high",
                             "request_index": i, "message": rec.get("reason")})
        if rec.get("multiple_testing"):
            families.append(rec["multiple_testing"] | {"request_index": i})
        if rec.get("test") in ("welch", "paired_t", "anova"):
            normal = rec.get("assumptions", {}).get("differences_normality") if rec.get("test") == "paired_t" else None
            normals = ([normal] if normal else list(rec.get("assumptions", {}).get("normality_jarque_bera", {}).values()))
            if any(n and n.get("p") is not None and n["p"] < alpha for n in normals):
                findings.append({"rule": "stats.normality_diagnostic", "severity": "medium",
                                 "request_index": i,
                                 "message": "JB diagnostic rejects normality; do not present parametric p as assumption-free"})
        variance = rec.get("assumptions", {}).get("variance_brown_forsythe", {})
        if rec.get("test") == "anova" and variance.get("p") is not None and variance["p"] < alpha:
            findings.append({"rule": "stats.variance_diagnostic", "severity": "medium",
                             "request_index": i,
                             "message": "Brown-Forsythe rejects variance homogeneity; classical ANOVA needs review"})
    corr_requests = spec.get("correlations") or []
    if not isinstance(corr_requests, list):
        findings.append({"rule": "stats.correlation_malformed", "severity": "high",
                         "message": "correlations must be a list"})
        corr_requests = []
    correlations = []
    for i, request in enumerate(corr_requests):
        alpha = request.get("alpha", spec.get("alpha", ALPHA)) if isinstance(request, dict) else spec.get("alpha", ALPHA)
        if not isinstance(alpha, (int, float)) or isinstance(alpha, bool) or not 0 < alpha < 1:
            rec = {"status": "undetermined", "reason": "alpha must be numeric and between zero and one"}
        elif not isinstance(request, dict):
            rec = {"status": "undetermined", "reason": "correlation request is not an object"}
        else:
            try:
                restriction = spec.get("_analysis_restriction")
                if restriction:
                    rec = {"status": "undetermined", "reason": str(restriction),
                           "duplicates_unresolved": True}
                else:
                    rec = correlation(rows, request, alpha)
            except Exception as exc:
                rec = {"status": "undetermined", "reason": f"correlation refused: {exc}"}
        rec["request_index"] = i
        rec["alpha"] = alpha if isinstance(alpha, (int, float)) and not isinstance(alpha, bool) else None
        rec["_declared_correction"] = request.get("correction") if isinstance(request, dict) else None
        rec["_correlation_method"] = rec.get("method")
        # Defer correlation prose until the family has supplied adjusted p/reject.
        if rec.get("status") != "computed":
            rec["result_text"] = "相关结果 undetermined：" + str(rec.get("reason") or "无法计算")
        rec["calculation_provenance"] = _calculation_provenance(rec, "correlation")
        correlations.append(rec)
        if rec.get("status") != "computed":
            findings.append({"rule": "stats.correlation_undetermined", "severity": "high",
                             "request_index": i, "message": rec.get("reason")})
    family = _apply_correlation_multiplicity(correlations, spec)
    if len(correlations) > 1:
        families.append(family)
        if family["status"] != "computed":
            findings.append({"rule": "stats.multiple_comparison", "severity": "high",
                             "message": "Correlation family not adjusted: " + str(family.get("reason"))})
    for rec in correlations:
        rec.pop("_declared_correction", None)
        rec.pop("_correlation_method", None)
        if rec.get("status") == "undetermined":
            rec.update({"p_adjusted": None, "reject": None,
                        "correction_status": "undetermined",
                        "correction_reason": rec.get("reason") or "correlation could not be computed"})
    return {"analyses": analyses, "correlations": correlations,
            "multiple_testing_families": families, "findings": findings,
            "limitations": ["Power/sample-size planning is not estimated from the observed effect; see each power_and_sample_size record.",
                            "Statistical association, including correlation and group differences, does not by itself establish causation."]}
