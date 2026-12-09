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
    p_food, food = _series(session, "mospi_cpi", "CPI_INDEX", "01")
    p_head, head = _series(session, "mospi_cpi", "CPI_INDEX", "GEN")
    p_rain, rain = _series(session, "demo_rainfall_monthly", "RAINFALL_MM", "TOTAL")
    smap = {
        "CPI_INDEX:01": AlignedSeries("CPI_INDEX:01", p_food, food, _desc("index_points", "index")),
        "CPI_INDEX:GEN": AlignedSeries("CPI_INDEX:GEN", p_head, head, _desc("index_points", "index")),
        "RAINFALL_MM:TOTAL": AlignedSeries("RAINFALL_MM:TOTAL", p_rain, rain, _desc("mm", "rainfall_mm")),
    }
    expert = {("CPI_INDEX:01", "CPI_INDEX:GEN"): "plausible",
              ("RAINFALL_MM:TOTAL", "CPI_INDEX:01"): "plausible"}
    # run_and_persist re-runs discovery; use its result for integration
    result = run_and_persist(session, smap, expert_constraints=expert)
    parent = latest_version(session)
    kv = integrate(session, ontologies, result["artifacts"],
                   parent_version=parent.version if parent else None)
    return {"graph_version": kv.version, "validation": kv.validation,
            "causal_run": result["run_id"], "causal_artifacts": len(result["artifacts"]),
            "rejected": len(result["rejected"]), "diagnostics": result["diagnostics"]}
