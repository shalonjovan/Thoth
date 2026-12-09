"""End-to-end demo wiring (§40 first milestone): CPI ontology + rainfall
ontology + causal run over [food inflation, headline inflation, rainfall
fixture] -> versioned Unified Knowledge Graph."""
from __future__ import annotations

from sqlalchemy.orm import Session

from thoth.layer1.catalogue import series
from thoth.layer2.causal.discovery import AlignedSeries, discover
from thoth.layer2.causal.service import run_and_persist
from thoth.layer2.graph.integrate import integrate, latest_version
from thoth.layer2.ontology.generator import OntologyBuilder


def _desc(unit, mtype):
    return {"frequency": "monthly", "geography_level": "country", "unit": unit,
            "measurement_type": mtype}


def _series(session, dataset, indicator, category):
    rows = series(session, dataset_code=dataset, indicator_code=indicator,
                  geography_code="ALL_INDIA", category_code=category,
                  sector="Combined" if dataset == "mospi_cpi" else None)
    return [r["period_code"] for r in rows], [r["value"] for r in rows]


def build_demo_graph(session: Session) -> dict:
    builder = OntologyBuilder()
    ontologies = []
    for code in ("mospi_cpi", "demo_rainfall_monthly"):
        art = builder.build(session, code)
        builder.publish(session, art)
        ontologies.append(art)

    # Index levels (22 months): YoY inflation is null for 2025 in the source
    # on this base series, so log-changed index levels are the causal inputs.
    # Screening population = GEN + all 12 CPI divisions (same population style
    # as the ontology A/B Granger screen), FDR-controlled inside discover();
    # plus ONE mechanism-based complementary test: rainfall -> food index.
    # Thresholds are unchanged — a bigger graph comes from more tested pairs
    # passing the same evidence bar, not from a lower bar.
    from thoth.layer1.catalogue import category_hierarchy
    divisions = sorted(n["code"] for n in category_hierarchy(session)
                       if n["level"] == "division")
    smap = {}
    for code in ["GEN"] + divisions:
        periods, values = _series(session, "mospi_cpi", "CPI_INDEX", code)
        if len(values) >= 12:
            smap[f"CPI_INDEX:{code}"] = AlignedSeries(
                f"CPI_INDEX:{code}", periods, values, _desc("index_points", "index"))
    p_rain, rain = _series(session, "demo_rainfall_monthly", "RAINFALL_MM", "TOTAL")
    if rain:
        smap["RAINFALL_MM:TOTAL"] = AlignedSeries(
            "RAINFALL_MM:TOTAL", p_rain, rain, _desc("mm", "rainfall_mm"))
    expert = {(f"CPI_INDEX:{d}", "CPI_INDEX:GEN"): "plausible" for d in divisions}
    if "RAINFALL_MM:TOTAL" in smap and "CPI_INDEX:01" in smap:
        expert[("RAINFALL_MM:TOTAL", "CPI_INDEX:01")] = "plausible"
    # run_and_persist re-runs discovery; use its result for integration
    result = run_and_persist(session, smap, expert_constraints=expert)
    parent = latest_version(session)
    kv = integrate(session, ontologies, result["artifacts"],
                   parent_version=parent.version if parent else None)
    return {"graph_version": kv.version, "validation": kv.validation,
            "causal_run": result["run_id"], "causal_artifacts": len(result["artifacts"]),
            "rejected": len(result["rejected"]), "diagnostics": result["diagnostics"]}
