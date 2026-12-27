"""Pure-Python statistical functions and rounding-interval comparisons for audit_case.

No third-party dependency is required: Student-t, F and chi-square tail probabilities use
Lentz's continued fraction / series for incomplete beta and gamma functions, and normal
quantiles use statistics.NormalDist (stdlib). Rounding intervals cover both conventional
rounding and truncation so rounded correct statistics never produce false mismatches.
"""
from __future__ import annotations

import math
import re
from statistics import NormalDist

_NORM = NormalDist()
_SQRT2 = math.sqrt(2.0)


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / _SQRT2))


def normal_sf(x: float) -> float:
    return 0.5 * math.erfc(x / _SQRT2)


def norm_ppf(p: float) -> float:
    p = min(max(p, 1e-15), 1.0 - 1e-15)
    return _NORM.inv_cdf(p)


def _betacf(a: float, b: float, x: float) -> float:
    maxit, eps, fpmin = 200, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    try:
        bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                      + a * math.log(x) + b * math.log(1.0 - x))
    except (ValueError, OverflowError):
        return 0.0
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return max(0.0, 1.0 - bt * _betacf(b, a, 1.0 - x) / b)


def _gammq(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x)."""
    if x < 0.0 or a <= 0.0:
        return 1.0 if x == 0.0 else 0.0
    if x == 0.0:
        return 1.0
    eps, itmax = 1e-14, 300
    gln = math.lgamma(a)
    if x < a + 1.0:
        ap = a
        s = 1.0 / a
        d = s
        for _ in range(itmax):
            ap += 1.0
            d *= x / ap
            s += d
            if abs(d) < abs(s) * eps:
                break
        p = s * math.exp(-x + a * math.log(x) - gln)
        return min(1.0, max(0.0, 1.0 - p))
    # Lentz continued fraction for Q
    b = x + 1.0 - a
    c = 1e300
    d = 1.0 / b
    h = d
    for i in range(1, itmax + 1):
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
        if abs(delta - 1.0) < eps:
            break
    return min(1.0, max(0.0, h * math.exp(-x + a * math.log(x) - gln)))


def student_t_p2(t: float, df: float) -> float | None:
    """Two-sided Student-t p-value P(|T_df| >= |t|)."""
    if df is None or df <= 0 or not math.isfinite(df) or not math.isfinite(t):
        return None
    if df > 1e7:
        return 2.0 * normal_sf(abs(t))
    x = df / (df + t * t)
    return min(1.0, max(0.0, betainc(0.5 * df, 0.5, x)))


def f_sf(f_val: float, df1: float, df2: float) -> float | None:
    if df1 <= 0 or df2 <= 0 or f_val < 0 or not all(map(math.isfinite, (f_val, df1, df2))):
        return None
    x = df2 / (df2 + df1 * f_val)
    return min(1.0, max(0.0, betainc(0.5 * df2, 0.5 * df1, x)))


def chi2_sf(x_val: float, df: float) -> float | None:
    if df <= 0 or x_val < 0 or not (math.isfinite(x_val) and math.isfinite(df)):
        return None
    return _gammq(0.5 * df, 0.5 * x_val)


def fisher_z_ci(r: float, n: int, confidence: float = 0.95) -> tuple[float, float] | None:
    if n <= 3 or abs(r) >= 1.0:
        return None
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3.0)
    alpha = 1.0 - confidence
    zc = norm_ppf(1.0 - alpha / 2.0)
    return math.tanh(z - zc * se), math.tanh(z + zc * se)


def decimals_of(raw) -> int:
    m = re.search(r"(\d*\.?\d+)(?:[eE]([-+]?\d+))?", str(raw or "").strip())
    if not m:
        return 1
    mant = m.group(1)
    frac = len(mant.split(".")[1]) if "." in mant else 0
    exp = int(m.group(2) or 0)
    return max(0, min(12, frac - exp))


def ulp(raw) -> float:
    """One unit in the last reported decimal place (e.g. 4.1 -> 0.1, .0002 -> 0.0001)."""
    return 10.0 ** (-decimals_of(raw))


def _stat_box(raw_val: float, raw_str: str) -> tuple[float, float]:
    """Interval of unrounded values compatible with a printed statistic (round or truncate)."""
    u = ulp(raw_str)
    return raw_val - 0.6 * u, raw_val + 1.1 * u


def test_p_interval(kind: str, stat_val: float, stat_raw: str,
                    df1: float, df1_raw: str, df2: float | None = None, df2_raw: str = "") -> tuple[float, float] | None:
    """Min/max two-sided (for t) or upper-tail (for F/chi2) p over rounding intervals of inputs."""
    s_lo, s_hi = _stat_box(abs(stat_val), stat_raw)
    s_lo = max(0.0, s_lo)
    s_hi = max(s_lo, s_hi)
    d1_lo, d1_hi = _stat_box(df1, df1_raw)
    d1_lo = max(0.5, d1_lo)
    d1_hi = max(d1_lo, d1_hi)
    vals = []
    if kind == "t":
        d_hi = max(d1_lo, d1_hi)
        d_lo = max(1.0, d1_lo)
        # p decreases with t and increases with df: max p at smallest t and smallest df
        grid_t = [s_lo, 0.5 * (s_lo + s_hi), s_hi]
        grid_d = [d_lo, 0.5 * (d_lo + d_hi), d_hi, float(int(df1))]
        for tv in grid_t:
            for dv in grid_d:
                p = student_t_p2(tv, dv)
                if p is not None:
                    vals.append(p)
    elif kind == "f":
        if df2 is None:
            return None
        d2_lo, d2_hi = _stat_box(df2, df2_raw)
        for dv1 in (max(1.0, d1_lo), max(1.0, d1_hi)):
            for dv2 in (max(1.0, d2_lo), max(1.0, d2_hi)):
                for fv in (s_lo, s_hi):
                    p = f_sf(fv, dv1, dv2)
                    if p is not None:
                        vals.append(p)
    elif kind == "chi2":
        for dv in (max(1.0, d1_lo), max(1.0, d1_hi)):
            for xv in (s_lo, s_hi):
                p = chi2_sf(xv, dv)
                if p is not None:
                    vals.append(p)
    if not vals:
        return None
    return min(vals), max(vals)


def compare_reported_p(op: str, p_raw: str, p_comp_lo: float, p_comp_hi: float,
                       alpha: float = 0.05) -> dict:
    """Compare a reported p claim with computed p interval using tolerance for rounding.

    Returns status: 'consistent' | 'inconsistent' | 'borderline', and whether the
    discrepancy changes the significance decision at alpha.
    """
    p_val = float(p_raw)
    u = ulp(p_raw)
    # Reported p-value tolerance window: +/- 1 unit in last place (covers round and truncate)
    p_low = max(0.0, p_val - u)
    p_high = min(1.0, p_val + u)
    op = (op or "=").replace("≤", "<=").replace("≥", ">=").replace("≈", "=")
    consistent = True
    borderline = False
    if op in ("=",):
        # For p < tiny values printed as 0.000, handle separately; caller filters exact zero.
        consistent = not (p_comp_hi < p_low or p_comp_lo > p_high)
        if not consistent:
            # Near-boundary within half ulp only -> borderline, not a confirmed defect
            if (0 < p_low - p_comp_hi <= u) or (0 < p_comp_lo - p_high <= u):
                consistent = True
                borderline = True
    elif op == "<":
        # True p < p_val; computed minimum above bound (beyond 2% relative slack) proves mismatch.
        tol_b = 0.02 * p_val + 1e-7
        if p_comp_lo > p_val - tol_b:
            if p_comp_lo <= p_val * 1.03 + 1e-9:
                consistent, borderline = True, True
            else:
                consistent = False
        elif p_comp_hi >= p_val:
            borderline = True
    elif op == "<=":
        tol_b = 0.02 * p_val + 1e-7
        if p_comp_lo > p_val + tol_b:
            consistent = False
        elif p_comp_hi > p_val:
            borderline = True
    elif op == ">":
        tol_b = 0.02 * p_val + 1e-7
        if p_comp_hi < p_val - tol_b:
            consistent = False
        elif p_comp_lo <= p_val:
            borderline = True
    elif op == ">=":
        tol_b = 0.02 * p_val + 1e-7
        if p_comp_hi < p_val - tol_b:
            consistent = False
        elif p_comp_lo < p_val:
            borderline = True

    # Significance decision implied by report vs computed at alpha
    if op in ("<", "<="):
        rep_sig = p_val <= alpha + 1e-12
    elif op in (">", ">="):
        rep_sig = False
    else:
        rep_sig = p_val < alpha
    comp_sig_definite = p_comp_hi < alpha
    comp_nonsig_definite = p_comp_lo >= alpha
    sig_flip = bool((rep_sig and comp_nonsig_definite) or ((not rep_sig) and comp_sig_definite and op in ("=", ">", ">=")))

    if borderline and consistent:
        status = "borderline"
    elif consistent:
        status = "consistent"
    else:
        status = "inconsistent"
    return {"status": status, "reported_point": p_val, "reported_window": [round(p_low, 12), round(p_high, 12)],
            "computed_interval": [p_comp_lo, p_comp_hi], "alpha": alpha, "sig_flip": sig_flip}


def fmt_p(p: float) -> str:
    if p is None:
        return "n/a"
    if p < 1e-6:
        return f"{p:.2e}"
    if p < 0.001:
        return f"{p:.5f}".rstrip("0")
    return f"{p:.4f}".rstrip("0").rstrip(".")
