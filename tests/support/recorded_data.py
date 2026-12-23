"""Recorded source-data helpers for integration and API smoke tests."""


def seed_recorded_tn_imd(session):
    """Ingest recorded IMD data for API and workflow smoke tests."""
    from thoth.layer1.connectors.manual_csv import ManualCsvConnector
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import SourceSpec

    spec = SourceSpec(
        source_code="imd",
        organisation="IMD via NWIC (recorded aggregation)",
        source_name="IMD Tamil Nadu manual daily (recorded monthly aggregation)",
        access_method="manual",
        trust_status="approved",
        dataset_code="imd_rainfall_tn_monthly",
        dataset_title="IMD rainfall, Tamil Nadu monthly (recorded from NWIC chunks)",
        domain="weather",
        frequency="monthly",
        geography_level="state",
        endpoint="tests/fixtures/imd_tn_monthly_recorded.csv",
        official=True,
        required_measures=["RAINFALL_MM"],
        indicator_units={"RAINFALL_MM": "mm"},
    )
    IngestionService(session, raw_dir="data/raw").run(spec, ManualCsvConnector())
