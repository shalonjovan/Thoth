"""Pinned assignment golden CPI fixture (brief §4.3).

The four benchmark values "as on 3 December 2026" (All India Oct-2026
110.05/6.09 %, Sep-2026 109.49/5.54 %, Food Oct-2026 112.78/8.51 %,
Tamil Nadu Oct-2026 111.01/7.29 %) are the assignment's golden acceptance
fixtures. They must be tested exactly as specified and never silently
replaced by a later refresh.

eSankhyiki is a live source and may revise an observation. The platform
therefore preserves BOTH versions:

- the recorded live snapshot (captured 2026-12-09, values as on 2026-12-03)
  is loaded as a pinned release tagged ``golden:assignment-cpi-2026-12-03``
  and is the canonical view for the keys it covers;
- live ingestion records the actual source version in its own release
  (``revision_of`` the pinned release when values differ), and answers
  surface the revision explicitly instead of silently swapping the value.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

GOLDEN_LABEL = "golden:assignment-cpi-2026-12-03"
GOLDEN_PUBLICATION_DATE = date(2026, 12, 3)
GOLDEN_FIXTURE_NAME = "mospi_cpi_assignment_2026-12-03.json"

# The four brief benchmarks (GOLD-01..04), as on 3 December 2026.
GOLDEN_BENCHMARKS = {
    ("ALL_INDIA", "2026-10", "GEN", "CPI_INDEX"): 110.05,
    ("ALL_INDIA", "2026-10", "GEN", "CPI_INFLATION_YOY"): 6.09,
    ("ALL_INDIA", "2026-09", "GEN", "CPI_INDEX"): 109.49,
    ("ALL_INDIA", "2026-09", "GEN", "CPI_INFLATION_YOY"): 5.54,
    ("ALL_INDIA", "2026-10", "01", "CPI_INDEX"): 112.78,
    ("ALL_INDIA", "2026-10", "01", "CPI_INFLATION_YOY"): 8.51,
    ("TAMIL_NADU", "2026-10", "GEN", "CPI_INDEX"): 111.01,
    ("TAMIL_NADU", "2026-10", "GEN", "CPI_INFLATION_YOY"): 7.29,
}


def is_golden_label(source_release_id: str | None) -> bool:
    """Pinned assignment-fixture releases carry a ``golden:`` label."""
    return bool(source_release_id and source_release_id.startswith("golden:"))


def golden_fixture_path() -> Path:
    """Locate the version-controlled recorded snapshot (cwd or repo root)."""
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / "configs" / "fixtures" / GOLDEN_FIXTURE_NAME,
        here.parents[3] / "configs" / "fixtures" / GOLDEN_FIXTURE_NAME,
        here.parents[2] / "configs" / "fixtures" / GOLDEN_FIXTURE_NAME,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"assignment golden fixture not found ({GOLDEN_FIXTURE_NAME}); "
        f"looked in {[str(c) for c in candidates]}")


def seed_assignment_fixture(session: Session, raw_dir: str = "data/raw") -> str:
    """Idempotently load the pinned assignment golden snapshot.

    Returns the pinned release_id. Existing pinned release is left untouched
    (and returned) so a later live refresh can never overwrite it.
    """
    from thoth.canonical.models import Dataset, DatasetRelease
    from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
    from thoth.layer1.ingestion import IngestionService
    from thoth.registry.spec import load_specs

    existing = session.scalar(
        select(DatasetRelease)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == "mospi_cpi",
               DatasetRelease.source_release_id == GOLDEN_LABEL))
    if existing is not None:
        return existing.release_id

    fixture = golden_fixture_path()
    # Sanity: the recorded snapshot must actually contain the four brief
    # benchmarks before it is pinned as the golden fixture.
    from thoth.layer1.connectors.mospi_cpi import normalise_row
    recorded = json.loads(fixture.read_text())
    seen = set()
    for sl in recorded.get("slices", []):
        for row in sl.get("rows", []):
            rec = normalise_row(row)
            if rec is None:
                continue
            for measure, value in rec["measures"].items():
                key = (rec["geography_code"], rec["period_code"],
                       rec["category_code"], measure)
                if key in GOLDEN_BENCHMARKS:
                    seen.add(key)
                    if abs(value - GOLDEN_BENCHMARKS[key]) > 1e-9:
                        raise ValueError(
                            f"golden fixture mismatch for {key}: "
                            f"{value} != {GOLDEN_BENCHMARKS[key]}")
    missing = set(GOLDEN_BENCHMARKS) - seen
    if missing:
        raise ValueError(f"golden fixture missing benchmarks: {sorted(missing)}")

    spec = next(s for s in load_specs("configs/sources")
                if s.dataset_code == "mospi_cpi")
    svc = IngestionService(session, raw_dir=raw_dir)
    conn = MospiCpiConnector(fixture_path=fixture, live=False)
    run = svc.run(spec, conn, params={
        "release_label": GOLDEN_LABEL,
        "publication_date": GOLDEN_PUBLICATION_DATE.isoformat(),
        "assignment_fixture": True,
    }, operator="assignment_golden_fixture")
    if run.status not in ("SUCCESS", "NO_NEW_RELEASE"):
        raise RuntimeError(f"golden fixture seed failed: {run.status} {run.errors[:3]}")
    rel = session.scalar(
        select(DatasetRelease)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == "mospi_cpi",
               DatasetRelease.source_release_id == GOLDEN_LABEL))
    if rel is None:
        raise RuntimeError("golden fixture seed produced no release")
    return rel.release_id
