"""Dataset catalogue / discovery (§9.2): what exists, coverage, and
compatibility checks IR & causal layers must pass before using a pairing.

Queries are SQL-filtered (indicator/dataset/geography/category/period) so
they stay fast on the broad ~800k-observation store; latest-release dedup
happens over the small filtered result set, preserving vintage semantics."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thoth.canonical.models import (
    ClassificationNode, Dataset, DatasetRelease, Indicator, Observation,
    PublicationState, TimePeriod,
)


def _filtered(session: Session, *, dataset_code, indicator_code, geography_code,
              category_code=None, period_codes=None):
    """Observations for one logical slice across all releases, newest first."""
    q = (
        select(Observation, DatasetRelease.publication_date, TimePeriod.code)
        .join(Indicator, Observation.indicator_id == Indicator.indicator_id)
        .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
        .where(
            Dataset.code == dataset_code,
            Indicator.code == indicator_code,
            Observation.geography_id == geography_code,
            DatasetRelease.state != PublicationState.quarantined,
        )
        .order_by(DatasetRelease.publication_date.desc())
    )
    if category_code is not None:
        q = q.where(Observation.category_code == category_code)
    if period_codes is not None:
        q = q.where(TimePeriod.code.in_(period_codes))
    return session.execute(q).all()


def _latest_per_key(rows):
    """rows: (obs, pub_date, period_code) newest-first -> one obs per logical key."""
    best: dict[tuple, tuple] = {}
    for obs, pub, pcode in rows:
        key = (pcode, obs.category_code, tuple(sorted((obs.dimensions or {}).items())))
        if key not in best:
            best[key] = (obs, pcode)
    return list(best.values())


def catalogue(session: Session) -> list[dict]:
    out = []
    for ds in session.scalars(select(Dataset)).all():
        rels = session.scalars(select(DatasetRelease).where(DatasetRelease.dataset_id == ds.dataset_id)).all()
        rel_ids = [r.release_id for r in rels]
        if rel_ids:
            n_obs = session.scalar(select(func.count()).select_from(Observation)
                                   .where(Observation.release_id.in_(rel_ids))) or 0
            pmin, pmax = session.execute(
                select(func.min(TimePeriod.code), func.max(TimePeriod.code))
                .join(Observation, Observation.period_id == TimePeriod.period_id)
                .where(Observation.release_id.in_(rel_ids))).one()
            geos = [g for (g,) in session.execute(
                select(Observation.geography_id).where(Observation.release_id.in_(rel_ids)).distinct()).all()]
            periods = [c for (c,) in session.execute(
                select(TimePeriod.code).join(Observation, Observation.period_id == TimePeriod.period_id)
                .where(Observation.release_id.in_(rel_ids)).distinct()).all()]
        else:
            n_obs, pmin, pmax, geos, periods = 0, None, None, [], []
        out.append({
            "dataset_code": ds.code, "title": ds.title, "domain": ds.domain,
            "frequency": ds.frequency, "geography_level": ds.geography_level,
            "official": ds.official, "access_method": ds.access_method,
            "releases": [{"source_release_id": r.source_release_id,
                          "status": r.release_status.value, "state": r.state.value} for r in rels],
            "observations": n_obs,
            "coverage": {"periods": sorted(periods), "period_start": pmin, "period_end": pmax},
            "geographies": sorted(geos),
        })
    return out


def get_indicator(session: Session, code: str) -> Indicator | None:
    return session.scalar(select(Indicator).where(Indicator.code == code))


def series(session: Session, *, dataset_code: str, indicator_code: str,
           geography_code: str, category_code: str | None = None,
           sector: str | None = None) -> list[dict]:
    """Latest-view time series [(period_code, value)] sorted, for IR/causal."""
    rows = _filtered(session, dataset_code=dataset_code, indicator_code=indicator_code,
                     geography_code=geography_code, category_code=category_code)
    out = []
    for obs, pcode in _latest_per_key(rows):
        if obs.value_numeric is None:
            continue
        if sector is not None and (obs.dimensions or {}).get("sector") != sector:
            continue
        out.append({"period_code": pcode, "value": obs.value_numeric,
                    "observation_id": obs.observation_id, "category_code": obs.category_code,
                    "dimensions": obs.dimensions})
    return sorted(out, key=lambda r: r["period_code"])


def find_observation(session: Session, *, dataset_code: str, indicator_code: str,
                     geography_code: str, period_code: str, category_code: str,
                     sector: str | None = None) -> Observation | None:
    rows = _filtered(session, dataset_code=dataset_code, indicator_code=indicator_code,
                     geography_code=geography_code, category_code=category_code,
                     period_codes=[period_code])
    for obs, _ in _latest_per_key(rows):
        if sector is None or (obs.dimensions or {}).get("sector") == sector:
            return obs
    return None


def category_hierarchy(session: Session) -> list[dict]:
    return [{"code": n.code, "name": n.name, "level": n.level, "parent_code": n.parent_code}
            for n in session.scalars(select(ClassificationNode)).all()]


# Source release calendar for the loaded CPI data (assignment §2.4):
# Oct-2026 was provisional at 3 Dec 2026 (due final 14 Dec 2026); Sep-2026 final.
PERIOD_RELEASE_STATUS = {"2026-10": "provisional"}


def period_release_status(period_code: str) -> str:
    return PERIOD_RELEASE_STATUS.get(period_code, "final")


def check_compatibility(a: dict, b: dict) -> dict:
    """§8.3–8.5: refuse pairings across mismatched frequency/geography/unit.
    `a`/`b` are catalogue-compatibility descriptors (frequency, geography_level, unit)."""
    issues = []
    if a.get("frequency") and b.get("frequency") and a["frequency"] != b["frequency"]:
        issues.append(f"frequency mismatch: {a['frequency']} vs {b['frequency']} "
                      "(never fabricate a higher-frequency series)")
    if a.get("geography_level") and b.get("geography_level") and a["geography_level"] != b["geography_level"]:
        issues.append(f"geography level mismatch: {a['geography_level']} vs {b['geography_level']} "
                      "(spatial aggregation must be explicit, with method/weights)")
    if a.get("unit") and b.get("unit") and a["unit"] != b["unit"]:
        issues.append(f"unit mismatch: {a['unit']} vs {b['unit']}")
    return {"compatible": not issues, "issues": issues}
