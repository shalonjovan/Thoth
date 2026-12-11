import math

import numpy as np
import pytest

from thoth.layer2.causal.discovery import AlignedSeries, discover
from thoth.layer2.causal.stats import bh_fdr, f_sf, granger, pearson

PERIODS = [f"2025-{i:02d}" if i <= 12 else f"2026-{i-12:02d}" for i in range(1, 25)]


def _desc(**kw):
    d = {"frequency": "monthly", "geography_level": "country", "unit": "index_points",
         "measurement_type": "index"}
    d.update(kw); return d


def _lagged_series(seed=7, n=24):
    rng = np.random.default_rng(seed)
    x = np.cumprod(1 + rng.normal(0.01, 0.02, n)) * 100
    y = np.empty(n); y[0] = 100.0
    for t in range(1, n):
        # y growth driven by lagged x growth
        y[t] = y[t - 1] * (1 + 0.8 * (x[t - 1] / x[t - 2] - 1 if t >= 2 else 0.01)
                           + rng.normal(0, 0.003))
    z = np.cumprod(1 + rng.normal(0.005, 0.005, n)) * 100  # unrelated-ish
    return x, y, z


def test_granger_f_sf_sanity():
    F, p, n = granger([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], [1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], lag=1)
    assert 0 <= p <= 1 and F >= 0
    assert f_sf(0.0, 1, 10) == 1.0


def test_bh_fdr_monotone():
    q = bh_fdr([0.01, 0.04, 0.03, 0.5])
    assert q[0] <= q[2] <= q[1] <= q[3] <= 1.0


def test_lagged_relationship_classified_predicts_or_influences_never_causes():
    x, y, z = _lagged_series()
    smap = {
        "candidate_driver": AlignedSeries("candidate_driver", PERIODS, x.tolist(), _desc()),
        "headline": AlignedSeries("headline", PERIODS, y.tolist(), _desc()),
        "unrelated": AlignedSeries("unrelated", PERIODS, z.tolist(), _desc()),
    }
    res = discover(smap, expert_constraints={("candidate_driver", "headline"): "plausible"})
    assert res["diagnostics"]["compatible"]
    arts = {(a.source, a.target): a for a in res["artifacts"]}
    key = ("cpt:variable:candidate_driver", "cpt:variable:headline")
    if key in arts:  # may be PREDICTS or INFLUENCES depending on robustness draw; never CAUSES
        a = arts[key]
        assert a.relation_type in ("PREDICTS", "INFLUENCES")
        assert a.evidence_status in ("ASSOCIATION_SUPPORTED", "CAUSAL_HYPOTHESIS")
        assert a.constraints["causal_claim_allowed"] is False
        assert a.properties["lag"] == {"value": 1, "unit": "months"}
        assert "q_value" in a.statistics["granger"]
    # global invariant: no CAUSES without strong identification
    assert all(a.relation_type != "CAUSES" for a in res["artifacts"])
    assert all(a.evidence_status != "CAUSAL_EFFECT_SUPPORTED" for a in res["artifacts"])


def test_forbidden_edge_rejected_and_recorded():
    x, y, z = _lagged_series()
    smap = {"a": AlignedSeries("a", PERIODS, x.tolist(), _desc()),
            "b": AlignedSeries("b", PERIODS, y.tolist(), _desc())}
    res = discover(smap, expert_constraints={("a", "b"): "forbidden"})
    rej = {(r.source, r.target) for r in res["rejected"]}
    assert ("cpt:variable:a", "cpt:variable:b") in rej
    assert all(a.source != "cpt:variable:a" or a.target != "cpt:variable:b" for a in res["artifacts"])


def test_strong_identification_only_path_to_causes():
    x, y, z = _lagged_series(seed=11)
    smap = {"a": AlignedSeries("a", PERIODS, x.tolist(), _desc()),
            "b": AlignedSeries("b", PERIODS, y.tolist(), _desc())}
    res = discover(smap, identification={("a", "b"): "regression_adjustment"})
    # regression adjustment estimates the effect but must NOT upgrade to CAUSES
    assert all(a.relation_type != "CAUSES" for a in res["artifacts"])
    est = [a for a in res["artifacts"] if a.evidence_assessment.causal_effect.estimated]
    for a in est:
        assert a.constraints["causal_claim_allowed"] is False
        assert a.evidence_assessment.causal_effect.estimate is not None


def test_contemporaneous_association_emitted_once_not_both_directions():
    rng = np.random.default_rng(3)
    x = np.cumprod(1 + rng.normal(0.008, 0.02, 24)) * 100
    y = x * (1 + rng.normal(0, 0.004, 24))  # contemporaneous only, no lag
    smap = {"alpha": AlignedSeries("alpha", PERIODS, x.tolist(), _desc()),
            "beta": AlignedSeries("beta", PERIODS, y.tolist(), _desc())}
    res = discover(smap)
    corr = [a for a in res["artifacts"] if a.relation_type == "CORRELATED_WITH"]
    assert len(corr) == 1  # symmetric association emitted once (canonical direction)
    pair = {(corr[0].source, corr[0].target)}
    assert pair == {("cpt:variable:alpha", "cpt:variable:beta")}


def test_frequency_mismatch_refused():
    x, y, z = _lagged_series()
    smap = {"monthly_var": AlignedSeries("monthly_var", PERIODS, x.tolist(), _desc()),
            "annual_var": AlignedSeries("annual_var", PERIODS, y.tolist(), _desc(frequency="annual"))}
    res = discover(smap)
    assert res["diagnostics"]["compatible"] is False
    assert res["artifacts"] == []


def test_insufficient_sample_rejected():
    smap = {"a": AlignedSeries("a", PERIODS[:6], [100, 101, 102, 103, 104, 105], _desc()),
            "b": AlignedSeries("b", PERIODS[:6], [100, 100, 101, 101, 102, 102], _desc())}
    res = discover(smap)
    assert res["artifacts"] == []
    assert len(res["rejected"]) >= 1


def test_edge_properties_carry_units():
    x, y, z = _lagged_series()
    smap = {"a": AlignedSeries("a", PERIODS, x.tolist(), _desc(unit="mm", measurement_type="rainfall_mm")),
            "b": AlignedSeries("b", PERIODS, y.tolist(), _desc())}
    res = discover(smap, expert_constraints={("a", "b"): "plausible"})
    for art in res["artifacts"] + res["rejected"]:
        assert "source_unit" in art.properties and "target_unit" in art.properties


def test_pc_orientation_collider():
    from thoth.layer2.causal.stats import pc_orient, pc_skeleton
    import numpy as _np
    rng = _np.random.default_rng(11)
    n = 400
    x = rng.normal(0, 1, n); y = rng.normal(0, 1, n); z = 0.8 * x + 0.8 * y + rng.normal(0, 0.5, n)
    edges, seps = pc_skeleton(_np.column_stack([x, y, z]))
    directed, undirected = pc_orient(edges, seps, 3)
    assert (0, 2) in directed and (1, 2) in directed  # x->z<-y
    assert undirected == []


def test_did_and_iv_estimators_recover_effects():
    import numpy as _np
    from thoth.layer2.causal.stats import did_estimate, iv_estimate
    rng = _np.random.default_rng(5)
    pre_t = 100 + rng.normal(0, 2, 20)
    post_t = 100 * _np.exp(0.30) + rng.normal(0, 2, 20)
    pre_c = 100 + rng.normal(0, 2, 20)
    post_c = 100 * _np.exp(0.05) + rng.normal(0, 2, 20)  # common shock +0.05 for both
    did = did_estimate(_np.concatenate([pre_t, post_t]), _np.concatenate([pre_c, post_c]), 19)
    assert did["estimated"] and abs(did["estimate"] - 0.25) < 0.08  # 0.30 treated jump - 0.05 common shock
    z = rng.normal(0, 1, 200); x = 2 * z + rng.normal(0, 0.5, 200); y = 3 * x + rng.normal(0, 1, 200)
    iv = iv_estimate(y, x, z)
    assert iv["estimated"] and abs(iv["estimate"] - 3.0) < 0.25
    assert iv["diagnostics"]["first_stage_F"] > 10


def test_discovery_did_identification_produces_estimate():
    import numpy as _np
    rng = _np.random.default_rng(9)
    n = 24
    treated = _np.cumprod(1 + rng.normal(0.01, 0.015, n)) * 100
    treated[16:] *= float(_np.exp(0.25))
    control = _np.cumprod(1 + rng.normal(0.01, 0.015, n)) * 100
    driver = _np.cumprod(1 + rng.normal(0.008, 0.02, n)) * 100
    smap = {
        "treated_var": AlignedSeries("treated_var", PERIODS, treated.tolist(), _desc()),
        "driver": AlignedSeries("driver", PERIODS, driver.tolist(), _desc()),
        "control_var": AlignedSeries("control_var", PERIODS, control.tolist(), _desc()),
    }
    res = discover(smap, identification={("treated_var", "driver"):
                                          {"method": "did", "control": "control_var", "pre_end_idx": 15}})
    ests = [a for a in res["artifacts"]
            if a.source == "cpt:variable:treated_var" and a.target == "cpt:variable:driver"]
    assert ests and ests[0].evidence_assessment.causal_effect.estimated
    assert ests[0].evidence_assessment.causal_effect.identification == "did"


def test_pair_filter_computes_only_focus_pairs():
    import numpy as _np
    rng = _np.random.default_rng(4)
    n = 24
    a = _np.cumprod(1 + rng.normal(0.01, 0.02, n)) * 100
    b = a * (1 + rng.normal(0, 0.004, n))          # contemporaneous with a
    c = _np.cumprod(1 + rng.normal(0.01, 0.02, n)) * 100
    smap = {"focus_a": AlignedSeries("focus_a", PERIODS, a.tolist(), _desc()),
            "other_b": AlignedSeries("other_b", PERIODS, b.tolist(), _desc()),
            "other_c": AlignedSeries("other_c", PERIODS, c.tolist(), _desc())}
    res = discover(smap, pair_filter=lambda x, y: x == "focus_a" or y == "focus_a")
    # only 2 ordered pairs computed (focus_a->other_b, other_b->focus_a, ...->other_c)
    assert res["diagnostics"]["n_tests"]["granger_ordered_pairs"] == 4
    assert all("focus_a" in (art.source + art.target) for art in res["artifacts"])


def test_ges_collider_and_chain_skeletons():
    import numpy as _np
    from thoth.layer2.causal.stats import ges_search
    rng = _np.random.default_rng(11)
    n = 400
    x = rng.normal(0, 1, n); y = rng.normal(0, 1, n); z = 0.8 * x + 0.8 * y + rng.normal(0, 0.5, n)
    d, _s = ges_search(_np.column_stack([x, y, z]))
    assert d == [(0, 2), (1, 2)]  # collider oriented into sink
    x2 = rng.normal(0, 1, n); y2 = 0.9 * x2 + rng.normal(0, 0.5, n); z2 = 0.9 * y2 + rng.normal(0, 0.5, n)
    d2, _s2 = ges_search(_np.column_stack([x2, y2, z2]))
    skel = sorted(tuple(sorted(e)) for e in d2)
    assert skel == [(0, 1), (1, 2)]  # chain skeleton (score-equivalent orientation acceptable)


def test_discovery_includes_ges_sensitivity():
    x, y, z = _lagged_series()
    smap = {"a": AlignedSeries("a", PERIODS, x.tolist(), _desc()),
            "b": AlignedSeries("b", PERIODS, y.tolist(), _desc()),
            "c": AlignedSeries("c", PERIODS, z.tolist(), _desc())}
    res = discover(smap, expert_constraints={("a", "b"): "plausible"})
    ges = res["diagnostics"]["ges_sensitivity"]
    assert "subset" in ges and "directed" in ges
    assert res["diagnostics"]["pc_skeleton"]["edges"] is not None
