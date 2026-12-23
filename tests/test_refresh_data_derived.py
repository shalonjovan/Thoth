from datetime import date

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.geographies import BY_CODE, GEOGRAPHIES
from thoth.layer1.connectors.mospi_cpi import live_slices
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.registry.spec import load_specs


@pytest.fixture()
def session():
    s = session_factory("sqlite://")()
    try:
        ingest_all(s, live=False, only_codes={"mospi_cpi"})
        yield s
    finally:
        s.close()


def _mospi_spec():
    return {
        spec.dataset_code: spec
        for spec in load_specs("configs/sources")
    }["mospi_cpi"]


def test_live_slices_follow_explicit_period_and_source_dimension_metadata():
    spec = _mospi_spec()
    slices = live_slices(
        spec,
        broad=True,
        start_period="2038-11",
        end_period="2039-01",
    )

    configured_states = {state_code for state_code, _, _, _ in GEOGRAPHIES}
    configured_sectors = set(spec.source_dimensions["sector"].values())
    periods = {
        (year, month)
        for _, _, year, month in slices
    }

    assert {state for state, _, _, _ in slices} == configured_states
    assert {sector for _, sector, _, _ in slices} == configured_sectors
    assert periods == {(2038, 11), (2038, 12), (2039, 1)}


def test_live_slices_can_continue_from_loaded_coverage_to_last_completed_period():
    spec = _mospi_spec()
    slices = live_slices(
        spec,
        geography_codes=["ALL_INDIA"],
        sector_names=["Combined"],
        coverage_end="2037-11",
        today=date(2038, 2, 15),
    )

    all_india_state = BY_CODE["ALL_INDIA"][0]
    combined_sector = spec.source_dimensions["sector"]["Combined"]
    assert slices == [(all_india_state, combined_sector, 2037, 12),
                      (all_india_state, combined_sector, 2038, 1)]


def test_live_slices_without_loaded_coverage_default_to_latest_completed_period():
    spec = _mospi_spec()
    slices = live_slices(
        spec,
        geography_codes=["ALL_INDIA"],
        sector_names=["Combined"],
        today=date(2038, 2, 15),
    )

    assert slices == [
        (BY_CODE["ALL_INDIA"][0], spec.source_dimensions["sector"]["Combined"], 2038, 1)
    ]


def test_quality_answer_does_not_invent_a_release_date(session):
    from thoth.layer3.answer import ask

    result = ask(session, "When is the next CPI release due?", {"agent": False})

    assert result["status"] == "ANSWERED"
    assert "no specific next-release date" in result["answer"].lower()
