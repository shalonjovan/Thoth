"""Dataset catalogue / discovery (§9.2): what exists, coverage, and
compatibility checks IR & causal layers must pass before using a pairing."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import (
    ClassificationNode, Dataset, DatasetRelease, Geography, Indicator,
    Observation, PublicationState, TimePeriod,
)
from thoth.canonical.store import latest_observations


def catalogue(session: Session) -> list[dict]:
    out = []
    for ds in session.scalars(select(Dataset)).all():
        rels = session.scalars(select(DatasetRelease).where(DatasetRelease.dataset_id == ds.dataset_id)).all()
        obs = latest_observations(session, dataset_code=ds.code)
        codes = {p.period_id: p.code for p in session.scalars(select(TimePeriod)).all()}
        periods = sorted({o.period_id for o in obs}, key=lambda pid: codes.get(pid, ""))
        out.append({
            "dataset_code": ds.code, "title": ds.title, "domain": ds.domain,
            "frequency": ds.frequency, "geography_level": ds.geography_level,
            "official": ds.official, "access_method": ds.access_method,
            "releases": [{"source_release_id": r.source_release_id,
                          "status": r.release_status.value, "state": r.state.value} for r in rels],
            "observations": len(obs),
            "coverage": {"periods": [codes.get(p) for p in periods],
                         "period_start": codes.get(periods[0]) if periods else None,
                         "period_end": codes.get(periods[-1]) if periods else None},
            "geographies": sorted({o.geography_id for o in obs}),
        })
    return out


def get_indicator(session: Session, code: str) -> Indicator | None:
    return session.scalar(select(Indicator).where(Indicator.code == code))


def series(session: Session, *, dataset_code: str, indicator_code: str,
           geography_code: str, category_code: str | None = None,
           sector: str | None = None) -> list[dict]:
    """Latest-view time series [(period_code, value)] sorted, for IR/causal."""
    ind = get_indicator(session, indicator_code)
    if ind is None:
        return []
    rows = [o for o in latest_observations(session, dataset_code=dataset_code)
            if o.indicator_id == ind.indicator_id and o.geography_id == geography_code
            and (category_code is None or o.category_code == category_code)
            and (sector is None or (o.dimensions or {}).get("sector") == sector)
            and o.value_numeric is not None]
    per = {p.period_id: p.code for p in session.scalars(select(TimePeriod)).all()}
    return sorted(({"period_code": per[o.period_id], "value": o.value_numeric,
                    "observation_id": o.observation_id, "category_code": o.category_code,
                    "dimensions": o.dimensions} for o in rows), key=lambda r: r["period_code"])


def find_observation(session: Session, *, dataset_code: str, indicator_code: str,
                     geography_code: str, period_code: str, category_code: str,
                     sector: str | None = None) -> Observation | None:
    ind = get_indicator(session, indicator_code)
    if ind is None:
        return None
    p = session.scalar(select(TimePeriod).where(TimePeriod.code == period_code))
    if p is None:
        return None
    for o in latest_observations(session, dataset_code=dataset_code):
        if (o.indicator_id == ind.indicator_id and o.geography_id == geography_code
                and o.period_id == p.period_id and o.category_code == category_code
                and (sector is None or (o.dimensions or {}).get("sector") == sector)):
            return o
    return None


def category_hierarchy(session: Session) -> list[dict]:
    return [{"code": n.code, "name": n.name, "level": n.level, "parent_code": n.parent_code}
            for n in session.scalars(select(ClassificationNode)).all()]


# Source release calendar for the loaded CPI fixture (assignment §2.4):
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
