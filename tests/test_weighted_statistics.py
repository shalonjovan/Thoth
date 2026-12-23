"""Official CPI 2024 weights, weighted core/contribution calculations,
reconciliation checks, and answer-layer provenance.

TDD: these tests pin the behavior before implementation. All weights are
copied verbatim from MoSPI Annexure 5.3a; nothing is approximated.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer3.answer import ask
from thoth.layer3.operations import execute_statistical_request
from thoth.layer3.statistics import (
    CORE_EXCLUDED_DIVISIONS,
    OFFICIAL_WEIGHTS_PATH,
    RECONCILIATION_TOLERANCE_PP,
    WeightValidationError,
    contributions_to_change_in_inflation,
    contributions_to_inflation,
    load_official_division_weights,
    reconcile_components,
    weight_provenance,
    weighted_core_inflation,
    weighted_index,
    weights_for_sector,
)
from thoth.layer3.understanding import parse_question

OFFLINE = {"agent": False}

def _recorded_slice(year, month):
    payload = json.loads(
        Path("tests/fixtures/mospi_cpi_fixture.json").read_text()
    )
    return next(
        entry["rows"] for entry in payload["slices"]
        if entry["state_code"] == 1 and entry["sector_code"] == 3
        and entry["year"] == year and entry["month_code"] == month
    )


def _division_indices(year, month):
    return {
        row["code"]: float(row["index"])
        for row in _recorded_slice(year, month)
        if row["code"] and row["index"] is not None
    }


def _headline_inflation(year, month):
    return float(next(
        row["inflation"] for row in _recorded_slice(year, month)
        if not row["code"]
    ))


SEP_2026 = _division_indices(2026, 9)
SEP_2025 = _division_indices(2025, 9)
AUG_2026 = _division_indices(2026, 8)
AUG_2025 = _division_indices(2025, 8)


@pytest.fixture(scope="module")
def official_weights():
    return load_official_division_weights()


@pytest.fixture(scope="module")
def cpi_session():
    factory = session_factory("sqlite://")
    s = factory()
    try:
        ingest_all(s, live=False)
        yield s
    finally:
        s.close()


def test_load_official_weights_exact_annexure_5_3a_values_and_provenance(official_weights):
    w = official_weights
    assert OFFICIAL_WEIGHTS_PATH.exists()
    assert w["base_year"] == 2024
    assert "HCES 2023-24" in w["weight_reference_period"]
    assert set(w["divisions"]) == set(SEP_2026)
    assert w["divisions"]["01"]["weights"]["Combined"] == pytest.approx(36.753106310100868)
    assert w["divisions"]["04"]["weights"]["Combined"] == pytest.approx(17.664572688342965)
    assert w["divisions"]["13"]["weights"]["Combined"] == pytest.approx(5.03776014859179)
    # Annexure 5.3a Rural/Urban columns are shares of the all-India total;
    # Combined is their sum and totals 100.
    for sector in ("Rural", "Urban", "Combined"):
        assert sum(d["weights"][sector] for d in w["divisions"].values()) > 0
    assert sum(d["weights"]["Combined"] for d in w["divisions"].values()) == pytest.approx(100.0, abs=1e-9)
    for code, node in w["divisions"].items():
        assert node["weights"]["Combined"] == pytest.approx(
            node["weights"]["Rural"] + node["weights"]["Urban"], abs=1e-9), code
    # Rural/Urban columns do not total 100; sector aggregates must renormalise.
    assert sum(d["weights"]["Rural"] for d in w["divisions"].values()) == pytest.approx(
        55.41920562300626, abs=1e-9)
    assert sum(d["weights"]["Urban"] for d in w["divisions"].values()) == pytest.approx(
        44.580794376993424, abs=1e-9)
    rural = weighted_core_inflation(
        {code: 110.0 for code in SEP_2026}, {code: 100.0 for code in SEP_2026},
        w, sector="Rural")
    assert rural["rate_pct"] == pytest.approx(10.0)
    assert rural["sector"] == "Rural"
    assert rural["included_weight_pct"] + rural["excluded_weight_pct"] == pytest.approx(100.0)
    assert "Annexure 5.3a" in w["source"]["annexure"]
    assert "CPI 2024" in w["source"]["version"]
    assert w["source"]["source_url"].endswith("Export_report_CPI.pdf")
    assert w["source"]["linked_workbook_url"].endswith("Annex_5.3.xlsx")
    assert w["source"]["faq_url"].endswith("Annexure_V.pdf")
    assert "verify terms at source" in w["provenance"]["licence"].lower()

    prov = weight_provenance(w)
    assert prov["annexure"] == w["source"]["annexure"]
    assert prov["source_url"] == w["source"]["source_url"]
    assert prov["version"] == w["source"]["version"]
    assert prov["licence"] == w["provenance"]["licence"]
    assert prov["base_year"] == 2024
    assert "HCES 2023-24" in prov["weight_reference_period"]
    assert "2024" in prov["price_reference_period"]


@pytest.mark.parametrize("mutation, match", [
    (lambda p: p.pop("provenance"), "provenance"),
    (lambda p: p["provenance"].update(licence=""), "licence"),
    (lambda p: p["source"].pop("source_url"), "source_url"),
    (lambda p: p["source"].update(version=""), "version"),
])
def test_load_official_weights_rejects_missing_provenance(tmp_path, mutation, match, official_weights):
    payload = copy.deepcopy(official_weights)
    mutation(payload)
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(payload))
    with pytest.raises(WeightValidationError, match=match):
        load_official_division_weights(bad)


@pytest.mark.parametrize("field", [
    "publisher", "publication", "annexure_title", "faq_url", "workbook_sha256",
])
def test_load_official_weights_requires_complete_source_citation(tmp_path, field, official_weights):
    payload = copy.deepcopy(official_weights)
    payload["source"].pop(field)
    bad = tmp_path / "incomplete.json"
    bad.write_text(json.dumps(payload))
    with pytest.raises(WeightValidationError, match=field):
        load_official_division_weights(bad)


def test_load_official_weights_rejects_bad_values_and_missing_divisions(tmp_path, official_weights):
    missing = copy.deepcopy(official_weights)
    missing["divisions"].pop("13")
    p = tmp_path / "missing.json"
    p.write_text(json.dumps(missing))
    with pytest.raises(WeightValidationError, match="division"):
        load_official_division_weights(p)

    non_sum = copy.deepcopy(official_weights)
    non_sum["divisions"]["01"]["weights"]["Combined"] += 1.0
    p = tmp_path / "nonsum.json"
    p.write_text(json.dumps(non_sum))
    with pytest.raises(WeightValidationError, match="sum"):
        load_official_division_weights(p)

    negative = copy.deepcopy(official_weights)
    negative["divisions"]["01"]["weights"]["Combined"] = -1.0
    p = tmp_path / "negative.json"
    p.write_text(json.dumps(negative))
    with pytest.raises(WeightValidationError, match="weight"):
        load_official_division_weights(p)

    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json")
    with pytest.raises(WeightValidationError, match="JSON"):
        load_official_division_weights(malformed)


def test_weighted_index_normalises_sector_totals_and_renormalises_exclusions():
    weights = {"A": 60.0, "B": 30.0, "C": 10.0}
    indices = {"A": 120.0, "B": 110.0, "C": 100.0}
    assert weighted_index(indices, weights) == pytest.approx(115.0)
    assert weighted_index(indices, weights, include_codes=("A", "C")) == pytest.approx(
        (60 * 120 + 10 * 100) / 70)
    with pytest.raises(ValueError):
        weighted_index({"A": 120.0}, weights)
    with pytest.raises(ValueError):
        weighted_index(indices, weights, include_codes=("A", "missing"))


def test_weighted_core_inflation_excludes_divisions_and_never_claims_official_core(official_weights):
    current = {code: 110.0 for code in SEP_2026}
    prior = {code: 100.0 for code in SEP_2026}
    current["01"] = 200.0
    current["04"] = 200.0
    result = weighted_core_inflation(current, prior, official_weights)
    assert result["rate_pct"] == pytest.approx(10.0)
    assert tuple(result["excluded_codes"]) == CORE_EXCLUDED_DIVISIONS
    assert "01" not in result["included_codes"] and "04" not in result["included_codes"]
    assert len(result["included_codes"]) == 10
    assert result["weights_loaded"] is True
    assert result["is_official_core"] is False
    assert result["official_definition_match"] is False
    caveat = result["caveat"].lower()
    assert "not" in caveat and "official" in caveat and "core" in caveat
    assert "housing" in caveat and "fuel" in caveat
    wmap = weights_for_sector(official_weights, "Combined")
    excluded_pct = 100 * sum(wmap[code] for code in CORE_EXCLUDED_DIVISIONS) / sum(wmap.values())
    assert result["included_weight_pct"] == pytest.approx(100 - excluded_pct)
    assert result["excluded_weight_pct"] == pytest.approx(excluded_pct)
    assert result["weight_provenance"]["annexure"] == official_weights["source"]["annexure"]


def test_weighted_core_and_contributions_reconcile_to_published_headline(official_weights):
    headline = _headline_inflation(2026, 9)
    wmap = weights_for_sector(official_weights, "Combined")
    included = set(wmap) - set(CORE_EXCLUDED_DIVISIONS)
    expected_core = (
        sum(wmap[code] * SEP_2026[code] for code in included)
        / sum(wmap[code] * SEP_2025[code] for code in included) - 1
    ) * 100
    core = weighted_core_inflation(
        SEP_2026, SEP_2025, official_weights, published_headline=headline)
    assert core["rate_pct"] == pytest.approx(expected_core)
    rec = core["reconciliation"]
    assert rec["passed"] is True
    assert rec["tolerance_pp"] == RECONCILIATION_TOLERANCE_PP
    assert rec["absolute_gap_pp"] == pytest.approx(
        abs(rec["calculated_headline_pp"] - headline))
    assert "rounded to 2 decimal" in rec["tolerance_basis"].lower()

    contrib = contributions_to_inflation(
        SEP_2026, SEP_2025, official_weights, published_headline=headline)
    assert contrib["semantics"] == "contribution to inflation"
    assert contrib["unit"] == "percentage points of headline YoY inflation"
    assert contrib["causal_claim"] is False
    assert "not contribution to change" in contrib["distinction"].lower()
    ranked = contrib["ranked"]
    denominator = sum(wmap[code] * SEP_2025[code] for code in wmap)
    expected = {
        code: 100 * wmap[code] * (SEP_2026[code] - SEP_2025[code]) / denominator
        for code in wmap
    }
    assert [row["code"] for row in ranked] == sorted(
        expected, key=lambda code: (-expected[code], code))
    assert [row["contribution_pp"] for row in ranked] == pytest.approx(
        [expected[row["code"]] for row in ranked])
    assert contrib["headline"]["calculated_yoy_inflation_pct"] == pytest.approx(sum(expected.values()))
    assert contrib["headline"]["published_yoy_inflation_pct"] == pytest.approx(headline)
    assert contrib["reconciliation"]["passed"] is True
    assert contrib["reconciliation"]["component_sum_pp"] == pytest.approx(sum(expected.values()))
    assert contrib["weight_provenance"]["licence"] == official_weights["provenance"]["licence"]


def test_contributions_to_change_in_inflation_is_a_distinct_measure(official_weights):
    current_headline = _headline_inflation(2026, 9)
    previous_headline = _headline_inflation(2026, 8)
    result = contributions_to_change_in_inflation(
        SEP_2026, AUG_2026, SEP_2025, AUG_2025, official_weights,
        published_headline=current_headline, published_previous_headline=previous_headline)
    assert result["semantics"] == "contribution to change in inflation"
    assert result["causal_claim"] is False
    assert "not the level contribution" in result["distinction"].lower()
    wmap = weights_for_sector(official_weights, "Combined")
    def rate(current, previous):
        return 100 * (
            sum(wmap[code] * current[code] for code in wmap)
            / sum(wmap[code] * previous[code] for code in wmap) - 1
        )
    current_rate = rate(SEP_2026, SEP_2025)
    previous_rate = rate(AUG_2026, AUG_2025)
    assert result["headline"]["current_yoy_inflation_pct"] == pytest.approx(current_rate)
    assert result["headline"]["previous_yoy_inflation_pct"] == pytest.approx(previous_rate)
    assert result["headline"]["calculated_change_pp"] == pytest.approx(current_rate - previous_rate)
    assert result["headline"]["published_change_pp"] == pytest.approx(current_headline - previous_headline)
    ranked = result["ranked"]
    assert [row["change_pp"] for row in ranked] == sorted(
        (row["change_pp"] for row in ranked), reverse=True)
    assert sum(r["change_pp"] for r in ranked) == pytest.approx(current_rate - previous_rate)
    assert result["reconciliation"]["passed"] is True


def test_reconcile_components_requires_components_to_match_headline_within_tolerance():
    ok = reconcile_components(
        {"01": 2.71, "13": 0.74}, calculated_headline=3.45, published_headline=3.44)
    assert ok["passed"] is True
    assert ok["component_sum_pp"] == pytest.approx(3.45)
    assert ok["absolute_gap_pp"] == pytest.approx(0.01)
    assert ok["tolerance_pp"] == RECONCILIATION_TOLERANCE_PP

    too_far = reconcile_components(
        {"01": 2.71, "13": 0.74}, calculated_headline=3.45, published_headline=3.50)
    assert too_far["passed"] is False

    mismatch = reconcile_components(
        {"01": 2.71, "13": 0.74}, calculated_headline=4.0, published_headline=4.0)
    assert mismatch["passed"] is False


def test_parser_distinguishes_contribution_to_inflation_and_change():
    level = parse_question(
        "Which CPI divisions contributed the most to headline inflation in September 2026?")
    assert level.analysis == "contribution_to_inflation"
    change = parse_question(
        "Which divisions contributed most to the change in inflation between August and September 2026?")
    assert change.analysis == "contribution_to_change_in_inflation"
    assert change.period_start == "2026-08" and change.period_end == "2026-09"


def test_parser_routes_bare_core_inflation_to_weighted_analytical_measure():
    parsed = parse_question("Calculate core inflation for rural India in September 2026.")
    assert parsed.analysis == "core_inflation"
    assert parsed.sector == "Rural" and parsed.period_start == "2026-09"


def test_answer_core_inflation_uses_official_weights_and_cites_provenance(cpi_session):
    r = ask(cpi_session,
            "Calculate the core inflation rate (excluding food and fuel) at the national level for September 2026.",
            OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["statistical_operation"] == "weighted"
    low = r["answer"].lower()
    assert "weighted" in low
    assert "annexure 5.3a" in low
    assert "not" in low and "official" in low and "core" in low
    assert "unweighted" not in low
    assert "housing" in low and "fuel" in low
    bundle = r["evidence_bundle"]
    wc = bundle["weighted_core"]
    assert wc["weights_loaded"] is True
    assert wc["is_official_core"] is False
    assert wc["reconciliation"]["passed"] is True
    assert bundle["reconciliation"]["passed"] is True
    assert bundle["weights_loaded"] is True
    prov = bundle["weight_provenance"]
    assert prov["source_url"].endswith("Export_report_CPI.pdf")
    assert prov["annexure"] == "Annexure 5.3a"
    assert "verify terms at source" in prov["licence"].lower()
    assert bundle["claim_validation"]["valid"] is True
    # Evidence includes both current and prior-year observations used.
    periods = {o["period"] for o in bundle["observations"] if o.get("period")}
    assert {"2026-09", "2025-09"} <= periods


def test_weighted_statistical_operation_returns_reconciliation_and_claim_evidence(cpi_session):
    parsed = parse_question(
        "Calculate the core inflation rate excluding food and fuel for All India "
        "in September 2026."
    )

    result = execute_statistical_request(
        cpi_session, "mospi_cpi", "CPI_INFLATION_YOY", parsed)

    assert result["status"] == "ANSWERED"
    assert result["evidence_bundle"]["weighted_core"]["reconciliation"]["passed"]
    assert result["evidence_bundle"]["claim_validation"]["valid"]


def test_evaluator_detects_a_weighted_core_result_changed_from_source(cpi_session):
    from thoth.evals.runner import resolve_store_expectations

    result = ask(
        cpi_session,
        "Calculate core inflation excluding food and fuel for All India in September 2026.",
        OFFLINE,
    )
    assert result["status"] == "ANSWERED"
    assert resolve_store_expectations(cpi_session, result)["issues"] == []
    result["evidence_bundle"]["weighted_core"]["rate_pct"] += 1

    expectations = resolve_store_expectations(cpi_session, result)

    assert any("weighted core" in issue for issue in expectations["issues"])


def test_answer_bare_core_inflation_question_uses_weighted_measure(cpi_session):
    r = ask(cpi_session, "What is core inflation in September 2026?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "weighted" in r["answer"].lower()
    assert "official" in r["answer"].lower()
    assert r["evidence_bundle"]["weighted_core"]["is_official_core"] is False
    assert r["evidence_bundle"]["claim_validation"]["valid"] is True


def test_answer_weighted_contributions_to_inflation_with_explainability(cpi_session):
    r = ask(cpi_session,
            "Which CPI divisions contributed the most to headline inflation in September 2026?",
            OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    ans = r["answer"]
    low = ans.lower()
    assert "percentage points" in low
    assert "not a causal" in low or "not causal" in low
    assert "not contribution to change" in low
    bundle = r["evidence_bundle"]
    wc = bundle["weighted_contributions"]
    assert wc["semantics"] == "contribution to inflation"
    assert wc["reconciliation"]["passed"] is True
    assert bundle["reconciliation"]["passed"] is True
    assert bundle["weight_provenance"]["annexure"] == "Annexure 5.3a"
    assert bundle["claim_validation"]["valid"] is True
    assert {o["period"] for o in bundle["observations"] if o.get("period")} >= {
        "2026-09", "2025-09"}


def test_answer_weighted_contributions_to_change_with_explainability(cpi_session):
    r = ask(cpi_session,
            "What was the contribution to the change in All India CPI inflation between August and September 2026?",
            OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    ans = r["answer"]
    low = ans.lower()
    assert "change in inflation" in low
    assert "august 2026" in low and "september 2026" in low
    assert "not the level contribution" in low
    assert "not a causal" in low or "not causal" in low
    bundle = r["evidence_bundle"]
    wc = bundle["weighted_contributions"]
    assert wc["semantics"] == "contribution to change in inflation"
    assert wc["reconciliation"]["passed"] is True
    assert bundle["reconciliation"]["passed"] is True
    assert bundle["claim_validation"]["valid"] is True
    assert {o["period"] for o in bundle["observations"] if o.get("period")} >= {
        "2026-08", "2026-09", "2025-08", "2025-09"}


def test_weighted_answer_refuses_other_geography_without_inventing_weights(cpi_session):
    r = ask(cpi_session,
            "Calculate core inflation excluding food and fuel for Tamil Nadu in September 2026.",
            OFFLINE)
    assert r["status"] == "ABSTAIN", r["answer"]
    assert "all-india" in r["answer"].lower() or "all india" in r["answer"].lower()
    assert "weight" in r["answer"].lower()
    assert r["evidence_bundle"].get("reason") == "weights_scope_mismatch"
