"""Input-robustness tests: normalized wording, paraphrases and relative periods.

The deterministic parser must recover the intended typed query for common
abbreviations, typos, word numbers and colloquial phrases. When a period is
relative, resolution happens transparently against the latest loaded data for
the selected slice — never by silently substituting a different slice.
"""
from __future__ import annotations

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import find_observation
from thoth.layer1.cli import ingest_all
from thoth.layer2.graph.build import build_graph
from thoth.layer3.answer import ask
from thoth.layer3.understanding import parse_question

OFFLINE = {"agent": False}


def _cpi_value(session, geography, period, category="GEN"):
    observation = find_observation(
        session, dataset_code="mospi_cpi", indicator_code="CPI_INFLATION_YOY",
        geography_code=geography, period_code=period,
        category_code=category, sector="Combined")
    assert observation is not None
    return observation.value_numeric


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    from tests.support.recorded_data import seed_recorded_tn_imd
    seed_recorded_tn_imd(s)
    build_graph(s)
    yield s
    s.close()


# --- Task 1: normalization and deterministic parser coverage ---------------

def test_parser_expands_month_abbreviations_two_digit_years_and_numeric_dates():
    p = parse_question("What was CPI inflation for Tamil Nadu in Oct '26?")
    assert p.period_code == p.period_start == p.period_end == "2026-10"

    p2 = parse_question("CPI inflation for Tamil Nadu in Sep-26")
    assert p2.period_code == p2.period_start == p2.period_end == "2026-09"

    p3 = parse_question("CPI inflation for Tamil Nadu in 09/2026")
    assert p3.period_code == "2026-09" and p3.period_start == p3.period_end == "2026-09"

    p4 = parse_question("CPI inflation for Tamil Nadu in 2026-10")
    assert p4.period_code == "2026-10"


def test_parser_month_ranges_and_ampersand_categories():
    p = parse_question("Show food & beverages inflation in Jan to Oct 2026")
    assert p.category_code is None  # category names are resolved against the store
    assert p.period_start == "2026-01" and p.period_end == "2026-10"
    assert p.intent == "TREND"


def test_parser_number_words_and_paraphrased_analyses():
    top = parse_question("List the top five states by Combined CPI inflation in September 2026.")
    assert top.analysis is None and top.top_n == 5
    assert top.statistical_request.operation == "rank"
    assert top.statistical_request.filters["limit"] == 5

    threshold = parse_question(
        "Which specific Items under the Food and beverages Division had an inflation "
        "rate over ten per cent in the Urban sector during July 2026?")
    assert threshold.analysis is None
    assert threshold.statistical_request.operation == "threshold"
    assert threshold.threshold == 10.0 and threshold.level_filter == "item"

    core = parse_question(
        "Calculate core inflation stripping out food and energy for September 2026.")
    assert core.analysis == "core_inflation"

    benchmark = parse_question(
        "How many states beat the national rural food index in August 2026?")
    assert benchmark.analysis is None
    assert benchmark.statistical_request.operation == "compare"
    assert benchmark.statistical_request.comparator == "gt"
    assert benchmark.statistical_request.filters["reference_geography"] == "ALL_INDIA"
    assert benchmark.sector == "Rural" and benchmark.category_code is None
    assert benchmark.indicator == "CPI_INDEX" and benchmark.period_code == "2026-08"

    eating_out = parse_question("What was eating out inflation in September 2026?")
    assert eating_out.category_code is None
    assert eating_out.indicator == "CPI_INFLATION_YOY"
    assert eating_out.period_code == "2026-09"


def test_parser_geography_abbreviations_multi_entity_and_typos():
    p = parse_question("Compare TN and Karnataka inflation in September 2026.")
    assert p.geography_code == "TAMIL_NADU"
    assert p.comparison_geography == "KARNATAKA"
    assert {"TAMIL_NADU", "KARNATAKA"} <= set(p.geography_codes)

    dotted = parse_question("What was CPI inflation in T.N. in September 2026?")
    assert dotted.geography_code == "TAMIL_NADU"

    typo = parse_question("What was inflaton in Karnatka in Septmber 2026?")
    assert typo.geography_code == "KARNATAKA"
    assert typo.indicator == "CPI_INFLATION_YOY" and typo.period_code == "2026-09"

    typo2 = parse_question("What was inflation in Tamil Nahdu in 09/26?")
    assert typo2.geography_code == "TAMIL_NADU"
    assert typo2.period_code == "2026-09"
    assert parse_question("What was inflation in Orissa in Sep '26?").geography_code == "ODISHA"
    assert parse_question("What was inflation in Uttar Pardesh in Sep '26?").geography_code == "UTTAR_PRADESH"


# --- Task 2: relative period resolution and transparent defaults ------------

def test_mangled_month_and_ampersand_answers(session):
    r = ask(session, "What was CPI inflation for Tamil Nadu in Oct '26?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert f'{_cpi_value(session, "TAMIL_NADU", "2026-10"):.2f}' in r["answer"]

    r2 = ask(session, "Show food & beverages inflation in Sep-26", OFFLINE)
    assert r2["status"] == "ANSWERED", r2["answer"]
    assert f'{_cpi_value(session, "ALL_INDIA", "2026-09", "01"):.2f}' in r2["answer"]
    assert r2["plan"]["category_code"] == "01"


def test_colloquial_category_and_core_paraphrase_answers(session):
    r = ask(session, "What was eating out inflation in September 2026?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert f'{_cpi_value(session, "ALL_INDIA", "2026-09", "11"):.2f}' in r["answer"]

    core = ask(session,
               "Calculate core inflation stripping out food and energy for September 2026.",
               OFFLINE)
    assert core["status"] == "ANSWERED", core["answer"]
    assert f'{core["evidence_bundle"]["weighted_core"]["rate_pct"]:.2f}' in core["answer"]
    low = core["answer"].lower()
    assert "weighted" in low and "annexure 5.3a" in low
    assert "unweighted" not in low
    assert core["evidence_bundle"]["claim_validation"]["valid"]


def test_bare_month_resolves_to_latest_loaded_occurrence(session):
    r = ask(session, "What was inflation in September?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["parsed_query"]["relative_period"] == "month:9"
    assert r["parsed_query"]["period_start"] == "2026-09"
    assert r["plan"]["period_start"] == "2026-09"
    assert "2026-09" in r["answer"]
    assert f'{_cpi_value(session, "ALL_INDIA", "2026-09"):.2f}' in r["answer"]
    assert "latest loaded" in r["answer"].lower()


def test_last_month_name_is_resolved_for_selected_slice(session):
    r = ask(session, "What was CPI inflation in Tamil Nadu last September?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["parsed_query"]["relative_period"] == "month:9"
    assert r["plan"]["period_start"] == "2026-09"
    assert f'{_cpi_value(session, "TAMIL_NADU", "2026-09"):.2f}' in r["answer"]


def test_last_n_months_resolves_against_latest_data(session):
    r = ask(session,
            "How has All India inflation trended over the last 6 months?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["parsed_query"]["relative_period"] == "latest:6"
    assert r["plan"]["period_start"] == "2026-05"
    assert r["plan"]["period_end"] == "2026-10"
    assert r["plan"]["intent"] == "TREND"
    for period in ("2026-05", "2026-10"):
        assert period in r["answer"]
        assert f'{_cpi_value(session, "ALL_INDIA", period):.2f}' in r["answer"]
    assert "latest loaded" in r["answer"].lower()

    word = ask(session, "What was inflation over the past six months?", OFFLINE)
    assert word["status"] == "ANSWERED", word["answer"]
    assert word["parsed_query"]["relative_period"] == "latest:6"
    assert word["plan"]["period_start"] == "2026-05"
    assert word["plan"]["period_end"] == "2026-10"


def test_month_range_without_year_resolves_and_returns_trend(session):
    r = ask(session, "How did inflation move from January to September?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["parsed_query"]["relative_period"] == "months:1-9"
    assert r["plan"]["period_start"] == "2026-01"
    assert r["plan"]["period_end"] == "2026-09"
    assert r["plan"]["intent"] == "TREND"
    assert "2026-01" in r["answer"] and "2026-09" in r["answer"]
    for period in ("2026-01", "2026-09"):
        assert f'{_cpi_value(session, "ALL_INDIA", period):.2f}' in r["answer"]


def test_quarter_and_quarter_range_without_year_resolve_and_return_trend(session):
    r = ask(session, "What was inflation in Q3?", OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["parsed_query"]["relative_period"] == "quarter:3"
    assert r["plan"]["period_start"] == "2026-07"
    assert r["plan"]["period_end"] == "2026-09"
    assert r["plan"]["intent"] == "TREND"
    assert "2026-07" in r["answer"] and "2026-09" in r["answer"]
    for period in ("2026-07", "2026-09"):
        assert f'{_cpi_value(session, "ALL_INDIA", period):.2f}' in r["answer"]

    r2 = ask(session, "How did inflation trend from Q1 to Q3?", OFFLINE)
    assert r2["status"] == "ANSWERED", r2["answer"]
    assert r2["parsed_query"]["relative_period"] == "quarter:1-3"
    assert r2["plan"]["period_start"] == "2026-01"
    assert r2["plan"]["period_end"] == "2026-09"
    assert r2["plan"]["intent"] == "TREND"
    assert "2026-01" in r2["answer"] and "2026-09" in r2["answer"]


def test_parser_couple_of_months_and_prev_year_without_data_abstains(session):
    p = parse_question("What was inflation over the past couple of months?")
    assert p.relative_period == "latest:2"

    # No previous-year data is loaded in the fixture: abstain transparently
    # instead of reporting a partial/empty window as if it were complete.
    r = ask(session, "How did inflation trend last year?", OFFLINE)
    assert r["status"] == "ABSTAIN"
    assert r["evidence_bundle"]["reason"] == "relative_period_unresolved"
    assert r["parsed_query"]["relative_period"] == "prev-year"
