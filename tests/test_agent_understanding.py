"""Richer LLM understanding under strict whitelist validation."""
from __future__ import annotations

import json

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import catalogue, category_hierarchy
from thoth.layer1.cli import ingest_all
from thoth.layer3 import answer as answer_module
from thoth.layer3.agent import UnderstandAgent
from thoth.layer3.planning import plan_query
from thoth.layer3.understanding import parse_question


class JsonClient:
    def __init__(self, payload: dict):
        self.payload = payload
        self.calls: list = []

    def chat(self, messages, **kw):
        self.calls.append(messages)
        return {"content": json.dumps(self.payload), "reasoning_details": []}


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    yield s
    s.close()


def _parse(session, question, payload):
    client = JsonClient(payload)
    return UnderstandAgent(client).parse(session, question, {}), client


def test_llm_cannot_inject_analysis_routing(session):
    q = "Which states ranked highest for CPI inflation in September 2026?"
    deterministic = parse_question(q)
    assert deterministic.analysis is None
    assert deterministic.statistical_request.operation == "rank"
    (parsed, detail), _ = _parse(session, q, {
        "intent": "LOOKUP", "analysis": "top_n_ranking", "top_n": 5,
        "geography_code": "ALL_INDIA", "sector": "Combined", "period_code": "2026-09",
        "period_start": "2026-09", "period_end": "2026-09",
        "measurement": "YOY_INFLATION",
    })
    assert parsed.analysis is None
    assert parsed.statistical_request.operation == "rank"
    assert any("analysis top_n_ranking rejected" in note for note in detail["notes"])


def test_colloquial_category_names_resolve_through_loaded_hierarchy(session):
    question = "What was eating out inflation?"
    parsed = parse_question(question)
    nodes = category_hierarchy(session)
    expected = next(
        node["code"] for node in nodes
        if "restaurants and accommodation services" in node["name"].lower()
    )

    assert parsed.category_code is None
    assert answer_module._resolve_category(session, question, parsed) == expected


def test_multiple_category_aliases_resolve_to_loaded_codes(session):
    question = "Show eating out and fuel inflation."
    parsed = parse_question(question)
    nodes = category_hierarchy(session)
    expected = [
        next(node["code"] for node in nodes
             if "restaurants and accommodation services" in node["name"].lower()),
        next(node["code"] for node in nodes
             if "electricity, gas and other fuels" in node["name"].lower()),
    ]

    resolver = getattr(answer_module, "_resolve_category_codes", None)
    assert callable(resolver)
    assert resolver(session, question, parsed) == expected


def test_default_category_is_selected_from_loaded_aggregate_nodes(session):
    nodes = category_hierarchy(session)
    present = set(
        answer_module.dataset_categories(
            session, "mospi_cpi", "CPI_INDEX", "ALL_INDIA")
    )
    expected = [
        node["code"] for node in nodes
        if node["code"] in present and node["level"] == "aggregate"
    ]

    resolver = getattr(answer_module, "_default_category_code", None)
    assert callable(resolver)
    assert resolver(session, "mospi_cpi", "CPI_INDEX", "ALL_INDIA") == (
        expected[0] if len(expected) == 1 else None
    )


def test_llm_category_codes_names_and_multi_lists_validated(session):
    q = "What was inflation for eating establishments in September 2026?"
    assert parse_question(q).category_code is None
    (parsed, _), _ = _parse(session, q, {
        "category_code": "11",
        "category_name": "Restaurants and accommodation services",
        "period_code": "2026-09", "measurement": "YOY_INFLATION",
    })
    assert parsed.category_code == "11"
    assert parsed.category_name == "Restaurants and accommodation services"

    q2 = "What was inflation for medical care in September 2026?"
    (parsed2, _), _ = _parse(session, q2, {
        "category_name": "Health", "period_code": "2026-09",
        "measurement": "YOY_INFLATION",
    })
    assert parsed2.category_code == "06"

    q3 = "Compare medical care and eating places inflation in September 2026."
    (parsed3, _), _ = _parse(session, q3, {
        "category_codes": ["06", "11"], "period_code": "2026-09",
        "measurement": "YOY_INFLATION",
    })
    assert parsed3.category_codes == ["06", "11"]
    assert parsed3.category_code == "06"


def test_llm_multi_geography_lists_validated(session):
    q = "What was CPI inflation in Tamil Nadu in September 2026?"
    (parsed, _), _ = _parse(session, q, {
        "geography_code": "TAMIL_NADU",
        "geography_codes": ["TAMIL_NADU", "ALL_INDIA"],
        "comparison_geography": "ALL_INDIA",
        "period_code": "2026-09", "measurement": "YOY_INFLATION",
    })
    assert parsed.geography_code == "TAMIL_NADU"
    assert parsed.geography_codes == ["TAMIL_NADU", "ALL_INDIA"]
    assert parsed.comparison_geography == "ALL_INDIA"

    (bad, detail), _ = _parse(session, q, {
        "geography_code": "ATLANTIS",
        "geography_codes": ["TAMIL_NADU", "ATLANTIS"],
        "comparison_geography": "NARNIA",
        "period_code": "2026-09", "measurement": "YOY_INFLATION",
    })
    assert bad.geography_code == "TAMIL_NADU"
    assert "ATLANTIS" not in bad.geography_codes
    assert bad.comparison_geography != "NARNIA"
    notes = " ".join(detail["notes"])
    assert "ATLANTIS" in notes and "NARNIA" in notes and "rejected" in notes


def test_llm_invalid_values_rejected_with_notes(session):
    q = "What was inflation in Tamil Nadu in September 2026?"
    (parsed, detail), _ = _parse(session, q, {
        "analysis": "magic_analysis", "category_code": "99",
        "category_codes": ["99", "Health"],
        "geography_code": "ATLANTIS",
        "top_n": -2, "threshold": "hot", "level_filter": "planet",
        "period_code": "2030-05", "measurement": "YOY_INFLATION",
    })
    assert parsed.analysis is None
    # code "99" rejected; the valid "Health" entry in the list is retained
    assert parsed.category_code == "06"
    assert parsed.category_codes == ["06"]
    assert parsed.geography_code == "TAMIL_NADU"
    assert parsed.top_n is None and parsed.threshold is None
    assert parsed.level_filter is None
    assert parsed.period_code == "2026-09"
    notes = " ".join(detail["notes"]).lower()
    for bad in ("magic_analysis", "99", "atlantis", "top_n", "threshold",
                "level_filter", "2030-05"):
        assert bad in notes and "rejected" in notes


def test_llm_clarification_reaches_plan(session):
    q = "What happened to the numbers?"
    (parsed, _), _ = _parse(session, q, {
        "clarification_needed": ["Which indicator and period do you mean?"],
    })
    assert "Which indicator and period do you mean?" in parsed.ambiguities
    plan = plan_query(parsed, catalogue(session))
    assert "Which indicator and period do you mean?" in plan.clarification_needed


def test_deterministic_analysis_ownership_is_preserved(session):
    q = ("Calculate the core inflation rate (excluding food and fuel) at the "
         "national level for September 2026.")
    deterministic = parse_question(q)
    (parsed, detail), _ = _parse(session, q, {
        "intent": "AVAILABILITY", "analysis": "trend_external_context",
        "category_code": "02", "category_codes": ["02"],
        "geography_codes": ["TAMIL_NADU"],
        "top_n": 5, "threshold": 4, "level_filter": "item",
        "period_code": "2030-01",
        "clarification_needed": ["unnecessary clarification"],
    })
    assert parsed.analysis == "core_inflation"
    assert parsed.intent == deterministic.intent
    assert parsed.category_code == answer_module._resolve_category(session, q, deterministic)
    assert parsed.category_codes == answer_module._resolve_category_codes(
        session, q, deterministic)
    assert parsed.geography_codes == deterministic.geography_codes
    assert parsed.top_n is None and parsed.threshold is None
    assert parsed.level_filter is None
    assert parsed.period_code == deterministic.period_code
    assert not parsed.ambiguities
    assert any("override rejected" in n for n in detail["notes"])


def test_agent_period_validation_uses_normalized_question(session):
    q = "What was CPI inflation for Tamil Nadu in Oct '26?"
    assert parse_question(q).period_code == "2026-10"
    (parsed, detail), _ = _parse(session, q, {
        "period_code": "2026-10", "period_start": "2026-10",
        "period_end": "2026-10", "measurement": "YOY_INFLATION",
    })
    assert parsed.period_code == "2026-10"
    assert not any("rejected" in n for n in detail["notes"])


def test_llm_period_must_match_mentioned_month(session):
    q = "What was CPI inflation for Tamil Nadu in September 2026?"
    (parsed, detail), _ = _parse(session, q, {
        "period_code": "2026-01", "period_start": "2026-01",
        "period_end": "2026-01", "measurement": "YOY_INFLATION",
    })
    assert parsed.period_code == "2026-09"
    assert parsed.period_start == parsed.period_end == "2026-09"
    notes = " ".join(detail["notes"])
    assert "2026-01 rejected" in notes


def test_llm_relative_period_must_be_mentioned_or_parsed(session):
    q = "What was CPI inflation for Tamil Nadu in September 2026?"
    (parsed, detail), _ = _parse(session, q, {
        "relative_period": "latest:6", "period_code": "2026-09",
        "measurement": "YOY_INFLATION",
    })
    assert parsed.relative_period is None
    assert any("relative_period latest:6 rejected" in n for n in detail["notes"])

    q2 = "What was CPI inflation for Tamil Nadu?"
    (parsed2, detail2), _ = _parse(session, q2, {
        "relative_period": "latest:6", "measurement": "YOY_INFLATION",
    })
    assert parsed2.relative_period is None
    assert any("not mentioned in question" in n for n in detail2["notes"])


def test_llm_conflicting_indicator_rejected_and_sector_normalized(session):
    q = "What was rural inflation for Tamil Nadu in September 2026?"
    (parsed, detail), _ = _parse(session, q, {
        "measurement": "YOY_INFLATION", "indicator": "CPI_INDEX",
        "sector": "rural", "period_code": "2026-09",
    })
    assert parsed.indicator == "CPI_INFLATION_YOY"
    assert parsed.measurement == "YOY_INFLATION"
    assert parsed.sector == "Rural"
    assert any("indicator CPI_INDEX rejected" in n for n in detail["notes"])


def test_llm_threshold_analysis_requires_threshold(session):
    q = "Which items under Food and beverages in September 2026 were high?"
    assert parse_question(q).analysis is None
    (parsed, detail), _ = _parse(session, q, {
        "analysis": "leaf_item_threshold", "category_code": "01",
        "period_code": "2026-09",
    })
    assert parsed.analysis is None
    assert any("analysis leaf_item_threshold rejected" in n
               for n in detail["notes"])


def test_llm_cannot_override_confidently_parsed_category(session):
    q = "What was eating out inflation in September 2026?"
    det = parse_question(q)
    assert det.category_code is None
    expected = answer_module._resolve_category(session, q, det)
    (parsed, detail), _ = _parse(session, q, {
        "category_code": "02", "category_codes": ["02"],
        "period_code": "2026-09", "measurement": "YOY_INFLATION",
    })
    assert parsed.category_code == expected
    assert parsed.category_name
    assert parsed.category_codes == [expected]
    assert any("category_code 02 rejected" in n for n in detail["notes"])


def test_llm_cannot_override_confidently_parsed_geography(session):
    q = "What was CPI inflation in Tamil Nadu in September 2026?"
    det = parse_question(q)
    assert det.geography_code == "TAMIL_NADU"
    (parsed, detail), _ = _parse(session, q, {
        "geography_code": "ALL_INDIA", "comparison_geography": "ALL_INDIA",
        "period_code": "2026-09", "measurement": "YOY_INFLATION",
    })
    assert parsed.geography_code == "TAMIL_NADU"
    assert any("geography_code ALL_INDIA rejected" in n for n in detail["notes"])
