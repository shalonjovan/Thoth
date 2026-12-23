import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import find_observation, series
from thoth.layer1.cli import ingest_all
from thoth.layer2.graph.build import build_graph
from thoth.layer3.answer import ask
from thoth.layer3.understanding import parse_question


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


def test_parse_lookup():
    p = parse_question("What was the CPI index and inflation for All India, Combined sector, in October 2026?")
    assert p.geography_code == "ALL_INDIA" and p.period_code == "2026-10"
    assert p.sector == "Combined"


def _cpi_value(session, geography, period, category, indicator):
    observation = find_observation(
        session, dataset_code="mospi_cpi", indicator_code=indicator,
        geography_code=geography, period_code=period,
        category_code=category, sector="Combined")
    assert observation is not None
    return observation.value_numeric


def test_cpi_lookup_answers_match_loaded_observations(session):
    cases = [
        ("What was the CPI inflation for All India, Combined sector, in October 2026?", "ALL_INDIA", "2026-10", "GEN", "CPI_INFLATION_YOY"),
        ("What was the CPI index for All India, Combined sector, in September 2026?", "ALL_INDIA", "2026-09", "GEN", "CPI_INDEX"),
        ("What was the CPI inflation for the Food and beverages category for All India, Combined sector, in October 2026?", "ALL_INDIA", "2026-10", "01", "CPI_INFLATION_YOY"),
        ("What was the CPI inflation for Tamil Nadu, Combined sector, in October 2026?", "TAMIL_NADU", "2026-10", "GEN", "CPI_INFLATION_YOY"),
    ]
    for q, geography, period, category, indicator in cases:
        r = ask(session, q)
        assert r["status"] == "ANSWERED", (q, r)
        assert f"{_cpi_value(session, geography, period, category, indicator):.2f}" in r["answer"]
        assert r["evidence_bundle"]["observations"]
        assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_provisional_status_reported(session):
    r = ask(session, "Is October 2026 CPI data final or provisional, and when is the next release due?")
    assert r["status"] == "ANSWERED"
    assert "provisional" in r["answer"].lower()


def test_ambiguous_measurement_answered_with_both_measures(session):
    # No silent assumption, but no clarification round-trip either: the answer
    # states BOTH the published YoY inflation and the MoM index change.
    r = ask(session, "Did inflation increase in June 2026?")
    assert r["status"] == "ANSWERED", r["answer"]
    current = _cpi_value(session, "ALL_INDIA", "2026-06", "GEN", "CPI_INDEX")
    previous = _cpi_value(session, "ALL_INDIA", "2026-05", "GEN", "CPI_INDEX")
    inflation = _cpi_value(session, "ALL_INDIA", "2026-06", "GEN", "CPI_INFLATION_YOY")
    assert f"{inflation:.2f}" in r["answer"]
    assert f"{current - previous:.2f}" in r["answer"]
    r2 = ask(session, "Did inflation increase in June 2026?", context={"measurement": "YOY_INFLATION"})
    assert r2["status"] == "ANSWERED"


def test_year_only_question_answers(session):
    r = ask(session, "Inflation rate of India in 2025")
    assert r["status"] == "ANSWERED", r
    # YoY is absent in source for 2025 on this base series -> index trend + note
    assert "not published" in r["answer"] or "2025" in r["answer"]


def test_year_only_fallback_explains_index_not_percent(session):
    r = ask(session, "Inflation rate of India in 2025")
    assert r["status"] == "ANSWERED", r
    assert "not published" in r["answer"]
    assert "CPI inflation, YoY (%) for" not in r["answer"]
    assert "index sets the average price level in 2024 to 100" in r["answer"]
    assert r["evidence_bundle"]["data_validation"]["expected_unit"] == "index_points"
    assert r["evidence_bundle"]["plain_language_explanation"].startswith("In simple terms: the index")


def test_no_period_defaults_to_latest_month(session):
    r = ask(session, "What is the CPI inflation for All India?")
    assert r["status"] == "ANSWERED", r
    assert "latest loaded month" in r["answer"]
    loaded = series(session, dataset_code="mospi_cpi", indicator_code="CPI_INFLATION_YOY",
                    geography_code="ALL_INDIA", category_code="GEN", sector="Combined")
    assert f'{loaded[-1]["value"]:.2f}' in r["answer"]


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
    for geography in ("TAMIL_NADU", "ALL_INDIA"):
        assert f'{_cpi_value(session, geography, "2026-10", "GEN", "CPI_INFLATION_YOY"):.2f}' in r["answer"]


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


def test_rainfall_question_uses_rainfall_dataset_not_cpi(session):
    r = ask(session, "What was rainfall in Tamil Nadu in January 2025?")
    assert r["status"] == "ANSWERED", r["answer"]
    assert "CPI" not in r["answer"].split(".")[0] or "Rainfall" in r["answer"]
    assert "17.80" in r["answer"]  # recorded real IMD TN Jan-2025
    assert r["plan"]["primary_dataset"] == "imd_rainfall_tn_monthly"
    assert r["plan"]["indicator_code"] == "RAINFALL_MM"
    assert r["evidence_bundle"]["observations"]


def test_rain_question_variant(session):
    r = ask(session, "How much rain fell in Tamil Nadu in July 2025?")
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["plan"]["indicator_code"] == "RAINFALL_MM"


def test_food_causal_still_cpi_with_graph_evidence(session):
    r = ask(session, "Why did food inflation increase between January 2026 and June 2026, and which factors contributed?",
            context={"measurement": "YOY_INFLATION"})
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["plan"]["primary_dataset"] == "mospi_cpi"
    assert "cannot establish" in r["answer"].lower()  # honest causal caveat retained


def _offline(url, timeout=20.0):
    raise RuntimeError("offline in test")


def test_average_price_question_does_not_substitute_inflation(session):
    r = ask(session, "What was the average price of Food and beverages in India in October 2026?",
            {"_external_http_get": _offline})
    assert r["status"] == "ANSWERED", r["answer"]
    assert "does not publish an absolute" in r["answer"]
    for indicator in ("CPI_INDEX", "CPI_INFLATION_YOY"):
        assert f'{_cpi_value(session, "ALL_INDIA", "2026-10", "01", indicator):.2f}' in r["answer"]
    assert r["evidence_bundle"].get("missing_datasets")


def test_price_flag_parsing():
    from thoth.layer3.understanding import parse_question
    assert parse_question("average onion price in india in january 2026").wants_absolute_price is True
    assert parse_question("What was onion inflation in January 2026?").wants_absolute_price is False


def test_unloaded_topic_abstains_instead_of_substituting_cpi(session):
    for q in ("What was GDP growth rate in India in 2025?",
              "What was temperature in India in July 2025?"):
        r = ask(session, q)
        assert r["status"] == "ABSTAIN", (q, r["answer"])
        assert "no loaded dataset" in r["answer"].lower()


def test_comparison_uses_percentage_points_for_inflation(session):
    r = ask(session, "Compare Tamil Nadu and All India headline inflation for October 2026.")
    assert r["status"] == "ANSWERED"
    assert "percentage points" in r["answer"]
    dv = r["evidence_bundle"]["data_validation"]
    assert dv["unit_match"] is True and dv["expected_unit"] == "percent"


def test_rainfall_trend_uses_mm_not_points(session):
    r = ask(session, "Show monthly rainfall in Tamil Nadu from January 2025 to June 2025")
    assert r["status"] == "ANSWERED", r["answer"]
    assert "mm" in r["answer"]
    assert "points" not in r["answer"]


def test_new_dataset_with_new_unit_is_queryable_generically(tmp_path):
    """A brand-new dataset+indicator+unit (°C temperature) ingested via the
    generic CSV path must be queryable with correct units and no code
    changes — proving units are handled in general, not per-dataset."""
    import csv as _csv
    from thoth.canonical.models import Unit
    from thoth.canonical.store import session_factory
    from thoth.layer1.cli import ingest_all
    from thoth.layer1.connectors.factory import make_connector
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import SourceSpec

    s = session_factory("sqlite://")()
    try:
        ingest_all(s, live=False)
        # previously this abstained (temperature not loaded) — see guard test
        assert ask(s, "What was temperature in India in July 2025?")["status"] == "ABSTAIN"
        csv_path = tmp_path / "temp.csv"
        with csv_path.open("w", newline="") as f:
            w = _csv.writer(f)
            w.writerow(["period_code", "geography_code", "geography_name",
                        "category_code", "sector", "TEMPERATURE_C"])
            w.writerow(["2025-07", "ALL_INDIA", "All India", "MEAN", "", "29.4"])
            w.writerow(["2025-06", "ALL_INDIA", "All India", "MEAN", "", "28.1"])
        s.add(Unit(code="celsius", label="°C", dimension="temperature", symbol="°C"))
        s.commit()
        spec = SourceSpec(
            source_code="demo_met", organisation="Demo (fixture)", source_name="Demo temperature fixture",
            access_method="manual", trust_status="fixture", dataset_code="demo_temperature",
            dataset_title="Demo mean temperature (fixture)", domain="weather",
            frequency="monthly", geography_level="country", endpoint=str(csv_path),
            official=False, required_measures=["TEMPERATURE_C"],
            indicator_units={"TEMPERATURE_C": "celsius"})
        run = IngestionService(s, raw_dir=str(tmp_path / "raw")).run(spec, make_connector(spec))
        assert run.status == "SUCCESS", run.errors
        r = ask(s, "What was temperature in India in July 2025?")
        assert r["status"] == "ANSWERED", r["answer"]
        assert "29.40" in r["answer"] and "°C" in r["answer"], r["answer"]
        assert "%" not in r["answer"] and "points" not in r["answer"]
        assert r["evidence_bundle"]["data_validation"]["expected_unit"] == "celsius"
    finally:
        s.close()


def test_smartphone_price_not_substituted_with_headline_cpi(session):
    r = ask(session, "what is the price of an average smart phone in 2025 in india",
            {"_external_http_get": _offline})
    assert r["status"] == "ABSTAIN", r["answer"]
    assert "smart phone" in r["answer"].lower() or "smartphone" in r["answer"].lower()
    assert "101.67" not in r["answer"]  # headline GEN index must not be substituted


def test_plain_language_explanation_present(session):
    r = ask(session, "What was the CPI inflation for All India, Combined sector, in October 2026?")
    assert r["status"] == "ANSWERED"
    assert "In simple terms" in r["answer"]
    assert "106.09" in r["answer"]  # ₹100 -> ₹106.09 worked example for +6.09%
    assert r["evidence_bundle"]["plain_language_explanation"]


def test_mandi_price_question_leads_with_rupee_value(session):
    # Regression: when a loaded mandi dataset answers an absolute-price
    # question, the answer must lead with the ₹/kg value — not the CPI
    # "does not publish an absolute price" gap template.
    from thoth.layer1.connectors.base import FetchResult, FetchStatus
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import load_specs

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["datagov_mandi_monthly"]
    rec = {
        "geography_code": "TAMIL_NADU", "geography_name": "Tamil Nadu", "geography_level": "state",
        "period_code": "2026-12", "category_code": "MODAL", "category_name": "Modal",
        "category_level": "aggregate",
        "dimensions": {"sector": None, "source": "datagov_mandi_resource", "commodity": "Onion",
                       "aggregation": "mean_of_market_modal_prices", "n_markets": 320},
        "measures": {"AGMKT_ONION_MODAL_INR_KG": 53.98},
        "measure_units": {"AGMKT_ONION_MODAL_INR_KG": "inr_per_kg"},
        "measure_names": {"AGMKT_ONION_MODAL_INR_KG": "Onion modal price (₹/kg, mean across markets)"},
        "quality_flags": [], "source_record_id": "datagov-mandi|TAMIL_NADU|AGMKT_ONION_MODAL_INR_KG|2026-12",
    }

    class _FakeMandi:
        version = "test-mandi"

        def fetch(self, _spec, _params=None):
            return FetchResult(FetchStatus.SUCCESS, records=[rec], raw_payload=b"[]", source_url="test")

    run = IngestionService(session, raw_dir="data/raw").run(spec, _FakeMandi())
    assert run.status == "SUCCESS"
    r = ask(session, "What was the onion modal price in Tamil Nadu in December 2026?")
    assert r["status"] == "ANSWERED", r["answer"][:300]
    assert "53.98" in r["answer"]
    assert "does not publish an absolute" not in r["answer"]
    assert "not loaded yet" not in r["answer"]
    assert r["plan"]["primary_dataset"] == "datagov_mandi_monthly"
