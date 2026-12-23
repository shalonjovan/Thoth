"""IR orchestration (§19, §22): understand -> plan -> retrieve/calculate ->
graph-reason -> validate claims -> grounded answer (or clarify/abstain).

Every ANSWERED response carries an evidence bundle: observation IDs, release
statuses, calculations, dataset/graph versions and caveats (§19.5)."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from thoth.canonical.models import DatasetRelease
from thoth.canonical.store import latest_observations
from thoth.layer1.catalogue import (
    catalogue, category_hierarchy, dataset_categories, dataset_sectors,
    find_observation, observations_for_slice, period_release_status, series,
)
from thoth.layer2.graph.integrate import latest_version
from thoth.layer2.graph.traverse import edges as graph_edges
from thoth.layer3 import statistics as stats
from thoth.layer3.history import record_question_run
from thoth.layer3.llm import phraser
from thoth.layer3.operations import execute_statistical_request
from thoth.layer3.planning import plan_query
from thoth.layer3.query_normalize import parse_int
from thoth.layer3.trace import TraceRecorder, attach, merge_agent_trace
from thoth.layer3.understanding import parse_question
from thoth.layer3.validation import validate_claims

IND_LABEL = {"CPI_INDEX": "CPI index (2024=100)", "CPI_INFLATION_YOY": "CPI inflation, YoY (%)"}


def _release_info(session: Session) -> dict:
    rows = session.query(DatasetRelease).all()
    return {"releases": [{"source_release_id": r.source_release_id, "status": r.release_status.value,
                          "state": r.state.value} for r in rows]}


def _ctx(session, plan):
    kv = latest_version(session)
    return {"graph_version": kv.version if kv else None,
            "ontology_versions": kv.ontology_version if kv else None,
            "causal_version": kv.causal_version if kv else None,
            "releases": _release_info(session)}


def _obs_bundle(rows, session=None):
    return [{"observation_id": r["observation_id"], "period": r["period_code"],
             "value": r["value"], "unit": r.get("unit", ""),
             "release_status": period_release_status(r["period_code"], session)}
            for r in rows]


def _graph_evidence_for(session, parsed):
    """Edges touching the parsed variable concept, with scope/status (§19.4)."""
    if not parsed.indicator or not parsed.category_code:
        return []
    var = f"cpt:variable:{parsed.indicator}:{parsed.category_code}"
    out = []
    for e in graph_edges(session):
        if e["source"] == var or e["target"] == var:
            if e["relation_type"] in ("PART_OF", "MEASURED_BY", "MEASURED_FOR", "HAS_UNIT", "MEASURED_IN"):
                continue  # structural ontology edges are context, not causal evidence
            out.append(e)
    return out


def _latest_period(session: Session, dataset_code: str, geography_code: str = "ALL_INDIA",
                   sector: str = "Combined", indicator_code: str = "CPI_INDEX",
                   category_code: str | None = None) -> str | None:
    rows = series(session, dataset_code=dataset_code, indicator_code=indicator_code,
                  geography_code=geography_code, category_code=category_code, sector=sector)
    return rows[-1]["period_code"] if rows else None


def _default_category_code(
    session: Session,
    dataset_code: str,
    indicator_code: str,
    geography_code: str,
) -> str | None:
    """Choose a unique loaded aggregate, or a sole loaded category."""
    categories = dataset_categories(
        session, dataset_code, indicator_code, geography_code)
    if len(categories) == 1:
        return categories[0]
    present = set(categories)
    aggregates = [
        node["code"] for node in category_hierarchy(session)
        if node["code"] in present and node["level"] == "aggregate"
    ]
    return aggregates[0] if len(aggregates) == 1 else None


def _resolve_relative_period(session: Session, parsed, dataset_code: str | None,
                             indicator_code: str | None) -> str | None:
    """Resolve a relative period phrase against loaded data for the parsed
    slice. Mutates parsed.period_start/end/code and returns a transparent note,
    or None when no loaded occurrence exists (caller must abstain, never guess)."""
    rp = getattr(parsed, "relative_period", None)
    if not rp or not dataset_code or not indicator_code:
        return None
    cats_present = dataset_categories(session, dataset_code, indicator_code,
                                      parsed.geography_code)
    if parsed.category_code and parsed.category_code in cats_present:
        cat = parsed.category_code
    else:
        cat = _default_category_code(
            session, dataset_code, indicator_code, parsed.geography_code)
    if cats_present and cat is None:
        return None
    sectors_present = dataset_sectors(session, dataset_code, indicator_code,
                                      parsed.geography_code)
    if parsed.sector in sectors_present:
        sec = parsed.sector
    elif sectors_present:
        sec = next((s for s in sectors_present if s), sectors_present[0])
    else:
        sec = parsed.sector
    rows = series(session, dataset_code=dataset_code, indicator_code=indicator_code,
                  geography_code=parsed.geography_code, category_code=cat, sector=sec)
    if not rows and indicator_code == "CPI_INFLATION_YOY":
        rows = series(session, dataset_code=dataset_code, indicator_code="CPI_INDEX",
                      geography_code=parsed.geography_code, category_code=cat, sector=sec)
    periods = sorted({r["period_code"] for r in rows
                      if r.get("period_code") and len(r["period_code"]) == 7})
    if not periods:
        return None
    period_set = set(periods)
    kind, _, arg = rp.partition(":")
    start = end = None
    requested = None
    if kind == "latest":
        n = parse_int(arg) or 1
        n = max(1, n)
        requested = n
        end = periods[-1]
        start = periods[-n] if n <= len(periods) else periods[0]
    elif kind == "month":
        m = parse_int(arg)
        if m is None:
            return None
        matches = [p for p in periods if int(p[5:7]) == m]
        if not matches:
            return None
        start = end = matches[-1]
    elif kind == "months":
        a_str, sep, b_str = arg.partition("-")
        a, b = parse_int(a_str), parse_int(b_str)
        if not sep or a is None or b is None or not (1 <= a <= 12 and 1 <= b <= 12):
            return None
        if a <= b:
            cands = [p for p in periods if a <= int(p[5:7]) <= b]
            if not cands:
                return None
            year = int(cands[-1][:4])
            window = [p for p in cands if p.startswith(f"{year}-")]
            exact_start, exact_end = f"{year}-{a:02d}", f"{year}-{b:02d}"
            if exact_start in period_set and exact_end in period_set:
                start, end = exact_start, exact_end
            else:
                # Only claim the months actually loaded in that window.
                start, end = min(window), max(window)
        else:
            end_matches = [p for p in periods if int(p[5:7]) == b]
            if not end_matches:
                return None
            end_candidate = end_matches[-1]
            end_year = int(end_candidate[:4])
            start_candidate = f"{end_year - 1}-{a:02d}"
            if start_candidate not in period_set:
                start_matches = [p for p in periods if int(p[5:7]) == a]
                if not start_matches:
                    return None
                start_candidate = start_matches[-1]
                end_year = int(start_candidate[:4]) + 1
                end_candidate = f"{end_year}-{b:02d}"
                if end_candidate not in period_set:
                    return None
            start, end = start_candidate, end_candidate
    elif kind == "quarter":
        a_str, sep, b_str = arg.partition("-")
        qa = parse_int(a_str)
        qb = parse_int(b_str) if sep else qa
        if qa is None or qb is None or not (1 <= qa <= 4 and 1 <= qb <= 4) or qb < qa:
            return None
        lo, hi = (qa - 1) * 3 + 1, qb * 3
        cands = [p for p in periods if lo <= int(p[5:7]) <= hi]
        if not cands:
            return None
        year = int(cands[-1][:4])
        window = [p for p in cands if p.startswith(f"{year}-")]
        exact_start, exact_end = f"{year}-{lo:02d}", f"{year}-{hi:02d}"
        if exact_start in period_set and exact_end in period_set:
            start, end = exact_start, exact_end
        else:
            start, end = min(window), max(window)
    elif kind == "ytd":
        year = periods[-1][:4]
        window = [p for p in periods if p.startswith(f"{year}-")]
        if not window:
            return None
        start, end = min(window), max(window)
    elif kind == "prev-year":
        year = int(periods[-1][:4]) - 1
        window = [p for p in periods if p.startswith(f"{year}-")]
        if not window:
            return None
        start, end = min(window), max(window)
    else:
        return None
    if not start or not end:
        return None
    parsed.period_start, parsed.period_end = start, end
    parsed.period_code = end
    if start != end and parsed.intent == "LOOKUP":
        parsed.intent = "TREND"
    if start == end:
        return (f"Relative period resolved against the latest loaded data for this "
                f"selection: {start} (latest loaded occurrence).")
    if kind == "latest" and requested and requested > len(periods):
        return (f"Relative period resolved against the latest loaded data for this "
                f"selection: requested last {requested} months, only {len(periods)} "
                f"loaded, showing {start} to {end}.")
    return (f"Relative period resolved against the latest loaded data for this "
            f"selection: {start} to {end}.")


def _resolve_category(session: Session, question: str, parsed) -> str | None:
    """Resolve category references against the currently loaded hierarchy."""
    loaded_codes = {node["code"] for node in category_hierarchy(session)}
    if (
        parsed.category_code
        and parsed.category_code != "GEN"
        and parsed.category_code in loaded_codes
    ):
        return parsed.category_code
    codes = _resolve_category_codes(session, question, parsed)
    if codes:
        node = next(
            (item for item in category_hierarchy(session) if item["code"] == codes[0]),
            None,
        )
        if node:
            parsed.category_name = node["name"]
        return codes[0]
    return parsed.category_code


def _resolve_category_codes(session: Session, question: str, parsed) -> list[str]:
    """Resolve names and common semantic synonyms to loaded catalogue nodes.

    Synonyms point to classification names, never to fixed category codes. The
    selected codes are read from the active catalogue, and a selected ancestor
    suppresses its descendants so a broad phrase does not double-count them.
    """
    nodes = category_hierarchy(session)
    by_code = {node["code"]: node for node in nodes}
    query = question.lower()
    found: list[tuple[int, str]] = []

    for code in list(parsed.category_codes or []):
        if code in by_code:
            found.append((-1, code))
    if parsed.category_code in by_code:
        found.append((-1, parsed.category_code))

    for node in nodes:
        name = (node.get("name") or "").lower()
        if (
            len(name) >= 3
            and name != "cpi (general)"
            and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", query)
        ):
            found.append((query.index(name), node["code"]))

    aliases = {
        r"\b(?:headline|general)\b": "cpi (general)",
        r"\bfood\b": "food and beverages",
        r"\b(?:paan|tobacco)\b": "paan, tobacco and intoxicants",
        r"\b(?:clothing|footwear)\b": "clothing and footwear",
        r"\bhousing\b": "housing, water, electricity, gas and other fuels",
        r"\bfurnishings\b|\bhousehold equipment\b": "furnishings, household equipment and routine household maintenance",
        r"\bhealth\b": "health",
        r"\btransport\b": "transport",
        r"\binformation and communication\b": "information and communication",
        r"\brecreation\b": "recreation, sport and culture",
        r"\beducation\b": "education services",
        r"\brestaurants?\b|\bhotels?\b": "restaurants and accommodation services",
        r"\bpersonal care\b": "personal care, social protection and miscellaneous goods and services",
        r"\b(?:eating|dining)\s+out\b": "restaurants and accommodation services",
        r"\bveggies?\b": "vegetables, tubers, plantains, cooking bananas and pulses",
        r"\bvegetables?\b": "vegetables, tubers, plantains, cooking bananas and pulses",
        r"\bpulses?\b": "pulses",
        r"\bspices?\b": "spices, culinary herbs and seeds",
        r"\bfuels?(?:\s+and\s+light)?\b": "electricity, gas and other fuels",
        r"\bpetrol\b|\bdiesel\b": "electricity, gas and other fuels",
        r"\blpg\b": "electricity, gas and other fuels",
    }
    for pattern, target in aliases.items():
        match = re.search(pattern, query)
        if not match:
            continue
        candidates = [
            node for node in nodes
            if (node.get("name") or "").lower() == target
        ]
        if not candidates:
            candidates = [
                node for node in nodes
                if target in (node.get("name") or "").lower()
            ]
        if candidates:
            candidates.sort(key=lambda node: len(node.get("name") or ""))
            found.append((match.start(), candidates[0]["code"]))

    ordered_codes = []
    for _, code in sorted(found, key=lambda item: item[0]):
        if code not in ordered_codes:
            ordered_codes.append(code)

    selected = set(ordered_codes)
    result = []
    for code in ordered_codes:
        parent = by_code.get(code)
        visited = set()
        has_selected_ancestor = False
        while parent and parent.get("parent_code") and parent["code"] not in visited:
            visited.add(parent["code"])
            parent = by_code.get(parent["parent_code"])
            if parent and parent["code"] in selected:
                has_selected_ancestor = True
                break
        if not has_selected_ancestor:
            result.append(code)
    return result


def _human_geo(code: str) -> str:
    return (code or "").replace("_", " ").title()


def _weighted_analysis_answer(session: Session, parsed, ds_code: str):
    """Calculate weighted measures from loaded CPI indices and validated weights.

    Returns (answer, computed_numbers, bundle_extra) or None. Every stated
    derived number is returned in computed_numbers for claim validation.
    """
    analysis = parsed.analysis

    def obs_dict_row(obs, pcode: str, sector: str | None = None) -> dict:
        return {"observation_id": obs.observation_id, "period": pcode,
                "value": obs.value_numeric, "unit": obs.unit_code,
                "release_status": period_release_status(pcode, session),
                "category_code": obs.category_code, "sector": sector}

    if analysis in stats.WEIGHTED_ANALYSES:
        if parsed.geography_code != "ALL_INDIA":
            geo_name = _human_geo(parsed.geography_code)
            return {
                "status": "ABSTAIN",
                "answer": (
                    f"I cannot calculate a weighted core or contribution measure for {geo_name}: "
                    "the official MoSPI CPI 2024 division weights in Annexure 5.3a cover All India "
                    "only, and no verified state-level weights are loaded. I will not approximate "
                    "or invent weights for this geography. Weighted core/contribution measures "
                    "are available for All India only."
                ),
                "evidence_bundle": {
                    "reason": "weights_scope_mismatch",
                    "requested_geography": parsed.geography_code,
                    "weights_geography": "ALL_INDIA",
                    "weights_scope": "All India",
                    "analysis": analysis,
                    "claim_validation": {"valid": True, "issues": []},
                },
            }
        try:
            weights_data = stats.load_official_division_weights()
        except stats.WeightValidationError as exc:
            return {
                "status": "ABSTAIN",
                "answer": (
                    "I cannot calculate a weighted measure because the official CPI 2024 "
                    f"division weights failed validation ({exc}). I will not fall back to "
                    "unverified or repeated weights."
                ),
                "evidence_bundle": {
                    "reason": "weights_invalid",
                    "analysis": analysis,
                    "claim_validation": {"valid": True, "issues": []},
                },
            }
        weights_prov = stats.weight_provenance(weights_data)
        sector = parsed.sector

        def _prior_year_code(period_code: str | None) -> str | None:
            if not period_code or len(period_code) != 7 or period_code[4] != "-":
                return None
            try:
                year, month = int(period_code[:4]), int(period_code[5:7])
            except ValueError:
                return None
            if not 1 <= month <= 12:
                return None
            return f"{year - 1:04d}-{month:02d}"

        def _month_period_label(period_code: str) -> str:
            months = ("January", "February", "March", "April", "May", "June",
                      "July", "August", "September", "October", "November", "December")
            try:
                return f"{months[int(period_code[5:7]) - 1]} {period_code[:4]}"
            except (ValueError, IndexError):
                return period_code

        def _indices_for(period_code: str):
            values: dict[str, float] = {}
            rows: list[dict] = []
            missing: list[str] = []
            for code in stats.REQUIRED_DIVISION_CODES:
                obs = find_observation(
                    session, dataset_code=ds_code, indicator_code="CPI_INDEX",
                    geography_code=parsed.geography_code, period_code=period_code,
                    category_code=code, sector=sector)
                if obs is None or obs.value_numeric is None:
                    missing.append(code)
                    continue
                values[code] = float(obs.value_numeric)
                row = obs_dict_row(obs, period_code, sector)
                row["indicator"] = "CPI_INDEX"
                rows.append(row)
            return values, rows, missing

        def _headline_for(period_code: str):
            obs = find_observation(
                session, dataset_code=ds_code, indicator_code="CPI_INFLATION_YOY",
                geography_code=parsed.geography_code, period_code=period_code,
                category_code="GEN", sector=sector)
            if obs is None or obs.value_numeric is None:
                return None, None
            row = obs_dict_row(obs, period_code, sector)
            row["indicator"] = "CPI_INFLATION_YOY"
            return float(obs.value_numeric), row

        def _missing_abstain(periods: list[str], missing: dict[str, list[str]]):
            parts = "; ".join(
                f"{p}: missing division indices {', '.join(codes)}"
                for p, codes in missing.items() if codes)
            return {
                "status": "ABSTAIN",
                "answer": (
                    "I cannot calculate the weighted measure because required division "
                    f"CPI index observations are absent from the loaded data ({parts}). "
                    "I will not substitute partial observations or estimate missing values."
                ),
                "evidence_bundle": {
                    "reason": "weighted_input_missing",
                    "analysis": analysis,
                    "missing": {p: codes for p, codes in missing.items() if codes},
                    "weights_scope": "All India (Annexure 5.3a)",
                    "claim_validation": {"valid": True, "issues": []},
                },
            }

        def _provenance_sentence() -> str:
            return (
                f"Provenance: {weights_prov['publisher']}; {weights_prov['publication']}; "
                f"source URL {weights_prov['source_url']}; licence: "
                f"{weights_prov['licence']}."
            )

        if analysis == "core_inflation":
            current_p = parsed.period_code or parsed.period_start or parsed.period_end
            prior_p = _prior_year_code(current_p)
            if not current_p or not prior_p:
                return {
                    "status": "ABSTAIN",
                    "answer": (
                        "I need a specific month to calculate the weighted analytical core "
                        "measure; no period was resolved from the question."
                    ),
                    "evidence_bundle": {
                        "reason": "period_missing",
                        "analysis": analysis,
                        "claim_validation": {"valid": True, "issues": []},
                    },
                }
            cur_idx, cur_rows, cur_missing = _indices_for(current_p)
            pri_idx, pri_rows, pri_missing = _indices_for(prior_p)
            missing = {current_p: cur_missing, prior_p: pri_missing}
            if cur_missing or pri_missing:
                return _missing_abstain([current_p, prior_p], missing)
            published, headline_row = _headline_for(current_p)
            result = stats.weighted_core_inflation(
                cur_idx, pri_idx, weights_data, sector=sector,
                published_headline=published)
            observations = cur_rows + pri_rows
            if headline_row is not None:
                observations.append(headline_row)
            computed = [
                result["rate_pct"], result["included_weight_pct"],
                result["excluded_weight_pct"],
                result["weighted_index_current"], result["weighted_index_prior"],
            ]
            rec = result.get("reconciliation")
            if rec:
                computed.extend([
                    rec["component_sum_pp"], rec["calculated_headline_pp"],
                    rec["published_headline_pp"], rec["absolute_gap_pp"],
                    rec["tolerance_pp"], rec["component_gap_pp"],
                ])
            excluded_desc = "; ".join(
                f"{code} ({(weights_data.get('divisions', {}).get(code) or {}).get('name', code)})"
                for code in result["excluded_codes"])
            headline_check = ""
            if rec:
                headline_check = (
                    f" Headline reconciliation check: weighted full-index headline "
                    f"{rec['calculated_headline_pp']:.2f}% vs published headline "
                    f"{rec['published_headline_pp']:.2f}% (reconciliation "
                    f"{'passed' if rec['passed'] else 'FAILED'} within the documented "
                    "rounding tolerance)."
                )
            text = (
                f"Weighted analytical core inflation measure for All India, {sector} sector, "
                f"{current_p}: {result['rate_pct']:.2f}%. Calculation: official CPI 2024 "
                f"division weights from {weights_prov['annexure']} (weight reference period "
                f"{weights_data['weight_reference_period']}; base {weights_prov['base_year']}=100) "
                f"applied to CPI division indices excluding {excluded_desc} "
                f"(excluded weight {result['excluded_weight_pct']:.2f}%, included weight "
                f"{result['included_weight_pct']:.2f}%). This is a weighted analytical measure, "
                "not the official MoSPI core inflation series: MoSPI does not publish an official "
                "core inflation series, and excluding division 04 removes housing, water and "
                "electricity as well as fuel/gas. "
                f"{headline_check} {_provenance_sentence()}"
            )
            return text, computed, {
                "observations": observations,
                "weights_loaded": True,
                "weighted_core": result,
                "reconciliation": rec,
                "weight_provenance": weights_prov,
                "weights_scope": "All India (Annexure 5.3a)",
                "calculations": [
                    "weighted index = Σ(w_i × I_i) / Σ(w_i) over included divisions",
                    "weighted core YoY = (included weighted index_t / included weighted index_t−12 − 1) × 100",
                    "reconcile full weighted-index headline against published headline within documented rounding tolerance",
                ],
            }

        if analysis == "contribution_to_inflation":
            current_p = parsed.period_code or parsed.period_end or parsed.period_start
            prior_p = _prior_year_code(current_p)
            if not current_p or not prior_p:
                return {
                    "status": "ABSTAIN",
                    "answer": (
                        "I need a specific month to calculate weighted division contributions "
                        "to headline inflation; no period was resolved from the question."
                    ),
                    "evidence_bundle": {
                        "reason": "period_missing",
                        "analysis": analysis,
                        "claim_validation": {"valid": True, "issues": []},
                    },
                }
            cur_idx, cur_rows, cur_missing = _indices_for(current_p)
            pri_idx, pri_rows, pri_missing = _indices_for(prior_p)
            missing = {current_p: cur_missing, prior_p: pri_missing}
            if cur_missing or pri_missing:
                return _missing_abstain([current_p, prior_p], missing)
            published, headline_row = _headline_for(current_p)
            result = stats.contributions_to_inflation(
                cur_idx, pri_idx, weights_data, sector=sector,
                published_headline=published)
            observations = cur_rows + pri_rows
            if headline_row is not None:
                observations.append(headline_row)
            head = result["headline"]
            computed = [float(row["contribution_pp"]) for row in result["ranked"]]
            computed.extend([
                head["calculated_yoy_inflation_pct"],
                head["weighted_index_current"], head["weighted_index_prior"],
                head["weight_denominator"],
            ])
            if head.get("published_yoy_inflation_pct") is not None:
                computed.append(head["published_yoy_inflation_pct"])
            rec = result.get("reconciliation")
            if rec:
                computed.extend([
                    rec["component_sum_pp"], rec["calculated_headline_pp"],
                    rec["published_headline_pp"], rec["absolute_gap_pp"],
                    rec["tolerance_pp"], rec["component_gap_pp"],
                ])
            top_rows = result["ranked"][:4]
            body = "; ".join(
                f"{row['name']} ({row['code']}): {row['contribution_pp']:.2f} percentage points"
                for row in top_rows)
            rec_txt = ""
            if rec:
                rec_txt = (
                    f" Weighted full-index headline: {head['calculated_yoy_inflation_pct']:.2f}% "
                    f"vs published headline {head['published_yoy_inflation_pct']:.2f}% "
                    f"(reconciliation {'passed' if rec['passed'] else 'FAILED'} within the "
                    "documented rounding tolerance; component sum "
                    f"{rec['component_sum_pp']:.2f} percentage points)."
                )
            text = (
                f"Contributions to headline CPI inflation (YoY) in {current_p}, All India, "
                f"{sector} sector: {body} (largest 4 of {len(result['ranked'])} divisions; "
                f"all are in the evidence bundle).{rec_txt} These are contributions to inflation "
                "in percentage points of headline YoY inflation, not contribution to change in "
                "inflation; this is an accounting decomposition, not a causal claim. "
                f"Official CPI 2024 division weights: {weights_prov['annexure']} "
                f"(weight reference period {weights_data['weight_reference_period']}; base "
                f"{weights_prov['base_year']}=100). {_provenance_sentence()}"
            )
            return text, computed, {
                "observations": observations,
                "weights_loaded": True,
                "weighted_contributions": result,
                "reconciliation": rec,
                "weight_provenance": weights_prov,
                "weights_scope": "All India (Annexure 5.3a)",
                "calculations": [
                    "contribution_i = (w_i / Σw) × (I_i,t − I_i,t−12) / I_agg,t−12 × 100",
                    "Σ contribution_i = weighted-index headline YoY inflation",
                    "reconcile component sum and weighted-index headline to published headline within documented rounding tolerance",
                ],
            }

        if analysis == "contribution_to_change_in_inflation":
            current_p = parsed.period_end or parsed.period_code
            previous_p = parsed.period_start
            if not current_p or not previous_p or current_p == previous_p:
                return {
                    "status": "ABSTAIN",
                    "answer": (
                        "I need two distinct months to calculate contributions to the change "
                        "in inflation; one month alone does not define a change."
                    ),
                    "evidence_bundle": {
                        "reason": "comparison_period_missing",
                        "analysis": analysis,
                        "claim_validation": {"valid": True, "issues": []},
                    },
                }
            current_prior_p = _prior_year_code(current_p)
            previous_prior_p = _prior_year_code(previous_p)
            if not current_prior_p or not previous_prior_p:
                return {
                    "status": "ABSTAIN",
                    "answer": (
                        "I cannot resolve the year-ago comparison months for the requested "
                        "change in inflation; no values will be guessed."
                    ),
                    "evidence_bundle": {
                        "reason": "comparison_period_missing",
                        "analysis": analysis,
                        "claim_validation": {"valid": True, "issues": []},
                    },
                }
            cur_idx, cur_rows, cur_missing = _indices_for(current_p)
            prev_idx, prev_rows, prev_missing = _indices_for(previous_p)
            cur_pri_idx, cur_pri_rows, cur_pri_missing = _indices_for(current_prior_p)
            prev_pri_idx, prev_pri_rows, prev_pri_missing = _indices_for(previous_prior_p)
            missing = {
                current_p: cur_missing, previous_p: prev_missing,
                current_prior_p: cur_pri_missing, previous_prior_p: prev_pri_missing,
            }
            if any(missing.values()):
                return _missing_abstain(
                    [current_p, previous_p, current_prior_p, previous_prior_p], missing)
            published_cur, headline_cur_row = _headline_for(current_p)
            published_prev, headline_prev_row = _headline_for(previous_p)
            if published_cur is None or published_prev is None:
                pub_cur_for_calc = pub_prev_for_calc = None
            else:
                pub_cur_for_calc, pub_prev_for_calc = published_cur, published_prev
            result = stats.contributions_to_change_in_inflation(
                cur_idx, prev_idx, cur_pri_idx, prev_pri_idx, weights_data,
                sector=sector, published_headline=pub_cur_for_calc,
                published_previous_headline=pub_prev_for_calc)
            observations = cur_rows + prev_rows + cur_pri_rows + prev_pri_rows
            for row in (headline_cur_row, headline_prev_row):
                if row is not None:
                    observations.append(row)
            head = result["headline"]
            computed = [float(row["change_pp"]) for row in result["ranked"]]
            for key in ("current_yoy_inflation_pct", "previous_yoy_inflation_pct",
                        "calculated_change_pp", "current_weighted_index",
                        "current_prior_year_weighted_index", "previous_weighted_index",
                        "previous_prior_year_weighted_index", "weight_denominator"):
                computed.append(head[key])
            for key in ("published_current_yoy_inflation_pct",
                        "published_previous_yoy_inflation_pct", "published_change_pp"):
                if head.get(key) is not None:
                    computed.append(head[key])
            rec = result.get("reconciliation")
            if rec:
                computed.extend([
                    rec["component_sum_pp"], rec["calculated_headline_pp"],
                    rec["published_headline_pp"], rec["absolute_gap_pp"],
                    rec["tolerance_pp"], rec["component_gap_pp"],
                ])
            top_rows = result["ranked"][:3]
            bottom = result["ranked"][-1]
            positives = "; ".join(
                f"{row['name']} ({row['code']}): {row['change_pp']:+.2f} percentage points"
                for row in top_rows)
            negative = ""
            if bottom["code"] not in {row["code"] for row in top_rows} \
                    and bottom["change_pp"] < 0:
                negative = (
                    f" Largest negative change: {bottom['name']} ({bottom['code']}): "
                    f"{bottom['change_pp']:+.2f} percentage points."
                )
            rec_txt = ""
            if rec:
                rec_txt = (
                    f" Calculated change in headline inflation = {head['calculated_change_pp']:.2f} "
                    f"percentage points (calculated {head['previous_yoy_inflation_pct']:.2f}% in "
                    f"{_month_period_label(previous_p)} to {head['current_yoy_inflation_pct']:.2f}% "
                    f"in {_month_period_label(current_p)}); published change = "
                    f"{head['published_change_pp']:.2f} percentage points (published headline "
                    f"{head['published_previous_yoy_inflation_pct']:.2f}% in "
                    f"{_month_period_label(previous_p)} to "
                    f"{head['published_current_yoy_inflation_pct']:.2f}% in "
                    f"{_month_period_label(current_p)}; reconciliation "
                    f"{'passed' if rec['passed'] else 'FAILED'} within the documented rounding "
                    "tolerance)."
                )
            text = (
                f"Contributions to the change in inflation between "
                f"{_month_period_label(previous_p)} and {_month_period_label(current_p)}, "
                f"All India, {sector} sector. Largest positive changes: {positives}.{negative}"
                f"{rec_txt} This is contribution to the change in inflation, not the level "
                "contribution to headline inflation, and not a causal claim. "
                f"Official CPI 2024 division weights: {weights_prov['annexure']} "
                f"(weight reference period {weights_data['weight_reference_period']}; base "
                f"{weights_prov['base_year']}=100). {_provenance_sentence()}"
            )
            return text, computed, {
                "observations": observations,
                "weights_loaded": True,
                "weighted_contributions": result,
                "reconciliation": rec,
                "weight_provenance": weights_prov,
                "weights_scope": "All India (Annexure 5.3a)",
                "calculations": [
                    "contribution_i,t = (w_i / Σw) × (I_i,t − I_i,t−12) / I_agg,t−12 × 100",
                    "change_i = contribution_i,current − contribution_i,previous",
                    "Σ change_i = calculated change in weighted-index headline YoY inflation",
                    "reconcile component changes to published change in headline inflation within documented rounding tolerance",
                ],
            }

    return None


def _external_attempt_run(session, parsed, context, topic: str, reason: str,
                          unit_kind: str = "money") -> dict | None:
    """Run (or fetch from cache) an external acquisition; returns the raw
    service result dict, or None when acquisition is not allowed."""
    context = context or {}
    if context.get("acquire_external") is False:
        return None
    from thoth.layer1.external import AcquisitionTrigger, ExternalAcquisitionService, make_extractor
    svc = ExternalAcquisitionService(
        session, http_get=context.get("_external_http_get"),
        extractor=make_extractor(prefer=context.get("_external_extractor"),
                                 jev_post=context.get("_jev_post")))
    trigger = AcquisitionTrigger(
        topic=topic, geography=parsed.geography_code,
        period=parsed.period_code or parsed.period_start, unit_kind=unit_kind,
        keywords=[w for w in topic.lower().split() if len(w) > 3],
        reason=reason, indicator_code="EXTERNAL_" + unit_kind.upper())
    if not context.get("_external_http_get"):
        cached = svc.latest_estimate(topic, parsed.geography_code,
                                     parsed.period_code or parsed.period_start)
        if cached:
            return {"estimate": cached, "run_id": cached["run_id"],
                    "dataset_code": cached["dataset_code"], "candidates": [], "cached": True}
    return svc.run(trigger)


def _external_paragraph(res: dict, parsed, topic: str) -> str:
    # display topic without trailing "in <month/year/place>" clause (period is stated separately)
    topic = topic.split(" in ")[0].strip() or topic
    est = res["estimate"]
    value, score = est["value"], est["credibility"]
    unit = est.get("unit") or ""
    return (f"External corroborated estimate (not official data): {topic} is about "
            f"{value:.2f} {unit} for {parsed.geography_code.replace('_', ' ').title()}"
            f"{f' in {parsed.period_code or parsed.period_start}' if (parsed.period_code or parsed.period_start) else ''}, based on "
            f"{len(est['domains'])} independent sources agreeing with each other "
            f"(credibility {score:.2f} out of 1.00 — lower than official statistics, "
            f"which are always preferred when available). Sources: {', '.join(est['domains'])}. "
            f"This estimate is kept separate from official MoSPI data.")


def _external_attempt_sentence(res: dict, topic: str) -> str:
    """Transparent note when acquisition ran but nothing corroborated."""
    clusters = res.get("clusters") or []
    best = clusters[0] if clusters else None
    detail = ""
    if best:
        detail = (f" the closest cluster was about {best['estimate']:.2f} "
                  f"from {len(best.get('domains') or [])} source(s) "
                  f"(credibility {best.get('score', 0):.2f})")
    return (f"External web check: I searched for {topic} prices and found "
            f"{len(res.get('candidates') or [])} candidate value(s), but they did not "
            f"corroborate across at least 3 independent sources{detail}, so I am not "
            f"quoting an external price. (Run status: {res.get('status')}"
            f"{', extractor fell back after Jev error: ' + str(res.get('extractor_error')) if res.get('extractor_error') else ''}.)")

def _external_amend(session, parsed, context, topic: str, reason: str,
                    unit_kind: str = "money", base: dict | None = None,
                    force: bool = False):
    """Run the Layer-1 external acquisition trigger (only when the caller
    opted in via context acquire_external). Returns an ANSWERED_EXTERNAL
    result dict if a corroborated estimate was found, else None (caller
    keeps its abstention). External data is never presented as official."""
    context = context or {}
    if context.get("acquire_external") is False:
        return None  # explicit opt-out always wins, even for forced price triggers
    if not force and not context.get("acquire_external"):
        return None
    res = _external_attempt_run(session, parsed, context, topic, reason, unit_kind)
    if res is None:
        return None
    est = res.get("estimate")
    if not est:
        return None
    answer = _external_paragraph(res, parsed, topic)
    computed = [est["value"], est["credibility"], 1.0]
    vals = validate_claims(answer, [], computed)
    out = dict(base or {})
    out.update({
        "status": "ANSWERED_EXTERNAL", "answer": answer,
        "evidence_bundle": {**(out.get("evidence_bundle") or {}),
                            "external_estimate": {**est, "run_id": res["run_id"],
                                                  "dataset_code": res["dataset_code"],
                                                  "candidates": res["candidates"]},
                            "acquisition_trigger": {"topic": topic, "reason": reason,
                                                    "external_run_id": res["run_id"]},
                            "claim_validation": vals}})
    return out


def _deterministic_core(session: Session, question: str, context: dict | None = None,
                        parsed_override=None) -> dict:
    """Run the deterministic core with a side-channel trace attached.

    The trace is collected by the implementation and never changes a value
    or a control-flow decision; it only records what already happened."""
    tr = TraceRecorder()
    result = _deterministic_core_impl(session, question, context,
                                      parsed_override=parsed_override, tr=tr)
    try:
        bundle = result.get("evidence_bundle") or {}
        cv = bundle.get("claim_validation")
        if isinstance(cv, dict):
            tr.add("validation", "claim_validation", "Claim validation",
                   status="ok" if cv.get("valid") else "warn",
                   detail={"valid": cv.get("valid") or False,
                           "issues": cv.get("issues") or []})
        status = result.get("status")
        tr.add("validation", "terminal", f"Answer status: {status}",
               status="ok" if status in ("ANSWERED", "ANSWERED_EXTERNAL") else "warn",
               detail={"status": status})
    except Exception:
        pass
    return attach(result, tr)


def _deterministic_core_impl(session: Session, question: str, context: dict | None = None,
                             parsed_override=None, tr: TraceRecorder | None = None) -> dict:
    """Deterministic core: parse (or accept agent override) -> plan ->
    retrieve -> calculate -> reason -> validate -> templated answer."""
    tr = tr or TraceRecorder()
    tr.add("layer3", "question", "Question received", detail={"question": question})
    parsed = parsed_override or parse_question(question, context)
    resolved_category_codes = _resolve_category_codes(session, question, parsed)
    if resolved_category_codes:
        parsed.category_codes = resolved_category_codes
    parsed.category_code = _resolve_category(session, question, parsed)
    explicit_category_match = parsed.category_code is not None
    request = parsed.statistical_request
    if request:
        group_dimensions = (
            request.group_by if isinstance(request.group_by, list)
            else [request.group_by] if request.group_by else []
        )
        if request.operation == "series" and len(parsed.category_codes) > 1:
            if "category" not in group_dimensions:
                group_dimensions.insert(
                    len(group_dimensions) - 1 if group_dimensions else 0,
                    "category",
                )
                request.group_by = group_dimensions
        if (
            "category" in group_dimensions
            and len(parsed.category_codes) > 1
        ):
            request.filters.pop("category_code", None)
            request.filters["category_codes"] = list(parsed.category_codes)
        elif request.operation == "threshold":
            request.filters.pop("category_code", None)
            if parsed.category_code:
                request.filters["category_parent"] = parsed.category_code
        elif (
            request.operation != "group_count"
            and "category" not in group_dimensions
            and parsed.category_code
        ):
            request.filters.setdefault("category_code", parsed.category_code)
    cat = catalogue(session)
    plan = plan_query(parsed, cat)
    relative_note = ""
    relative_error = None
    if getattr(parsed, "relative_period", None):
        resolved_note = _resolve_relative_period(
            session, parsed, plan.primary_dataset, plan.indicator_code or parsed.indicator)
        if resolved_note is None:
            relative_error = (
                f"relative period '{parsed.relative_period}' has no loaded occurrence "
                "for the selected slice; no value will be guessed")
        else:
            relative_note = resolved_note
            plan = plan_query(parsed, cat)
    tr.add("layer3", "understood", "Question understood",
           detail={"intent": parsed.intent, "measurement": parsed.measurement,
                   "indicator": parsed.indicator, "geography": parsed.geography_code,
                   "category": parsed.category_code, "sector": parsed.sector,
                   "period_start": parsed.period_start, "period_end": parsed.period_end,
                   "relative_period": getattr(parsed, "relative_period", None),
                   "ambiguities": getattr(parsed, "ambiguities", [])},
           refs={"geography": parsed.geography_code, "category": parsed.category_code})
    tr.add("layer3", "plan", "Plan constructed",
           detail={"intent": plan.intent, "primary_dataset": plan.primary_dataset,
                   "indicator": plan.indicator_code, "operations": plan.operations,
                   "semantic_traversal_required": plan.semantic_traversal_required,
                   "missing_datasets": plan.missing_datasets,
                   "clarification_needed": plan.clarification_needed},
           refs={"dataset": plan.primary_dataset, "indicator": plan.indicator_code})
    DS = plan.primary_dataset or "mospi_cpi"  # fallback only when catalogue is empty
    base = {"question": question, "parsed_query": parsed.model_dump(),
            "plan": plan.model_dump(), "evidence_bundle": {"context": _ctx(session, plan)}}
    if relative_error:
        return {**base, "status": "ABSTAIN",
                "answer": f"I cannot answer from the loaded data: {relative_error}.",
                "evidence_bundle": {**base["evidence_bundle"],
                                    "reason": "relative_period_unresolved"}}

    # 1) methodology needs no data
    if plan.intent == "METHODOLOGY" and not parsed.analysis:
        text = ("CPI inflation (YoY) = 100 × (index_t / index_{t−12} − 1), using the CPI "
                "index with base 2024=100. The published inflation figure is the year-on-year "
                "rate; month-on-month change is the difference between consecutive index values. "
                f"Source: MoSPI eSankhyiki CPI (base 2024=100).")
        vals = validate_claims(text, [], [])
        return {**base, "status": "ANSWERED", "answer": text,
                "evidence_bundle": {**base["evidence_bundle"], "method": text,
                                    "claim_validation": vals}}

    # 2) clarification before any retrieval
    if plan.clarification_needed:
        return {**base, "status": "CLARIFY",
                "answer": "I need one clarification before answering: " + "; ".join(plan.clarification_needed) +
                          ". Please specify, or I can proceed with year-on-year inflation if you confirm.",
                "evidence_bundle": {**base["evidence_bundle"], "clarifications": plan.clarification_needed}}

    # 3) missing data -> abstain with handoff (never fabricate)
    if plan.missing_datasets:
        reasons = "; ".join(m["reason"] for m in plan.missing_datasets)
        _topic = parsed.indicator_hint or question
        _trig = {"topic": _topic, "reason": reasons,
                 "endpoint": "POST /acquire, or ask again with acquire_external=true"}
        _ext = _external_amend(session, parsed, context, _topic,
                               f"IR missing data: {reasons}", base=base)
        if _ext is not None:
            return _ext
        return {**base, "status": "ABSTAIN",
                "answer": f"I cannot answer from the loaded data: {reasons}. "
                          "A Layer 1 acquisition request has been recorded in the plan; "
                          "I will not guess a value.",
                "evidence_bundle": {**base["evidence_bundle"], "missing_datasets": plan.missing_datasets,
                                    "acquisition_trigger": _trig}}

    # --- generic per-dataset resolution (indicator/category/sector) ---
    # The planner already picked dataset+indicator from the loaded
    # catalogue; here category/sector are validated against what the
    # dataset actually contains, so non-CPI datasets (no sectors, TOTAL
    # category, ...) work without CPI-shaped assumptions.
    geo = parsed.geography_code
    ds_entry = next((c for c in cat if c["dataset_code"] == DS), {})
    ds_indicators = set(ds_entry.get("indicators") or [])
    ind = plan.indicator_code or parsed.indicator or next(
        (i for i in sorted(ds_indicators) if "INFLATION" in i),
        sorted(ds_indicators)[0] if ds_indicators else "CPI_INFLATION_YOY")
    label = IND_LABEL.get(ind, (next((d["name"] for d in ds_entry.get("indicator_details") or []
                                      if d["code"] == ind), ind)))
    cats_present = dataset_categories(session, DS, ind, geo)
    generic_statistical_request = (
        parsed.statistical_request
        and parsed.statistical_request.operation != "weighted"
    )
    requested_category = (
        parsed.statistical_request.filters.get("category_code")
        if generic_statistical_request else None
    )
    if requested_category and requested_category in cats_present:
        cat_code = requested_category
    elif generic_statistical_request:
        if parsed.category_code in cats_present:
            cat_code = parsed.category_code
        else:
            cat_code = _default_category_code(session, DS, ind, geo)
    elif parsed.category_code and parsed.category_code in cats_present:
        cat_code = parsed.category_code
    else:
        cat_code = _default_category_code(session, DS, ind, geo)
    parsed.category_code = cat_code
    _nodes = {n["code"]: n for n in category_hierarchy(session)}
    cat_name = (
        parsed.category_name
        or (_nodes[cat_code]["name"] if cat_code in _nodes else "loaded categories")
    )
    request_dimensions = (
        parsed.statistical_request.group_by
        if parsed.statistical_request
        and isinstance(parsed.statistical_request.group_by, list)
        else [parsed.statistical_request.group_by]
        if parsed.statistical_request and parsed.statistical_request.group_by
        else []
    )
    operation_groups_categories = (
        parsed.statistical_request is not None
        and (
            parsed.statistical_request.operation == "group_count"
            or "category" in request_dimensions
        )
    )
    if cats_present and cat_code is None and not operation_groups_categories:
        return {
            **base,
            "status": "ABSTAIN",
            "answer": (
                "The loaded data has multiple categories but no unique aggregate "
                "or category match for this question; no category was substituted."
            ),
            "evidence_bundle": {
                **base["evidence_bundle"],
                "reason": "category_unresolved",
                "available_categories": cats_present,
            },
        }
    _UNIT_DISPLAY = {"percent": "%", "mm": "mm", "index_points": "index points, base 2024=100"}
    _det = next((d for d in ds_entry.get("indicator_details") or [] if d["code"] == ind), {})
    unit_code = _det.get("unit", "")
    # General rule: phrasing comes from the indicator's registered unit.
    # The display map only pretty-prints known codes; unknown units fall
    # back to their registry label — never to "%" or "points" by assumption.
    unit_label = _UNIT_DISPLAY.get(unit_code) or _det.get("unit_label") or unit_code
    diff_unit = {"percent": "percentage points", "index_points": "index points",
                 "mm": "mm"}.get(unit_code) or _det.get("unit_label") or unit_code or "units"
    sectors_present = dataset_sectors(session, DS, ind, geo)
    if parsed.sector in sectors_present:
        sec_f = parsed.sector
    elif sectors_present:
        sec_f = next((s for s in sectors_present if s), sectors_present[0])
    else:
        sec_f = None
    sector_txt = f"{sec_f} sector" if sec_f else ""
    category_matched = explicit_category_match
    _det_mt = _det.get("measurement_type", "")
    price_like_unit = ("inr" in unit_code or unit_code in ("currency", "rs")
                       or _det_mt in ("price", "price_inr"))
    sector_suffix = f", {sec_f} sector" if sec_f else " (all sectors)"
    src_name = "MoSPI eSankhyiki CPI" if ind.startswith("CPI") else f"{DS} dataset"

    # Layer 2: the concrete semantic variable and ontology nodes that the
    # deterministic resolution settled on (recorded, never re-decided here).
    tr.add("layer2", "semantic_variable", "Semantic variable resolved",
           detail={"dataset": DS, "indicator": ind, "indicator_label": label,
                   "category": cat_code, "category_name": cat_name,
                   "sector": sec_f, "unit": unit_code},
           refs={"nodes": [f"cpt:indicator:{ind}", f"cpt:category:{cat_code}",
                           f"cpt:dataset:{DS}", f"cpt:geography:{geo}"]})
    tr.add("layer2", "ontology_node", "Ontology hierarchy consulted",
           detail={"loaded_nodes": len(_nodes), "selected": cat_code,
                   "selected_name": cat_name,
                   "parent": (_nodes.get(cat_code) or {}).get("parent_code"),
                   "level": (_nodes.get(cat_code) or {}).get("level")},
           refs={"nodes": [f"cpt:category:{cat_code}"]})

    def record_retrieval(extra, dataset=None, indicator=None, category=None):
        """Record what Layer 1 returned. Side-channel only."""
        obs = (extra or {}).get("observations") or []
        periods = sorted({o.get("period") for o in obs if o.get("period")})
        tr.add("layer1", "retrieval", "Data retrieved",
               status="ok" if obs else "warn",
               detail={"dataset": dataset or DS, "indicator": indicator or ind,
                       "filters": {"geography": geo,
                                   "category": category or parsed.category_code,
                                   "sector": sec_f,
                                   "period_start": parsed.period_start,
                                   "period_end": parsed.period_end},
                       "observations": len(obs), "periods": periods[:24]},
               refs={"dataset": dataset or DS,
                     "observations": [o.get("observation_id") for o in obs[:40]
                                      if o.get("observation_id")]})

    # absolute-price question with no matching loaded item/dataset:
    # never substitute an unrelated series (e.g. headline CPI for a phone price)
    if getattr(parsed, "wants_absolute_price", False) and not category_matched and not price_like_unit:
        _topic = "this item"
        import re as _re
        _m = _re.search(r"(?:price of|average cost of|average price of)\s+(.+?)(?:\s+in\s+\d{4}|\s*$)", question.lower())
        if _m:
            _topic = _re.sub(r"^(an|a|the)\s+", "", _m.group(1).strip(" ?"))
        _ext_price = _external_amend(session, parsed, context, _topic,
                                     "absolute price not in loaded official data", base=base,
                                     force=True)
        if _ext_price is not None:
            return _ext_price
        return {**base, "status": "ABSTAIN",
                "answer": (f"I can't give a price for {_topic}: no loaded dataset contains "
                           f"{_topic} prices in rupees. CPI measures price *changes* (index, "
                           f"base 2024=100) for categories it tracks — it has no {_topic} price "
                           f"series, and substituting the headline CPI trend would be misleading. "
                           f"Loaded datasets: {', '.join(sorted({c['dataset_code'] for c in cat}))}. "
                           "A price dataset (e.g. AGMARKNET mandi modal prices or retail price "
                           "monitoring) is registered as a candidate but not loaded yet."),
                "evidence_bundle": {**base["evidence_bundle"],
                                    "reason": "absolute_price_not_loaded",
                                    "missing_datasets": [{
                                        "dataset": "price series for " + _topic,
                                        "reason": "no loaded dataset contains this price in rupees",
                                        "handoff": "verify a candidate price source endpoint and ingest via download connector"}],
                                    "acquisition_trigger": {"topic": _topic,
                                                            "reason": "absolute price not in loaded official data",
                                                            "endpoint": "POST /acquire, or ask again with acquire_external=true"},
                                    "claim_validation": {"valid": True, "issues": []}}}

    # forecast: no validated forecasting support in this slice
    if plan.intent == "PREDICTION" and not parsed.analysis:
        return {**base, "status": "ABSTAIN",
                "answer": "I cannot produce a supported forecast: no validated forecasting "
                          "model is configured for this series in this system, and extrapolation "
                          "would be speculation. I can report the observed trend instead.",
                "evidence_bundle": {**base["evidence_bundle"], "reason": "unsupported_forecast"}}

    # 4) data-quality / availability
    if plan.intent == "DATA_QUALITY" and not parsed.analysis:
        srows = series(session, dataset_code=DS, indicator_code=ind,
                       geography_code=geo, category_code=cat_code, sector=sec_f)
        periods = [
            row["period_code"]
            for row in srows
            if (not parsed.period_start
                or parsed.period_start <= row["period_code"] <= (parsed.period_end or "9999-99"))
        ]
        prov = [p for p in periods if period_release_status(p, session) == "provisional"]
        fin = [p for p in periods if period_release_status(p, session) == "final"]
        record_retrieval({"observations": [{"period": p} for p in periods]})
        from datetime import date as _date
        from sqlalchemy import select as _select
        from thoth.canonical.models import (
            Dataset, DatasetRelease, PublicationState, ReleaseStatus,
        )
        dataset = session.scalar(_select(Dataset).where(Dataset.code == DS))
        scheduled = []
        if dataset is not None:
            scheduled = session.scalars(
                _select(DatasetRelease.publication_date).where(
                    DatasetRelease.dataset_id == dataset.dataset_id,
                    DatasetRelease.release_status == ReleaseStatus.scheduled,
                    DatasetRelease.state.in_(
                        [PublicationState.published, PublicationState.approved]),
                    DatasetRelease.publication_date >= _date.today(),
                )
            ).all()
        next_release = min(scheduled) if scheduled else None
        schedule_note = (
            f"Next scheduled release date in loaded metadata: {next_release}."
            if next_release
            else "No specific next-release date is recorded in the loaded release metadata."
        )
        text = (f"Release status for {geo} CPI in the loaded data: provisional months = "
                f"{prov[:3]}{'...' if len(prov) > 3 else ''} ({len(prov)} total); "
                f"final months = {fin[:3]}{'...' if len(fin) > 3 else ''} "
                f"({len(fin)} total). {schedule_note}")
        if "imput" in question.lower():
            all_obs = latest_observations(session, dataset_code=DS)
            n_imp = sum(1 for o in all_obs if "imputed" in (o.quality_flags or []))
            text += (f" Imputation: {n_imp} of {len(all_obs)} loaded (division-level) observations "
                     "carry an imputation flag in the loaded data.")
        vals = validate_claims(text, [], [])
        return {**base, "status": "ANSWERED", "answer": text,
                "evidence_bundle": {**base["evidence_bundle"],
                                    "release_statuses": {"provisional": prov, "final": fin},
                                    "claim_validation": vals}}
    if plan.intent == "AVAILABILITY" and not parsed.analysis:
        cpi = next((c for c in cat if c["dataset_code"] == DS), {})
        tr.add("layer1", "catalogue", "Dataset catalogue inspected",
               detail={"dataset": DS, "datasets_in_catalogue": len(cat),
                       "coverage": cpi.get("coverage", {}),
                       "geographies": len(cpi.get("geographies", []) or [])},
               refs={"dataset": DS})
        text = (f"Loaded CPI coverage: {cpi.get('coverage', {}).get('period_start')} to "
                f"{cpi.get('coverage', {}).get('period_end')}; geographies: "
                f"{', '.join(cpi.get('geographies', []))}; datasets in catalogue: "
                f"{', '.join(c['dataset_code'] for c in cat)}.")
        return {**base, "status": "ANSWERED", "answer": text,
                "evidence_bundle": {**base["evidence_bundle"], "catalogue": cat,
                                    "claim_validation": validate_claims(text, [], [])}}

    # 4b) hierarchy questions over the classification/ontology graph
    if (
        plan.intent == "HIERARCHY"
        and not parsed.analysis
        and not parsed.statistical_request
    ):
        nodes_h = category_hierarchy(session)
        by_code = {n["code"]: n for n in nodes_h}
        code = parsed.category_code
        lines = []
        if code and code in by_code:
            node = by_code[code]
            parent = node["parent_code"] or ("GEN" if node["level"] == "division" else None)
            if "above" in question.lower() or "parent" in question.lower():
                if parent and parent in by_code:
                    lines.append(f"{node['name']} ({code}, level={node['level']}) sits directly under "
                                 f"{by_code[parent]['name']} ({parent}).")
                elif parent:
                    lines.append(f"{node['name']} ({code}, level={node['level']}) sits directly under {parent}.")
                else:
                    lines.append(f"{node['name']} ({code}) is the root aggregate of the CPI hierarchy.")
            children = [n for n in nodes_h if n["parent_code"] == code]
            if not children and code == "GEN":
                children = [n for n in nodes_h if n["level"] == "division"]
            if children:
                lines.append(f"Direct children ({len(children)}): " +
                             ", ".join(f"{c['name']} ({c['code']})" for c in children) + ".")
            if "how many" in question.lower():
                lines.append(f"Count: {len(children)} direct children at the loaded (division) level; "
                             f"{len(nodes_h)} classification nodes loaded in total.")
        if not lines:
            divs = [n for n in nodes_h if n["level"] == "division"]
            lines.append(f"Loaded CPI hierarchy: {len(divs)} divisions under CPI (General): " +
                         ", ".join(f"{d['name']} ({d['code']})" for d in divs) + ".")
        text_h = " ".join(lines) + " Source: MoSPI CPI classification hierarchy (division/group/class/sub-class/item as loaded)."
        return {**base, "status": "ANSWERED", "answer": text_h,
                "evidence_bundle": {**base["evidence_bundle"], "hierarchy": nodes_h,
                                    "claim_validation": validate_claims(text_h, [], [])}}

    # 4c) no period specified -> latest loaded month, stated explicitly (never silent)
    period_note = relative_note
    if (
        not parsed.period_start
        and plan.intent in ("LOOKUP", "TREND", "COMPARISON", "EXPLANATION", "CAUSAL_ANALYSIS")
        and not (
            parsed.statistical_request
            and parsed.statistical_request.operation == "group_count"
        )
    ):
        latest = _latest_period(session, DS, geo, sec_f, indicator_code=ind, category_code=cat_code)
        if latest:
            parsed.period_code = parsed.period_start = parsed.period_end = latest
            plan.period_start = plan.period_end = latest
            period_note = f"Using the latest loaded month, {latest} (no period was specified)."

    # 5) retrieval + deterministic computation
    computed: list[float] = []
    bundle_extra: dict = {}
    answer = ""

    def fetch(ind_code, g, cat_code, sector):
        rows = series(session, dataset_code=DS, indicator_code=ind_code,
                      geography_code=g, category_code=cat_code, sector=sector)
        if parsed.period_start:
            rows = [r for r in rows if parsed.period_start <= r["period_code"] <= (parsed.period_end or "9999-99")]
        return rows

    statistical_request = parsed.statistical_request
    if (
        statistical_request
        and statistical_request.operation not in ("group_count", "weighted")
        and not statistical_request.filters.get("comparison_values")
        and "sector" not in statistical_request.dimensions
        and sec_f
    ):
        statistical_request.dimensions["sector"] = sec_f
    if (
        statistical_request
        and statistical_request.operation == "series"
        and ind == "CPI_INFLATION_YOY"
        and not fetch(ind, geo, parsed.category_code, sec_f)
    ):
        statistical_request = None
    if statistical_request:
        operation_result = execute_statistical_request(
            session, DS, ind, parsed)
        if operation_result["status"] != "ANSWERED":
            return {
                **base,
                "status": operation_result["status"],
                "answer": operation_result["answer"],
                "statistical_operation": statistical_request.operation,
                "evidence_bundle": {
                    **base["evidence_bundle"],
                    **operation_result.get("evidence_bundle", {}),
                    "calculations": operation_result.get("calculations", []),
                },
            }
        answer = operation_result["answer"]
        if period_note:
            answer = f"{answer}. {period_note}"
        if src_name:
            answer = f"{answer}. Source: {src_name}."
        if statistical_request.dimensions.get("sector"):
            answer += f" Sector: {statistical_request.dimensions['sector']}."
        if statistical_request.operation == "group_count":
            answer += " Unit: count."
        elif unit_label:
            answer += f" Unit: {unit_label}."
        if statistical_request.operation == "compare" and unit_code == "percent":
            answer += " Differences are in percentage points."
        if plan.intent in ("CAUSAL_ANALYSIS", "EXPLANATION"):
            answer += (
                " External context was not fetched; the observed series alone "
                "cannot establish causes or socioeconomic impacts."
            )
        if "imput" in question.lower():
            evidence_rows = operation_result.get("observations") or []
            imputed = sum(
                1 for row in evidence_rows
                if any("imput" in str(flag).lower()
                       for flag in row.get("quality_flags", []))
            )
            answer += (
                f" Imputation audit: {imputed} of {len(evidence_rows)} "
                "returned observations carry an imputation flag."
            )
        claim_validation = validate_claims(
            answer,
            bundle_extra.get("graph_evidence", []),
            operation_result.get("computed_numbers", []),
        )
        operation_evidence = {
            **operation_result.get("evidence_bundle", {}),
            "calculations": operation_result.get("calculations", []),
            "claim_validation": claim_validation,
        }
        observed_units = sorted({
            row.get("unit") for row in operation_result.get("observations", [])
            if row.get("unit")
        })
        operation_evidence["data_validation"] = {
            "indicator": ind,
            "expected_unit": unit_code,
            "units_in_evidence": observed_units,
            "unit_match": not observed_units or all(
                observed_unit == unit_code for observed_unit in observed_units
            ),
        }
        return {
            **base,
            "status": "ANSWERED",
            "answer": answer,
            "statistical_operation": statistical_request.operation,
            "computed_numbers": operation_result.get("computed_numbers", []),
            "evidence_bundle": {
                **base["evidence_bundle"],
                **operation_evidence,
            },
        }

    if plan.intent == "LOOKUP":
        obs = find_observation(session, dataset_code=DS, indicator_code=ind,
                               geography_code=geo, period_code=parsed.period_code or parsed.period_end or "",
                                category_code=parsed.category_code, sector=sec_f)
        if obs is None and ind == "CPI_INFLATION_YOY":
            # YoY inflation is absent in the source for early base-series
            # months (no prior-year value) — report the index, say why.
            alt = find_observation(session, dataset_code=DS, indicator_code="CPI_INDEX",
                                   geography_code=geo, period_code=parsed.period_code or "",
                                    category_code=parsed.category_code, sector=sec_f)
            if alt is not None and alt.value_numeric is not None:
                computed = [alt.value_numeric]
                rel_a = period_release_status(parsed.period_code or "", session)
                alt_extra = {"observations": [{"observation_id": alt.observation_id,
                                               "period": parsed.period_code,
                                               "value": alt.value_numeric,
                                               "release_status": rel_a,
                                               "indicator": "CPI_INDEX"}],
                             "calculations": ["YoY absent in source; index reported instead"]}
                record_retrieval(alt_extra, indicator="CPI_INDEX")
                return {**base, "status": "ANSWERED",
                        "answer": (f"CPI inflation (YoY) is not published for {parsed.period_code} "
                                   f"({cat_name}, {geo}, {parsed.sector}) in the source — the value is "
                                   f"absent, not zero. The CPI index for that month is "
                                   f"{alt.value_numeric:.2f} (base 2024=100), release status: {rel_a}. "
                                   "Source: " + src_name + "."),
                        "evidence_bundle": {**base["evidence_bundle"],
                                            **alt_extra,
                                            "claim_validation": validate_claims(
                                                f"CPI index {alt.value_numeric:.2f}", [], computed)}}
        if obs is None:
            return {**base, "status": "ABSTAIN",
                    "answer": f"No loaded observation for {label}, {cat_name}, {geo}, "
                              f"{parsed.period_code} ({parsed.sector}). I will not guess.",
                    "evidence_bundle": {**base["evidence_bundle"], "reason": "observation_not_found"}}
        rel = period_release_status(parsed.period_code, session)
        computed = [obs.value_numeric]
        answer = (f"{label} for {cat_name}, {geo.replace('_', ' ').title()}"
                  f"{', ' + sector_txt if sector_txt else ''}, "
                  f"{parsed.period_code}: {obs.value_numeric:.2f} "
                  f"({unit_label}), "
                  f"release status: {rel}. Source: {src_name}.")
        bundle_extra = {"observations": [{"observation_id": obs.observation_id,
                                           "period": parsed.period_code, "value": obs.value_numeric,
                                           "release_status": rel}],
                        "calculations": ["direct observation lookup (no transformation)"]}
        # absolute-price questions: CPI has no ₹/kg — say so, give the index.
        # (Only when the retrieved series is NOT itself a ₹ price: when a
        # loaded mandi/price dataset answered, lead with its value as-is.)
        if getattr(parsed, "wants_absolute_price", False) and not price_like_unit:
            yoy_obs = find_observation(session, dataset_code=DS, indicator_code="CPI_INFLATION_YOY",
                                       geography_code=geo, period_code=parsed.period_code or "",
                                        category_code=parsed.category_code, sector=sec_f)
            prior_code = None
            if parsed.period_code and len(parsed.period_code) == 7:
                prior_code = f"{int(parsed.period_code[:4]) - 1}{parsed.period_code[4:]}"
            prior_obs = find_observation(session, dataset_code=DS, indicator_code=ind,
                                         geography_code=geo, period_code=prior_code or "",
                                          category_code=parsed.category_code, sector=sec_f) if prior_code else None
            computed = [obs.value_numeric]
            extra = ""
            if yoy_obs is not None and yoy_obs.value_numeric is not None:
                computed.append(yoy_obs.value_numeric)
                extra += f" Its year-on-year change was {yoy_obs.value_numeric:+.2f}%"
                if prior_obs is not None and prior_obs.value_numeric is not None:
                    computed.append(prior_obs.value_numeric)
                    extra += f" (index in {prior_code} was {prior_obs.value_numeric:.2f})."
            answer = (f"CPI does not publish an absolute {cat_name} price in ₹/kg, so an average "
                      f"market price cannot be quoted from CPI data. What CPI does publish for "
                      f"{cat_name}, {geo.replace('_', ' ').title()}, {parsed.period_code} is the index "
                      f"(base 2024=100): {obs.value_numeric:.2f}.{extra} "
                      f"Release status: {rel}. An actual ₹/kg price needs a complementary price "
                      f"dataset (e.g. AGMARKNET mandi modal prices or retail price monitoring), "
                      f"which is registered as a candidate source but not loaded yet. "
                      f"Source: " + src_name + ".")
            bundle_extra["missing_datasets"] = [{
                "dataset": "agmarknet_mandi (candidate, unverified endpoint)",
                "reason": "absolute ₹/kg price not in loaded CPI data; CPI is an index (base 2024=100)",
                "handoff": "verify AGMARKNET/retail-price endpoint, then ingest via download connector"}]
            bundle_extra["calculations"] = ["index level as published; YoY change as published (no ₹/kg conversion possible from CPI alone)"]

        # dual-measure questions ("index and inflation") answer both series
        ql = question.lower()
        if "index" in ql and "inflation" in ql and ind in ("CPI_INDEX", "CPI_INFLATION_YOY"):
            other_code = "CPI_INFLATION_YOY" if ind == "CPI_INDEX" else "CPI_INDEX"
            o2 = find_observation(session, dataset_code=DS, indicator_code=other_code,
                                  geography_code=geo, period_code=parsed.period_code or "",
                                   category_code=parsed.category_code, sector=sec_f)
            if o2 is not None and o2.value_numeric is not None:
                computed.append(o2.value_numeric)
                answer = (f"CPI index and inflation for {cat_name}, {geo.replace('_', ' ').title()}, "
                          f"{parsed.sector} sector, {parsed.period_code}: index = "
                          f"{obs.value_numeric if ind == 'CPI_INDEX' else o2.value_numeric:.2f} "
                          f"(base 2024=100), inflation (YoY) = "
                          f"{obs.value_numeric if ind == 'CPI_INFLATION_YOY' else o2.value_numeric:.2f}%, "
                          f"release status: {rel}. Source: MoSPI eSankhyiki CPI.")
                bundle_extra["observations"].append(
                    {"observation_id": o2.observation_id, "period": parsed.period_code,
                     "value": o2.value_numeric, "release_status": rel, "indicator": other_code})

    elif plan.intent == "COMPARISON":
        sectors_found = [s for s in ("Rural", "Urban", "Combined") if s.lower() in question.lower()]
        if len(sectors_found) >= 2:
            parts, obs_list = [], []
            for sec in sectors_found:
                o = find_observation(session, dataset_code=DS, indicator_code=ind,
                                     geography_code=geo, period_code=parsed.period_code or "",
                                      category_code=parsed.category_code, sector=sec)
                if o is not None and o.value_numeric is not None:
                    parts.append(f"{sec} = {o.value_numeric:.2f}")
                    computed.append(o.value_numeric)
                    obs_list.append({"observation_id": o.observation_id, "period": parsed.period_code,
                                     "value": o.value_numeric, "sector": sec,
                                     "release_status": period_release_status(parsed.period_code or "", session)})
            if not parts:
                return {**base, "status": "ABSTAIN",
                        "answer": "None of the named sectors are loaded for that period/geography.",
                        "evidence_bundle": {**base["evidence_bundle"], "reason": "sector_comparison_missing"}}
            answer = (f"{label} for {cat_name}, {geo}, {parsed.period_code}: " + "; ".join(parts) +
                      f" ({unit_label}). Release status: {period_release_status(parsed.period_code or '', session)}. "
                      "Source: " + src_name + ".")
            bundle_extra = {"observations": obs_list,
                            "calculations": ["direct observation lookup per sector"]}
        else:
            g2 = parsed.comparison_geography or "ALL_INDIA"
            o1 = find_observation(session, dataset_code=DS, indicator_code=ind, geography_code=geo,
                                   period_code=parsed.period_code or "", category_code=parsed.category_code,
                                  sector=sec_f)
            o2 = find_observation(session, dataset_code=DS, indicator_code=ind, geography_code=g2,
                                   period_code=parsed.period_code or "", category_code=parsed.category_code,
                                  sector=sec_f)
            if o1 is None or o2 is None:
                return {**base, "status": "ABSTAIN",
                        "answer": "One side of the comparison is not in the loaded data; I cannot compare.",
                        "evidence_bundle": {**base["evidence_bundle"], "reason": "comparison_side_missing"}}
            diff = round(o1.value_numeric - o2.value_numeric, 2)
            computed = [o1.value_numeric, o2.value_numeric, diff]
            answer = (f"For {parsed.period_code} ({parsed.sector}): {geo} = {o1.value_numeric:.2f}, "
                      f"{g2} = {o2.value_numeric:.2f}; difference = {diff:.2f} {diff_unit}. "
                      f"Release status: {period_release_status(parsed.period_code, session)}. Source: {src_name}.")
            from thoth.layer3.explain import explain_difference
            _pp_text, _ = explain_difference(unit_code=unit_code, v1=o1.value_numeric,
                                             v2=o2.value_numeric, diff=diff)
            if _pp_text:
                answer += "\n" + _pp_text
            bundle_extra = {"observations": [_obs_bundle([{"observation_id": o.observation_id, "period_code": parsed.period_code, "value": o.value_numeric}], session)[0] for o in (o1, o2)],
                            "calculations": [f"{o1.value_numeric:.2f} − {o2.value_numeric:.2f} = {diff:.2f}"]}

    elif plan.intent == "TREND":
        rows = fetch(ind, geo, parsed.category_code, sec_f)
        single_month = bool(parsed.period_start and parsed.period_start == parsed.period_end)
        if not rows and ind == "CPI_INFLATION_YOY" and "CPI_INDEX" in ds_indicators:
            # YoY unpublished for early base-series periods: answer with the
            # index trend and say so (absent != zero).
            irows = fetch("CPI_INDEX", geo, parsed.category_code, sec_f)
            if irows:
                t = stats.trend_summary(irows)
                computed = [t["start_value"], t["end_value"], t["change"], t["min"]["value"], t["max"]["value"]]
                answer = (f"CPI inflation (YoY) is not published in the source for "
                          f"{parsed.period_start} to {parsed.period_end} ({cat_name}, {geo}) — "
                          f"absent, not zero. CPI index over that window: {t['start']} = {t['start_value']:.2f} to "
                          f"{t['end']} = {t['end_value']:.2f} (change {t['change']:+.2f} index points over {t['n']} months; "
                          f"highest {t['max']['period']} = {t['max']['value']:.2f}, lowest {t['min']['period']} = {t['min']['value']:.2f}). "
                          "Source: " + src_name + ".")
                bundle_extra = {"observations": _obs_bundle(irows, session),
                                "calculations": ["YoY absent in source for window; index trend reported instead"]}
                rows = irows  # skip the both-measures block below
                # The reported series is now CPI_INDEX, not CPI_INFLATION_YOY:
                # keep downstream metadata/explainers consistent with the
                # observations actually returned so index levels are never
                # described as percentage inflation.
                ind = "CPI_INDEX"
                _det = next((d for d in ds_entry.get("indicator_details") or []
                             if d["code"] == ind), {})
                unit_code = _det.get("unit", "")
                unit_label = _UNIT_DISPLAY.get(unit_code) or _det.get("unit_label") or unit_code
                diff_unit = {"percent": "percentage points", "index_points": "index points",
                             "mm": "mm"}.get(unit_code) or _det.get("unit_label") or unit_code or "units"
                single_month = False
        if rows and single_month and "CPI_INDEX" not in ds_indicators:
            r0 = rows[0]
            computed = [r0["value"]]
            answer = (f"{label} for {cat_name}, {geo}, {r0['period_code']}: {r0['value']:.2f} "
                      f"({unit_label}), release status: {period_release_status(r0['period_code'], session)}. "
                      f"Source: {DS} dataset.")
            bundle_extra = {"observations": _obs_bundle(rows, session),
                            "calculations": ["direct observation lookup"]}
        elif rows and single_month:
            # Directional single-month question: state BOTH labelled measures
            # (published YoY inflation + MoM index change) — never silently assume.
            yoy_row = next((r for r in rows if r["period_code"] == parsed.period_start), None)
            all_idx = series(session, dataset_code=DS, indicator_code="CPI_INDEX",
                              geography_code=geo, category_code=parsed.category_code,
                             sector=sec_f)
            mom_val = None
            idx_map = {r["period_code"]: r["value"] for r in all_idx}
            prev = None
            for r in all_idx:
                if r["period_code"] < parsed.period_start:
                    prev = r
                elif r["period_code"] == parsed.period_start and prev:
                    mom_val = round(r["value"] - prev["value"], 2)
            parts = []
            if yoy_row:
                parts.append(f"YoY inflation in {parsed.period_start} was {yoy_row['value']:.2f}%")
                computed.append(yoy_row['value'])
            if mom_val is not None:
                parts.append(f"month-on-month index change was {mom_val:+.2f} index points")
                computed.append(mom_val)
            if parts:
                answer = (f"For {cat_name}, {geo} ({parsed.sector}): " + "; ".join(parts) +
                          ". Both measures are stated so nothing is silently assumed. "
                          "Source: " + src_name + ".")
                bundle_extra = {"observations": _obs_bundle(rows, session),
                                "calculations": ["YoY as published; MoM = index_t − index_{t−1}"]}
            else:
                return {**base, "status": "ABSTAIN", "answer": "No loaded data for that month.",
                        "evidence_bundle": {**base["evidence_bundle"], "reason": "empty_series"}}
        elif parsed.measurement == "MOM_CHANGE":
            mc = stats.mom_changes(rows)
            computed = [r["value"] for r in mc]
            answer = (f"Month-on-month CPI index changes for {cat_name}, {geo}, "
                      f"{parsed.period_start} to {parsed.period_end}: " +
                      ", ".join(f"{r['period_code']}: {r['value']:+.2f}" for r in mc) + ".")
            bundle_extra = {"observations": _obs_bundle(rows, session), "calculations": ["index_t − index_{t−1} per month"]}
        elif not rows:
            return {**base, "status": "ABSTAIN", "answer": "No loaded series for that selection.",
                    "evidence_bundle": {**base["evidence_bundle"], "reason": "empty_series"}}
        elif not bundle_extra.get("observations"):
            t = stats.trend_summary(rows)
            computed = [t["start_value"], t["end_value"], t["change"], t["min"]["value"], t["max"]["value"]]
            answer = (f"{label} for {cat_name}, {geo}{sector_suffix}: {t['start']} = {t['start_value']:.2f} to "
                      f"{t['end']} = {t['end_value']:.2f} (change {t['change']:+.2f} {diff_unit} over {t['n']} months). "
                      f"Highest: {t['max']['period']} ({t['max']['value']:.2f}); lowest: {t['min']['period']} ({t['min']['value']:.2f}). "
                      "Source: " + src_name + ".")
            bundle_extra = {"observations": _obs_bundle(rows, session), "calculations": ["start/end/min/max over retrieved monthly observations"]}

    elif plan.intent in ("EXPLANATION", "CAUSAL_ANALYSIS"):
        rows = fetch(ind, geo, parsed.category_code, sec_f)
        if not rows:
            return {**base, "status": "ABSTAIN", "answer": "No loaded series for that selection.",
                    "evidence_bundle": {**base["evidence_bundle"], "reason": "empty_series"}}
        t = stats.trend_summary(rows)
        gev = _graph_evidence_for(session, parsed)
        tr.add("layer2", "graph_evidence", "Graph evidence retrieved",
               status="ok" if gev else "info",
               detail={"edges": len(gev),
                       "relations": sorted({e["relation_type"] for e in gev})[:20]},
               refs={"edges": [f"{e['source']}->{e['target']}:{e['relation_type']}"
                               for e in gev[:20]],
                     "nodes": sorted({e["source"] for e in gev}
                                     | {e["target"] for e in gev})[:40]})
        # candidate factor movement: planner-discovered complementary dataset
        # (any loaded non-primary monthly dataset — rainfall fixture today,
        # IMD/RBI/AGMARKNET once verified+loaded) over the same window.
        factor_lines, factor_obs = [], []
        if plan.complementary_dataset and plan.complementary_indicator:
            comp_entry = next((c for c in cat if c["dataset_code"] == plan.complementary_dataset), {})
            comp_geo = geo if geo in (comp_entry.get("geographies") or []) else "ALL_INDIA"
            comp_cats = dataset_categories(session, plan.complementary_dataset,
                                           plan.complementary_indicator, comp_geo)
            comp_cat = comp_cats[0] if comp_cats else None
            comp_secs = dataset_sectors(session, plan.complementary_dataset,
                                        plan.complementary_indicator, comp_geo)
            comp_sec = next((s for s in comp_secs if s), comp_secs[0] if comp_secs else None)
            comp_rows = [r for r in series(session, dataset_code=plan.complementary_dataset,
                                           indicator_code=plan.complementary_indicator,
                                           geography_code=comp_geo, category_code=comp_cat,
                                           sector=comp_sec)
                         if not parsed.period_start or parsed.period_start <= r["period_code"] <= (parsed.period_end or "9999-99")]
            if comp_rows:
                rt = stats.trend_summary(comp_rows)
                factor_obs = _obs_bundle(comp_rows, session)
                official_note = "" if comp_entry.get("official") else " (NOT official data)"
                comp_label = next((d["name"] for d in comp_entry.get("indicator_details") or []
                                   if d["code"] == plan.complementary_indicator),
                                  plan.complementary_indicator)
                _comp_unit = next((d["unit"] for d in comp_entry.get("indicator_details") or []
                                   if d["code"] == plan.complementary_indicator), "")
                _comp_diff = {"percent": "percentage points", "index_points": "index points",
                              "mm": "mm"}.get(_comp_unit, _comp_unit or "units")
                factor_lines.append(
                    f"{comp_label} [{plan.complementary_dataset}]{official_note} over the same window: "
                    f"{rt['start']} = {rt['start_value']:.2f} to {rt['end']} = {rt['end_value']:.2f} {_comp_unit} "
                    f"(change {rt['change']:+.2f} {_comp_diff}).")
                computed += [rt["start_value"], rt["end_value"], rt["change"]]
        computed += [t["start_value"], t["end_value"], t["change"]]
        # catalogue-wide causal-edge listing (counts / strongest / scope questions)
        all_causal = [e for e in graph_edges(session)
                      if e["relation_type"] in ("CORRELATED_WITH", "PREDICTS", "INFLUENCES", "CAUSES")]
        def _corr_of(e):
            for ev in e.get("evidence", []):
                c = (ev.get("statistics") or {}).get("correlation") or {}
                if isinstance(c, dict) and isinstance(c.get("correlation"), (int, float)):
                    return c["correlation"]
            return None
        strongest = None
        for e in all_causal:
            c = _corr_of(e)
            if c is not None:
                computed.append(c)  # stated correlations must be in the validated value set
            if c is not None and (strongest is None or abs(c) > abs(strongest[1])):
                strongest = (e, c)
        extra_lines = []
        ql2 = question.lower()
        if any(k in ql2 for k in ("association", "predictive", "precedence", "supported", "how many", "strongest", "list")):
            extra_lines.append(f"Loaded graph holds {len(all_causal)} causal-type edge(s): " +
                               ("; ".join(f"{e['source']} {e['relation_type']} {e['target']} "
                                           f"[status={e['evidence_status']}, lag={e['properties'].get('lag')}, "
                                           f"scope={e['properties'].get('temporal_scope')}]"
                                           for e in all_causal) or "none"))
            if strongest:
                e0, c0 = strongest
                extra_lines.append(f"Strongest contemporaneous association by |correlation|: "
                                   f"{e0['source']} -> {e0['target']} with correlation {c0:.2f} "
                                   f"({e0['relation_type']}, evidence status {e0['evidence_status']}). "
                                   "Correlation is association, not causation.")
        if geo != "ALL_INDIA":
            scoped = [e for e in all_causal if (e["properties"] or {}).get("geography") == geo]
            extra_lines.append(f"No causal-graph edge scoped to {geo} is loaded "
                               f"({len(scoped)} found); the loaded causal run covers ALL_INDIA. "
                               "Absence here is a coverage gap, not evidence of no relationship.")
        if any(k in ql2 for k in ("crude", "oil", "fuel")):
            extra_lines.append("No loaded dataset or graph edge covers crude oil / fuel prices in "
                               "this system yet, so I cannot attribute CPI movement to them.")
        ev_lines = list(extra_lines)
        for e in gev:
            ev_lines.append(
                f"- {e['source']} {e['relation_type']} {e['target']} "
                f"[status={e['evidence_status']}, lag={e['properties'].get('lag')}, "
                f"scope={e['properties'].get('temporal_scope')}, "
                f"causal_claim_allowed={e['causal_claim_allowed']}]")
        answer = (
            f"Observed movement: {label} for {cat_name}, {geo}, {parsed.sector} sector moved from "
            f"{t['start_value']:.2f} ({t['start']}) to {t['end_value']:.2f} ({t['end']}), "
            f"a change of {t['change']:+.2f} {diff_unit}. That is the measured change; earlier data remain "
            "available in the evidence bundle.\n"
            + ("\n".join(factor_lines) + "\n" if factor_lines else "")
            + "Graph evidence considered:\n" + ("\n".join(ev_lines) if ev_lines else "- none loaded")
            + "\nCaveat: CPI alone cannot establish why inflation changed. Any INFLUENCES/"
              "CAUSAL_HYPOTHESIS edge above is a candidate explanation supported to the stated "
              "evidence level only — it is not an established cause, and movement size is not "
              "causal contribution. Complementary series above are shown for their observed "
              "movement and labelled with their provenance.")
        bundle_extra = {"observations": _obs_bundle(rows, session), "calculations": ["start/end change over retrieved observations"],
                        "graph_evidence": gev + [e for e in all_causal if e not in gev],
                        "all_causal_edges": all_causal, "factor_observations": factor_obs}

    else:  # LOOKUP-like fallback
        rows = fetch(ind, geo, parsed.category_code, sec_f)
        if not rows:
            return {**base, "status": "ABSTAIN", "answer": "No loaded observation matches.",
                    "evidence_bundle": {**base["evidence_bundle"], "reason": "empty_series"}}
        last = rows[-1]; computed = [last["value"]]
        answer = f"Latest loaded {label} for {cat_name}, {geo}: {last['value']:.2f} in {last['period_code']}."
        bundle_extra = {"observations": _obs_bundle(rows, session)}

    record_retrieval(bundle_extra)

    if period_note and period_note not in answer:
        answer += " " + period_note

    # external ₹ estimate for matched-item price gaps: auto-triggered
    # (opt-out via context acquire_external=false), prepended when corroborated,
    # transparently reported when acquisition ran but nothing corroborated.
    if getattr(parsed, "wants_absolute_price", False) \
            and (context or {}).get("acquire_external") is not False \
            and not price_like_unit and plan.intent in ("LOOKUP", "TREND"):
        import re as _re2
        _m2 = _re2.search(r"(?:price of|average cost of|average price of)\s+(.+?)(?:\s+in\s+\d{4}|\s*$)", question.lower())
        _topic2 = (_re2.sub(r"^(an|a|the)\s+", "", _m2.group(1).strip(" ?"))
                   if _m2 else cat_name)
        _res2 = _external_attempt_run(session, parsed, context, _topic2,
                                      "absolute price not in loaded official data", "money")
        if _res2 is not None:
            bundle_extra["external_attempt"] = {
                "status": _res2.get("status"), "run_id": _res2.get("run_id"),
                "candidates": len(_res2.get("candidates") or []),
                "extractor_error": _res2.get("extractor_error")}
            # strip now-contradictory gap sentences from the official answer
            answer = _re2.sub(r" An actual ₹/kg price needs a complementary price dataset.*?not loaded yet\.", "", answer)
            answer = _re2.sub(r" Note: CPI does not publish an absolute .*?not loaded yet\)\.", "", answer, flags=_re2.S)
            if _res2.get("estimate"):
                _est2 = _res2["estimate"]
                _para = _external_paragraph(_res2, parsed, _topic2)
                _obs_all = bundle_extra.get("observations") or []
                _match = next((o for o in _obs_all if o.get("period") == (parsed.period_code or parsed.period_start)), None) \
                    or (_obs_all[0] if _obs_all else None)
                _multi = bool(parsed.period_start and parsed.period_end
                              and parsed.period_start != parsed.period_end)
                if _match is not None and not _multi:
                    _ctx_line = (f"Official context: CPI {cat_name} index for {_match.get('period')} is "
                                 f"{float(_match['value']):.2f} (base 2024=100) — it tracks price changes "
                                 f"over time, not rupee amounts. Source: MoSPI eSankhyiki CPI.")
                    answer = _para + "\n" + _ctx_line
                else:
                    answer = _para + "\n" + answer
                bundle_extra["external_estimate"] = {**_est2, "run_id": _res2["run_id"],
                                                     "dataset_code": _res2["dataset_code"],
                                                     "candidates": _res2.get("candidates") or []}
                computed.extend([_est2["value"], _est2["credibility"], 1.0])
                if _match is not None:
                    computed.append(float(_match["value"]))
            elif _res2.get("status") not in (None,):
                _cls = _res2.get("clusters") or []
                if _cls:
                    computed.extend([_cls[0].get("estimate", 0), _cls[0].get("score", 0)])
                answer += "\n" + _external_attempt_sentence(_res2, _topic2)
    if getattr(parsed, "wants_absolute_price", False) and plan.intent == "TREND" and not price_like_unit:
        answer += (f" Note: CPI does not publish an absolute {cat_name} price in rupees — the "
                   "values above are index levels (base 2024=100), not ₹ amounts. A real market "
                   "price needs a complementary price dataset (not loaded yet).")

    # plain-language explanation (deterministic; LLM phrasing is optional/env-gated)
    plain_text = ""
    if plan.intent in ("LOOKUP", "TREND") and bundle_extra.get("observations") and not parsed.analysis:
        from thoth.layer3.explain import explain_indicator
        _o0 = bundle_extra["observations"][0]
        plain_text, _extra_nums = explain_indicator(
            indicator_code=ind, unit_code=unit_code, unit_label=unit_label,
            measurement_type=_det.get("measurement_type", ""), value=float(_o0["value"]),
            category_name=cat_name, period=_o0.get("period"))
        computed.extend(_extra_nums)
        if plain_text and "In simple terms" not in answer:
            answer += "\n" + plain_text

    # optional LLM phrasing (validated output re-checked; fallback = template)
    phrase = phraser()
    if phrase:
        alt = phrase("Rewrite the answer faithfully from the evidence. Never add causation "
                     "or new numbers.", answer)
        if alt and validate_claims(alt, bundle_extra.get("graph_evidence", []), computed)["valid"]:
            answer = alt

    vals = validate_claims(answer, bundle_extra.get("graph_evidence", []), computed)
    if not vals["valid"]:
        # deterministic safeguard: fall back note forces qualification
        answer = answer + "\n[Claim validation note: " + "; ".join(vals["issues"]) + "]"
    query_summary = (
        f"dataset={DS} indicator={ind} geography={geo} category={parsed.category_code} "
        f"sector={parsed.sector} period={parsed.period_start}..{parsed.period_end} "
        f"operations={plan.operations}")
    sql_like = (
        "SELECT o.period, o.value, o.unit FROM observation o "
        "JOIN indicator i ON o.indicator_id=i.indicator_id "
        f"WHERE i.code='{ind}' AND o.geography_id='{geo}' "
        f"AND o.category_code='{parsed.category_code}' AND o.dimensions->>'sector'='{parsed.sector}' "
        f"AND o.period BETWEEN '{parsed.period_start}' AND '{parsed.period_end}' "
        "(latest published release view; equivalent ORM query — see evidence observations)")
    _obs_units = sorted({o.get("unit", "") for o in bundle_extra.get("observations", []) if o.get("unit")})
    return {**base, "status": "ANSWERED", "answer": answer,
            "evidence_bundle": {**base["evidence_bundle"], **bundle_extra,
                                "query_summary": query_summary, "query_sql_like": sql_like,
                                "plain_language_explanation": plain_text,
                                "data_validation": {
                                    "indicator": ind, "expected_unit": unit_code,
                                    "units_in_evidence": _obs_units,
                                    "unit_match": (not _obs_units) or unit_code in _obs_units},
                                "claim_validation": vals}}

def _attach_source_revisions(session: Session, result: dict) -> dict:
    """Attach generic source-revision provenance for revised observations."""
    if result.get("status") != "ANSWERED":
        return result
    bundle = result.get("evidence_bundle") or {}
    entries = bundle.get("observations") or []
    obs_ids = list(dict.fromkeys(
        e.get("observation_id") for e in entries if e.get("observation_id")
    ))
    if not obs_ids:
        return result

    import json as _json
    from sqlalchemy import select as _select
    from thoth.canonical.models import (
        DatasetRelease, Indicator, Observation, PublicationState, TimePeriod,
    )

    def _dims_key(dims) -> tuple:
        return tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                            for k, v in (dims or {}).items()))

    chosen = {}
    for start in range(0, len(obs_ids), 200):
        batch = obs_ids[start:start + 200]
        rows = session.execute(
            _select(Observation, DatasetRelease, Indicator, TimePeriod.code)
            .join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
            .join(Indicator, Observation.indicator_id == Indicator.indicator_id)
            .join(TimePeriod, Observation.period_id == TimePeriod.period_id)
            .where(Observation.observation_id.in_(batch))).all()
        chosen.update({
            obs.observation_id: (obs, rel, indicator, pcode)
            for obs, rel, indicator, pcode in rows
        })
    revisions: list[dict] = []
    seen: set = set()
    releases = {
        release.release_id: release
        for release in session.scalars(_select(DatasetRelease)).all()
    }
    for obs_id in obs_ids:
        item = chosen.get(obs_id)
        if not item:
            continue
        obs, rel, indicator, pcode = item
        parent_id = rel.revision_of
        visited = set()
        prior_obs = prior_release = None
        while parent_id and parent_id not in visited:
            visited.add(parent_id)
            parent = releases.get(parent_id)
            if parent is None:
                break
            prior_obs = next(
                (
                    candidate
                    for candidate in session.scalars(
                        _select(Observation).where(
                            Observation.release_id == parent.release_id,
                            Observation.indicator_id == obs.indicator_id,
                            Observation.geography_id == obs.geography_id,
                            Observation.period_id == obs.period_id,
                            Observation.category_code == obs.category_code,
                        )
                    ).all()
                    if _dims_key(candidate.dimensions) == _dims_key(obs.dimensions)
                ),
                None,
            )
            if prior_obs is not None:
                prior_release = parent
                break
            parent_id = parent.revision_of
        if prior_obs is None or prior_release is None:
            continue
        if obs.value_numeric == prior_obs.value_numeric:
            continue
        key = (indicator.code, pcode, obs.geography_id, obs.category_code,
               _dims_key(obs.dimensions))
        if key in seen:
            continue
        seen.add(key)
        revisions.append({
            "indicator": indicator.code, "indicator_name": indicator.name,
            "geography": obs.geography_id, "period": pcode,
            "category": obs.category_code,
            "sector": (obs.dimensions or {}).get("sector"),
            "current_value": obs.value_numeric,
            "current_release": rel.source_release_id,
            "current_publication_date": (
                str(rel.publication_date) if rel.publication_date else None
            ),
            "prior_value": prior_obs.value_numeric,
            "prior_release": prior_release.source_release_id,
            "prior_publication_date": (
                str(prior_release.publication_date)
                if prior_release.publication_date else None
            ),
        })
    if not revisions:
        return result

    lines = []
    for rev in revisions:
        label = rev["indicator_name"]
        place = rev["geography"].replace("_", " ").title()
        if rev.get("sector"):
            place += f", {rev['sector']} sector"
        if rev["category"]:
            place += f", category {rev['category']}"
        lines.append(
            f"Source revision: {label} for {place}, {rev['period']} is "
            f"{rev['current_value']} in the current release "
            f"({rev['current_release']}, published "
            f"{rev['current_publication_date'] or 'date unavailable'}); the prior "
            f"release ({rev['prior_release']}, published "
            f"{rev['prior_publication_date'] or 'date unavailable'}) recorded "
            f"{rev['prior_value']}."
        )
    note_text = "\n".join(lines)
    answer = (result.get("answer") or "").rstrip() + "\n" + note_text
    note_nums = [
        value
        for rev in revisions
        for value in (rev["current_value"], rev["prior_value"])
        if value is not None
    ]
    note_check = validate_claims(note_text, bundle.get("graph_evidence") or [], note_nums)
    old_cv = bundle.get("claim_validation") or {}
    issues = list(old_cv.get("issues") or []) + list(note_check.get("issues") or [])
    cv = dict(old_cv)
    cv["issues"] = issues
    cv["valid"] = bool(old_cv.get("valid", True) and note_check.get("valid", True) and not issues)
    if "has_allowed_cause" in note_check and "has_allowed_cause" not in cv:
        cv["has_allowed_cause"] = note_check["has_allowed_cause"]
    out = dict(result)
    out["answer"] = answer
    out["evidence_bundle"] = {**bundle, "source_revisions": revisions,
                              "claim_validation": cv}
    return out


def _deterministic_ask(session: Session, question: str, context: dict | None = None,
                       parsed_override=None) -> dict:
    return _attach_source_revisions(
        session,
        _deterministic_core(session, question, context,
                            parsed_override=parsed_override),
    )


def agent_enabled(context: dict | None) -> bool:
    """Agent path opt-in: context {"agent": true} or THOTH_AGENT_ENABLED=1.
    Explicit {"agent": false} always disables."""
    import os
    ctx = context or {}
    if ctx.get("agent") is False:
        return False
    if ctx.get("agent") is True or ctx.get("_agent_client") is not None:
        return True
    return os.environ.get("THOTH_AGENT_ENABLED", "").lower() in ("1", "true", "yes")


def _ask_result(session: Session, question: str, context: dict | None = None) -> dict:
    """Run deterministic or agent-orchestrated answer generation."""
    if agent_enabled(context):
        try:
            from thoth.layer3.agent import make_orchestrator
            from thoth.layer3.agent_client import SandbaseClient
            client = (context or {}).get("_agent_client") or SandbaseClient()
            return merge_agent_trace(
                make_orchestrator(client, context).ask(session, question, context))
        except Exception:
            return _deterministic_ask(session, question, context)
    return _deterministic_ask(session, question, context)


def ask(session: Session, question: str, context: dict | None = None) -> dict:
    """Public entry: deterministic by default; agent-orchestrated when
    enabled (see layer3/agent.py). The agent layer only re-parses and
    rewrites — every number still comes from the deterministic core.

    Every call is recorded to question history as a side channel; storage
    failures never affect the returned answer."""
    import time as _time
    started = _time.perf_counter()
    try:
        result = _ask_result(session, question, context)
    except Exception:
        try:
            record_question_run(
                session, question, context,
                {"question": question, "status": "ERROR", "answer": "",
                 "parsed_query": {}, "plan": {}, "evidence_bundle": {},
                 "layer_trace": []},
                duration_ms=round((_time.perf_counter() - started) * 1000),
            )
        except Exception:
            pass
        raise
    try:
        run_id = record_question_run(
            session, question, context, result,
            duration_ms=round((_time.perf_counter() - started) * 1000),
        )
        if run_id:
            result = {**result, "question_id": run_id}
    except Exception:
        pass
    return result
