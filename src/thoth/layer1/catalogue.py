"""Dataset catalogue / discovery (§9.2): what exists, coverage, and
compatibility checks IR & causal layers must pass before using a pairing.

Queries are SQL-filtered (indicator/dataset/geography/category/period) so
they stay fast on the broad ~800k-observation store; latest-release dedup
happens over the small filtered result set, preserving vintage semantics."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thoth.canonical.store import release_precedes
from thoth.canonical.models import (
    ClassificationNode, Dataset, DatasetRelease, Indicator, IngestionRun,
    Observation, PublicationState, TimePeriod, Unit,
)


def _filtered(session: Session, *, dataset_code, indicator_code, geography_code,
              category_code=None, period_codes=None):
    """Observations for one logical slice across all releases, newest first."""
    q = (
        select(Observation, DatasetRelease, TimePeriod.code, IngestionRun.started_at)
        .join(Indicator, Observation.indicator_id == Indicator.indicator_id)
        .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
        .outerjoin(IngestionRun, DatasetRelease.ingestion_run_id == IngestionRun.run_id)
        .where(
            Dataset.code == dataset_code,
            Indicator.code == indicator_code,
            Observation.geography_id == geography_code,
            DatasetRelease.state.in_([PublicationState.published, PublicationState.approved]),
        )
    )
    if category_code is not None:
        q = q.where(Observation.category_code == category_code)
    if period_codes is not None:
        q = q.where(TimePeriod.code.in_(period_codes))
    return session.execute(q).all()


def _latest_per_key(rows):
    """Choose one current observation per logical key across release vintages."""
    best: dict[tuple, tuple] = {}
    releases_by_id = {
        release.release_id: release
        for _, release, _, _ in rows
    }
    import json as _json
    for obs, release, pcode, started_at in rows:
        key = (pcode, obs.category_code,
               tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                             for k, v in (obs.dimensions or {}).items())))
        incumbent = best.get(key)
        if incumbent is None or release_precedes(
            release, started_at, incumbent[2], incumbent[3], releases_by_id
        ):
            best[key] = (obs, pcode, release, started_at)
    return [(row[0], row[1]) for row in best.values()]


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
        if rel_ids:
            ind_ids = session.scalars(
                select(Observation.indicator_id).where(
                    Observation.release_id.in_(rel_ids)).distinct()).all()
            ind_rows = session.scalars(
                select(Indicator).where(Indicator.indicator_id.in_(ind_ids))).all()
            ind_codes = sorted(i.code for i in ind_rows)
            _units = {u.code: u.label for u in session.scalars(select(Unit)).all()}
            ind_details = [{"code": i.code, "name": i.name, "unit": i.unit_code,
                            "unit_label": _units.get(i.unit_code, i.unit_code),
                            "measurement_type": i.measurement_type} for i in ind_rows]
        else:
            ind_codes, ind_details = [], []
        out.append({
            "dataset_code": ds.code, "title": ds.title, "domain": ds.domain,
            "frequency": ds.frequency, "geography_level": ds.geography_level,
            "official": ds.official, "access_method": ds.access_method,
            "releases": [{"source_release_id": r.source_release_id,
                          "status": r.release_status.value, "state": r.state.value} for r in rels],
            "observations": n_obs,
            "coverage": {"periods": sorted(periods), "period_start": pmin, "period_end": pmax},
            "geographies": sorted(geos),
            "indicators": ind_codes,
            "indicator_details": ind_details,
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
        out.append({"period_code": pcode, "value": obs.value_numeric, "unit": obs.unit_code,
                    "observation_id": obs.observation_id, "category_code": obs.category_code,
                    "dimensions": obs.dimensions})
    return sorted(out, key=lambda r: r["period_code"])


def observations_for_slice(session: Session, *, dataset_code: str, indicator_code: str,
                           geography_code: str, category_code: str | None = None,
                           period_codes: list[str] | None = None,
                           sector: str | None = None) -> list[dict]:
    """Latest-view observations for a slice, including quality_flags.

    Used for deterministic derived analyses (leaf-item filters, scoped
    imputation audits) that need the observation metadata, not just a series.
    """
    rows = _filtered(session, dataset_code=dataset_code, indicator_code=indicator_code,
                     geography_code=geography_code, category_code=category_code,
                     period_codes=period_codes)
    out = []
    for obs, pcode in _latest_per_key(rows):
        if obs.value_numeric is None:
            continue
        obs_sector = (obs.dimensions or {}).get("sector")
        if sector is not None and obs_sector != sector:
            continue
        out.append({
            "period_code": pcode, "value": obs.value_numeric, "unit": obs.unit_code,
            "observation_id": obs.observation_id, "category_code": obs.category_code,
            "sector": obs_sector, "quality_flags": list(obs.quality_flags or []),
            "dimensions": obs.dimensions,
        })
    return sorted(out, key=lambda r: (r["period_code"], r["category_code"] or ""))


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


def period_release_status(period_code: str, session: Session | None = None,
                          dataset_code: str = "mospi_cpi") -> str:
    # DB-derived from dataset releases (see provisional_periods).
    if session is None:
        raise ValueError("period_release_status requires a DB session")
    prov = provisional_periods(session, dataset_code)
    return "provisional" if period_code in prov else "final"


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


def dataset_indicators(session: Session, dataset_code: str) -> list[str]:
    """Distinct indicator codes present for a dataset (latest releases)."""
    rows = session.execute(
        select(Indicator.code).distinct()
        .join(Observation, Observation.indicator_id == Indicator.indicator_id)
        .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == dataset_code)).all()
    return sorted(c for (c,) in rows)


def _with_indicators(session: Session, cat: list[dict]) -> list[dict]:
    for c in cat:
        c["indicators"] = dataset_indicators(session, c["dataset_code"])
    return cat


def discover_datasets(session: Session, query: str = "", *,
                      domain: str | None = None, geography: str | None = None,
                      period: str | None = None) -> list[dict]:
    """Dataset Discovery Service (§9.9): rank catalogue datasets for a topic
    query by keyword/domain/coverage match. Deterministic, no LLM."""
    cat = catalogue(session)  # already carries indicators
    terms = [w for w in (query or "").lower().replace("-", " ").split() if len(w) > 2]
    scored = []
    for c in cat:
        hay = f"{c['dataset_code']} {c['title']} {c['domain']} {c['description'] if 'description' in c else ''}".lower()
        score = sum(2 for t in terms if t in hay) + sum(1 for t in terms if t in c["dataset_code"])
        if domain and c["domain"] == domain:
            score += 5
        if geography and geography in (c.get("geographies") or []):
            score += 5
        if period and c["coverage"].get("period_start") and c["coverage"]["period_start"] <= period <= (c["coverage"].get("period_end") or ""):
            score += 3
        if score > 0 or not terms:
            scored.append({**c, "match_score": score})
    return sorted(scored, key=lambda c: -c["match_score"])


def provisional_periods(session: Session | None = None, dataset_code: str = "mospi_cpi") -> set[str]:
    """Provisional periods derived from releases: a release flagged
    provisional applies to its final reference period (the newest month it
    published). Falls back to the single-sourced constant offline."""
    if session is None:
        raise ValueError("provisional_periods requires a DB session (no hard-coded fallback)")
    from thoth.canonical.models import ReleaseStatus
    rows = session.scalars(
        select(DatasetRelease)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == dataset_code,
               DatasetRelease.release_status == ReleaseStatus.provisional)).all()
    out = set()
    for r in rows:
        if r.reference_period_end:
            out.add(r.reference_period_end.strftime("%Y-%m"))
    return out



def dataset_categories(session: Session, dataset_code: str, indicator_code: str,
                       geography_code: str) -> list[str]:
    ind = get_indicator(session, indicator_code)
    if ind is None:
        return []
    rows = session.execute(
        select(Observation.category_code).distinct()
        .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == dataset_code, Observation.indicator_id == ind.indicator_id,
               Observation.geography_id == geography_code)).all()
    return sorted(c for (c,) in rows if c)


def dataset_sectors(session: Session, dataset_code: str, indicator_code: str,
                    geography_code: str) -> list:
    """Distinct sector dimension values present (may include None/'')."""
    ind = get_indicator(session, indicator_code)
    if ind is None:
        return []
    rows = session.execute(
        select(Observation.dimensions)
        .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
        .join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id)
        .where(Dataset.code == dataset_code, Observation.indicator_id == ind.indicator_id,
               Observation.geography_id == geography_code)).all()
    return sorted({(d or {}).get("sector") for (d,) in rows}, key=lambda v: str(v))
