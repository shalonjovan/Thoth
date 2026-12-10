"""Failure injection (§34) at IR/eval level. Connector-level injection
(timeout/429/schema/quality) lives in tests/test_layer1_failures.py."""
import json

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer1.connectors.base import FetchStatus
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer3.answer import ask
from thoth.layer3.llm import phraser
from thoth.layer3.validation import validate_claims
from thoth.registry.spec import load_specs


def _spec():
    return {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]


def test_partial_pagination_is_partial_load_not_silent_success():
    payload = json.loads(open("tests/fixtures/mospi_cpi_fixture.json").read())
    rows = payload["slices"][0]["rows"]
    calls = {"n": 0}

    def flaky(url):
        calls["n"] += 1
        if "page=2" in url:
            raise ConnectionError("page 2 dropped")
        return {"data": rows, "meta_data": {"totalPages": 2}}

    conn = MospiCpiConnector(live=True, http_get=flaky, sleep=lambda *_: None)
    res = conn.fetch(_spec(), params={"slices": [(1, 3, 2025, 1)]})
    assert res.status == FetchStatus.PARTIAL_LOAD
    assert res.complete is False and len(res.records) == len(rows)


def test_access_denied_status():
    import urllib.error
    def denied(url):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
    conn = MospiCpiConnector(live=True, http_get=denied, sleep=lambda *_: None)
    res = conn.fetch(_spec(), params={"slices": [(1, 3, 2025, 1)]})
    assert res.status == FetchStatus.ACCESS_DENIED


def test_claim_validator_blocks_causal_wording_for_hypothesis_edge():
    gev = [{"relation_type": "INFLUENCES", "evidence_status": "CAUSAL_HYPOTHESIS",
            "causal_claim_allowed": False}]
    v = validate_claims("Food inflation rose due to rainfall effects.", gev, [8.51])
    assert v["valid"] is False  # hypothesis edge can never license 'due to'
    v2 = validate_claims("Food inflation was 8.51% in October 2026.", gev, [8.51])
    assert v2["valid"] is True


def test_claim_validator_blocks_invented_number():
    v = validate_claims("Inflation was 99.99% in October 2026.", [], [6.09])
    assert v["valid"] is False


def test_empty_database_abstains_not_crashes():
    s = session_factory("sqlite://")()
    try:
        r = ask(s, "What was the CPI inflation for All India, Combined sector, in October 2026?")
        assert r["status"] in ("ABSTAIN", "CLARIFY")
    finally:
        s.close()


def test_model_unavailable_falls_back_to_deterministic(monkeypatch):
    monkeypatch.delenv("THOTH_LLM_API_KEY", raising=False)
    monkeypatch.delenv("THOTH_LLM_MODEL", raising=False)
    assert phraser() is None  # no key -> template path, no network attempted
    s = session_factory("sqlite://")()
    try:
        ingest_all(s, include_fixture=True)
        r = ask(s, "What was the CPI inflation for All India, Combined sector, in October 2026?")
        assert r["status"] == "ANSWERED" and "6.09" in r["answer"]
    finally:
        s.close()
