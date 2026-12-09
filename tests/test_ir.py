import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer2.graph.demo import build_demo_graph
from thoth.layer3.answer import ask
from thoth.layer3.understanding import parse_question


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s)
    build_demo_graph(s)
    yield s
    s.close()


def test_parse_lookup():
    p = parse_question("What was the CPI index and inflation for All India, Combined sector, in October 2026?")
    assert p.geography_code == "ALL_INDIA" and p.period_code == "2026-10"
    assert p.sector == "Combined"


def test_must_pass_benchmarks(session):
    cases = [
        ("What was the CPI inflation for All India, Combined sector, in October 2026?", "6.09"),
        ("What was the CPI index for All India, Combined sector, in September 2026?", "109.49"),
        ("What was the CPI inflation for the Food and beverages category for All India, Combined sector, in October 2026?", "8.51"),
        ("What was the CPI inflation for Tamil Nadu, Combined sector, in October 2026?", "7.29"),
    ]
    for q, expected in cases:
        r = ask(session, q)
        assert r["status"] == "ANSWERED", (q, r)
        assert expected in r["answer"]
        assert r["evidence_bundle"]["observations"]
        assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_provisional_status_reported(session):
    r = ask(session, "Is October 2026 CPI data final or provisional, and when is the next release due?")
    assert r["status"] == "ANSWERED"
    assert "provisional" in r["answer"].lower()


def test_ambiguous_measurement_clarifies(session):
    r = ask(session, "Did inflation increase in June 2026?")
    assert r["status"] == "CLARIFY"
    assert "clarification" in r["answer"].lower()
    # resolved by context -> answers
    r2 = ask(session, "Did inflation increase in June 2026?", context={"measurement": "YOY_INFLATION"})
    assert r2["status"] in ("ANSWERED", "ABSTAIN")  # trend path with single period may abstain on empty window; must not CLARIFY


def test_missing_geography_abstains(session):
    r = ask(session, "What was CPI for Karnataka in October 2026?")
    assert r["status"] == "ABSTAIN"
    assert "karnataka" in r["answer"].lower()


def test_unreleased_month_abstains(session):
    r = ask(session, "What was the All India Combined CPI for November 2026?")
    assert r["status"] == "ABSTAIN"


def test_comparison(session):
    r = ask(session, "Compare Tamil Nadu and All India headline inflation for October 2026.")
    # TN is loaded; All India loaded -> should answer with both values
    assert r["status"] == "ANSWERED", r
    assert "7.29" in r["answer"] and "6.09" in r["answer"]


def test_trend(session):
    # YoY inflation is null in the source for 2025 on this base series, so the
    # index trend is the full-window demo; the YoY window starts 2026-01.
    r = ask(session, "Show the monthly CPI index for All India, Combined sector, from January 2025 to October 2026.")
    assert r["status"] == "ANSWERED", r
    assert "2025-01" in r["answer"] and "2026-10" in r["answer"]


def test_causal_question_qualified_not_causal_claim(session):
    r = ask(session, "Why did food inflation increase between January 2025 and June 2025, and which factors contributed?",
            context={"measurement": "YOY_INFLATION"})
    assert r["status"] != "CLARIFY", r
    if r["status"] == "ANSWERED":
        low = r["answer"].lower()
        assert "causal_hypothesis" in low or "association_supported" in low or "predicts" in low \
            or "candidate" in low or "cannot establish" in low
        assert r["evidence_bundle"]["claim_validation"]["valid"]
        for e in r["evidence_bundle"].get("graph_evidence", []):
            if e["relation_type"] == "CAUSES":
                assert e["causal_claim_allowed"] is True


def test_prediction_abstains(session):
    r = ask(session, "What will CPI inflation be next month?")
    assert r["status"] == "ABSTAIN"
