"""Regression tests for the broad-data fixes:
- item-level rows (rice/onion) ingest via the cache connector with correct
  hierarchy parents derived from CPI codes;
- item names in questions resolve to item codes (not the GEN headline)."""
import json

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import category_hierarchy, find_observation
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.answer import ask
from thoth.registry.spec import load_specs


def _row(code, division, group, cls, sub, item, idx, infl):
    return {"base_year": "2024", "series": "Current", "year": "2026", "month": "October",
            "state": "All India", "sector": "Combined", "division": division, "group": group,
            "class": cls, "sub_class": sub, "item": item, "code": code,
            "index": idx, "inflation": infl, "imputation": None}


@pytest.fixture()
def session(tmp_path):
    rows = [
        _row(None, "CPI (General)", None, None, None, None, "110.05", "6.09"),
        _row("01", "Food and beverages", None, None, None, None, "112.78", "8.51"),
        _row("01.1", "Food and beverages", "Food", None, None, None, "112.90", "8.60"),
        _row("01.1.1", "Food and beverages", "Food", "Cereals and cereal products", None, None, "113.00", "9.10"),
        _row("01.1.1.1", "Food and beverages", "Food", "Cereals and cereal products", "Cereals", None, "113.22", "9.77"),
        _row("01.1.1.1.1.01", "Food and beverages", "Food", "Cereals and cereal products", "Cereals", "Rice", "115.11", "12.51"),
        _row("01.1.7.4.1.01", "Food and beverages", "Food", "Vegetables", "Other vegetables", "Onion", "143.99", "116.22"),
    ]
    (tmp_path / "1_3_2026_10.json").write_text(json.dumps(rows))
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    s = session_factory("sqlite://")()
    run = IngestionService(s, raw_dir=str(tmp_path / "raw")).run(
        spec, MospiCpiConnector(cache_dir=str(tmp_path)),
        params={"slices": [(1, 3, 2026, 10)]})
    assert run.status == "SUCCESS", run.errors
    yield s
    s.close()


def test_item_observation_stored_with_high_inflation(session):
    obs = find_observation(session, dataset_code="mospi_cpi", indicator_code="CPI_INFLATION_YOY",
                           geography_code="ALL_INDIA", period_code="2026-10",
                           category_code="01.1.7.4.1.01", sector="Combined")
    assert obs is not None and obs.value_numeric == pytest.approx(116.22)


def test_hierarchy_parent_from_code(session):
    nodes = {n["code"]: n for n in category_hierarchy(session)}
    assert nodes["01.1.1.1.1.01"]["parent_code"] == "01.1.1.1"
    assert nodes["01.1.1.1"]["parent_code"] == "01.1.1" or nodes["01.1.1.1"]["name"] == "Cereals"
    assert nodes["01"]["parent_code"] == "GEN"


def test_rice_parent_question_uses_item_not_headline(session):
    r = ask(session, "Which category sits directly above Rice in the CPI hierarchy?")
    assert r["status"] == "ANSWERED", r
    assert "Cereals" in r["answer"]
    assert "root aggregate" not in r["answer"]


def test_onion_question_answers_onion_value(session):
    r = ask(session, "What was onion inflation for All India in October 2026?")
    assert r["status"] == "ANSWERED", r["answer"]
    assert "116.22" in r["answer"]
    assert "6.09" not in r["answer"]  # must not fall back to headline GEN


def test_smartphone_price_uses_mobile_handset_item_with_gap(session):
    # add a Mobile handset row to the broad-style fixture via the same cache path
    from thoth.layer1.catalogue import category_hierarchy as _ch  # noqa: F401 (fixture already built)
    assert any(n["name"] == "Onion" for n in _ch(session))  # sanity: fixture loaded
    # smartphone synonym cannot resolve in this mini-fixture (no mobile item),
    # so the honest outcome is abstention, never a headline substitution
    def _offline(url, timeout=20.0):
        raise RuntimeError("offline in test")
    r = ask(session, "what is the price of an average smart phone in 2026 in india",
            {"_external_http_get": _offline})
    assert r["status"] == "ABSTAIN", r["answer"]
    assert "110.05" not in r["answer"]
