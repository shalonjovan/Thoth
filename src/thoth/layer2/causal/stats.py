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


# --- stationarity: ADF + KPSS (statsmodels when available, else numpy) ---
# Critical values are the standard asymptotic ones (const case, no trend):
ADF_CRIT = {"1%": -3.43, "5%": -2.86, "10%": -2.57}
KPSS_CRIT_LEVEL = {"10%": 0.347, "5%": 0.463, "1%": 0.739}


def _adf_numpy(y, maxlag=None):
    y = np.asarray(y, float)
    n = len(y)
    if n < 20:
        return None
    if maxlag is None:
        maxlag = int(min(4, max(0, math.floor(12 * (n / 100) ** 0.25))))
    dy = np.diff(y)
    best = None
    for p in range(maxlag + 1):
        # rows t = p+1 .. n-1 (0-indexed on y)
        dep = dy[p:]
        cols = [np.ones(len(dep)), y[p:-1] if p else y[:-1]]
        # align: y_{t-1} for dep_t = Δy_t, t=p+1..n-1 -> y[p:n-1]
        cols[1] = y[p:n - 1] if n - 1 - p == len(dep) else y[p:-1][:len(dep)]
        for lag in range(1, p + 1):
            cols.append(dy[p - lag: len(dy) - lag][:len(dep)])
        X = np.column_stack(cols)
        if X.shape[0] <= X.shape[1] + 5:
            continue
        beta, *_ = np.linalg.lstsq(X, dep, rcond=None)
        resid = dep - X @ beta
        dof = max(X.shape[0] - X.shape[1], 1)
        s2 = float(resid @ resid) / dof
        try:
            cov = s2 * np.linalg.inv(X.T @ X)
            se = math.sqrt(max(cov[1, 1], 0.0))
        except np.linalg.LinAlgError:
            continue
        if se == 0:
            continue
        tstat = float(beta[1] / se)
        rss = float(resid @ resid)
        aic = X.shape[0] * math.log(max(rss / X.shape[0], 1e-300)) + 2 * X.shape[1]
        if best is None or aic < best[0]:
            best = (aic, {"statistic": tstat, "lags": p, "n": int(X.shape[0]),
                          "crit_5pct": ADF_CRIT["5%"],
                          "stationary_5pct": bool(tstat < ADF_CRIT["5%"])})
    return best[1] if best else None


def _kpss_numpy(y):
    y = np.asarray(y, float)
    n = len(y)
    if n < 20:
        return None
    e = y - y.mean()
    S = np.cumsum(e)
    lag = int(math.floor(4 * (n / 100) ** 0.25))
    lrv = float(e @ e) / n
    for l in range(1, lag + 1):
        w = 1.0 - l / (lag + 1.0)
        lrv += 2.0 * w * float(e[l:] @ e[:-l]) / n
    if lrv <= 0:
        return None
    eta = float(S @ S) / (n * n * lrv)
    return {"statistic": eta, "crit_5pct": KPSS_CRIT_LEVEL["5%"],
            "stationary_5pct": bool(eta < KPSS_CRIT_LEVEL["5%"]), "lag": lag}


def stationarity_report(series):
    """ADF + KPSS verdicts. Uses statsmodels when installed, else the numpy
    implementations above — never silently null for n>=20."""
    y = [float(v) for v in series if v is not None]
    sm = None
    try:
        from statsmodels.tsa.stattools import adfuller, kpss as _kpss
        sm = (adfuller, _kpss)
    except Exception:
        sm = None
    if sm:
        adf_fn, kpss_fn = sm
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                stat, pval, *_ = adf_fn(np.array(y), autolag="AIC")
                kstat, kpval, klag, _ = kpss_fn(np.array(y), regression="c", nlags="auto")
            return {"method": "statsmodels",
                    "adf": {"statistic": float(stat), "pvalue": float(pval),
                            "stationary_5pct": bool(pval < 0.05)},
                    "kpss": {"statistic": float(kstat), "pvalue": float(kpval),
                             "stationary_5pct": bool(kpval > 0.05), "lag": int(klag)}}
        except Exception:
            pass  # fall through to numpy implementations
    adf = _adf_numpy(y)
    kpss = _kpss_numpy(y)
    return {"method": "numpy_fallback", "adf": adf, "kpss": kpss}


# --- PC-stable skeleton (Fisher-Z CI tests) — sensitivity analysis only ---
def _partial_corr_pvalue(data: np.ndarray, x: int, y: int, cond: tuple, corr: np.ndarray):
    """Fisher-Z p-value for X _||_ Y | cond using the correlation matrix."""
    idx = [x, y] + list(cond)
    sub = corr[np.ix_(idx, idx)]
    try:
        P = np.linalg.inv(sub)
    except np.linalg.LinAlgError:
        return 1.0
    r = -P[0, 1] / math.sqrt(max(P[0, 0] * P[1, 1], 1e-300))
    r = max(min(r, 0.999999), -0.999999)
    df = data.shape[0] - len(cond) - 3
    if df <= 0:
        return 1.0
    z = 0.5 * math.log((1 + r) / (1 - r)) * math.sqrt(df)
    # two-sided normal p-value
    return float(math.erfc(abs(z) / math.sqrt(2.0)))


def pc_skeleton(data: np.ndarray, *, alpha: float = 0.05, max_level: int = 3,
                max_cond: int = 3):
    """PC-stable skeleton phase. Returns (edges, sepsets) with edges as sorted
    index pairs. Undirected candidate structure ONLY — orientation/causal
    claims require the evidence assessment in discovery.py."""
    from itertools import combinations
    data = np.asarray(data, float)
    n, p = data.shape
    if p < 2 or n < 12:
        return [], {}
    corr = np.corrcoef(data.T)
    adj = {i: set(range(p)) - {i} for i in range(p)}
    sepsets: dict[tuple, tuple] = {}
    level = 0
    while level <= max_level:
        frozen = {i: set(adj[i]) for i in range(p)}
        removed = []
        for x in range(p):
            for y in sorted(frozen[x]):
                if y <= x:
                    continue
                neigh = sorted(frozen[x] - {y})
                if len(neigh) < level or len(neigh) > max_cond and level > max_cond:
                    continue
                subsets = [()] if level == 0 else list(combinations(neigh, level))
                for S in subsets:
                    if len(S) > max_cond:
                        continue
                    pv = _partial_corr_pvalue(data, x, y, S, corr)
                    if pv > alpha:
                        removed.append((x, y, S))
                        break
        if not removed and level > 0 and all(len(adj[i]) <= level for i in range(p)):
            break
        for x, y, S in removed:
            adj[x].discard(y); adj[y].discard(x); sepsets[(x, y)] = S
        level += 1
        if level > 0 and all(len(adj[i]) < level for i in range(p)):
            break
    edges = sorted((x, y) for x in range(p) for y in adj[x] if y > x)
    return edges, sepsets
