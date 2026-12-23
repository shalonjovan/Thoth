"""Offline deterministic benchmark tests for the 12 MoSPI CPI questions (v3).

These tests use a compact cache fixture ingested through the normal connector
and ingestion path. No network, no LLM/Sandbase calls (context agent=false).
Expected values are hand-checked from the fixture; they exercise parsing,
planning, retrieval, derived calculations, claim validation and caveats.
"""
from __future__ import annotations

import json

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.constants import MONTH_NAMES
from thoth.canonical.geographies import BY_NAME as GEO_CODES
from thoth.canonical.store import session_factory
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.answer import ask
from thoth.layer3.understanding import parse_question
from thoth.registry.spec import load_specs

OFFLINE = {"agent": False}


def _row(year, month, state, sector, *, code=None, division="CPI (General)",
         group=None, cls=None, sub_class=None, item=None, index=None,
         inflation=None, imputation=None):
    return {
        "base_year": "2024", "series": "Current", "year": str(year),
        "month": MONTH_NAMES[month - 1], "state": state, "sector": sector,
        "division": division, "group": group, "class": cls,
        "sub_class": sub_class, "item": item, "code": code,
        "index": None if index is None else str(index),
        "inflation": None if inflation is None else str(inflation),
        "imputation": imputation,
    }


DIVISIONS = {
    "01": "Food and beverages",
    "02": "Paan, tobacco and intoxicants",
    "03": "Clothing and footwear",
    "04": "Housing, water, electricity, gas and other fuels",
    "05": "Furnishings, household equipment and routine household maintenance",
    "06": "Health",
    "07": "Transport",
    "08": "Information and communication",
    "09": "Recreation, sport and culture",
    "10": "Education services",
    "11": "Restaurants and accommodation services",
    "13": "Personal care, social protection and miscellaneous goods and services",
}

# All India, September 2026 division YoY inflation (%) from the recorded store.
AI_SEP = {
    "01": {"Combined": 7.36, "Rural": 7.71, "Urban": 6.76},
    "02": {"Combined": 4.80, "Rural": 4.55, "Urban": 5.36},
    "03": {"Combined": 3.93, "Rural": 4.55, "Urban": 2.90},
    "04": {"Combined": 2.74, "Rural": 3.44, "Urban": 2.32},
    "05": {"Combined": 3.11, "Rural": 3.54, "Urban": 2.52},
    "06": {"Combined": 1.40, "Rural": 1.40, "Urban": 1.39},
    "07": {"Combined": 5.01, "Rural": 5.09, "Urban": 4.90},
    "08": {"Combined": 2.44, "Rural": 2.56, "Urban": 2.29},
    "09": {"Combined": 2.15, "Rural": 2.37, "Urban": 1.94},
    "10": {"Combined": 3.94, "Rural": 3.00, "Urban": 4.56},
    "11": {"Combined": 9.36, "Rural": 9.36, "Urban": 9.35},
    "13": {"Combined": 13.75, "Rural": 14.52, "Urban": 12.75},
}

SUBCLASSES = {
    "01": ["01.1.1", "01.1.2", "01.1.7.6", "01.1.9.4"],
    "02": ["02.1.1"],
    "03": ["03.1.1", "03.1.2"],
    "04": ["04.1.1", "04.5.1", "04.5.2"],
    "05": ["05.1.1"],
    "06": ["06.1.1", "06.2.1"],
    "07": ["07.1.1", "07.2.2"],
    "08": ["08.1.1"],
    "09": ["09.1.1"],
    "10": ["10.1.1"],
    "11": ["11.1.1"],
    "13": ["13.1.1", "13.2.1"],
}

STATE_NAMES = {
    "ALL_INDIA": "All India",
    "PUDUCHERRY": "Puducherry",
    "TAMIL_NADU": "Tamil Nadu",
    "ODISHA": "Odisha",
    "MADHYA_PRADESH": "Madhya Pradesh",
    "TELANGANA": "Telangana",
    "KARNATAKA": "Karnataka",
    "KERALA": "Kerala",
}

STATE_CODES = {
    "ALL_INDIA": 1, "PUDUCHERRY": 27, "TAMIL_NADU": 31, "ODISHA": 26,
    "MADHYA_PRADESH": 19, "TELANGANA": 32, "KARNATAKA": 15, "KERALA": 16,
}
SECTOR_CODES = {"Rural": 1, "Urban": 2, "Combined": 3}


def _build_rows():
    rows = {}

    def add(year, month, geo, sector, **kw):
        code = kw.get("code")
        state = STATE_NAMES[geo]
        row = _row(year, month, state, sector, **kw)
        rows[(state, sector, year, month, code)] = row

    # Q1: All India Rural headline (GEN) September 2026.
    add(2026, 9, "ALL_INDIA", "Rural", inflation=6.08, index=109.10)

    # Q3/Q6/Q9/Q12: All India divisions, September 2026, all sectors.
    for code, name in DIVISIONS.items():
        for sector in ("Combined", "Rural", "Urban"):
            add(2026, 9, "ALL_INDIA", sector, code=code, division=name,
                inflation=AI_SEP[code][sector], index=100 + int(code))

    # Q9: subclass hierarchy nodes across all 12 divisions.
    for code, subcodes in SUBCLASSES.items():
        for sc in subcodes:
            add(2026, 9, "ALL_INDIA", "Combined", code=sc,
                division=DIVISIONS[code], group="Hierarchy fixture",
                sub_class=f"Subclass {sc}", inflation=1.0, index=100.0)

    # Q2: All India Urban, August 2026: vegetables+pulses class and pulses child.
    add(2026, 8, "ALL_INDIA", "Urban", code="01.1.7",
        division="Food and beverages", group="Food",
        cls="Vegetables, tubers, plantains, cooking bananas and pulses",
        inflation=1.44, index=101.76)
    add(2026, 8, "ALL_INDIA", "Urban", code="01.1.7.6",
        division="Food and beverages", group="Food",
        cls="Vegetables, tubers, plantains, cooking bananas and pulses",
        sub_class="Pulses", inflation=3.54, index=92.61)

    # Q4: state/UT Combined CPI (General) inflation, September 2026.
    state_gen = {
        "PUDUCHERRY": 6.86, "TAMIL_NADU": 6.81, "ODISHA": 6.71,
        "MADHYA_PRADESH": 6.68, "TELANGANA": 6.64, "KARNATAKA": 5.86,
        "KERALA": 5.26,
    }
    for geo, val in state_gen.items():
        add(2026, 9, geo, "Combined", inflation=val, index=105.0)

    # Q5: All India + state Rural Food and beverages index, August 2026.
    add(2026, 8, "ALL_INDIA", "Rural", code="01",
        division="Food and beverages", index=110.44, inflation=5.0)
    state_rural = {
        "TAMIL_NADU": 111.10, "KERALA": 110.90, "MADHYA_PRADESH": 110.60,
        "KARNATAKA": 110.50, "PUDUCHERRY": 109.50, "ODISHA": 110.10,
        "TELANGANA": 110.30,
    }
    for geo, val in state_rural.items():
        add(2026, 8, geo, "Rural", code="01",
            division="Food and beverages", index=val, inflation=5.0)

    # Q7: Tamil Nadu Combined General CPI index, Jan-Oct 2026.
    tn_index = [105.57, 105.30, 105.29, 105.81, 107.14, 108.16, 108.77,
                109.47, 110.26, 111.01]
    for month, val in enumerate(tn_index, start=1):
        inflation = 6.81 if month == 9 else 5.0
        add(2026, month, "TAMIL_NADU", "Combined", index=val,
            inflation=inflation)

    # Q8: All India Urban leaf items under division 01, July 2026.
    add(2026, 7, "ALL_INDIA", "Urban", code="01",
        division="Food and beverages", inflation=5.00, index=110.0)
    items = [
        ("01.1.7.4.1.01", "Onion", "Other vegetables, fresh or chilled", 19.97, 143.99),
        ("01.1.9.4.1.04", "Ginger", "Spices, culinary herbs and seeds", 89.33, 150.00),
        ("01.1.1.1.1.01", "Rice", "Cereals", 12.51, 115.11),
        ("01.1.7.2.1.01", "Tomato", "Fruit-bearing vegetables", 9.50, 102.00),
        ("01.1.2.2.1.01", "Chicken", "Meat, fresh, chilled or frozen", 19.35, 118.00),
    ]
    for code, item, sub, infl, idx in items:
        add(2026, 7, "ALL_INDIA", "Urban", code=code,
            division="Food and beverages", group="Food",
            cls="Food group class", sub_class=sub, item=item,
            inflation=infl, index=idx)

    # Q10: Kerala Combined fuel/light group (04.5), May-Oct 2026.
    kerala_fuel = {
        5: (3.82, 105.97), 6: (5.24, 107.63), 7: (5.10, 107.53),
        8: (4.86, 107.40), 9: (5.34, 108.04), 10: (5.33, 108.38),
    }
    for month, (infl, idx) in kerala_fuel.items():
        add(2026, month, "KERALA", "Combined", code="04.5",
            division="Housing, water, electricity, gas and other fuels",
            group="Electricity, gas and other fuels", inflation=infl, index=idx)

    # Q11: Tamil Nadu + Karnataka vegetables class and spices subclass, Q3 2026.
    q11 = {
        ("TAMIL_NADU", "01.1.7"): [7.28, 7.15, 19.35],
        ("TAMIL_NADU", "01.1.9.4"): [17.49, 18.74, 18.98],
        ("KARNATAKA", "01.1.7"): [4.05, 0.77, 8.75],
        ("KARNATAKA", "01.1.9.4"): [12.54, 14.32, 15.38],
    }
    for (geo, code), vals in q11.items():
        for month, infl in zip((7, 8, 9), vals):
            if code == "01.1.7":
                add(2026, month, geo, "Combined", code=code,
                    division="Food and beverages", group="Food",
                    cls="Vegetables, tubers, plantains, cooking bananas and pulses",
                    inflation=infl, index=100.0 + infl)
            else:
                add(2026, month, geo, "Combined", code=code,
                    division="Food and beverages", group="Food",
                    cls="Spices class", sub_class="Spices, culinary herbs and seeds",
                    inflation=infl, index=100.0 + infl)

    # Q12: All India Combined divisions 01 and 02 monthly inflation, Jan-Sep 2026.
    q12 = {
        "01": [2.11, 3.35, 3.71, 4.01, 4.55, 5.05, 5.24, 5.68, 7.36],
        "02": [2.86, 3.50, 4.24, 4.77, 4.83, 4.82, 4.79, 4.67, 4.80],
    }
    for code, vals in q12.items():
        for month, infl in enumerate(vals, start=1):
            add(2026, month, "ALL_INDIA", "Combined", code=code,
                division=DIVISIONS[code], inflation=infl, index=100.0 + month)

    # Unrelated imputed observation: Q12's audit must remain scoped to requested rows.
    add(2026, 8, "ALL_INDIA", "Urban", code="13",
        division="Personal care, social protection and miscellaneous goods and services",
        group="Personal care", inflation=2.00, index=101.0, imputation="Y")
    return rows


@pytest.fixture(scope="module")
def session(tmp_path_factory):
    cache = tmp_path_factory.mktemp("cache")
    rows = _build_rows()
    by_slice: dict[tuple, list] = {}
    for (state, sector, year, month, _code), row in rows.items():
        slice_key = (STATE_CODES[GEO_CODES[state]], SECTOR_CODES[sector], year, month)
        by_slice.setdefault(slice_key, []).append(row)
    for (st, sec, year, month), slice_rows in by_slice.items():
        (cache / f"{st}_{sec}_{year}_{month:02d}.json").write_text(json.dumps(slice_rows))
    slices = list(by_slice.keys())
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    s = session_factory("sqlite://")()
    run = IngestionService(s, raw_dir=str(cache / "raw")).run(
        spec, MospiCpiConnector(cache_dir=str(cache)), params={"slices": slices})
    assert run.status == "SUCCESS", run.errors
    yield s
    s.close()


def test_q1_synonyms_rural_headline(session):
    p = parse_question("What was headline retail inflation across villages nationwide in September 2026?")
    assert p.sector == "Rural" and p.indicator == "CPI_INFLATION_YOY"
    assert p.geography_code == "ALL_INDIA" and p.period_start == "2026-09"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "6.08" in r["answer"] and "Rural" in r["answer"]
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q2_colloquial_categories_not_absolute_price(session):
    p = parse_question("Show the year-over-year price surge for kitchen staples like veggies and pulses in cities during August 2026.")
    assert p.wants_absolute_price is False
    assert p.sector == "Urban"
    assert p.category_code == "01.1.7"
    assert p.indicator == "CPI_INFLATION_YOY" and p.period_start == "2026-08"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "1.44" in r["answer"]
    assert "3.54" not in r["answer"]  # not the narrower Pulses child
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q3_core_inflation_transparent_exclusion_approx(session):
    p = parse_question("Calculate the core inflation rate (excluding food and fuel) at the national level for September 2026.")
    assert p.analysis == "core_inflation"
    assert p.period_start == "2026-09" and p.sector == "Combined"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    # Unweighted average across the 10 non-food, non-fuel divisions:
    assert "4.99" in r["answer"]
    assert "unweighted" in r["answer"].lower()
    assert "weights" in r["answer"].lower()
    assert "approximation" in r["answer"].lower() or "proxy" in r["answer"].lower()
    assert "7.36" in r["answer"]  # excluded food value stated transparently
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q4_top5_states_excludes_all_india(session):
    p = parse_question("Which top 5 States or Union Territories recorded the highest Combined CPI (General) inflation rate in September 2026?")
    assert p.analysis == "top_n_ranking" and p.top_n == 5
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for v in ("6.86", "6.81", "6.71", "6.68", "6.64"):
        assert v in r["answer"]
    assert "5.54" not in r["answer"]  # All India national aggregate excluded
    assert r["answer"].find("Puducherry") < r["answer"].find("Tamil Nadu") < r["answer"].find("Odisha")
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q5_state_rural_index_exceeding_all_india(session):
    p = parse_question("List all States where the Rural CPI Index for 'Food and beverages' exceeded the 'All India' Rural index in August 2026.")
    assert p.analysis == "benchmark_exceedance" and p.sector == "Rural"
    assert p.category_code == "01" and p.indicator == "CPI_INDEX"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "110.44" in r["answer"]
    for g in ("Tamil Nadu", "Kerala", "Madhya Pradesh", "Karnataka"):
        assert g in r["answer"]
    for g in ("Puducherry", "Odisha", "Telangana"):
        assert g not in r["answer"]
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q6_division_sector_spread_not_methodology(session):
    p = parse_question("For each Division under the 2024 Base Year, what is the difference between Urban and Rural inflation rates at the All-India level for September 2026?")
    assert p.intent != "METHODOLOGY" and p.analysis == "sector_spread"
    assert p.period_start == "2026-09"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for name in ("Food and beverages", "Transport", "Health"):
        assert name in r["answer"]
    assert "6.76" in r["answer"] and "7.71" in r["answer"] and "-0.95" in r["answer"]
    assert "5.36" in r["answer"] and "4.55" in r["answer"] and "0.81" in r["answer"]
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q7_monthly_index_lists_every_month(session):
    p = parse_question("Show the monthly Combined CPI (General) index values for Tamil Nadu from January through October 2026.")
    assert p.analysis == "monthly_listing" and p.list_all_periods is True
    assert p.period_start == "2026-01" and p.period_end == "2026-10"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for period in [f"2026-{m:02d}" for m in range(1, 11)]:
        assert period in r["answer"]
    for value in ("105.57", "105.30", "105.29", "105.81", "107.14",
                  "108.16", "108.77", "109.47", "110.26", "111.01"):
        assert value in r["answer"]
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q8_leaf_items_above_threshold_only(session):
    p = parse_question("Which specific Items under the 'Food and beverages' Division had an inflation rate above 10% in the Urban sector during July 2026?")
    assert p.analysis == "leaf_item_threshold" and p.level_filter == "item"
    assert p.threshold == 10.0 and p.sector == "Urban"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for item in ("Onion", "Ginger", "Rice", "Chicken"):
        assert item in r["answer"]
    assert "Tomato" not in r["answer"]
    for v in ("19.97", "89.33", "12.51", "19.35"):
        assert v in r["answer"]
    assert "Direct children" not in r["answer"]
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q9_distinct_subclass_counts_per_division(session):
    p = parse_question("How many distinct Sub Classes belong to each of the 12 Divisions in the Current Series (Base Year 2024)?")
    assert p.analysis == "distinct_subclass_counts" and p.intent != "METHODOLOGY"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    expected_counts = {code: len(codes) for code, codes in SUBCLASSES.items()}
    for code, name in DIVISIONS.items():
        assert name in r["answer"]
        assert f"{name} ({code}): {expected_counts[code]}" in r["answer"], r["answer"]
    assert "Direct children" not in r["answer"]
    assert "90" not in r["answer"]  # not a methodology formula
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q10_kerala_fuel_trend_with_labelled_external_fallback(session):
    p = parse_question("How has fuel inflation and its socioeconomic impact in Kerala been trending over the last 6 months (May to October 2026)?")
    assert p.geography_code == "KERALA" and p.category_code == "04.5"
    assert p.period_start == "2026-05" and p.period_end == "2026-10"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for value in ("3.82", "5.24", "5.10", "4.86", "5.34", "5.33"):
        assert value in r["answer"]
    low = r["answer"].lower()
    assert "external context" in low
    assert "not fetched" in low or "not loaded" in low
    assert "official" in low
    assert "causal" in low
    assert "kseb" not in low or "not" in low  # no fabricated web findings
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q11_multi_state_veg_spice_q3_with_labelled_context(session):
    p = parse_question("How did vegetable and spice inflation trend in Tamil Nadu and Karnataka during Q3 2026 (July–September), and what regional weather or mandi supply factors drove those movements?")
    assert p.period_start == "2026-07" and p.period_end == "2026-09"
    assert {"TAMIL_NADU", "KARNATAKA"} <= set(p.geography_codes)
    assert {"01.1.7", "01.1.9.4"} <= set(p.category_codes)
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    for geo in ("Tamil Nadu", "Karnataka"):
        assert geo in r["answer"]
    for value in ("7.28", "7.15", "19.35", "17.49", "18.74", "18.98",
                  "4.05", "0.77", "8.75", "12.54", "14.32", "15.38"):
        assert value in r["answer"]
    low = r["answer"].lower()
    assert "external context" in low
    assert "weather" in low and "mandi" in low
    assert "not fetched" in low or "not loaded" in low
    assert "official" in low
    assert r["evidence_bundle"]["claim_validation"]["valid"]


def test_q12_quarterly_division_comparison_and_scoped_imputation(session):
    p = parse_question("What was the Combined inflation rate for Division Code '01' ('Food and beverages') versus Division Code '02' ('Paan, tobacco and intoxicants') across the first three quarters (Q1–Q3) of 2026, and were any values flagged as imputed?")
    assert p.period_start == "2026-01" and p.period_end == "2026-09"
    assert p.category_codes == ["01", "02"]
    assert p.analysis == "quarterly_comparison_imputation"
    r = ask(session, p.question, OFFLINE)
    assert r["status"] == "ANSWERED", r["answer"]
    assert "Food and beverages" in r["answer"]
    assert "Paan, tobacco and intoxicants" in r["answer"]
    for q in ("Q1", "Q2", "Q3"):
        assert q in r["answer"]
    # simple quarterly averages of monthly YoY inflation
    for value in ("3.06", "4.54", "6.09", "3.53", "4.81", "4.75"):
        assert value in r["answer"]
    low = r["answer"].lower()
    assert "imput" in low
    assert "0 of 18" in low or "none of the 18" in low
    assert r["evidence_bundle"]["claim_validation"]["valid"]
