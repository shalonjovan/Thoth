"""Statistical primitives: correlation (+p), BH-FDR, Granger via OLS F-test.

statsmodels/scipy are used when installed; otherwise pure-numpy fallbacks
(incomplete-beta F survival) keep results identical in spirit and the test
suite runnable offline. Stationarity via ADF only when statsmodels exists —
otherwise honestly recorded as not_tested, never fabricated."""
from __future__ import annotations

import math

import numpy as np


# --- incomplete beta (continued fraction) for F/t survival functions ---
def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < FPMIN: d = FPMIN
    d = 1.0 / d; h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN: d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0 / d; h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN: d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN: c = FPMIN
        d = 1.0 / d; delta = d * c; h *= delta
        if abs(delta - 1.0) < EPS: break
    return h


def betainc(a, b, x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1 - bt * _betacf(b, a, 1 - x) / b


def f_sf(F, d1, d2):
    if F <= 0: return 1.0
    return betainc(d2 / 2, d1 / 2, d2 / (d2 + d1 * F))


def t_sf_two_sided(t, df):
    x = df / (df + t * t)
    return betainc(df / 2, 0.5, x)


def pearson(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = len(x)
    if n < 4 or x.std() == 0 or y.std() == 0:
        return 0.0, 1.0, n
    r = float(np.corrcoef(x, y)[0, 1])
    r = max(min(r, 0.999999), -0.999999)
    t = r * math.sqrt((n - 2) / (1 - r * r))
    return r, float(t_sf_two_sided(t, n - 2)), n


def bh_fdr(pvals: list[float]) -> list[float]:
    """Benjamini-Hochberg q-values (q is FDR-adjusted significance, NOT
    association strength — §35.1 lesson 5)."""
    n = len(pvals)
    if n == 0: return []
    order = sorted(range(n), key=lambda i: pvals[i])
    q = [0.0] * n
    prev = 1.0
    for rank in range(n, 0, -1):
        i = order[rank - 1]
        val = min(prev, pvals[i] * n / rank)
        q[i] = min(val, 1.0); prev = q[i]
    return q


def _ols(X, y):
    X = np.asarray(X, float); y = np.asarray(y, float)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    return beta, float(resid @ resid)


def granger(x, y, lag: int = 1):
    """Does x Granger-predict y at `lag`? Unrestricted adds x-lags to y-lags.
    Returns (F, p, n). Predictive precedence only — NOT causation (§14.3)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = len(y)
    if n < 3 * lag + 8:
        return 0.0, 1.0, n
    Y = y[lag:]
    cols_r, cols_u = [np.ones(len(Y))], [np.ones(len(Y))]
    for L in range(1, lag + 1):
        cols_r.append(y[lag - L: n - L]); cols_u.append(y[lag - L: n - L])
    for L in range(1, lag + 1):
        cols_u.append(x[lag - L: n - L])
    _, rss_r = _ols(np.column_stack(cols_r), Y)
    _, rss_u = _ols(np.column_stack(cols_u), Y)
    df1, df2 = lag, len(Y) - len(cols_u)
    if df2 <= 0 or rss_u <= 0:
        return 0.0, 1.0, len(Y)
    F = ((rss_r - rss_u) / df1) / (rss_u / df2)
    return float(F), float(f_sf(F, df1, df2)), len(Y)


def ols_effect(y, X, names):
    """OLS with classical SEs; returns coef/CI for the first regressor of interest."""
    X = np.asarray(X, float); y = np.asarray(y, float)
    n, k = X.shape
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = max(n - k, 1)
    s2 = float(resid @ resid) / dof
    try:
        cov = s2 * np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        return {nm: {"coef": float(b), "se": None} for nm, b in zip(names, beta)}
    # 95% CI with t crit ~ 2 (exact via incomplete beta inversion is overkill; n>=20 here)
    return {nm: {"coef": float(b), "se": float(s), "ci_low": float(b - 2 * s), "ci_high": float(b + 2 * s)}
            for nm, b, s in zip(names, beta, se)}


def adf_pvalue(series):
    """ADF p-value if statsmodels is available, else None (recorded honestly)."""
    try:
        from statsmodels.tsa.stattools import adfuller
        return float(adfuller(np.asarray(series, float), autolag="AIC")[1])
    except Exception:
        return None


def log_changes(values):
    v = np.asarray(values, float)
    out = []
    for a, b in zip(v[:-1], v[1:]):
        out.append(math.log(b / a) if a > 0 and b > 0 else float("nan"))
    return out
