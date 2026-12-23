from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from thoth.canonical.store import session_factory
from thoth.canonical.models import Observation
from thoth.layer1.connectors.base import FetchResult, FetchStatus
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.operations import execute_statistical_request
from thoth.layer3.understanding import ParsedQuery, StatisticalRequest
from thoth.registry.spec import SourceSpec
from thoth.evals import runner


class _RecordsConnector:
    version = "test"

    def fetch(self, _spec, _params=None):
        records = [{
            "geography_code": "ALPHA",
            "geography_name": "Alpha",
            "geography_level": "region",
            "period_code": "2041-03",
            "category_code": "TOTAL",
            "category_name": "Total",
            "category_level": "aggregate",
            "dimensions": {"sector": "Combined"},
            "measures": {"TEST_VALUE": 42.25},
        }, {
            "geography_code": "ALPHA",
            "geography_name": "Alpha",
            "geography_level": "region",
            "period_code": "2041-03",
            "category_code": "A",
            "category_name": "Division A",
            "category_level": "division",
            "dimensions": {"sector": "Combined"},
            "measures": {"TEST_VALUE": 1.0},
        }, {
            "geography_code": "ALPHA",
            "geography_name": "Alpha",
            "geography_level": "region",
            "period_code": "2041-03",
            "category_code": "A.1",
            "category_name": "Class A.1",
            "category_level": "class",
            "dimensions": {"sector": "Combined"},
            "measures": {"TEST_VALUE": 2.0},
        }, {
            "geography_code": "ALPHA",
            "geography_name": "Alpha",
            "geography_level": "region",
            "period_code": "2041-03",
            "category_code": "A.1.1",
            "category_name": "Sub Class A.1.1",
            "category_level": "sub_class",
            "dimensions": {"sector": "Combined"},
            "measures": {"TEST_VALUE": 3.0},
        }, {
            "geography_code": "ALPHA",
            "geography_name": "Alpha",
            "geography_level": "region",
            "period_code": "2041-03",
            "category_code": "A.1.2",
            "category_name": "Sub Class A.1.2",
            "category_level": "sub_class",
            "dimensions": {"sector": "Combined"},
            "measures": {"TEST_VALUE": 4.0},
        }]
        return FetchResult(
            FetchStatus.SUCCESS,
            records=records,
            raw_payload=json.dumps(records).encode(),
            source_url="test://evaluator",
        )


@pytest.fixture()
def session(tmp_path):
    s = session_factory("sqlite://")()
    spec = SourceSpec(
        source_code="eval-test",
        organisation="test publisher",
        source_name="test series",
        access_method="manual",
        trust_status="fixture",
        dataset_code="eval_test",
        dataset_title="Evaluator test series",
        domain="test",
        frequency="monthly",
        geography_level="region",
        classification_system="eval_test",
        required_measures=["TEST_VALUE"],
        indicator_units={"TEST_VALUE": "units"},
    )
    run = IngestionService(s, raw_dir=tmp_path / "raw").run(
        spec, _RecordsConnector())
    assert run.status == "SUCCESS", run.errors
    try:
        yield s
    finally:
        s.close()


def test_benchmark_expectations_are_resolved_from_store(session):
    result = {
        "status": "ANSWERED",
        "evidence_bundle": {
            "observations": [{
                "observation_id": "populated after ingestion",
                "value": 42.25,
            }]
        },
    }
    evidence = session.scalar(
        select(Observation).where(Observation.category_code == "TOTAL")
    )
    result["evidence_bundle"]["observations"][0]["observation_id"] = (
        evidence.observation_id
    )

    expectations = runner.resolve_store_expectations(session, result)

    assert expectations["issues"] == []
    assert expectations["observations"][0]["value"] == 42.25
    assert expectations["observations"][0]["period"] == "2041-03"


def test_store_expectations_verify_nested_group_counts(session, monkeypatch):
    parsed = ParsedQuery(
        question="Count subclasses under each loaded division.",
        indicator="TEST_VALUE",
        geography_code="ALPHA",
        statistical_request=StatisticalRequest(
            operation="group_count",
            filters={"parent_level": "division", "child_level": "sub_class"},
            group_by="parent",
        ),
    )
    result = execute_statistical_request(
        session, "eval_test", "TEST_VALUE", parsed)
    result["parsed_query"] = {
        "statistical_request": parsed.statistical_request.model_dump()
    }
    original = runner.observations_for_slice
    slice_queries = []

    def counted_observations_for_slice(*args, **kwargs):
        slice_queries.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(runner, "observations_for_slice", counted_observations_for_slice)

    expectations = runner.resolve_store_expectations(session, result)

    assert expectations["issues"] == []
    assert expectations["derived_checks"] > 0
    assert len(slice_queries) == 1


def test_store_expectations_detect_missing_requested_category_and_month(session):
    observation = session.scalar(
        select(Observation).where(Observation.category_code == "TOTAL")
    )
    result = {
        "status": "ANSWERED",
        "parsed_query": {
            "period_start": "2041-03",
            "period_end": "2041-04",
            "category_codes": ["TOTAL", "A"],
            "geography_codes": ["ALPHA"],
            "statistical_request": {
                "operation": "series",
                "group_by": ["category", "period"],
                "filters": {"category_codes": ["TOTAL", "A"]},
            },
        },
        "evidence_bundle": {
            "observations": [{
                "observation_id": observation.observation_id,
                "value": observation.value_numeric,
            }],
            "groups": [{
                "key": ["Total", "2041-03"],
                "value": observation.value_numeric,
                "observation_ids": [observation.observation_id],
            }],
        },
        "computed_numbers": [observation.value_numeric],
    }

    expectations = runner.resolve_store_expectations(session, result)

    assert any("requested coverage" in issue for issue in expectations["issues"])


def test_store_expectations_detect_an_incorrect_ranking(session):
    rows = session.scalars(select(Observation).where(
        Observation.category_code.in_(["TOTAL", "A"])
    )).all()
    wrong = next(row for row in rows if row.category_code == "A")
    result = {
        "status": "ANSWERED",
        "parsed_query": {"statistical_request": {
            "operation": "rank", "group_by": "category", "aggregation": "mean",
            "filters": {"limit": 1},
        }},
        "evidence_bundle": {
            "observations": [
                {"observation_id": row.observation_id, "value": row.value_numeric}
                for row in rows
            ],
            "groups": [{
                "key": "Division A",
                "value": wrong.value_numeric,
                "observation_ids": [wrong.observation_id],
            }],
        },
        "computed_numbers": [wrong.value_numeric],
    }

    expectations = runner.resolve_store_expectations(session, result)

    assert any("ranking" in issue for issue in expectations["issues"])


def test_eval_schema_rejects_pinned_expected_values():
    with pytest.raises(ValueError, match="pinned expectation"):
        runner.validate_questions({
            "questions": [{
                "id": "query",
                "group": "generic",
                "question": "Question text remains an input.",
                "expected_values": [42.25],
            }]
        })


def test_benchmark_runner_never_seeds_handcrafted_cpi_rows(monkeypatch):
    monkeypatch.setattr(runner, "benchmark_database_url", lambda: None)
    calls = []
    monkeypatch.setattr(
        runner, "session_factory",
        lambda *_args, **_kwargs: calls.append("session_factory"),
    )

    with pytest.raises(runner.BenchmarkDataUnavailable, match="broad"):
        runner.run_suite()

    assert calls == []


def test_benchmark_runner_does_not_create_a_missing_sqlite_file(tmp_path):
    path = tmp_path / "not-yet-created.db"

    with pytest.raises(runner.BenchmarkDataUnavailable, match="broad"):
        runner.run_suite(database_url=f"sqlite:///{path}")

    assert not path.exists()


def test_questions_file_has_only_question_inputs():
    questions = runner.load_questions("evals/questions.json")

    assert len(questions) == 12
    assert all(set(question) == {"id", "group", "question"} for question in questions)


def test_default_questions_follow_working_directory_for_installed_package(
    tmp_path, monkeypatch,
):
    questions_dir = tmp_path / "evals"
    questions_dir.mkdir()
    local_question = {
        "id": "local",
        "group": "custom",
        "question": "Use the questions beside the application.",
    }
    (questions_dir / "questions.json").write_text(
        json.dumps({"questions": [local_question]}))
    monkeypatch.chdir(tmp_path)

    assert runner.load_questions() == [local_question]


def test_default_benchmark_database_follows_working_directory(tmp_path, monkeypatch):
    database = tmp_path / "thoth.db"
    database.touch()
    monkeypatch.delenv("THOTH_BENCHMARK_DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)

    assert runner.benchmark_database_url() == f"sqlite:///{database}"
