"""Persist causal runs and expose the latest accepted artifacts to Layer 2C."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.layer2.causal.discovery import AlignedSeries, discover
from thoth.layer2.causal.models import CausalAnalysisRow, RelationshipArtifact


def run_and_persist(session: Session, series_map: dict[str, AlignedSeries], **kw) -> dict:
    result = discover(series_map, **kw)
    payload = {"run_id": result["run_id"], "version": result["version"],
               "artifacts": [a.model_dump() for a in result["artifacts"]],
               "rejected": [a.model_dump() for a in result["rejected"]],
               "diagnostics": result["diagnostics"], "provenance": result["provenance"]}
    row = CausalAnalysisRow(run_id=result["run_id"], version=result["version"], payload=payload)
    session.merge(row)
    session.commit()
    return result


def latest_artifacts(session: Session) -> list[RelationshipArtifact]:
    row = session.scalars(select(CausalAnalysisRow).order_by(
        CausalAnalysisRow.created_at.desc())).first()
    if row is None:
        return []
    return [RelationshipArtifact(**a) for a in row.payload.get("artifacts", [])]


def build_screening_series(session: Session, geography: str = "ALL_INDIA"):
    """Screening population for Component B (catalogue-driven):
    GEN + all CPI divisions (index levels) from the primary prices
    dataset, plus ONE mechanism-based complementary series (rainfall
    fixture / IMD when loaded). Returns (smap, expert, geography, meta)
    where meta maps variable name -> dataset_code (for incremental runs)."""
    from thoth.layer1.catalogue import catalogue, category_hierarchy, dataset_categories
    from thoth.layer1.catalogue import series as cat_series
    from thoth.layer2.causal.discovery import AlignedSeries

    cat = catalogue(session)
    primary = next((c for c in cat if c["domain"] == "prices"
                    and any(i.endswith("INDEX") for i in (c.get("indicators") or []))), None)
    if primary is None:
        primary = next((c for c in cat if (c.get("indicators") or [])), None)
    if primary is None:
        return {}, {}, "ALL_INDIA", {}
    idx_ind = next(i for i in primary["indicators"] if i.endswith("INDEX"))
    divisions = sorted(n["code"] for n in category_hierarchy(session) if n["level"] == "division")

    def _desc(unit):
        return {"frequency": "monthly", "geography_level": "country", "unit": unit,
                "measurement_type": "index"}

    def _fetch(dataset, indicator, category):
        rows = cat_series(session, dataset_code=dataset, indicator_code=indicator,
                          geography_code=geography, category_code=category, sector="Combined")
        if not rows:
            rows = cat_series(session, dataset_code=dataset, indicator_code=indicator,
                              geography_code=geography, category_code=category)
        return [r["period_code"] for r in rows], [r["value"] for r in rows]

    smap, meta = {}, {}
    for code in ["GEN"] + divisions:
        periods, values = _fetch(primary["dataset_code"], idx_ind, code)
        if len(values) >= 12:
            name = f"{idx_ind}:{code}"
            unit = next((d["unit"] for d in primary.get("indicator_details") or []
                         if d["code"] == idx_ind), "index_points")
            smap[name] = AlignedSeries(name, periods, values, _desc(unit))
            meta[name] = primary["dataset_code"]
    # complementary weather series (rainfall fixture today, IMD when loaded)
    for c in sorted(cat, key=lambda c: (not c["official"], c["dataset_code"])):
        if c["dataset_code"] == primary["dataset_code"]:
            continue
        rain_ind = next((i for i in (c.get("indicators") or []) if "RAINFALL" in i), None)
        if not rain_ind:
            continue
        cats = dataset_categories(session, c["dataset_code"], rain_ind, geography)
        periods, values = _fetch(c["dataset_code"], rain_ind, cats[0] if cats else "TOTAL")
        if len(values) >= 12:
            name = f"{rain_ind}:{cats[0] if cats else 'TOTAL'}"
            smap[name] = AlignedSeries(name, periods, values,
                                       {"frequency": "monthly", "geography_level": "country",
                                        "unit": "mm", "measurement_type": "rainfall_mm"})
            meta[name] = c["dataset_code"]
            break
        # too short (e.g. current-season IMD file): try next candidate
    expert = {(f"{idx_ind}:{d}", f"{idx_ind}:GEN"): "plausible" for d in divisions}
    food_var = f"{idx_ind}:01"
    rain_var = next((k for k in smap if k.startswith("RAINFALL")), None)
    if rain_var and food_var in smap:
        expert[(rain_var, food_var)] = "plausible"
    return smap, expert, geography, meta
