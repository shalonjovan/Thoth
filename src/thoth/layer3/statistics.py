"""Deterministic statistical execution (§19.3): the LLM never invents numbers."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

WEIGHT_SECTORS = ("Rural", "Urban", "Combined")
REQUIRED_DIVISION_CODES = (
    "01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "13",
)
CORE_EXCLUDED_DIVISIONS = ("01", "04")
RECONCILIATION_TOLERANCE_PP = 0.02
WEIGHTED_ANALYSES = {
    "core_inflation", "contribution_to_inflation",
    "contribution_to_change_in_inflation",
}
OFFICIAL_WEIGHTS_FILENAME = "mospi_cpi_2024_division_weights.json"


class WeightValidationError(ValueError):
    """Official weights metadata/values failed validation."""


def _resolve_official_weights_path() -> Path:
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / "configs" / "weights" / OFFICIAL_WEIGHTS_FILENAME,
        here.parents[3] / "configs" / "weights" / OFFICIAL_WEIGHTS_FILENAME,
        here.parents[2] / "configs" / "weights" / OFFICIAL_WEIGHTS_FILENAME,
        Path(sys.prefix) / "configs" / "weights" / OFFICIAL_WEIGHTS_FILENAME,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


OFFICIAL_WEIGHTS_PATH = _resolve_official_weights_path()


def _is_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def load_official_division_weights(path: str | Path | None = None) -> dict:
    """Load and strictly validate the official MoSPI Annexure 5.3a weights.

    Refuses any dataset whose provenance/licence/version/source is absent,
    whose division set is incomplete, or whose weights are negative or do
    not sum to 100.
    """
    target = Path(path) if path is not None else OFFICIAL_WEIGHTS_PATH
    try:
        raw = target.read_text(encoding="utf-8")
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WeightValidationError(
            f"official division weights file is not valid JSON: {exc}") from exc
    except OSError as exc:
        raise WeightValidationError(
            f"cannot read official division weights JSON at {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise WeightValidationError(
            "official division weights JSON must be an object with provenance")
    if payload.get("base_year") != 2024:
        raise WeightValidationError(
            f"official division weights base_year must be 2024, got {payload.get('base_year')!r}")
    weight_ref = payload.get("weight_reference_period")
    if not isinstance(weight_ref, str) or "HCES 2023-24" not in weight_ref:
        raise WeightValidationError(
            "official division weights weight_reference_period must cite HCES 2023-24")
    if not isinstance(payload.get("price_reference_period"), str) \
            or not payload["price_reference_period"].strip():
        raise WeightValidationError(
            "official division weights price_reference_period is required")

    source = payload.get("source")
    if not isinstance(source, dict) or not source:
        raise WeightValidationError(
            "official division weights missing source provenance metadata")
    for field in ("source_url", "version", "annexure", "linked_workbook_url",
                  "publisher", "publication", "annexure_title", "faq_url",
                  "workbook_sha256"):
        value = source.get(field)
        if not isinstance(value, str) or not value.strip():
            raise WeightValidationError(
                f"official division weights source field '{field}' must be non-empty")

    provenance = payload.get("provenance")
    if not isinstance(provenance, dict) or not provenance:
        raise WeightValidationError(
            "official division weights missing provenance metadata")
    for field in ("licence", "verification"):
        value = provenance.get(field)
        if not isinstance(value, str) or not value.strip():
            raise WeightValidationError(
                f"official division weights provenance field '{field}' must be non-empty")

    divisions = payload.get("divisions")
    if not isinstance(divisions, dict) or not divisions:
        raise WeightValidationError(
            "official division weights missing divisions mapping")
    expected = set(REQUIRED_DIVISION_CODES)
    missing = sorted(expected - set(divisions))
    extra = sorted(set(divisions) - expected)
    if missing:
        raise WeightValidationError(
            f"official division weights missing required division(s): {missing}")
    if extra:
        raise WeightValidationError(
            f"official division weights contain unexpected division(s): {extra}")

    for code in REQUIRED_DIVISION_CODES:
        node = divisions.get(code)
        if not isinstance(node, dict):
            raise WeightValidationError(
                f"official division weights entry for division {code} must be an object")
        if not isinstance(node.get("name"), str) or not node["name"].strip():
            raise WeightValidationError(
                f"official division weights division {code} is missing its name")
        weights = node.get("weights")
        if not isinstance(weights, dict):
            raise WeightValidationError(
                f"official division weights division {code} is missing weights")
        for sector in WEIGHT_SECTORS:
            value = weights.get(sector)
            if not _is_number(value) or float(value) <= 0.0:
                raise WeightValidationError(
                    f"invalid weight for division {code} sector {sector}: "
                    f"{value!r} (weights must be positive numbers)")
            weights[sector] = float(value)
        pair_sum = weights["Rural"] + weights["Urban"]
        if abs(pair_sum - weights["Combined"]) > 1e-6:
            raise WeightValidationError(
                f"division {code} Rural + Urban weights do not sum to Combined "
                f"(sum {pair_sum} != {weights['Combined']})")

    combined_total = sum(float(divisions[c]["weights"]["Combined"])
                         for c in REQUIRED_DIVISION_CODES)
    if abs(combined_total - 100.0) > 1e-6:
        raise WeightValidationError(
            f"Combined division weights sum to {combined_total}, expected 100 "
            "(sum check failed)")
    return payload


def weight_provenance(weights_data: dict) -> dict:
    """Small JSON-safe provenance block attached to weighted evidence bundles."""
    source = weights_data.get("source") or {}
    prov = weights_data.get("provenance") or {}
    return {
        "annexure": source.get("annexure"),
        "annexure_title": source.get("annexure_title"),
        "source_url": source.get("source_url"),
        "linked_workbook_url": source.get("linked_workbook_url"),
        "faq_url": source.get("faq_url"),
        "version": source.get("version"),
        "publisher": source.get("publisher"),
        "publication": source.get("publication"),
        "workbook_sha256": source.get("workbook_sha256"),
        "licence": prov.get("licence"),
        "verification": prov.get("verification"),
        "scope": prov.get("scope"),
        "base_year": weights_data.get("base_year"),
        "price_reference_period": weights_data.get("price_reference_period"),
        "weight_reference_period": weights_data.get("weight_reference_period"),
        "geography": weights_data.get("geography"),
    }


def weights_for_sector(weights_data: dict, sector: str = "Combined") -> dict[str, float]:
    """Return division weights for one sector; caller normalises when aggregating."""
    if sector not in WEIGHT_SECTORS:
        raise WeightValidationError(
            f"unsupported weight sector {sector!r}; expected one of {WEIGHT_SECTORS}")
    divisions = weights_data.get("divisions") if isinstance(weights_data, dict) else None
    if not isinstance(divisions, dict) or not divisions:
        raise WeightValidationError("official weights data has no divisions mapping")
    out: dict[str, float] = {}
    for code, node in divisions.items():
        weights = (node or {}).get("weights") if isinstance(node, dict) else None
        value = (weights or {}).get(sector) if isinstance(weights, dict) else None
        if not _is_number(value) or float(value) <= 0.0:
            raise WeightValidationError(
                f"invalid {sector} weight for division {code}: {value!r}")
        out[code] = float(value)
    return out


def weighted_index(indices: dict[str, float], weights: dict[str, float],
                   include_codes=None) -> float:
    """Weighted arithmetic mean of indices: Σ(w_i × I_i) / Σ(w_i).

    Weights are normalised over the included codes, so sector columns that
    total below 100 (Annexure 5.3a Rural/Urban) and exclusions work correctly.
    """
    if not isinstance(indices, dict) or not isinstance(weights, dict):
        raise ValueError("indices and weights must be mappings")
    codes = list(weights.keys()) if include_codes is None else list(include_codes)
    if not codes:
        raise ValueError("no codes selected for weighted index")
    total_w = 0.0
    total_wi = 0.0
    for code in codes:
        if code not in weights:
            raise ValueError(f"missing weight for code {code!r}")
        if code not in indices:
            raise ValueError(f"missing index for code {code!r}")
        w, value = weights[code], indices[code]
        if not _is_number(w) or float(w) <= 0.0:
            raise ValueError(f"invalid weight for code {code!r}: {w!r}")
        if not _is_number(value):
            raise ValueError(f"invalid index for code {code!r}: {value!r}")
        wf, vf = float(w), float(value)
        total_w += wf
        total_wi += wf * vf
    if total_w <= 0.0:
        raise ValueError("weights must sum to a positive number")
    return total_wi / total_w


def _aligned_indices(indices: dict[str, float], codes: list[str],
                     label: str) -> dict[str, float]:
    if not isinstance(indices, dict):
        raise ValueError(f"{label} indices must be a mapping")
    out: dict[str, float] = {}
    for code in codes:
        if code not in indices:
            raise ValueError(f"missing {label} index for code {code!r}")
        value = indices[code]
        if not _is_number(value) or float(value) <= 0.0:
            raise ValueError(f"invalid {label} index for code {code!r}: {value!r}")
        out[code] = float(value)
    return out


def reconcile_components(components: dict[str, float], calculated_headline: float,
                         published_headline: float,
                         *, tolerance_pp: float = RECONCILIATION_TOLERANCE_PP) -> dict:
    """Check components sum to the calculated headline AND that the calculated
    headline reconciles with the published headline within rounding tolerance."""
    component_sum = sum(float(v) for v in (components or {}).values())
    calculated = float(calculated_headline)
    published = float(published_headline)
    component_gap = abs(component_sum - calculated)
    headline_gap = abs(calculated - published)
    tol = float(tolerance_pp)
    passed = bool(component_gap <= tol + 1e-12 and headline_gap <= tol + 1e-12)
    return {
        "passed": passed,
        "component_sum_pp": component_sum,
        "calculated_headline_pp": calculated,
        "published_headline_pp": published,
        "component_gap_pp": component_gap,
        "absolute_gap_pp": headline_gap,
        "tolerance_pp": tol,
        "tolerance_basis": (
            "Published CPI figures are rounded to 2 decimal places; a 0.02 "
            "percentage-point tolerance covers rounding in the published division "
            "indices and headline (observed All-India index-based gap <= 0.0061 pp; "
            "averaging rounded division YoY rates would exceed it)."
        ),
    }


def _contribution_breakdown(current_indices: dict[str, float],
                            prior_indices: dict[str, float],
                            wmap: dict[str, float], weight_total: float) -> dict:
    codes = sorted(wmap)
    cur = _aligned_indices(current_indices, codes, "current")
    pri = _aligned_indices(prior_indices, codes, "prior-year")
    agg_cur = weighted_index(cur, wmap)
    agg_pri = weighted_index(pri, wmap)
    rate = (agg_cur / agg_pri - 1.0) * 100.0
    contributions = {
        code: (wmap[code] / weight_total) * (cur[code] - pri[code]) / agg_pri * 100.0
        for code in codes
    }
    return {
        "current": cur,
        "prior": pri,
        "aggregate_current": agg_cur,
        "aggregate_prior": agg_pri,
        "rate_pct": rate,
        "contributions": contributions,
    }


def contributions_to_inflation(current_indices: dict[str, float],
                               prior_indices: dict[str, float],
                               weights_data: dict, *, sector: str = "Combined",
                               published_headline: float | None = None) -> dict:
    """Exact index-level contributions to the LEVEL of headline YoY inflation.

    contribution_i = (w_i / Σw) × (I_i,t - I_i,t-12) / I_agg,t-12 × 100
    """
    wmap = weights_for_sector(weights_data, sector)
    weight_total = sum(wmap.values())
    breakdown = _contribution_breakdown(current_indices, prior_indices, wmap, weight_total)
    codes = sorted(wmap)
    divisions = weights_data.get("divisions") or {}
    ranked = []
    for code in codes:
        ranked.append({
            "code": code,
            "name": (divisions.get(code) or {}).get("name") or code,
            "weight": wmap[code],
            "weight_pct": wmap[code] / weight_total * 100.0,
            "index_current": breakdown["current"][code],
            "index_prior": breakdown["prior"][code],
            "contribution_pp": breakdown["contributions"][code],
        })
    ranked.sort(key=lambda row: (-row["contribution_pp"], row["code"]))
    calculated = breakdown["rate_pct"]
    headline = {
        "calculated_yoy_inflation_pct": calculated,
        "weighted_index_current": breakdown["aggregate_current"],
        "weighted_index_prior": breakdown["aggregate_prior"],
        "weight_denominator": weight_total,
    }
    reconciliation = None
    if published_headline is not None:
        published = float(published_headline)
        headline["published_yoy_inflation_pct"] = published
        reconciliation = reconcile_components(
            breakdown["contributions"], calculated, published)
    else:
        headline["published_yoy_inflation_pct"] = None
    return {
        "semantics": "contribution to inflation",
        "unit": "percentage points of headline YoY inflation",
        "sector": sector,
        "causal_claim": False,
        "distinction": (
            "Contributions to the level of headline YoY inflation; not contribution "
            "to change in inflation, and not a causal claim."
        ),
        "headline": headline,
        "contributions": breakdown["contributions"],
        "ranked": ranked,
        "reconciliation": reconciliation,
        "weight_provenance": weight_provenance(weights_data),
    }


def contributions_to_change_in_inflation(
        current_indices: dict[str, float],
        previous_indices: dict[str, float],
        current_prior_year_indices: dict[str, float],
        previous_prior_year_indices: dict[str, float],
        weights_data: dict, *, sector: str = "Combined",
        published_headline: float | None = None,
        published_previous_headline: float | None = None) -> dict:
    """Contributions to the CHANGE in headline YoY inflation between two months.

    Each division's current and previous YoY contribution is computed at its
    own year-ago weighted aggregate, then differenced:
    change_i = contribution_i,t - contribution_i,t-1; Σ change_i = Δ headline.
    """
    wmap = weights_for_sector(weights_data, sector)
    weight_total = sum(wmap.values())
    codes = sorted(wmap)
    cur = _contribution_breakdown(current_indices, current_prior_year_indices,
                                  wmap, weight_total)
    prev = _contribution_breakdown(previous_indices, previous_prior_year_indices,
                                   wmap, weight_total)
    divisions = weights_data.get("divisions") or {}
    changes = {code: cur["contributions"][code] - prev["contributions"][code]
               for code in codes}
    ranked = []
    for code in codes:
        ranked.append({
            "code": code,
            "name": (divisions.get(code) or {}).get("name") or code,
            "weight": wmap[code],
            "weight_pct": wmap[code] / weight_total * 100.0,
            "current_contribution_pp": cur["contributions"][code],
            "previous_contribution_pp": prev["contributions"][code],
            "change_pp": changes[code],
            "current_index": cur["current"][code],
            "current_prior_year_index": cur["prior"][code],
            "previous_index": prev["current"][code],
            "previous_prior_year_index": prev["prior"][code],
        })
    ranked.sort(key=lambda row: (-row["change_pp"], row["code"]))
    calculated_change = cur["rate_pct"] - prev["rate_pct"]
    headline = {
        "current_yoy_inflation_pct": cur["rate_pct"],
        "previous_yoy_inflation_pct": prev["rate_pct"],
        "calculated_change_pp": calculated_change,
        "current_weighted_index": cur["aggregate_current"],
        "current_prior_year_weighted_index": cur["aggregate_prior"],
        "previous_weighted_index": prev["aggregate_current"],
        "previous_prior_year_weighted_index": prev["aggregate_prior"],
        "weight_denominator": weight_total,
    }
    reconciliation = None
    if published_headline is not None and published_previous_headline is not None:
        pub_cur = float(published_headline)
        pub_prev = float(published_previous_headline)
        published_change = pub_cur - pub_prev
        headline.update({
            "published_current_yoy_inflation_pct": pub_cur,
            "published_previous_yoy_inflation_pct": pub_prev,
            "published_change_pp": published_change,
        })
        reconciliation = reconcile_components(
            changes, calculated_change, published_change)
    else:
        headline.update({
            "published_current_yoy_inflation_pct": (
                float(published_headline) if published_headline is not None else None),
            "published_previous_yoy_inflation_pct": (
                float(published_previous_headline)
                if published_previous_headline is not None else None),
            "published_change_pp": None,
        })
    return {
        "semantics": "contribution to change in inflation",
        "unit": "percentage points change in headline YoY inflation",
        "sector": sector,
        "causal_claim": False,
        "distinction": (
            "Contributions to the change in headline YoY inflation between the two "
            "months; not the level contribution to headline inflation, and not a "
            "causal claim."
        ),
        "headline": headline,
        "changes": changes,
        "ranked": ranked,
        "reconciliation": reconciliation,
        "weight_provenance": weight_provenance(weights_data),
    }


def weighted_core_inflation(current_indices: dict[str, float],
                            prior_indices: dict[str, float],
                            weights_data: dict, *, sector: str = "Combined",
                            excluded_codes=CORE_EXCLUDED_DIVISIONS,
                            published_headline: float | None = None) -> dict:
    """Weighted index-based analytical core measure excluding given divisions.

    Never presented as official MoSPI core inflation: MoSPI does not publish
    an official core series, and excluding division 04 removes housing/water/
    electricity in addition to fuel/gas.
    """
    wmap = weights_for_sector(weights_data, sector)
    codes = sorted(wmap)
    cur = _aligned_indices(current_indices, codes, "current")
    pri = _aligned_indices(prior_indices, codes, "prior-year")
    excluded = tuple(code for code in excluded_codes if code in wmap)
    included = [code for code in codes if code not in set(excluded)]
    if not included:
        raise ValueError("no divisions remain after exclusions")
    idx_cur = weighted_index(cur, wmap, include_codes=included)
    idx_pri = weighted_index(pri, wmap, include_codes=included)
    if idx_pri <= 0.0:
        raise ValueError("prior-year weighted core index must be positive")
    rate = (idx_cur / idx_pri - 1.0) * 100.0
    total_w = sum(wmap.values())
    included_w = sum(wmap[code] for code in included)
    excluded_w = total_w - included_w
    caveat = (
        "Transparent weighted analytical measure derived from official CPI 2024 "
        "division indices and Annexure 5.3a weights; it is not an official MoSPI "
        "core inflation series (MoSPI does not publish an official core inflation "
        "series). Excluded divisions are 01 (Food and beverages) and 04 (Housing, "
        "water, electricity, gas and other fuels): excluding division 04 removes "
        "housing, water and electricity as well as fuel/gas, so it is not purely "
        "a food and fuel/energy exclusion."
    )
    provenance = weight_provenance(weights_data)
    reconciliation = None
    if published_headline is not None:
        agg_cur = weighted_index(cur, wmap)
        agg_pri = weighted_index(pri, wmap)
        full_rate = (agg_cur / agg_pri - 1.0) * 100.0
        full_contribs = {
            code: (wmap[code] / total_w) * (cur[code] - pri[code]) / agg_pri * 100.0
            for code in codes
        }
        reconciliation = reconcile_components(
            full_contribs, full_rate, float(published_headline))
    return {
        "rate_pct": rate,
        "sector": sector,
        "included_codes": included,
        "excluded_codes": excluded,
        "weights_loaded": True,
        "is_official_core": False,
        "official_definition_match": False,
        "caveat": caveat,
        "included_weight_pct": included_w / total_w * 100.0,
        "excluded_weight_pct": excluded_w / total_w * 100.0,
        "weighted_index_current": idx_cur,
        "weighted_index_prior": idx_pri,
        "reconciliation": reconciliation,
        "weight_provenance": provenance,
    }


def mom_changes(series_rows: list[dict]) -> list[dict]:
    out = []
    for a, b in zip(series_rows, series_rows[1:]):
        if b["period_code"] > a["period_code"]:
            out.append({"period_code": b["period_code"],
                        "value": round(b["value"] - a["value"], 4),
                        "from_period": a["period_code"]})
    return out


def trend_summary(rows: list[dict]) -> dict:
    if not rows: return {}
    vals = [r["value"] for r in rows]
    return {"n": len(rows), "start": rows[0]["period_code"], "end": rows[-1]["period_code"],
            "start_value": vals[0], "end_value": vals[-1],
            "change": round(vals[-1] - vals[0], 4),
            "min": {"period": rows[vals.index(min(vals))]["period_code"], "value": min(vals)},
            "max": {"period": rows[vals.index(max(vals))]["period_code"], "value": max(vals)}}


def movement_share(rows: list[dict]) -> dict:
    """Share of total absolute index-point movement — explicitly NOT a causal
    contribution (§21: 'biggest price movement' != 'largest causal contribution')."""
    t = trend_summary(rows)
    total = sum(abs(r["value"]) for r in mom_changes(rows)) if rows else 0
    lead = max(mom_changes(rows), key=lambda r: abs(r["value"]), default=None)
    return {"total_abs_movement": round(total, 4), "largest_single_month_move": lead,
            "note": "movement share describes observed change only; it is not causal attribution",
            **t}
