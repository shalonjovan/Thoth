"""Regression tests for brief §4.3 golden-fixture preservation.

The four assignment benchmarks "as on 3 December 2026" must be tested
exactly as specified and never silently replaced by a later live refresh;
the live source may revise an observation, so BOTH versions are preserved.
"""
import json
from datetime import date
from pathlib import Path

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.models import (
    Dataset, DatasetRelease, Observation, PublicationState,
)
from thoth.canonical.store import latest_observations, session_factory
from thoth.layer1.catalogue import find_observation
from thoth.layer1.connectors.base import FetchResult, FetchStatus
from thoth.layer1.golden import (
    GOLDEN_BENCHMARKS, GOLDEN_LABEL, GOLDEN_PUBLICATION_DATE,
    golden_fixture_path, seed_assignment_fixture,
)
from thoth.layer1.ingestion import IngestionService
from thoth.layer3.answer import ask
from thoth.registry.spec import load_specs


def test_golden_fixture_matches_recorded_snapshot_and_benchmarks():
    golden = golden_fixture_path()
    recorded = Path("tests/fixtures/mospi_cpi_fixture.json")
    assert golden.read_text() == recorded.read_text()
    assert json.loads(golden.read_text())["_provenance"]
    from thoth.layer1.connectors.mospi_cpi import normalise_row
    got = {}
    for sl in json.loads(golden.read_text())["slices"]:
        for row in sl["rows"]:
            rec = normalise_row(row)
            if rec is None:
                continue
            for measure, value in rec["measures"].items():
                key = (rec["geography_code"], rec["period_code"],
                       rec["category_code"], measure)
                if key in GOLDEN_BENCHMARKS:
                    got[key] = value
    assert got == GOLDEN_BENCHMARKS


class _RevisedLiveConnector:
    """Stands in for a later live fetch where MoSPI revised Oct-2026 index
    from 110.05 to 110.06 (inflation unchanged at 6.09)."""

    version = "test-live-revision"

    def fetch(self, spec, params=None):
        rec = {
            "geography_code": "ALL_INDIA", "geography_name": "All India",
            "geography_level": "country", "period_code": "2026-10",
            "category_code": "GEN", "category_name": "CPI (General)",
            "category_level": "aggregate",
            "dimensions": {"sector": "Combined", "series": "Current",
                           "state_code": None},
            "measures": {"CPI_INDEX": 110.06, "CPI_INFLATION_YOY": 6.09},
            "quality_flags": [],
            "source_record_id": "All India|Combined|2026-10|GEN",
        }
        return FetchResult(FetchStatus.SUCCESS, records=[rec],
                           raw_payload=b'{"live_revision": "2026-10 index 110.06"}',
                           source_url="https://api.mospi.gov.in/api/cpi/getCPIData")


def _fresh_session():
    return session_factory("sqlite://")()


def test_golden_seed_is_idempotent(tmp_path):
    s = _fresh_session()
    try:
        first = seed_assignment_fixture(s, raw_dir=str(tmp_path / "raw"))
        second = seed_assignment_fixture(s, raw_dir=str(tmp_path / "raw"))
        assert first == second
        rels = s.query(DatasetRelease).filter(
            DatasetRelease.source_release_id == GOLDEN_LABEL).all()
        assert len(rels) == 1
        assert rels[0].publication_date == GOLDEN_PUBLICATION_DATE
        assert rels[0].state == PublicationState.published
    finally:
        s.close()


def test_pinned_fixture_survives_live_revision_with_both_versions_preserved(tmp_path):
    s = _fresh_session()
    try:
        golden_id = seed_assignment_fixture(s, raw_dir=str(tmp_path / "raw"))
        spec = {sp.dataset_code: sp for sp in load_specs("configs/sources")}["mospi_cpi"]
        svc = IngestionService(s, raw_dir=str(tmp_path / "raw_live"))
        run = svc.run(spec, _RevisedLiveConnector(), params={})
        assert run.status == "SUCCESS", run.errors

        ds = s.query(Dataset).filter(Dataset.code == "mospi_cpi").one()
        rels = s.query(DatasetRelease).filter(
            DatasetRelease.dataset_id == ds.dataset_id).all()
        golden = next(r for r in rels if r.release_id == golden_id)
        live = next(r for r in rels if r.release_id != golden_id)
        # The live source version is preserved and linked as a revision of
        # the pinned fixture — neither version overwrites the other.
        assert golden.source_release_id == GOLDEN_LABEL
        assert live.revision_of == golden_id
        vals = sorted(o.value_numeric for o in s.query(Observation)
                      .join(DatasetRelease)
                      .filter(DatasetRelease.release_id == live.release_id).all())
        assert 110.06 in vals and 6.09 in vals

        # Current view / lookup reproduces the assignment fixture exactly
        obs = find_observation(s, dataset_code="mospi_cpi", indicator_code="CPI_INDEX",
                               geography_code="ALL_INDIA", period_code="2026-10",
                               category_code="GEN", sector="Combined")
        assert obs is not None and obs.value_numeric == pytest.approx(110.05)
        current = [o for o in latest_observations(s, dataset_code="mospi_cpi")
                   if o.value_numeric in (110.05, 110.06)]
        assert [o.value_numeric for o in current] == [110.05]

        # The answer reproduces 110.05/6.09 AND surfaces the live revision
        r = ask(s, "What was the CPI index and inflation for All India, Combined "
                   "sector, in October 2026?")
        assert r["status"] == "ANSWERED"
        ans = r["answer"]
        assert "110.05" in ans and "6.09" in ans
        assert "110.06" in ans and "Source revision note" in ans
        assert "preserved" in ans.lower()
        revs = r["evidence_bundle"]["source_revisions"]
        assert len(revs) == 1
        assert revs[0]["fixture_value"] == pytest.approx(110.05)
        assert revs[0]["live_value"] == pytest.approx(110.06)
        assert revs[0]["fixture_release"] == GOLDEN_LABEL
        assert revs[0]["live_release"] == live.source_release_id
        assert r["evidence_bundle"]["claim_validation"]["valid"] is True

        # Unrevised golden values (Sep 2026) carry no revision note
        r_sep = ask(s, "What was the CPI index and inflation for All India, "
                       "Combined sector, in September 2026?")
        assert r_sep["status"] == "ANSWERED"
        assert "109.49" in r_sep["answer"] and "5.54" in r_sep["answer"]
        assert "Source revision note" not in r_sep["answer"]
        assert "source_revisions" not in r_sep["evidence_bundle"]
    finally:
        s.close()
