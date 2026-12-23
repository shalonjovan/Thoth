from __future__ import annotations

import json

import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.connectors.base import FetchResult, FetchStatus
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.answer import _deterministic_core_impl, ask
from thoth.layer3.operations import execute_statistical_request
from thoth.layer3.understanding import ParsedQuery, StatisticalRequest, parse_question
from thoth.registry.spec import SourceSpec


class _RecordsConnector:
    version = "test"

    def __init__(self, records):
        self.records = records

    def fetch(self, _spec, _params=None):
        payload = json.dumps(self.records, sort_keys=True).encode()
        return FetchResult(
            FetchStatus.SUCCESS,
            records=self.records,
            raw_payload=payload,
            source_url="test://arbitrary-statistics",
        )


def _record(geography, period, value, *, category="TOTAL", level="aggregate",
            sector="Combined"):
    return {
        "geography_code": geography.upper(),
        "geography_name": geography,
        "geography_level": "region",
        "period_code": period,
        "category_code": category,
        "category_name": category,
        "category_level": level,
        "dimensions": {"sector": sector},
        "measures": {"TEST_VALUE": value},
    }


@pytest.fixture()
def session(tmp_path):
    s = session_factory("sqlite://")()
    spec = SourceSpec(
        source_code="arbitrary-statistics",
        organisation="test publisher",
        source_name="arbitrary statistical series",
        access_method="manual",
        trust_status="fixture",
        dataset_code="arbitrary_statistics",
        dataset_title="Arbitrary statistical series",
        domain="test",
        frequency="monthly",
        geography_level="region",
        classification_system="test_classification",
        required_measures=["TEST_VALUE"],
        indicator_units={"TEST_VALUE": "units"},
    )
    records = [
        _record("Alpha", "2038-01", 3),
        _record("Beta", "2038-01", 5),
        _record("Gamma", "2038-01", 8),
        _record("Alpha", "2038-02", 5),
        _record("Alpha", "2038-04", 7),
        _record("Alpha", "2038-01", 2.5, category="A", level="division"),
        _record("Alpha", "2038-01", 2.7, category="A.1", level="sub_class"),
        _record("Beta", "2038-02", 2.8, category="A.1", level="sub_class"),
        _record("Alpha", "2038-01", 2.9, category="A.2", level="sub_class"),
        _record("Alpha", "2038-01", 2.8, category="A.1.1", level="item"),
        _record("Alpha", "2038-01", 3.1, category="B", level="division"),
        _record("Alpha", "2038-01", 3.3, category="B.1", level="sub_class"),
        _record("Alpha", "2038-01", 2.0, category="A", level="division", sector="Rural"),
        _record("Alpha", "2038-01", 4.0, category="A", level="division", sector="Urban"),
        _record("Alpha", "2038-01", 3.0, category="B", level="division", sector="Rural"),
        _record("Alpha", "2038-01", 3.5, category="B", level="division", sector="Urban"),
    ]
    run = IngestionService(s, raw_dir=tmp_path / "raw").run(
        spec, _RecordsConnector(records))
    assert run.status == "SUCCESS", run.errors
    try:
        yield s
    finally:
        s.close()


def _parsed(operation, *, filters=None, dimensions=None, group_by=None,
            aggregation=None, comparator=None, threshold=None,
            category_code="TOTAL"):
    request = StatisticalRequest(
        operation=operation,
        filters=filters or {},
        dimensions=dimensions or {},
        group_by=group_by,
        aggregation=aggregation,
        comparator=comparator,
        threshold=threshold,
    )
    return ParsedQuery(
        question="generic statistical operation",
        indicator="TEST_VALUE",
        indicator_hint="TEST_VALUE",
        category_code=category_code,
        geography_code="ALPHA",
        statistical_request=request,
    )


def test_rank_operation_uses_loaded_geographies(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "rank",
            filters={"period_code": "2038-01", "category_code": "TOTAL"},
            dimensions={"sector": "Combined"},
            group_by="geography",
            aggregation="mean",
        ),
    )

    assert result["status"] == "ANSWERED", result.get("evidence_bundle")
    assert [(row["key"], row["value"]) for row in result["groups"]] == [
        ("Gamma", 8.0), ("Beta", 5.0), ("Alpha", 3.0),
    ]
    assert len(result["observations"]) == 3


def test_rank_of_regions_excludes_loaded_national_aggregate(session):
    from sqlalchemy import select
    from thoth.canonical.models import Geography

    national = session.scalar(select(Geography).where(Geography.code == "ALPHA"))
    national.level = "country"
    session.flush()
    parsed = _parsed(
        "rank",
        filters={
            "period_code": "2038-01",
            "category_code": "TOTAL",
            "geography_level": "region",
        },
        dimensions={"sector": "Combined"},
        group_by="geography",
        aggregation="mean",
    )

    result = execute_statistical_request(
        session, "arbitrary_statistics", "TEST_VALUE", parsed)

    assert result["status"] == "ANSWERED"
    assert [row["key"] for row in result["groups"]] == ["Gamma", "Beta"]


def test_compare_operation_uses_loaded_reference_observation(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "compare",
            filters={
                "period_code": "2038-01",
                "category_code": "TOTAL",
                "reference_geography": "ALPHA",
            },
            dimensions={"sector": "Combined"},
            group_by="geography",
            aggregation="mean",
            comparator="gt",
        ),
    )

    assert result["status"] == "ANSWERED"
    assert [row["key"] for row in result["groups"]] == ["Gamma", "Beta"]
    assert result["computed_numbers"] == [8.0, 5.0]


def test_threshold_operation_uses_loaded_hierarchy_and_values(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "threshold",
            filters={
                "period_code": "2038-01",
                "category_parent": "A",
                "category_level": "sub_class",
            },
            dimensions={"sector": "Combined"},
            comparator="gt",
            threshold=2.8,
            category_code="A",
        ),
    )

    assert result["status"] == "ANSWERED", result
    assert len(result["observations"]) == 1
    assert result["observations"][0]["category_code"] == "A.2"
    assert result["computed_numbers"] == [2.9]
    assert "A.2" in result["answer"]


def test_compare_operation_calculates_paired_differences_per_category(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "compare",
            filters={
                "period_code": "2038-01",
                "category_codes": ["A", "B"],
                "comparison_values": ["Urban", "Rural"],
            },
            group_by=["category", "sector"],
            aggregation="mean",
        ),
    )

    assert result["status"] == "ANSWERED"
    assert [(row["key"], row["value"]) for row in result["groups"]] == [
        ("A", 2.0), ("B", 0.5),
    ]
    assert result["computed_numbers"] == [2.0, 0.5]


def test_evaluation_rechecks_both_sides_of_paired_comparison(session):
    from thoth.evals.runner import resolve_store_expectations

    parsed = _parsed(
        "compare",
        filters={
            "period_code": "2038-01",
            "category_codes": ["A", "B"],
            "comparison_values": ["Urban", "Rural"],
        },
        group_by=["category", "sector"],
        aggregation="mean",
    )
    result = execute_statistical_request(
        session, "arbitrary_statistics", "TEST_VALUE", parsed)
    result["parsed_query"] = {"statistical_request": parsed.statistical_request.model_dump()}
    assert resolve_store_expectations(session, result)["issues"] == []

    group = result["evidence_bundle"]["groups"][0]
    group["left_value"] += 1
    group["right_value"] += 1

    assert any(
        "comparison values" in issue
        for issue in resolve_store_expectations(session, result)["issues"]
    )


def test_ask_routes_general_ranking_through_the_statistical_operation(session):
    from thoth.layer3.answer import ask

    result = ask(
        session,
        "Rank the regions by test value for the total category in January 2038.",
        {"agent": False},
    )

    assert result["status"] == "ANSWERED", result.get("evidence_bundle")
    assert result["statistical_operation"] == "rank"
    assert "Gamma" in result["answer"], result["parsed_query"]["statistical_request"]
    assert result["answer"].index("Gamma") < result["answer"].index("Beta")
    assert result["answer"].index("Beta") < result["answer"].index("Alpha")


def test_group_count_uses_loaded_hierarchy(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "group_count",
            filters={"parent_level": "division", "child_level": "sub_class"},
            group_by="parent",
        ),
    )

    assert result["status"] == "ANSWERED"
    assert [(row["key"], row["value"]) for row in result["groups"]] == [
        ("A", 2), ("B", 1),
    ]
    observed_codes = [row["category_code"] for row in result["observations"]]
    assert len(observed_codes) == len(set(observed_codes))


def test_group_count_includes_loaded_descendants_below_intermediate_levels(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "group_count",
            filters={"parent_level": "division", "child_level": "item"},
            group_by="parent",
        ),
    )

    assert result["status"] == "ANSWERED"
    assert [(row["key"], row["value"]) for row in result["groups"]] == [
        ("A", 1), ("B", 0),
    ]
    assert result["groups"][0]["child_codes"] == ["A.1.1"]


def test_revision_evidence_handles_more_ids_than_sqlite_variable_limit(session):
    import sqlite3
    from sqlalchemy import select
    from thoth.canonical.models import Observation
    from thoth.layer3.answer import _attach_source_revisions

    observation = session.scalar(select(Observation).limit(1))
    connection = session.connection().connection.driver_connection
    previous_limit = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 250)
    try:
        result = _attach_source_revisions(session, {
            "status": "ANSWERED",
            "answer": "Loaded value.",
            "evidence_bundle": {
                "observations": (
                    [{"observation_id": observation.observation_id}]
                    + [{"observation_id": f"unavailable-{number}"}
                       for number in range(300)]
                ),
            },
        })
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous_limit)

    assert result["status"] == "ANSWERED"


def test_period_aggregate_uses_only_loaded_months(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "period_aggregate",
            filters={
                "geography_code": "ALPHA",
                "category_code": "TOTAL",
                "period_start": "2038-01",
                "period_end": "2038-04",
            },
            dimensions={"sector": "Combined"},
            group_by="quarter",
            aggregation="mean",
        ),
    )

    assert result["status"] == "ANSWERED"
    assert [(row["key"], row["value"]) for row in result["groups"]] == [
        ("2038-Q1", 4.0), ("2038-Q2", 7.0),
    ]
    assert len(result["observations"]) == 3


def test_missing_operation_inputs_abstain(session):
    result = execute_statistical_request(
        session,
        "arbitrary_statistics",
        "TEST_VALUE",
        _parsed(
            "lookup",
            filters={"geography_code": "ALPHA", "period_code": "2042-07"},
            dimensions={"sector": "Combined"},
        ),
    )

    assert result["status"] == "ABSTAIN"
    assert result["evidence_bundle"]["reason"] == "no_matching_observations"


def test_parser_defers_category_grouping_to_catalogue_resolution():
    parsed = parse_question(
        "Show monthly inflation for food and beverages and housing "
        "from January 2038 through February 2038."
    )

    assert parsed.statistical_request is not None
    assert parsed.statistical_request.operation == "series"
    assert parsed.statistical_request.group_by == "period"
    assert parsed.category_codes == []


def test_base_year_context_does_not_turn_a_statistical_comparison_into_methodology():
    parsed = parse_question(
        "For each Division under the 2024 Base Year, what is the difference "
        "between Urban and Rural inflation rates at the All-India level for "
        "September 2026?"
    )

    assert parsed.intent != "METHODOLOGY"
    assert parsed.statistical_request.operation == "compare"
    assert parsed.statistical_request.group_by == ["category", "sector"]


def test_hierarchical_threshold_uses_the_statistical_executor(session):
    parsed = ParsedQuery(
        question="Which items under division A exceed the threshold?",
        intent="HIERARCHY",
        indicator="TEST_VALUE",
        indicator_hint="TEST_VALUE",
        geography_code="ALPHA",
        sector="Combined",
        category_code="A",
        period_start="2038-01",
        period_end="2038-01",
        statistical_request=StatisticalRequest(
            operation="threshold",
            dimensions={"sector": "Combined"},
            filters={
                "period_code": "2038-01",
                "category_level": "division",
                "category_parent": "A",
            },
            comparator="gt",
            threshold=2.0,
        ),
    )

    result = _deterministic_core_impl(
        session, parsed.question, {"agent": False}, parsed_override=parsed)

    assert result["status"] == "ANSWERED"
    assert result["statistical_operation"] == "threshold"
    assert result["evidence_bundle"]["observations"]


def test_default_sector_does_not_average_mixed_sector_observations(session):
    parsed = ParsedQuery(
        question="Show the monthly test value for Alpha in January 2038.",
        intent="TREND",
        indicator="TEST_VALUE",
        indicator_hint="TEST_VALUE",
        geography_code="ALPHA",
        sector="Combined",
        category_code="A",
        period_start="2038-01",
        period_end="2038-01",
        statistical_request=StatisticalRequest(
            operation="series",
            filters={"category_code": "A", "geography_code": "ALPHA"},
            group_by="period",
            aggregation="mean",
        ),
    )

    result = _deterministic_core_impl(
        session, parsed.question, {"agent": False}, parsed_override=parsed)

    assert result["status"] == "ANSWERED"
    assert result["computed_numbers"] == [2.5]
    assert {row["dimensions"]["sector"] for row in result["evidence_bundle"]["observations"]} == {"Combined"}


def test_category_name_uses_loaded_code_not_a_preset_code(session):
    from sqlalchemy import select
    from thoth.canonical.models import ClassificationNode
    from thoth.layer3.answer import _resolve_category

    node = session.scalar(select(ClassificationNode).where(ClassificationNode.code == "A"))
    node.name = "Food and beverages"
    session.flush()
    question = "Show the food and beverages value."
    parsed = parse_question(question)

    assert parsed.category_code is None
    assert _resolve_category(session, question, parsed) == "A"


def test_group_count_question_routes_without_an_indicator_and_uses_loaded_levels(session):
    question = "How many distinct sub classes belong to each division in the current series?"

    result = ask(session, question, {"agent": False})

    assert result["status"] == "ANSWERED", result.get("answer")
    assert result["statistical_operation"] == "group_count"
    assert "A (A): 2" in result["answer"]
    assert "B (B): 1" in result["answer"]
    assert result["evidence_bundle"]["claim_validation"]["valid"]


def test_group_count_parsing_orders_subject_as_child_and_each_as_parent():
    parsed = parse_question(
        "How many distinct sub classes belong to each division in the current series?"
    )

    assert parsed.ambiguities == []
    assert parsed.statistical_request.filters["parent_level"] == "division"
    assert parsed.statistical_request.filters["child_level"] == "sub_class"


def test_parser_uses_typed_rank_operation_without_analysis_routing():
    parsed = parse_question(
        "Which top 5 states or union territories recorded the highest "
        "CPI inflation in August 2038?"
    )

    assert parsed.analysis is None
    assert parsed.statistical_request is not None
    assert parsed.statistical_request.operation == "rank"
    assert parsed.statistical_request.filters["limit"] == 5
