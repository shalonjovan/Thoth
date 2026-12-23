"""Broad-store integration coverage for the 12 MoSPI CPI question inputs."""
from __future__ import annotations

import pytest

from thoth.evals import runner


def test_twelve_mospi_questions_use_the_production_answer_path():
    database_url = runner.benchmark_database_url()
    if not database_url:
        pytest.skip(
            "broad MoSPI data unavailable; set THOTH_BENCHMARK_DATABASE_URL "
            "or provide the local thoth.db store"
        )

    try:
        result = runner.run_suite(database_url=database_url)
    except runner.BenchmarkDataUnavailable as exc:
        pytest.skip(str(exc))

    assert result["total"] == 12
    failures = [item for item in result["results"] if not item["pass"]]
    assert not failures, failures
    assert {item["status"] for item in result["results"]} == {"ANSWERED"}
    assert all(item["observation_count"] > 0 for item in result["results"])
