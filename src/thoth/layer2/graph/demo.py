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


def _primary_prices_dataset(session) -> str | None:
    from thoth.layer1.catalogue import catalogue
    for c in catalogue(session):
        if c["domain"] == "prices" and "CPI_INDEX" in (c.get("indicators") or []):
            return c["dataset_code"]
    return None


def _series(session, dataset, indicator, category, sector=None):
    rows = series(session, dataset_code=dataset, indicator_code=indicator,
                  geography_code="ALL_INDIA", category_code=category, sector=sector)
    return [r["period_code"] for r in rows], [r["value"] for r in rows]


def build_demo_graph(session: Session) -> dict:
    from thoth.layer1.catalogue import catalogue as _cat
    present = {c["dataset_code"] for c in _cat(session)}
    builder = OntologyBuilder()
    ontologies = []
    for code in sorted(present):
        # Component A: NVIDIA Auto Ontology terms (when its stack is
        # reachable) PLUS deterministic canonical concepts (variables etc.
        # that causal artifacts attach to). AO-only datasets still get the
        # rules artifact so endpoints resolve; provenance records engines.
        try:
            art_auto = builder.build(session, code, engine="auto", fallback="raise")
            builder.publish(session, art_auto)
            ontologies.append(art_auto)
        except Exception:
            pass  # fall through to rules-only below
        art = builder.build(session, code, engine="rules")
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
    primary = _primary_prices_dataset(session)
    smap = {}
    for code in ["GEN"] + divisions:
        periods, values = _series(session, primary, "CPI_INDEX", code, sector="Combined")
        if len(values) >= 12:
            smap[f"CPI_INDEX:{code}"] = AlignedSeries(
                f"CPI_INDEX:{code}", periods, values, _desc("index_points", "index"))
    # complementary weather dataset discovered by indicator, not by code literal
    from thoth.layer1.catalogue import dataset_indicators as _di
    rain_ds = next((c for c in sorted(present)
                    if "RAINFALL_MM" in _di(session, c)), None)
    p_rain, rain = _series(session, rain_ds, "RAINFALL_MM", "TOTAL") if rain_ds else ([], [])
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
