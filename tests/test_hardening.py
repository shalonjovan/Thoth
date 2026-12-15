"""Hardening regression tests: refresh cadence, approval-gated visibility,
download connector honesty, dataset discovery ranking."""
from datetime import date

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.models import Approval, DatasetRelease, PublicationState
from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import discover_datasets, find_observation
from thoth.layer1.cli import ingest_all
from thoth.layer1.connectors.base import FetchStatus
from thoth.layer1.connectors.download_csv import DownloadCsvConnector
from thoth.layer1.ingestion import IngestionService
from thoth.layer1.refresh import RefreshService
from thoth.registry.spec import load_specs


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    yield s
    s.close()


def test_refresh_due_logic(session):
    svc = RefreshService(session)
    # loaded through 2026-10; on 2026-11-05 the latest complete month is 2026-10 -> not due
    ev = svc.evaluate("mospi_cpi", today=date(2026, 11, 5))
    assert ev["due"] is False and ev["coverage_end"] == "2026-10"
    # by 2026-12-10 a new month (2026-11) should exist -> due
    ev2 = svc.evaluate("mospi_cpi", today=date(2026, 12, 10))
    assert ev2["due"] is True
    # never-loaded dataset -> due with reason
    ev3 = svc.evaluate("rbi_economic_indicators", today=date(2026, 12, 10))
    assert ev3["due"] is True


def test_discovery_ranks_prices_first(session):
    res = discover_datasets(session, "inflation prices consumer")
    assert res and res[0]["dataset_code"] == "mospi_cpi"
    res2 = discover_datasets(session, "", geography="ALL_INDIA", period="2026-10")
    assert {r["dataset_code"] for r in res2} >= {"mospi_cpi"}


def _spec(code):
    return {s.dataset_code: s for s in load_specs("configs/sources")}[code]


def test_staged_release_invisible_until_approved():
    s = session_factory("sqlite://")()
    try:
        svc = IngestionService(s, raw_dir="/tmp/opencode/thoth_raw_test2")
        from thoth.layer1.connectors.factory import make_connector
        spec = _spec("mospi_cpi")
        run = svc.run(spec, make_connector(spec, live=False), publish=False)
        assert run.status == "SUCCESS"
        assert find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                                geography_code="ALL_INDIA", period_code="2026-10",
                                category_code="GEN", sector="Combined") is None
        rel = s.query(DatasetRelease).one()
        assert rel.state == PublicationState.staged
        s.add(Approval(entity_kind="release", entity_id=rel.release_id,
                       reviewer="tester", decision="approved"))
        rel.state = PublicationState.published
        s.commit()
        obs = find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                               geography_code="ALL_INDIA", period_code="2026-10",
                               category_code="GEN", sector="Combined")
        assert obs is not None and obs.value_numeric == pytest.approx(110.05)
    finally:
        s.close()


def test_download_connector_empty_endpoint_honest():
    res = DownloadCsvConnector().fetch(_spec("agmarknet_mandi"))  # endpoint="" candidate
    assert res.status == FetchStatus.SCHEMA_CHANGE
    assert "no endpoint" in res.errors[0]


def test_download_connector_parses_csv():
    csv_bytes = (b"period_code,geography_code,geography_name,category_code,sector,RAINFALL_MM\n"
                 b"2026-10,ALL_INDIA,All India,TOTAL,,123.4\n")
    conn = DownloadCsvConnector(http_get=lambda url: csv_bytes, sleep=lambda *_: None)
    spec = _spec("agmarknet_mandi")
    spec.endpoint = "https://example.invalid/rainfall.csv"  # test-only override
    res = conn.fetch(spec)
    assert res.status == FetchStatus.SUCCESS
    assert res.records[0]["measures"] == {"RAINFALL_MM": 123.4}


def test_ui_static_assets_declared_as_package_data():
    """Regression: installed wheels/Docker images omitted api/static, so
    GET / fell back to a bare <h1>Thoth</h1> and /static/* 404'd."""
    import pathlib
    import tomllib

    root = pathlib.Path(__file__).resolve().parents[1]
    cfg = tomllib.loads((root / "pyproject.toml").read_text())
    pkg_data = cfg["tool"]["setuptools"]["package-data"]
    assert pkg_data["thoth.api"] == ["static/*.html", "static/*.css", "static/*.js", "static/*.svg"]
    for name in ("index.html", "app.css", "app.js", "favicon.svg"):
        assert (root / "src" / "thoth" / "api" / "static" / name).is_file(), name


def test_compose_services_survive_host_restart():
    """Regression: postgres had no restart policy, so after a host/Docker
    restart it stayed down while thoth restarted into a DNS-failure loop."""
    import pathlib
    import yaml

    root = pathlib.Path(__file__).resolve().parents[1]
    compose = yaml.safe_load((root / "docker-compose.yml").read_text())
    for svc in ("postgres", "thoth"):
        assert compose["services"][svc].get("restart") == "unless-stopped", svc
    # data must live in named volumes, never host paths or container layers
    assert compose["services"]["postgres"]["volumes"] == ["thoth-pgdata:/var/lib/postgresql/data"]
    assert compose["services"]["thoth"]["volumes"] == ["thoth-data:/app/data"]
