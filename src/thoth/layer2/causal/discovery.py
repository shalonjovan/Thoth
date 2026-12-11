"""Causal discovery + Enhanced Evidence Assessment (§14.3, §14.5 A-D).

Pipeline per ordered pair (x -> y):
  compatibility pre-check -> contemporaneous correlation (BH-FDR within run)
  -> Granger lag-1 (primary) + lag-2 (sensitivity)  -> split-half robustness
  -> confounder/mediator candidate assessment     -> effect estimation
     only under a recorded identification strategy -> classification.

Classification invariants (enforced here, tested in Phase 8):
  * correlation only                -> CORRELATED_WITH / ASSOCIATION_SUPPORTED
  * Granger supported               -> PREDICTS (at most PREDICTS if unstable)
  * Granger + expert-plausible + robustness stable/partial + confounders
    unresolved-or-adjusted            -> INFLUENCES / CAUSAL_HYPOTHESIS (claim NOT allowed)
  * CAUSES / CAUSAL_EFFECT_SUPPORTED  -> only strong identification (iv|did|rct_like)
                                        with passing diagnostics; claim allowed
  * expert-forbidden edge             -> REJECTED (recorded, never published as supported)
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone

import numpy as np

from thoth.layer1.catalogue import check_compatibility
from thoth.layer2.causal.models import (
    CausalEffect, EvidenceAssessment, RelationshipArtifact,
)
from thoth.layer2.causal.stats import (bh_fdr, did_estimate, ges_search, granger, iv_estimate,
                                     log_changes, ols_effect, pc_orient, pc_skeleton,
                                     pearson, stationarity_report)

Q_THRESHOLD = 0.10
STRONG_IDENTIFICATION = {"iv", "did", "rct_like"}
RUN_VERSION = "thoth-causal-1.0"


class AlignedSeries:
    """name -> aligned log-change-ready monthly values + descriptors."""

    def __init__(self, name: str, periods: list[str], values: list[float], descriptor: dict):
        self.name, self.periods, self.values, self.descriptor = name, periods, values, descriptor


def align(series_map: dict[str, AlignedSeries]) -> tuple[list[str], dict[str, np.ndarray]]:
    common = None
    for s in series_map.values():
        common = set(s.periods) if common is None else common & set(s.periods)
    periods = sorted(common or [])
    aligned = {}
    for name, s in series_map.items():
        idx = {p: i for i, p in enumerate(s.periods)}
        aligned[name] = np.array([s.values[idx[p]] for p in periods], float)
    return periods, aligned


def _logch(v: np.ndarray) -> np.ndarray:
    return np.array(log_changes(v.tolist()), float)


def _split_half_sign_stable(x, y, lag=1) -> dict:
    n = len(y)
    if n < 16:
        return {"stable": False, "reason": "sample too small for split-half", "n": n}
    def sign(a, b):
        # partial sign proxy: correlation of lagged x with y
        xx, yy = a[:-lag] if lag else a, b[lag:] if lag else b
        r, _, _ = pearson(xx, yy)
        return (r > 0) - (r < 0)
    h = n // 2
    s1, s2 = sign(x[:h], y[:h]), sign(x[h:], y[h:])
    return {"stable": s1 == s2 and s1 != 0, "first_half_sign": int(s1),
            "second_half_sign": int(s2), "n": n}


def discover(series_map: dict[str, AlignedSeries], *,
             expert_constraints: dict[tuple[str, str], str] | None = None,
             identification: dict[tuple[str, str], str] | None = None,
             geography: str = "ALL_INDIA", min_n: int = 12,
             pair_filter=None) -> dict:
    """Returns {run_id, version, artifacts, rejected, diagnostics}."""
    expert = expert_constraints or {}
    ident = identification or {}
    periods, aligned = align(series_map)
    names = list(aligned.keys())
    desc = {n: series_map[n].descriptor for n in names}

    run_id = "causal-" + hashlib.sha256(
        f"{RUN_VERSION}|{periods}|{sorted(names)}".encode()).hexdigest()[:12]

    # transforms: level-like series (index, rainfall, price) -> log changes;
    # already-rate series pass through. All series are truncated to the same
    # transformed period axis so lengths always match.
    level_like = {"index", "rainfall_mm", "price", "level"}
    has_level = any(desc[n].get("measurement_type") in level_like for n in names)
    trans: dict[str, np.ndarray] = {}
    for n in names:
        if desc[n].get("measurement_type") in level_like:
            trans[n] = _logch(aligned[n])
        else:
            trans[n] = aligned[n][1:] if has_level else aligned[n]
    tperiods = periods[1:] if has_level else periods

    # --- stationarity + PC-stable skeleton (sensitivity analysis) ---
    stationarity = {n: stationarity_report(trans[n]) for n in names}
    pc_info: dict = {"edges": [], "method": "pc_stable_skeleton_fisherz", "alpha": 0.05,
                     "note": "sensitivity only — skeleton adjacency never creates or removes artifacts by itself"}
    pc_adjacent: set[tuple] = set()
    pc_directed_pairs: set[tuple] = set()
    if 3 <= len(names) <= 16:
        try:
            mat = np.column_stack([trans[n] for n in names])
            pc_edges, _seps = pc_skeleton(mat, alpha=0.05, max_level=3, max_cond=3)
            pc_info["edges"] = [[names[i], names[j]] for i, j in pc_edges]
            _dir, _und = pc_orient(pc_edges, _seps, len(names))
            pc_info["directed"] = [[names[i], names[j]] for i, j in _dir]
            pc_info["undirected"] = [[names[i], names[j]] for i, j in _und]
            pc_directed_pairs = {(names[i], names[j]) for i, j in _dir}
            pc_adjacent = {(names[i], names[j]) for i, j in pc_edges} | {(names[j], names[i]) for i, j in pc_edges}
        except Exception as _e:  # sensitivity must never break the primary pipeline
            pc_info["error"] = str(_e)

    # --- GES score-based sensitivity (subset: most-connected variables) ---
    ges_info: dict = {"directed": [], "subset": [], "note": "score-based sensitivity only; equivalence-class orientations are not causal proof"}
    ges_directed_pairs: set[tuple] = set()
    if len(names) >= 3:
        try:
            _mat = np.column_stack([trans[n] for n in names])
            _corr = np.corrcoef(_mat.T)
            _strength = np.nanmean(np.abs(_corr), axis=1)
            _order = list(np.argsort(-_strength)[:7])
            _sub_idx = sorted(_order.tolist())
            _sub_names = [names[i] for i in _sub_idx]
            _edges, _score = ges_search(_mat[:, _sub_idx])
            ges_directed_pairs = {(_sub_names[a], _sub_names[b]) for a, b in _edges}
            ges_info = {"directed": [[_sub_names[a], _sub_names[b]] for a, b in _edges],
                        "subset": _sub_names, "score": _score,
                        "note": "GES hill-climbing (Gaussian BIC) on top-connected subset; sensitivity only"}
        except Exception as _e:
            ges_info["error"] = str(_e)[:200]

    # --- compatibility pre-check (all pairs share run-level descriptors) ---
    compat_issues = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            c = check_compatibility(desc[a], desc[b])
            # unit dimension differences are expected across variables; only
            # frequency/geography-grain mismatches block the run
            blocking = [x for x in c["issues"] if not x.startswith("unit mismatch")]
            compat_issues.extend(blocking)
    if compat_issues:
        return {"run_id": run_id, "version": RUN_VERSION, "artifacts": [], "rejected": [],
                "diagnostics": {"compatible": False, "issues": compat_issues},
                "provenance": {"run_id": run_id, "generator": RUN_VERSION,
                               "generated_at": datetime.now(timezone.utc).isoformat()}}

    # --- contemporaneous correlations + Granger, with FDR over the run ---
    corr_tests, granger_tests = [], []  # (src,tgt,kind,p,extra)
    pairs = [(a, b) for a in names for b in names if a != b
             and (pair_filter is None or pair_filter(a, b))]
    for a, b in pairs:
        r, p, n = pearson(trans[a], trans[b])
        corr_tests.append((a, b, p, {"correlation": r, "n": int(n)}))
        F, pg, ng = granger(trans[a], trans[b], lag=1)
        granger_tests.append((a, b, pg, {"F": F, "n": int(ng), "lag": 1}))
    corr_q = bh_fdr([t[2] for t in corr_tests])
    gr_q = bh_fdr([t[2] for t in granger_tests])
    corr_lookup = {(a, b): (corr_tests[i][3], corr_q[i]) for i, (a, b, _, _) in enumerate(corr_tests)}
    gr_lookup = {(a, b): (granger_tests[i][3], gr_q[i]) for i, (a, b, _, _) in enumerate(granger_tests)}

    artifacts, rejected = [], []
    for a, b in sorted(pairs):
        (cstats, cq), (gstats, gq) = corr_lookup[(a, b)], gr_lookup[(a, b)]
        n = gstats["n"]
        constraint = expert.get((a, b), "unknown")
        cstats = {**cstats, "q_value": cq}
        gstats = {**gstats, "q_value": gq}
        base = dict(source=f"cpt:variable:{a}", target=f"cpt:variable:{b}",
                    properties={"source_unit": desc[a].get("unit"), "target_unit": desc[b].get("unit"),
                                "lag": {"value": 1, "unit": "months"},
                                "temporal_scope": f"{tperiods[0]}_to_{tperiods[-1]}" if tperiods else "",
                                "geography": geography,
                                "frequency": desc[a].get("frequency", "monthly"),
                                "contemporaneous": False},
                    provenance={"run_id": run_id, "generator": RUN_VERSION,
                                "methods": ["pearson", "granger_ols_f", "bh_fdr", "split_half", "pc_stable_skeleton_sensitivity", "ges_bic_sensitivity", "adf_kpss_stationarity"],
                                "alignment": "log-changes for index series; native otherwise",
                                "geography": geography})
        ev = EvidenceAssessment()
        ev.data_quality = {"n": int(n), "periods": [tperiods[0], tperiods[-1]] if tperiods else [],
                           "stationarity_target": stationarity.get(b)}
        ev.temporal = {"lag_months": 1, "frequency": desc[a].get("frequency", "monthly"),
                       "temporal_ordering": "source leads target by lag (Granger tested direction)"}
        ev.expert_knowledge = {"plausible": "supported", "forbidden": "contradicted"}.get(constraint, "unknown")

        # forbidden edge: recorded as rejected, never supported
        if constraint == "forbidden":
            rejected.append(RelationshipArtifact(
                artifact_id=f"{run_id}:{a}->{b}", relation_type="PREDICTS",
                evidence_status="REJECTED",
                evidence_assessment=ev,
                statistics={"correlation": cstats, "granger": gstats},
                constraints={"causal_claim_allowed": False, "reason": "expert-forbidden edge"},
                **base))
            continue

        if n < min_n:
            rejected.append(RelationshipArtifact(
                artifact_id=f"{run_id}:{a}->{b}", relation_type="CORRELATED_WITH",
                evidence_status="REJECTED", evidence_assessment=ev,
                statistics={"correlation": cstats, "granger": gstats},
                constraints={"causal_claim_allowed": False,
                             "reason": f"insufficient sample (n={n} < {min_n})"},
                **base))
            continue

        assoc_supported = cq < Q_THRESHOLD and abs(cstats["correlation"]) >= 0.2
        discusses = gq < Q_THRESHOLD

        # robustness: split-half + lag sensitivity
        F2, p2, _ = granger(trans[a], trans[b], lag=2)
        lag2_q = bh_fdr([p2])[0] if False else p2  # raw p recorded; primary decision uses lag-1 q
        stab = _split_half_sign_stable(trans[a], trans[b], lag=1)
        ev.robustness_detail = {"split_half": stab, "lag2_pvalue": p2,
                                "pc_skeleton_adjacent": (a, b) in pc_adjacent,
                                "pc_directed": (a, b) in pc_directed_pairs,
                                "ges_directed": (a, b) in ges_directed_pairs}
        if discusses and stab.get("stable"):
            ev.robustness = "stable"
        elif discusses:
            ev.robustness = "partially_stable" if stab.get("first_half_sign") != 0 else "unstable"
        else:
            ev.robustness = "not_tested" if not discusses else "unstable"

        # confounder / mediator candidates (§14.5A): third variable correlated
        # with both; classified mediator only if a->z and z->b Granger both hold
        # and a->b weakens after controlling z.
        conf_candidates, med_candidates = [], []
        for z in names:
            if z in (a, b):
                continue
            rz1, pz1, _ = pearson(trans[z], trans[a])
            rz2, pz2, _ = pearson(trans[z], trans[b])
            if pz1 < 0.05 and pz2 < 0.05:
                _, paz, _ = granger(trans[a], trans[z], lag=1)
                _, pzb, _ = granger(trans[z], trans[b], lag=1)
                if paz < 0.05 and pzb < 0.05:
                    med_candidates.append(z)
                else:
                    conf_candidates.append(z)
        ev.confounder_candidates = conf_candidates
        ev.mediator_candidates = med_candidates
        ev.confounders = "not_assessed" if not (conf_candidates or med_candidates) else "unresolved"

        # effect estimation only under recorded identification (§14.5C)
        _id_raw = ident.get((a, b))
        id_strategy = _id_raw.get("method") if isinstance(_id_raw, dict) else _id_raw
        effect = CausalEffect()
        if isinstance(_id_raw, dict) and _id_raw.get("method") == "did" and _id_raw.get("control"):
            _ctrl = _id_raw["control"]
            if _ctrl in aligned and a in aligned:
                _r = did_estimate(aligned[a], aligned[_ctrl], int(_id_raw.get("pre_end_idx", 11)))
                if _r.get("estimated"):
                    effect = CausalEffect(estimated=True, method=_r["method"], identification="did",
                                          estimate=_r["estimate"], ci_low=_r.get("ci_low"),
                                          ci_high=_r.get("ci_high"), diagnostics=_r.get("diagnostics") or {},
                                          reason="DiD under recorded identification (treated vs control series)")
                    if conf_candidates:
                        ev.confounders = "assessed_adjusted"
        elif isinstance(_id_raw, dict) and _id_raw.get("method") == "iv" and _id_raw.get("instrument"):
            _inst = _id_raw["instrument"]
            if _inst in trans and _inst not in (a, b):
                _r = iv_estimate(trans[b][1:], trans[a][:-1], trans[_inst][:-1])
                if _r.get("estimated"):
                    effect = CausalEffect(estimated=True, method=_r["method"], identification="iv",
                                          estimate=_r["estimate"], ci_low=_r.get("ci_low"),
                                          ci_high=_r.get("ci_high"), diagnostics=_r.get("diagnostics") or {},
                                          reason=f"IV/2SLS with instrument {_inst} under recorded identification")
                    if conf_candidates:
                        ev.confounders = "assessed_adjusted"
        elif id_strategy:
            # lagged-x regression on log-changes with optional controls (confounder candidates)
            yv, xv = trans[b][1:], trans[a][:-1]
            X = np.column_stack([np.ones(len(yv)), xv] + [trans[z][:-1] for z in conf_candidates])
            res = ols_effect(yv, X, ["const", a] + conf_candidates)
            coef = res[a]
            effect = CausalEffect(estimated=True, method="lagged_ols",
                                  identification=id_strategy,
                                  estimate=coef["coef"],
                                  ci_low=coef.get("ci_low"), ci_high=coef.get("ci_high"),
                                  diagnostics={"controls": conf_candidates, "se": coef.get("se")},
                                  reason="estimated under recorded identification strategy")
            if conf_candidates:
                ev.confounders = "assessed_adjusted"
        ev.causal_effect = effect
        ev.statistical = "supported" if (discusses or assoc_supported) else "not_supported"

        # --- classification ---
        if effect.estimated and id_strategy in STRONG_IDENTIFICATION \
                and effect.ci_low is not None and effect.ci_low * effect.ci_high > 0:
            rtype, status, claim = "CAUSES", "CAUSAL_EFFECT_SUPPORTED", True
        elif discusses and ev.robustness in ("stable", "partially_stable") and constraint == "plausible":
            rtype, status, claim = "INFLUENCES", "CAUSAL_HYPOTHESIS", False
        elif discusses:
            rtype, status, claim = "PREDICTS", "ASSOCIATION_SUPPORTED", False
        elif assoc_supported:
            rtype, status, claim = "CORRELATED_WITH", "ASSOCIATION_SUPPORTED", False
        else:
            rejected.append(RelationshipArtifact(
                artifact_id=f"{run_id}:{a}->{b}", relation_type="CORRELATED_WITH",
                evidence_status="REJECTED", evidence_assessment=ev,
                statistics={"correlation": cstats, "granger": gstats},
                constraints={"causal_claim_allowed": False, "reason": "no supported evidence"}, **base))
            continue

        # Contemporaneous association is symmetric: emit CORRELATED_WITH once
        # per unordered pair (canonical a<b), never in both directions.
        # Directional results (PREDICTS/INFLUENCES/CAUSES) are kept per direction.
        if rtype == "CORRELATED_WITH" and a > b:
            continue

        artifacts.append(RelationshipArtifact(
            artifact_id=f"{run_id}:{a}->{b}", relation_type=rtype, evidence_status=status,
            evidence_assessment=ev,
            statistics={"correlation": cstats, "granger": gstats,
                        "n_tests_granger": len(granger_tests)},
            constraints={"causal_claim_allowed": claim,
                         "causal_claim_reason": ("identification strategy recorded and passed diagnostics"
                                                 if claim else
                                                 "association/prediction/hypothesis only — causal claim not allowed")},
            **base))

    return {"run_id": run_id, "version": RUN_VERSION, "artifacts": artifacts, "rejected": rejected,
            "diagnostics": {"compatible": True, "n_series": len(names), "periods": [periods[0], periods[-1]] if periods else [],
                            "n_tests": {"granger_ordered_pairs": len(granger_tests)},
                            "stationarity": stationarity, "pc_skeleton": pc_info,
                            "ges_sensitivity": ges_info},
            "provenance": {"run_id": run_id, "generator": RUN_VERSION,
                           "generated_at": datetime.now(timezone.utc).isoformat(),
                           "q_threshold": Q_THRESHOLD,
                           "note": "Granger = predictive precedence, not causation; CAUSES requires strong identification."}}
