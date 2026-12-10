import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import catalogue, find_observation, series
from thoth.layer1.cli import ingest_all
from thoth.registry.spec import load_specs


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, include_fixture=True)
    yield s
    s.close()


def test_cpi_benchmarks(session):
    cases = [
        ("ALL_INDIA", "2026-10", "GEN", "CPI_INDEX", 110.05),
        ("ALL_INDIA", "2026-10", "GEN", "CPI_INFLATION_YOY", 6.09),
        ("ALL_INDIA", "2026-09", "GEN", "CPI_INDEX", 109.49),
        ("ALL_INDIA", "2026-09", "GEN", "CPI_INFLATION_YOY", 5.54),
        ("ALL_INDIA", "2026-10", "01", "CPI_INDEX", 112.78),
        ("ALL_INDIA", "2026-10", "01", "CPI_INFLATION_YOY", 8.51),
        ("TAMIL_NADU", "2026-10", "GEN", "CPI_INDEX", 111.01),
        ("TAMIL_NADU", "2026-10", "GEN", "CPI_INFLATION_YOY", 7.29),
    ]
    for geo, per, cat, ind, expected in cases:
        obs = find_observation(session, dataset_code="mospi_cpi", indicator_code=ind,
                               geography_code=geo, period_code=per, category_code=cat,
                               sector="Combined")
        assert obs is not None, (geo, per, cat, ind)
        assert obs.value_numeric == pytest.approx(expected), (geo, per, cat, ind, obs.value_numeric)


def test_catalogue_and_series(session):
    cat = {c["dataset_code"]: c for c in catalogue(session)}
    assert cat["mospi_cpi"]["coverage"]["period_start"] == "2025-01"
    assert cat["mospi_cpi"]["coverage"]["period_end"] == "2026-10"
    assert cat["demo_rainfall_monthly"]["official"] is False  # fixture never masquerades as official
    s = series(session, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
               geography_code="ALL_INDIA", category_code="GEN", sector="Combined")
    assert len(s) == 22 and s[0]["period_code"] == "2025-01" and s[-1]["value"] == 110.05


def test_reingest_is_idempotent_no_new_release(session):
    before = {c["dataset_code"]: c["observations"] for c in catalogue(session)}
    results = ingest_all(session, include_fixture=True)
    assert all(r["status"] in ("NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT", "SKIPPED_DOWNLOAD") for r in results)
    after = {c["dataset_code"]: c["observations"] for c in catalogue(session)}
    assert before == after


def test_specs_registered():
    specs = {s.dataset_code: s for s in load_specs("configs/sources")}
    assert specs["mospi_cpi"].official is True
    assert specs["demo_rainfall_monthly"].official is False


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
