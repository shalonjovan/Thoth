from datetime import date, datetime, timezone

from sqlalchemy import select

from thoth.canonical.models import (
    DataSource,
    Dataset,
    DatasetRelease,
    Geography,
    Indicator,
    IngestionRun,
    Observation,
    PublicationState,
    ReleaseStatus,
    TimePeriod,
    Unit,
)
from thoth.canonical.store import latest_observations, session_factory
from thoth.layer1.connectors.base import FetchResult, FetchStatus
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.answer import _attach_source_revisions
from thoth.registry.spec import SourceSpec


def _seed_current_view(session):
    source = DataSource(code="revision-test", organisation="test", name="test")
    session.add(source)
    session.flush()
    dataset = Dataset(code="revision_test", source_id=source.source_id, title="Revision test")
    indicator = Indicator(code="TEST_VALUE", name="Test value", unit_code="units")
    unit = Unit(code="units", label="units", dimension="count", symbol="u")
    geography = Geography(code="TEST_GEO", name="Test geography", level="country")
    period = TimePeriod(
        code="2032-01",
        start_date=date(2032, 1, 1),
        end_date=date(2032, 1, 31),
        label="2032-01",
    )
    session.add_all([dataset, indicator, unit, geography, period])
    session.flush()
    return dataset, indicator, geography, period


def _add_release(session, dataset, indicator, geography, period, *,
                 release_id, source_release_id, observation_id, value,
                 publication_date, started_at, revision_of=None):
    run_id = f"run-{release_id}"
    session.add(IngestionRun(
        run_id=run_id,
        dataset_code=dataset.code,
        connector_version="test",
        status="SUCCESS",
        started_at=started_at,
    ))
    session.flush()
    session.add(DatasetRelease(
        release_id=release_id,
        dataset_id=dataset.dataset_id,
        source_release_id=source_release_id,
        publication_date=publication_date,
        revision_of=revision_of,
        ingestion_run_id=run_id,
        release_status=ReleaseStatus.final,
        state=PublicationState.published,
    ))
    session.add(Observation(
        observation_id=observation_id,
        release_id=release_id,
        indicator_id=indicator.indicator_id,
        geography_id=geography.code,
        period_id=period.period_id,
        value_numeric=value,
        unit_code=indicator.unit_code,
        category_code="TOTAL",
        dimensions={"sector": "Combined"},
    ))
    session.flush()


def _record(period, value):
    return {
        "geography_code": "TEST_GEO",
        "geography_name": "Test geography",
        "geography_level": "country",
        "period_code": period,
        "category_code": None,
        "dimensions": {"sector": "Combined"},
        "measures": {"TEST_VALUE": value},
    }


class _RecordsConnector:
    version = "test"

    def __init__(self, records, payload):
        self.records = records
        self.payload = payload

    def fetch(self, _spec, _params=None):
        return FetchResult(
            FetchStatus.SUCCESS,
            records=self.records,
            raw_payload=self.payload,
            source_url="test://revision-source",
        )


def _spec():
    return SourceSpec(
        source_code="revision-test",
        organisation="test",
        source_name="revision test",
        access_method="manual",
        trust_status="fixture",
        dataset_code="revision_test",
        dataset_title="Revision test",
        domain="test",
        frequency="monthly",
        geography_level="country",
        official=False,
        required_measures=["TEST_VALUE"],
        indicator_units={"TEST_VALUE": "units"},
    )


def test_current_view_prefers_revision_descendant_over_ancestor():
    session = session_factory("sqlite://")()
    try:
        dataset, indicator, geography, period = _seed_current_view(session)
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="parent", source_release_id="source-parent",
            observation_id="obs-parent", value=2.5,
            publication_date=date(2032, 4, 8),
            started_at=datetime(2032, 4, 8, tzinfo=timezone.utc),
        )
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="revision", source_release_id="source-revision",
            observation_id="obs-revision", value=3.75,
            publication_date=date(2032, 4, 7),
            started_at=datetime(2032, 4, 9, tzinfo=timezone.utc),
            revision_of="parent",
        )
        current = latest_observations(session, dataset_code=dataset.code)
        assert [row.value_numeric for row in current] == [3.75]
        assert session.query(Observation).count() == 2
    finally:
        session.close()


def test_current_view_breaks_unrelated_same_day_ties_by_ingestion_time():
    session = session_factory("sqlite://")()
    try:
        dataset, indicator, geography, period = _seed_current_view(session)
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="a-release", source_release_id="source-a",
            observation_id="a-observation", value=1.25,
            publication_date=date(2032, 5, 1),
            started_at=datetime(2032, 5, 2, 10, tzinfo=timezone.utc),
        )
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="z-release", source_release_id="source-z",
            observation_id="z-observation", value=1.75,
            publication_date=date(2032, 5, 1),
            started_at=datetime(2032, 5, 2, 9, tzinfo=timezone.utc),
        )
        current = latest_observations(session, dataset_code=dataset.code)
        assert [row.value_numeric for row in current] == [1.25]
    finally:
        session.close()


def test_answer_evidence_reports_generic_revision_relationship():
    session = session_factory("sqlite://")()
    try:
        dataset, indicator, geography, period = _seed_current_view(session)
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="parent", source_release_id="source-parent",
            observation_id="obs-parent", value=2.5,
            publication_date=date(2032, 4, 8),
            started_at=datetime(2032, 4, 8, tzinfo=timezone.utc),
        )
        _add_release(
            session, dataset, indicator, geography, period,
            release_id="revision", source_release_id="source-revision",
            observation_id="obs-revision", value=3.75,
            publication_date=date(2032, 4, 7),
            started_at=datetime(2032, 4, 9, tzinfo=timezone.utc),
            revision_of="parent",
        )
        result = {
            "status": "ANSWERED",
            "answer": "The current observation is 3.75.",
            "evidence_bundle": {
                "observations": [{"observation_id": "obs-revision"}],
                "claim_validation": {"valid": True, "issues": []},
            },
        }
        enriched = _attach_source_revisions(session, result)
        revision = enriched["evidence_bundle"]["source_revisions"][0]
        assert revision["current_release"] == "source-revision"
        assert revision["prior_release"] == "source-parent"
        assert revision["current_value"] == 3.75
        assert revision["prior_value"] == 2.5
    finally:
        session.close()


def test_ingestion_links_only_changed_overlapping_release_as_revision(tmp_path):
    session = session_factory("sqlite://")()
    try:
        service = IngestionService(session, raw_dir=tmp_path / "raw")
        spec = _spec()
        first_run = service.run(
            spec, _RecordsConnector([_record("2032-01", 2.5)], b"initial"),
            params={"publication_date": "2032-03-01"},
        )
        first_release = session.scalar(
            select(DatasetRelease).where(
                DatasetRelease.ingestion_run_id == first_run.run_id))
        revised_run = service.run(
            spec, _RecordsConnector([_record("2032-01", 3.75)], b"revised"),
            params={"publication_date": "2032-03-02"},
        )
        revised_release = session.scalar(
            select(DatasetRelease).where(
                DatasetRelease.ingestion_run_id == revised_run.run_id))
        additive_run = service.run(
            spec, _RecordsConnector([_record("2032-02", 4.25)], b"additive"),
            params={"publication_date": "2032-03-03"},
        )
        additive_release = session.scalar(
            select(DatasetRelease).where(
                DatasetRelease.ingestion_run_id == additive_run.run_id))

        assert revised_release.revision_of == first_release.release_id
        assert additive_release.revision_of is None
        assert session.query(Observation).count() == 3
    finally:
        session.close()
