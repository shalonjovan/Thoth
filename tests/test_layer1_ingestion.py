import json
from pathlib import Path

import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import catalogue, find_observation, series
from thoth.layer1.cli import ingest_all
from thoth.registry.spec import load_specs


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    yield s
    s.close()


def test_recorded_cpi_rows_are_ingested_without_changing_source_values(session):
    payload = json.loads(Path("tests/fixtures/mospi_cpi_fixture.json").read_text())
    checked = 0
    for source_slice in payload["slices"]:
        if source_slice["sector_code"] != 3:
            continue
        period = f'{source_slice["year"]}-{source_slice["month_code"]:02d}'
        for row in source_slice["rows"]:
            geography = row["state"].upper().replace(" ", "_")
            for field, indicator in (("index", "CPI_INDEX"), ("inflation", "CPI_INFLATION_YOY")):
                if row.get(field) is None:
                    continue
                obs = find_observation(
                    session, dataset_code="mospi_cpi", indicator_code=indicator,
                    geography_code=geography, period_code=period,
                    category_code=row["code"] or "GEN", sector="Combined")
                assert obs is not None, (geography, period, row["code"], indicator)
                assert obs.value_numeric == pytest.approx(float(row[field]))
                checked += 1
    assert checked


def test_catalogue_and_series(session):
    cat = {c["dataset_code"]: c for c in catalogue(session)}
    # synthetic fixture dataset must NOT be in production catalogue seeding
    assert "demo_rainfall_monthly" not in cat
    s = series(session, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
               geography_code="ALL_INDIA", category_code="GEN", sector="Combined")
    assert s
    assert s[0]["period_code"] == cat["mospi_cpi"]["coverage"]["period_start"]
    assert s[-1]["period_code"] == cat["mospi_cpi"]["coverage"]["period_end"]


def test_reingest_is_idempotent_no_new_release(session):
    before = {c["dataset_code"]: c["observations"] for c in catalogue(session)}
    results = ingest_all(session, live=False)
    assert all(r["status"] in ("NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT", "SKIPPED_DOWNLOAD") for r in results)
    after = {c["dataset_code"]: c["observations"] for c in catalogue(session)}
    assert before == after


def test_specs_registered():
    specs = {s.dataset_code: s for s in load_specs("configs/sources")}
    assert specs["mospi_cpi"].official is True
    assert specs["imd_rainfall_state_monthly"].official is True


def test_imd_connector_aggregates_district_daily_to_state_monthly(tmp_path):
    """Real IMD path: district daily rows -> state monthly means (last
    Monthly Actual per district-month), quintal-free units (mm)."""
    from thoth.layer1.connectors.imd_rainfall import ImdRainfallConnector, aggregate_monthly
    csv_text = (
        "State,District,Date,Daily Actual,Monthly Date,Monthly Acutual\n"
        "TAMIL NADU,D1,2025-01-01,10,From 01-01-2025 To 01-01-2025,100.0\n"
        "TAMIL NADU,D1,2025-01-02,12,From 01-01-2025 To 02-01-2025,120.0\n"
        "TAMIL NADU,D2,2025-01-01,20,From 01-01-2025 To 01-01-2025,200.0\n"
        "TAMIL NADU,D1,2024-12-31,5,From 01-12-2024 To 31-12-2024,90.0\n"
    )
    recs = aggregate_monthly(csv_text, since="2025-01")
    assert len(recs) == 1
    r = recs[0]
    assert r["geography_code"] == "TAMIL_NADU" and r["period_code"] == "2025-01"
    assert r["measures"]["RAINFALL_MM"] == pytest.approx((120.0 + 200.0) / 2)  # D1 last=120, D2=200
    assert r["dimensions"]["aggregation"] == "mean_of_district_monthly_totals"

    conn = ImdRainfallConnector(http_get=lambda url: csv_text.encode())
    from thoth.registry.spec import load_specs
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["imd_rainfall_state_monthly"]
    res = conn.fetch(spec, params={"since": "2025-01"})
    assert res.status.value == "SUCCESS" and len(res.records) == 1


def test_imd_manual_daily_aggregation_both_date_formats():
    from thoth.layer1.connectors.imd_manual_daily import aggregate_manual_daily
    old_fmt = ("Station Code,Station Name,State,District,Data Acquisition Time,Rainfall (mm)\n"
               "S1,A,Tamil Nadu,Chennai,01-01-2015 08:30,10\n"
               "S1,A,Tamil Nadu,Chennai,02-01-2015 08:30,20\n"
               "S2,B,Tamil Nadu,Madurai,01-01-2015 08:30,60\n")
    new_fmt = ("Station Code,Station Name,State,District,Data Acquisition Time,Rainfall (mm)\n"
               "S1,A,Tamil Nadu,Chennai,2015-02-01 08:30:00,5\n"
               "S1,A,Tamil Nadu,Chennai,2015-02-02 08:30:00,5\n")
    recs = aggregate_manual_daily([old_fmt, new_fmt], since="2015-01")
    by_period = {r["period_code"]: r["measures"]["RAINFALL_MM"] for r in recs}
    assert by_period["2015-01"] == pytest.approx((30.0 + 60.0) / 2)  # station sums 30,60 -> mean 45
    assert by_period["2015-02"] == pytest.approx(10.0)
    assert all(r["geography_code"] == "TAMIL_NADU" for r in recs)


def test_rbi_unpivot_wide_table():
    from thoth.layer1.connectors.rbi_dbie import unpivot
    cols = ["src_file", "tab", "period", "row_no", "c1", "c2", "c3"]
    rows = [
        ["f", "Monthly", "full-history", 4, "", "1 Real Sector (% Change)", "2 Money (% Change)"],
        ["f", "Monthly", "full-history", 6, "", "1.1 GDP Growth", "2.1.1 Deposits"],
        ["f", "Monthly", "full-history", 7, "2025", None, None],
        ["f", "Monthly", "full-history", 8, "Jan", "5.5", "9.1"],
        ["f", "Monthly", "full-history", 9, "Feb", "6.0", ""],
    ]
    recs, meta = unpivot(rows, cols)
    assert len(recs) == 2
    jan = recs[0]
    assert jan["period_code"] == "2025-01"
    assert jan["measures"] == {"RBI_C02": 5.5, "RBI_C03": 9.1} or set(jan["measures"]) == {"RBI_C01", "RBI_C02"}
    # labels/units aligned by column position (c1=idx4 -> RBI_C01 is year/month col, skipped as value)
    assert meta["units"].get("RBI_C01") == "rbi_reported"


def test_imd_manual_daily_mh_ka_schemas():
    from thoth.layer1.connectors.imd_manual_daily import aggregate_manual_daily
    mh = ("SlNo,Station,State,District,Data Acquisition Time,Manual Daily Rainfall (mm)\n"
          "1,Adan Dam,Maharashtra,Yavatmal,04-06-2021 08:30,20.2\n"
          "1,Adan Dam,Maharashtra,Yavatmal,06-06-2021 08:30,14.2\n"
          "2,Bhandara,Maharashtra,Bhandara,04-06-2021 08:30,10.0\n")
    ka = ("Station Code,Location Name,State,District,Monitoring Date,Rainfall (MM)\n"
          "K1,Alur,Karnataka,Hassan,01-01-2015,5\n"
          "K1,Alur,Karnataka,Hassan,02-01-2015,7\n")
    recs = aggregate_manual_daily([mh, ka], since="2015-01")
    by_geo = {r["geography_code"]: r for r in recs}
    assert by_geo["MAHARASHTRA"]["measures"]["RAINFALL_MM"] == pytest.approx((34.4 + 10.0) / 2)
    assert by_geo["KARNATAKA"]["measures"]["RAINFALL_MM"] == pytest.approx(12.0)


def test_national_geo_variant_aliases():
    from thoth.layer1.connectors.imd_rainfall import _geo_code
    assert _geo_code("CHHATISGARH") == "CHHATTISGARH"
    assert _geo_code("TAMILNADU") == "TAMIL_NADU"
    assert _geo_code("ANDAMAN & NICOBAR") == "ANDAMAN_AND_NICOBAR_ISLANDS"


def test_imd_gridded_monthly_means():
    import struct
    from thoth.layer1.connectors.imd_gridded import _monthly_means, GRID_NX, GRID_NY
    # synthetic year: 365 days, all cells 1.0mm except Ladakh box cells 2.0
    import numpy as _np
    day_arr = _np.ones((GRID_NX, GRID_NY), dtype="<f4")
    for i in range(GRID_NX):
        lon = 66.5 + i * 0.25
        for j in range(GRID_NY):
            lat = 6.5 + j * 0.25
            if 32.3 <= lat <= 37.0 and 74.0 <= lon <= 81.0:
                day_arr[i, j] = 2.0
    blob = day_arr.tobytes() * 365  # lon-major per-day records (verified layout)
    out = _monthly_means(blob, 2023, (32.3, 37.0, 74.0, 81.0))
    assert out["2023-01"] == 62.0  # 2.0mm/day * 31 days
    assert out["2023-02"] == 56.0


def test_imd_subdivision_html_parser():
    from thoth.layer1.connectors.imd_subdivision import parse_subdivision_html
    html = """<table>
    <tr><td>Year</td><td></td><td>Jan</td><td>Feb</td></tr>
    <tr><td>(1971-2020)</td><td>NORM</td><td>10.0</td><td>20.0</td></tr>
    <tr><td>2023</td><td>ACTL</td><td>30.5</td><td>40.0</td><td>50.0</td><td>60.0</td><td>70.0</td><td>80.0</td><td>271.8</td><td>90.0</td><td>100.0</td><td>110.0</td><td>120.0</td><td>130.0</td><td>999.9</td></tr>
    </table>"""
    recs = parse_subdivision_html(html, "LAKSHADWEEP", "Lakshadweep", "Lakshadweep", since="2015-01")
    assert len(recs) == 12
    jul = [r for r in recs if r["period_code"] == "2023-07"][0]
    assert jul["measures"]["RAINFALL_MM"] == 271.8
    assert jul["dimensions"]["subdivision"] == "Lakshadweep"


def test_agmarknet_connector_aggregates_weighted_modal_fake_transport():
    import json as _json
    from thoth.layer1.connectors.agmarknet import AgmarknetConnector
    from thoth.registry.spec import load_specs

    def fake_get(url):
        if "/location/state" in url:
            return _json.dumps({"states": [{"id": 31, "state_name": "Tamil Nadu"}],
                                "pagination": {"next_page": None}}).encode()
        if "/commodities" in url:
            return _json.dumps({"data": [{"id": 23, "cmdt_name": "Onion"}],
                                "pagination": {"next_page": None}}).encode()
        if "specific-commodity" in url:
            return _json.dumps({"markets": [
                {"marketName": "M1", "dates": [{"arrivalDate": "02/01/2025", "data": [
                    {"variety": "Red", "arrivals": 10.0, "minimumPrice": 1500,
                     "maximumPrice": 2500, "modalPrice": 2000}]}]},
                {"marketName": "M2", "dates": [{"arrivalDate": "03/01/2025", "data": [
                    {"variety": "Red", "arrivals": 30.0, "minimumPrice": 2500,
                     "maximumPrice": 3500, "modalPrice": 3000}]}]},
            ]}).encode()
        raise AssertionError(url)

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["agmarknet_mandi_monthly"]
    res = AgmarknetConnector(http_get=fake_get).fetch(spec, params={"since": "2025-01", "years": [2025]})
    assert res.status.value == "SUCCESS"
    tn = [r for r in res.records if r["geography_code"] == "TAMIL_NADU" and r["period_code"] == "2025-01"]
    assert len(tn) == 1
    # weighted: (2000*10 + 3000*30)/40 = 2750 Rs/qtl -> 27.5 Rs/kg
    assert tn[0]["measures"]["AGMKT_ONION_MODAL_INR_KG"] == pytest.approx(27.5)
    assert tn[0]["measure_units"]["AGMKT_ONION_MODAL_INR_KG"] == "inr_per_kg"


def test_agmarknet_captcha_gate_maps_to_access_denied():
    import urllib.error
    from thoth.layer1.connectors.agmarknet import AgmarknetConnector
    from thoth.registry.spec import load_specs

    def fake_get(url):
        if "/location/state" in url:
            import json as _j
            return _j.dumps({"states": [{"id": 31, "state_name": "Tamil Nadu"}], "pagination": {"next_page": None}}).encode()
        if "/commodities" in url:
            import json as _j
            return _j.dumps({"data": [{"id": 23, "cmdt_name": "Onion"}], "pagination": {"next_page": None}}).encode()
        raise urllib.error.HTTPError(url, 400, "Bad Request", {}, _io_bytes(b'{"detail":"Captcha key and captcha value are required.","code":"TOKEN_OR_CAPTCHA_REQUIRED"}'))

    def _io_bytes(b):
        import io as _io
        return _io.BytesIO(b)

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["agmarknet_mandi_monthly"]
    res = AgmarknetConnector(http_get=fake_get).fetch(spec, params={"since": "2025-01", "years": [2025]})
    assert res.status.value == "ACCESS_DENIED"
    assert "captcha" in res.errors[0].lower() or "TOKEN" in res.errors[0]


def test_live_slices_use_configured_dimensions_and_requested_periods():
    from datetime import date
    from thoth.canonical.geographies import GEOGRAPHIES
    from thoth.layer1.connectors.mospi_cpi import live_slices
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    slices = live_slices(
        spec,
        broad=True,
        start_period="2038-11",
        end_period="2039-01",
        today=date(2039, 2, 1),
    )
    assert {s[0] for s in slices} == {row[0] for row in GEOGRAPHIES}
    assert {s[1] for s in slices} == set(spec.source_dimensions["sector"].values())
    assert {(s[2], s[3]) for s in slices} == {
        (2038, 11), (2038, 12), (2039, 1),
    }


def test_broad_scripts_build_slices_and_groups_from_source_metadata():
    import importlib.util
    import pathlib
    from thoth.canonical.geographies import GEOGRAPHIES
    p = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "fetch_mospi_broad.py"
    spec = importlib.util.spec_from_file_location("fetch_mospi_broad", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    configured_spec = mod._spec()
    slices = mod.plan_slices(
        start_period="2038-11",
        end_period="2039-01",
        spec=configured_spec,
    )
    assert {item[0] for item in slices} == {row[0] for row in GEOGRAPHIES}
    assert {item[1] for item in slices} == set(
        configured_spec.source_dimensions["sector"].values())
    assert {(item[2], item[3]) for item in slices} == {
        (2038, 11), (2038, 12), (2039, 1),
    }
    p2 = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "ingest_broad.py"
    spec2 = importlib.util.spec_from_file_location("ingest_broad", p2)
    mod2 = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mod2)
    assert set(mod2.groups_from_slices(slices)) == {
        (state, sector) for state, sector, _, _ in slices
    }


def test_incremental_sector_slice_ingest_preserves_existing_release(tmp_path):
    """Adding missing state Rural/Urban slices creates a new release and
    never mutates/removes previously ingested observations/releases."""
    import json as _json
    from sqlalchemy import select
    from thoth.canonical.models import DatasetRelease, Observation
    from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import load_specs

    def row(state, sector, month, idx, infl):
        return {"base_year": "2024", "series": "Current", "year": "2026",
                "month": month, "state": state, "sector": sector,
                "division": "Food and beverages", "group": None, "class": None,
                "sub_class": None, "item": None, "code": "01", "index": idx,
                "inflation": infl, "imputation": None}

    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "1_3_2026_08.json").write_text(_json.dumps(
        [row("All India", "Combined", "August", "103.12", "2.34")]))
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    s = session_factory("sqlite://")()
    svc = IngestionService(s, raw_dir=str(tmp_path / "raw"))
    conn = MospiCpiConnector(cache_dir=str(cache))
    r1 = svc.run(spec, conn, params={"slices": [(1, 3, 2026, 8)]})
    assert r1.status == "SUCCESS"
    old_release_ids = set(s.scalars(select(DatasetRelease.release_id)).all())
    old_obs_ids = set(s.scalars(select(Observation.observation_id)).all())
    assert len(old_obs_ids) == 2  # index + inflation

    # Add only the previously missing state Rural slice (new release).
    (cache / "31_1_2026_08.json").write_text(_json.dumps(
        [row("Tamil Nadu", "Rural", "August", "111.10", "4.20")]))
    r2 = svc.run(spec, conn, params={"slices": [(31, 1, 2026, 8)]})
    assert r2.status == "SUCCESS"
    assert set(s.scalars(select(DatasetRelease.release_id)).all()) > old_release_ids
    after_obs_ids = set(s.scalars(select(Observation.observation_id)).all())
    assert after_obs_ids > old_obs_ids
    assert old_obs_ids <= after_obs_ids  # original vintages untouched
    # Both old Combined and new Rural remain queryable in the latest view.
    assert find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                            geography_code="ALL_INDIA", period_code="2026-08",
                            category_code="01", sector="Combined").value_numeric == 103.12
    assert find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                            geography_code="TAMIL_NADU", period_code="2026-08",
                            category_code="01", sector="Rural").value_numeric == 111.10
    s.close()


def test_live_connector_tn_slice_fake_transport():
    import urllib.parse as _up
    from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
    rows_by_state = {
        "1": {"state": "All India", "sector": "Combined", "year": 2026, "month": "October",
              "code": "GEN", "index": "103.12", "inflation": "2.34"},
        "31": {"state": "Tamil Nadu", "sector": "Combined", "year": 2026, "month": "October",
               "code": "GEN", "index": "104.21", "inflation": "3.45"},
    }

    def fake_get(url):
        q = _up.parse_qs(_up.urlparse(url).query)
        row = dict(rows_by_state[q["state_code"][0]])
        return {"data": [row], "meta_data": {"totalPages": 1}}

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    conn = MospiCpiConnector(live=True, http_get=fake_get, sleep=lambda _s: None)
    res = conn.fetch(spec, params={"slices": [(1, 3, 2026, 10), (31, 3, 2026, 10)]})
    assert res.status.value == "SUCCESS"
    by_geo = {r["geography_code"]: r for r in res.records}
    assert by_geo["TAMIL_NADU"]["measures"]["CPI_INDEX"] == pytest.approx(float(rows_by_state["31"]["index"]))
    assert by_geo["ALL_INDIA"]["measures"]["CPI_INDEX"] == pytest.approx(float(rows_by_state["1"]["index"]))


def test_ingest_all_dataset_filter_skips_others(monkeypatch):
    import thoth.layer1.cli as cli_mod
    from thoth.layer1.connectors.base import FetchResult, FetchStatus

    specs = {s.dataset_code: s for s in load_specs("configs/sources")}
    picked = {k: specs[k] for k in ("mospi_cpi", "imd_rainfall_tn_monthly")}
    monkeypatch.setattr(cli_mod, "_specs", lambda: dict(picked))
    called = []

    class _FakeConn:
        version = "test"

        def fetch(self, spec, params=None):
            called.append(spec.dataset_code)
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=b"[]", source_url="test")

    import thoth.layer1.connectors.factory as factory_mod
    monkeypatch.setattr(factory_mod, "make_connector", lambda spec, live=True, **kw: _FakeConn())
    factory = session_factory("sqlite://")
    s = factory()
    try:
        results = ingest_all(s, live=True, only_codes={"mospi_cpi"})
    finally:
        s.close()
    by_code = {r["dataset"]: r["status"] for r in results}
    assert by_code["mospi_cpi"] != "SKIPPED_FILTER"
    assert by_code["imd_rainfall_tn_monthly"] == "SKIPPED_FILTER"
    assert called == ["mospi_cpi"]


def test_live_connector_slice_retry_recovers_flaky_slice():
    import urllib.error as _ue
    import urllib.parse as _up
    from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
    calls = {"31": 0}

    def flaky_get(url):
        q = _up.parse_qs(_up.urlparse(url).query)
        st = q["state_code"][0]
        if st == "31":
            calls["31"] += 1
            if calls["31"] <= 3:  # exhaust the first _fetch_page retry budget (3 attempts)
                raise _ue.HTTPError(url, 500, "boom", {}, None)
            row = {"state": "Tamil Nadu", "sector": "Combined", "year": 2026,
                   "month": "October", "code": "GEN", "index": "104.21", "inflation": "3.45"}
        else:
            row = {"state": "All India", "sector": "Combined", "year": 2026,
                   "month": "October", "code": "GEN", "index": "103.12", "inflation": "2.34"}
        return {"data": [row], "meta_data": {"totalPages": 1}}

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    conn = MospiCpiConnector(live=True, http_get=flaky_get, sleep=lambda _s: None)
    res = conn.fetch(spec, params={"slices": [(1, 3, 2026, 10), (31, 3, 2026, 10)]})
    assert res.status.value == "SUCCESS"
    assert any(r["geography_code"] == "TAMIL_NADU" for r in res.records)


def test_partial_load_publishes_succeeded_records_only():
    from thoth.layer1.connectors.base import FetchResult, FetchStatus
    from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
    from thoth.layer1.ingestion import IngestionService

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    inner = MospiCpiConnector(live=False).fetch(spec, params={"slices": [(1, 3, 2026, 10)]})
    assert inner.status.value == "SUCCESS" and inner.records

    class _PartialConn:
        version = "test-partial"

        def fetch(self, _spec, _params=None):
            return FetchResult(FetchStatus.PARTIAL_LOAD, records=inner.records[:50],
                               raw_payload=b"[]", source_url="test", complete=False,
                               errors=["slice (31,3,2026,10) failed: connection reset"])

    factory = session_factory("sqlite://")
    s = factory()
    try:
        run = IngestionService(s, raw_dir="data/raw").run(spec, _PartialConn())
        assert run.status == "PARTIAL_LOAD"
        assert run.accepted > 0
        obs = find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                               geography_code="ALL_INDIA", period_code="2026-10",
                               category_code="GEN", sector="Combined")
        source = next(row for row in inner.records if
                      row["geography_code"] == "ALL_INDIA"
                      and row["category_code"] == "GEN")
        assert obs is not None and obs.value_numeric == pytest.approx(source["measures"]["CPI_INDEX"])
        # absent slice stays absent (no TN in this partial) -> honest abstention upstream
        tn = find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                              geography_code="TAMIL_NADU", period_code="2026-10",
                              category_code="GEN", sector="Combined")
        assert tn is None
    finally:
        s.close()


def test_datagov_mandi_connector_aggregates_snapshot_fake_transport():
    import json as _json
    import urllib.parse as _up
    from thoth.layer1.connectors.datagov_mandi import DatagovMandiConnector

    page1 = [
        {"state": "Tamil Nadu", "district": "X", "market": "M1", "commodity": "Onion",
         "variety": "Red", "arrival_date": "13/12/2026", "min_price": 4000, "max_price": 6000, "modal_price": 5000},
        {"state": "Tamil Nadu", "district": "Y", "market": "M2", "commodity": "Onion",
         "variety": "Red", "arrival_date": "13/12/2026", "min_price": 6000, "max_price": 8000, "modal_price": 7000},
        {"state": "Tamil Nadu", "district": "Z", "market": "M3", "commodity": "Potato",
         "variety": "Other", "arrival_date": "13/12/2026", "min_price": 2000, "max_price": 3000, "modal_price": 2500},
    ]

    def fake_get(url):
        q = _up.parse_qs(_up.urlparse(url).query)
        offset = int(q.get("offset", ["0"])[0])
        if offset == 0:
            return _json.dumps({"total": 3, "records": page1}).encode()
        return _json.dumps({"total": 3, "records": []}).encode()

    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["datagov_mandi_monthly"]
    res = DatagovMandiConnector(http_get=fake_get).fetch(spec, params={"commodities": ["Onion"]})
    assert res.status.value == "SUCCESS"
    assert len(res.records) == 1  # Potato filtered out by commodities param
    rec = res.records[0]
    assert rec["geography_code"] == "TAMIL_NADU" and rec["period_code"] == "2026-12"
    # mean modal (5000+7000)/2 = 6000 Rs/qtl -> 60.0 Rs/kg
    assert rec["measures"]["AGMKT_ONION_MODAL_INR_KG"] == pytest.approx(60.0)
    assert rec["measure_units"]["AGMKT_ONION_MODAL_INR_KG"] == "inr_per_kg"
    assert rec["dimensions"]["n_markets"] == 2
