from datetime import date

import pytest

from thoth.canonical.models import (
    DataSource, Dataset, DatasetRelease, Geography, Indicator, Observation,
    PublicationState, ReleaseStatus, TimePeriod, Unit,
)
from thoth.canonical.store import as_of_release_ids, latest_observations, session_factory
from thoth.registry.spec import SourceSpec, load_specs


@pytest.fixture()
def session():
    factory = session_factory("sqlite://")
    s = factory()
    yield s
    s.close()


def _seed(session):
    src = DataSource(code="mospi", organisation="MoSPI", name="eSankhyiki")
    ds = Dataset(code="mospi_cpi", source_id="x", title="CPI")
    session.add_all([src]); session.flush()
    ds.source_id = src.source_id
    session.add(ds); session.flush()
    ind = Indicator(code="CPI_INDEX", name="CPI Index", unit_code="index_points", base_year=2024)
    unit = Unit(code="index_points", label="Index points", dimension="index_points", symbol="idx")
    geo = Geography(code="IN", name="All India", level="country")
    per = TimePeriod(code="2026-10", start_date=date(2026, 10, 1), end_date=date(2026, 10, 31), label="Oct 2026")
    session.add_all([ind, unit, geo, per]); session.flush()
    return ds, ind, geo, per


def test_round_trip_and_vintage_supersede_not_erase(session):
    ds, ind, geo, per = _seed(session)
    r1 = DatasetRelease(dataset_id=ds.dataset_id, source_release_id="rel-prov",
                        publication_date=date(2026, 11, 12), release_status=ReleaseStatus.provisional,
                        state=PublicationState.published)
    r2 = DatasetRelease(dataset_id=ds.dataset_id, source_release_id="rel-final",
                        publication_date=date(2026, 12, 14), release_status=ReleaseStatus.final,
                        revision_of=None, state=PublicationState.published)
    session.add_all([r1, r2]); session.flush()
    session.add(Observation(release_id=r1.release_id, indicator_id=ind.indicator_id,
                            geography_id=geo.code, period_id=per.period_id,
                            value_numeric=110.05, unit_code="index_points",
                            category_code="GEN", dimensions={"sector": "Combined"}))
    session.add(Observation(release_id=r2.release_id, indicator_id=ind.indicator_id,
                            geography_id=geo.code, period_id=per.period_id,
                            value_numeric=110.10, unit_code="index_points",
                            category_code="GEN", dimensions={"sector": "Combined"}))
    session.commit()
    latest = latest_observations(session, dataset_code="mospi_cpi")
    assert len(latest) == 1 and latest[0].value_numeric == 110.10  # final supersedes in current view
    # ...but the provisional vintage is preserved, and an as-of view before Dec sees only it
    assert session.query(Observation).count() == 2
    assert as_of_release_ids(session, date(2026, 11, 30)) == [r1.release_id]


def test_missing_is_not_zero(session):
    ds, ind, geo, per = _seed(session)
    r = DatasetRelease(dataset_id=ds.dataset_id, source_release_id="r1",
                       publication_date=date(2026, 1, 1), state=PublicationState.published)
    session.add(r); session.flush()
    session.add(Observation(release_id=r.release_id, indicator_id=ind.indicator_id,
                            geography_id=geo.code, period_id=per.period_id,
                            value_numeric=None, unit_code="index_points",
                            missing_reason="not_released"))
    session.commit()
    obs = session.query(Observation).one()
    assert obs.value_numeric is None and obs.missing_reason == "not_released"


def test_source_specs_load_and_reject_secrets():
    specs = load_specs("configs/sources")
    assert {"mospi_cpi", "demo_rainfall_monthly", "rbi_economic_indicators", "imd_rainfall_state_monthly", "agmarknet_mandi"} <= {s.dataset_code for s in specs}
    with pytest.raises(ValueError):
        SourceSpec(source_code="x", organisation="o", source_name="n",
                   dataset_code="d", dataset_title="t", auth_ref_env="Bearer abc123secret")
