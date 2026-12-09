"""Failure injection for Layer 1 (§34): transport/schema/quality failures
must map to the right status — retryable vs quarantine vs no-new-release."""
import json

from thoth.canonical.store import session_factory
from thoth.layer1.connectors.base import FetchResult, FetchStatus
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.registry.spec import load_specs


def _spec():
    return {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]


def _run(connector):
    factory = session_factory("sqlite://")
    s = factory()
    try:
        return IngestionService(s, raw_dir="/tmp/opencode/thoth_raw_test").run(_spec(), connector)
    finally:
        s.close()


def test_http_429_then_success_after_retry():
    calls = {"n": 0}

    def flaky(url):
        calls["n"] += 1
        if calls["n"] == 1:
            import urllib.error
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        payload = json.loads(open("tests/fixtures/mospi_cpi_fixture.json").read())
        return {"data": payload["slices"][0]["rows"], "meta_data": {"totalPages": 1}}

    conn = MospiCpiConnector(live=True, http_get=flaky, sleep=lambda *_: None)
    # live path requires explicit slices (no silent default slice)
    factory = session_factory("sqlite://")
    s = factory()
    try:
        run = IngestionService(s, raw_dir="/tmp/opencode/thoth_raw_test").run(
            _spec(), conn, params={"slices": [(1, 3, 2025, 1)]})
    finally:
        s.close()
    # slice (1,3,2025,1) succeeds on retry after the 429
    assert run.status == "SUCCESS" and calls["n"] >= 2


class _BoomConnector:
    name = "boom"; version = "1.0"
    def fetch(self, spec, params=None):
        return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=["simulated timeout"])


class _SchemaConnector:
    name = "schema"; version = "1.0"
    def fetch(self, spec, params=None):
        return FetchResult(FetchStatus.SCHEMA_CHANGE, raw_payload=b"{}",
                           errors=["simulated schema drift"])


class _BadValuesConnector:
    name = "bad"; version = "1.0"
    def fetch(self, spec, params=None):
        rec = {"geography_code": "ALL_INDIA", "geography_name": "All India",
               "geography_level": "country", "period_code": "2026-10",
               "category_code": "GEN", "category_name": "CPI (General)",
               "category_level": "aggregate", "dimensions": {"sector": "Combined"},
               "measures": {"CPI_INDEX": 99999.0, "CPI_INFLATION_YOY": 6.09},
               "quality_flags": [], "source_record_id": "bad|1"}
        return FetchResult(FetchStatus.SUCCESS, records=[rec], raw_payload=b"bad-values")


def test_retryable_failure_status():
    assert _run(_BoomConnector()).status == "RETRYABLE_FAILURE"


def test_schema_change_status():
    assert _run(_SchemaConnector()).status == "SCHEMA_CHANGE"


def test_quality_failure_quarantines_release():
    run = _run(_BadValuesConnector())
    assert run.status == "QUALITY_FAILURE" and run.rejected == 1
