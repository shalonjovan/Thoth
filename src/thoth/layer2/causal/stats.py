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


# --- PC orientation: v-structures + Meek rules (sensitivity structure) ---
def pc_orient(edges, sepsets, p: int):
    """Orient a PC skeleton. edges: [(i,j)]; sepsets: {(i,j): tuple}.
    Returns (directed, undirected) as sorted index-pair lists.
    v-structure: unshielded triple x-z-y with z not in sepset(x,y) -> x->z<-y.
    Meek R1/R2 applied to closure (simplified, documented)."""
    adj = {i: set() for i in range(p)}
    for a, b in edges:
        adj[a].add(b); adj[b].add(a)
    directed: set[tuple[int, int]] = set()
    def _sep(x, y):
        return sepsets.get((x, y), sepsets.get((y, x), ()))
    # v-structures
    for z in range(p):
        nbrs = sorted(adj[z])
        for ii in range(len(nbrs)):
            for jj in range(ii + 1, len(nbrs)):
                x, y = nbrs[ii], nbrs[jj]
                if y in adj[x]:
                    continue  # shielded
                if z not in _sep(x, y):
                    directed.add((x, z)); directed.add((y, z))
    # Meek R1: a->b, b-c, a not adj c  => b->c ; R2: a->b->c, a-c => a->c
    changed = True
    while changed:
        changed = False
        undirected = {(a, b) for a, b in edges if (a, b) not in directed and (b, a) not in directed}
        for (a, b) in list(directed):
            for (u, v) in list(undirected):
                if u == b and v not in adj[a] and a != v:
                    directed.add((b, v)); changed = True
                elif v == b and u not in adj[a] and a != u:
                    directed.add((b, u)); changed = True
        for (a, b) in list(directed):
            for (b2, c) in list(directed):
                if b2 != b:
                    continue
                if c in adj[a] and (a, c) not in directed and (c, a) not in directed:
                    directed.add((a, c)); changed = True
    undirected_final = sorted((a, b) for a, b in edges
                                if (a, b) not in directed and (b, a) not in directed)
    return sorted(directed), undirected_final


# --- effect estimators: DiD (2x2 pooled OLS) and IV/2SLS ---
def did_estimate(treated_levels, control_levels, pre_end_idx: int):
    """Difference-in-differences on log levels, pooled OLS outcome model.
    Indices 0..pre_end_idx = pre, rest = post. Returns effect + CI + diagnostics."""
    y_t = np.log(np.asarray(treated_levels, float))
    y_c = np.log(np.asarray(control_levels, float))
    n_t, n_c = len(y_t), len(y_c)
    if pre_end_idx < 1 or n_t <= pre_end_idx + 1 or n_c <= pre_end_idx + 1:
        return {"estimated": False, "reason": "insufficient pre/post periods for DiD"}
    # pooled rows: [const, treat, post, treat*post]
    rows, y = [], []
    for i, v in enumerate(y_c):
        rows.append([1, 0, 1 if i > pre_end_idx else 0, 0]); y.append(v)
    for i, v in enumerate(y_t):
        post = 1 if i > pre_end_idx else 0
        rows.append([1, 1, post, post]); y.append(v)
    res = ols_effect(np.array(y), np.array(rows, float), ["const", "treat", "post", "treat_post"])
    eff = res["treat_post"]
    return {"estimated": True, "method": "did_2x2_ols_log_levels", "estimate": eff["coef"],
            "ci_low": eff.get("ci_low"), "ci_high": eff.get("ci_high"), "se": eff.get("se"),
            "diagnostics": {"n_treat": n_t, "n_control": n_c, "pre_end_idx": pre_end_idx}}


def iv_estimate(y, x_endog, z_instrument):
    """Single-instrument 2SLS: y ~ x (instrumented by z), with intercept.
    Returns estimate/CI + first-stage F diagnostic."""
    y = np.asarray(y, float); x = np.asarray(x_endog, float); z = np.asarray(z_instrument, float)
    n = len(y)
    if n < 10 or np.std(z) == 0 or np.std(x) == 0:
        return {"estimated": False, "reason": "insufficient variation for IV"}
    Z = np.column_stack([np.ones(n), z])
    beta_first, *_ = np.linalg.lstsq(Z, x, rcond=None)
    resid_fs = x - Z @ beta_first
    dof = max(n - 2, 1)
    s2 = float(resid_fs @ resid_fs) / dof
    try:
        cov = s2 * np.linalg.inv(Z.T @ Z)
        se_first = math.sqrt(max(cov[1, 1], 0.0))
    except np.linalg.LinAlgError:
        return {"estimated": False, "reason": "singular first stage"}
    F = float((beta_first[1] / se_first) ** 2) if se_first else 0.0
    x_hat = Z @ beta_first
    X2 = np.column_stack([np.ones(n), x_hat])
    beta2, *_ = np.linalg.lstsq(X2, y, rcond=None)
    resid = y - np.column_stack([np.ones(n), x]) @ beta2
    s2_2 = float(resid @ resid) / max(n - 2, 1)
    try:
        cov2 = s2_2 * np.linalg.inv(X2.T @ X2)
        se2 = math.sqrt(max(cov2[1, 1], 0.0))
    except np.linalg.LinAlgError:
        return {"estimated": False, "reason": "singular second stage"}
    est = float(beta2[1])
    return {"estimated": True, "method": "iv_2sls_single_instrument", "estimate": est,
            "ci_low": est - 2 * se2, "ci_high": est + 2 * se2, "se": se2,
            "diagnostics": {"first_stage_F": F, "first_stage_coef": float(beta2[1] * 0 + beta_first[1])}}


# --- GES-style greedy DAG search (Gaussian BIC hill-climbing) ---
def _local_bic(data: np.ndarray, node: int, parents: tuple, cache: dict) -> float:
    key = (node, parents)
    if key in cache:
        return cache[key]
    y = data[:, node]
    n = len(y)
    if parents:
        X = np.column_stack([np.ones(n)] + [data[:, p] for p in parents])
    else:
        X = np.ones((n, 1))
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    rss = max(float(resid @ resid), 1e-12)
    score = -0.5 * n * math.log(rss / n) - 0.5 * (len(parents) + 1) * math.log(n)
    cache[key] = score
    return score


def _reaches(adj: dict, src: int, dst: int) -> bool:
    stack, seen = [src], set()
    while stack:
        u = stack.pop()
        if u == dst:
            return True
        if u in seen:
            continue
        seen.add(u)
        stack.extend(adj.get(u, ()))
    return False


def ges_search(data: np.ndarray):
    """Greedy equivalence-style DAG hill-climbing (add/delete/reverse moves
    maximizing total Gaussian BIC). Bounded for p<=8 variables (callers
    subset). Returns (directed_edges, total_score). Sensitivity analysis:
    score-equivalent DAGs fit identically — orientation claims still go
    through discovery.py evidence classification."""
    data = np.asarray(data, float)
    n, p = data.shape
    if p < 2 or n < 12:
        return [], 0.0
    cache: dict = {}
    parents: dict[int, set] = {i: set() for i in range(p)}

    def total_score(par: dict) -> float:
        return sum(_local_bic(data, i, tuple(sorted(par[i])), cache) for i in range(p))

    cur = total_score(parents)
    improved = True
    while improved:
        improved = False
        best_gain, best_move, best_par = 1e-9, None, None
        # generate moves
        moves = []
        for a in range(p):
            for b in range(p):
                if a == b:
                    continue
                if b not in parents[a]:  # add a->b if acyclic (no path b~>a)
                    adj = {i: set(parents[i]) for i in range(p)}
                    # edge a->b means a parent of b; cycle if b reaches a via parent links reversed:
                    # build children adjacency for reachability b -> ... -> a
                    children = {i: set() for i in range(p)}
                    for node, ps in parents.items():
                        for par in ps:
                            children[par].add(node)
                    if not _reaches(children, b, a):
                        moves.append(("add", a, b))
                if a in parents[b]:  # delete a->b and reverse b->a candidates handled below
                    moves.append(("del", a, b))
                    # reverse: delete a->b then add b->a if acyclic
                    moves.append(("rev", a, b))
        for kind, a, b in moves:
            trial = {i: set(parents[i]) for i in range(p)}
            if kind == "add":
                trial[b].add(a)
            elif kind == "del":
                trial[b].discard(a)
            else:  # rev a->b becomes b->a
                trial[b].discard(a)
                children = {i: set() for i in range(p)}
                for node, ps in trial.items():
                    for par in ps:
                        children[par].add(node)
                if _reaches(children, a, b):
                    continue
                trial[a].add(b)
            # only affected nodes change score: b (and a for reverse)
            gain = 0.0
            for node in ({b} if kind != "rev" else {a, b}):
                gain += _local_bic(data, node, tuple(sorted(trial[node])), cache) \
                    - _local_bic(data, node, tuple(sorted(parents[node])), cache)
            if gain > best_gain:
                best_gain, best_move, best_par = gain, (kind, a, b), trial
        if best_move is not None:
            parents = best_par
            cur += best_gain
            improved = True
    directed = sorted((par, node) for node in range(p) for par in parents[node])
    return directed, round(float(cur), 3)
