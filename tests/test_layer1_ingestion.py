import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import catalogue, find_observation, series
from thoth.layer1.cli import ingest_all
from thoth.registry.spec import load_specs


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s)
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
    results = ingest_all(session)
    assert all(r["status"] in ("NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT") for r in results)
    after = {c["dataset_code"]: c["observations"] for c in catalogue(session)}
    assert before == after


def test_specs_registered():
    specs = {s.dataset_code: s for s in load_specs("configs/sources")}
    assert specs["mospi_cpi"].official is True
    assert specs["demo_rainfall_monthly"].official is False
