"""IR Component 2 — Statistical Query Planner (§19.2).

Produces a typed, machine-checkable plan BEFORE any tool runs: required
datasets, operations, whether graph traversal is needed, missing-data
policy (handoff to Layer 1, never silent fabrication)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from thoth.layer3.understanding import ParsedQuery

GRAPH_INTENTS = {"EXPLANATION", "CAUSAL_ANALYSIS"}


class TypedPlan(BaseModel):
    primary_dataset: str | None = None
    complementary_dataset: str | None = None
    complementary_indicator: str | None = None
    intent: str
    indicator: str | None = None
    measurement: str | None = None
    category_code: str | None = None
    geography_code: str
    sector: str = "Combined"
    period_start: str | None = None
    period_end: str | None = None
    comparison_geography: str | None = None
    required_datasets: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
    semantic_traversal_required: bool = False
    missing_datasets: list[dict] = Field(default_factory=list)
    validation_requirements: list[str] = Field(default_factory=list)
    clarification_needed: list[str] = Field(default_factory=list)


def plan_query(parsed: ParsedQuery, catalogue: list[dict]) -> TypedPlan:
    plan = TypedPlan(intent=parsed.intent, indicator=parsed.indicator,
                     measurement=parsed.measurement, category_code=parsed.category_code,
                     geography_code=parsed.geography_code, sector=parsed.sector,
                     period_start=parsed.period_start, period_end=parsed.period_end,
                     comparison_geography=parsed.comparison_geography,
                     clarification_needed=list(parsed.ambiguities))
    # Discovery-driven selection from the live catalogue (no hardcoded codes):
    # primary = best prices-domain dataset covering the geography/period;
    # complementary = any other monthly dataset covering the geography.
    def _covers(c, geo=None, period=None):
        if geo and geo not in (c.get("geographies") or []):
            return False
        if period and c["coverage"].get("period_start"):
            if not (c["coverage"]["period_start"] <= period <= (c["coverage"].get("period_end") or "")):
                return False
        return True
    prices = [c for c in catalogue if c["domain"] == "prices"]
    primary = next((c for c in prices if _covers(c, parsed.geography_code, parsed.period_start)), None) \
        or next(iter(prices), None)
    plan.primary_dataset = primary["dataset_code"] if primary else None
    plan.required_datasets = [plan.primary_dataset] if plan.primary_dataset else []
    if parsed.intent in GRAPH_INTENTS:
        comp = next((c for c in catalogue
                     if c["dataset_code"] != plan.primary_dataset
                     and c["frequency"] == "monthly"
                     and _covers(c, parsed.geography_code, parsed.period_start)), None)
        if comp:
            plan.complementary_dataset = comp["dataset_code"]
            plan.complementary_indicator = (comp.get("indicators") or [None])[0]
            plan.required_datasets.append(comp["dataset_code"])
        plan.semantic_traversal_required = True
    ops = {
        "LOOKUP": ["retrieve_observation", "report_value_with_release_status"],
        "COMPARISON": ["retrieve_observation", "compare_periods", "calculate_change"],
        "TREND": ["retrieve_monthly_observations", "summarise_trend"],
        "EXPLANATION": ["retrieve_monthly_observations", "calculate_change_movement",
                        "retrieve_graph_evidence", "assess_candidate_factors"],
        "CAUSAL_ANALYSIS": ["retrieve_monthly_observations", "calculate_change_movement",
                            "retrieve_graph_evidence", "assess_candidate_factors"],
        "METHODOLOGY": ["explain_measurement_definition"],
        "DATA_QUALITY": ["report_release_statuses"],
        "AVAILABILITY": ["check_catalogue_coverage"],
        "PREDICTION": ["assess_forecast_support"],
    }.get(parsed.intent, ["retrieve_observation"])
    if parsed.measurement == "MOM_CHANGE":
        ops = ["retrieve_monthly_observations", "calculate_mom_change"]
    plan.operations = ops
    plan.validation_requirements = ["data_validator", "statistical_validator", "claim_validator"]

    # availability / gap detection against the catalogue (latest view)
    cpi = next((c for c in catalogue if c["dataset_code"] == plan.primary_dataset), None)
    if cpi and parsed.intent not in ("METHODOLOGY", "DATA_QUALITY", "AVAILABILITY"):
        geos = set(cpi.get("geographies") or [])
        for g in [parsed.geography_code] + ([parsed.comparison_geography] if parsed.comparison_geography else []):
            if g and g not in geos:
                plan.missing_datasets.append({
                    "dataset": plan.primary_dataset, "geography": g,
                    "reason": f"geography {g} not in the loaded CPI catalogue (loaded: {sorted(geos)})",
                    "handoff": "Layer 1 acquisition request recorded; no value will be fabricated."})
        if parsed.period_start and cpi["coverage"].get("period_start"):
            if not (cpi["coverage"]["period_start"] <= parsed.period_start and parsed.period_end <= cpi["coverage"]["period_end"]):
                plan.missing_datasets.append({
                    "dataset": plan.primary_dataset, "period": f"{parsed.period_start}..{parsed.period_end}",
                    "reason": f"period outside loaded coverage {cpi['coverage']['period_start']}..{cpi['coverage']['period_end']}",
                    "handoff": "Layer 1 acquisition request recorded; not released yet or not loaded."})
    return plan
