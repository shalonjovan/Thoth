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
    indicator_code: str | None = None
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
    request = parsed.statistical_request
    query_geography = parsed.geography_code
    if request and (
        request.operation == "group_count"
        or (request.operation == "rank" and request.group_by == "geography")
        or (request.operation == "compare"
            and request.filters.get("reference_geography"))
    ):
        query_geography = None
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
    # --- generic dataset+indicator resolution against loaded indicators ---
    # Score every loaded indicator by question-term matches (code parts and
    # indicator names); the best-scoring dataset becomes primary. This is
    # what makes non-CPI datasets (rainfall, future RBI/IMD/AGMARKNET)
    # queryable without code changes. CPI hints from the parser still win
    # when they match a loaded indicator exactly.
    qtext = (parsed.question or "").lower()
    qterms = [w.strip("?.:,") for w in qtext.split() if len(w.strip("?.:,")) > 2]
    _GEO_TERMS = {"india", "indian", "all", "total"}
    def _ind_score(det: dict) -> int:
        toks = [x.lower() for x in det["code"].replace("_", " ").split()] + \
               [x.lower().strip("(),") for x in det.get("name", "").split()]
        s = 0
        for term in qterms:
            if term in _GEO_TERMS:
                continue  # geography words alone must never select a dataset
            if term in det["code"].lower():
                s += 3
            elif any(tok.startswith(term) or term in tok for tok in toks if len(tok) > 2):
                s += 1
        if parsed.indicator_hint and det["code"] == parsed.indicator_hint:
            s += 10
        if parsed.indicator and det["code"] == parsed.indicator:
            s += 10
        return s
    best = None  # (score, dataset_entry, indicator_code)
    for c in catalogue:
        if not _covers(c, query_geography, parsed.period_start):
            continue
        for det in c.get("indicator_details") or []:
            sc = _ind_score(det)
            if best is None or sc > best[0]:
                best = (sc, c, det["code"])
    prices = [c for c in catalogue if c["domain"] == "prices"]
    if best and best[0] >= 3:  # require a substantive (non-geography) match
        primary, plan.indicator_code = best[1], best[2]
    else:
        primary = next((c for c in prices if _covers(c, parsed.geography_code, parsed.period_start)), None) \
            or next(iter(prices), None) or (catalogue[0] if catalogue else None)
        if primary:
            inds = primary.get("indicators") or []
            plan.indicator_code = parsed.indicator if parsed.indicator in inds else \
                next((i for i in inds if "INFLATION" in i), inds[0] if inds else None)
    plan.primary_dataset = primary["dataset_code"] if primary else None
    plan.required_datasets = [plan.primary_dataset] if plan.primary_dataset else []
    if parsed.intent in GRAPH_INTENTS:
        _pref_domain = "weather" if (primary or {}).get("domain") == "prices" else None
        def _comp_key(c):
            # keyword-aware: prefer complementary datasets whose domain/
            # indicators match the question (e.g. rainfall for food questions)
            hay = f"{c['domain']} {c['dataset_code']} " + " ".join(
                d.get("name", "") for d in c.get("indicator_details") or []).lower()
            score = sum(1 for w in ("rain", "weather", "fuel", "oil", "price", "money", "credit", "rate")
                        if w in qtext and w in hay)
            return (not c["official"], 0 if c["domain"] == _pref_domain else 1, -score, c["dataset_code"])
        comp = next((c for c in sorted(catalogue, key=_comp_key)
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
    if getattr(parsed, "wants_absolute_price", False):
        # CPI has no ₹/kg series: report the index level and name the gap.
        inds = (primary or {}).get("indicators") or []
        idx_like = next((i for i in inds if i.endswith("INDEX")), None)
        if idx_like:
            plan.indicator_code = idx_like
        ops = ops + ["report_index_with_absolute_price_gap"]
    plan.operations = ops
    plan.validation_requirements = ["data_validator", "statistical_validator", "claim_validator"]

    # absent-topic guard: if no loaded indicator matches the question and
    # the parser found no CPI hint, abstain-by-plan instead of substituting
    # whatever dataset happens to be primary (e.g. GDP/temperature -> CPI).
    _graph_meta = parsed.intent in ("CAUSAL_ANALYSIS", "EXPLANATION") and any(
        k in qtext for k in ("graph", "evidence", "relationship", "scope", "supported"))
    _hierarchy_operation = bool(
        request and request.operation == "group_count"
    )
    _no_match = (
        (best is None or best[0] == 0)
        and parsed.indicator is None
        and not getattr(parsed, "wants_absolute_price", False)
        and parsed.category_code in (None, "GEN")
        and not any(k in qtext for k in ("cpi", "inflation", "index"))
        and parsed.intent not in ("METHODOLOGY", "AVAILABILITY", "HIERARCHY", "DATA_QUALITY")
        and not _hierarchy_operation
        and not _graph_meta  # questions ABOUT the graph/evidence are answerable from the loaded graph
    )
    if _no_match:
        loaded = ", ".join(sorted({c["dataset_code"] for c in catalogue})) or "none"
        inds = ", ".join(sorted({d["code"] for c in catalogue for d in (c.get("indicator_details") or [])})) or "none"
        plan.missing_datasets.append({
            "dataset": None,
            "reason": (f"no loaded dataset/indicator matches this topic "
                       f"(loaded datasets: {loaded}; indicators: {inds})"),
            "handoff": "no value will be substituted from an unrelated dataset; "
                       "register+ingest the relevant source first (see configs/sources/)"})

    # availability / gap detection against the catalogue (latest view)
    cpi = next((c for c in catalogue if c["dataset_code"] == plan.primary_dataset), None)
    if cpi and parsed.intent not in ("METHODOLOGY", "DATA_QUALITY", "AVAILABILITY") \
            and query_geography is not None:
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
