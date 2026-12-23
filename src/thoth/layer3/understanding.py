"""IR Component 1 — Query Understanding (§19.1).

Deterministic parser (LLM adapter may enrich later; core must run offline).
Ambiguity is surfaced, never silently resolved: "did inflation increase in
June?" without YoY/MoM specification is a clarification case (§19.1)."""
from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

from thoth.canonical.constants import MONTH_TO_NUM as MONTHS
from thoth.canonical.geographies import TEXT_ALIASES
from thoth.layer3.query_normalize import (
    NUMBER_TOKEN_RE, normalize_question, parse_int, parse_number,
)

# longest alias first so "nct of delhi" beats "delhi", "uttar pradesh" beats "pradesh" fragments
_ALIASES = {
    **TEXT_ALIASES,
    # Common older/concatenated Indian state names.
    "orissa": "ODISHA",
    "pondicherry": "PUDUCHERRY",
    "uttaranchal": "UTTARAKHAND",
    "tamilnadu": "TAMIL_NADU",
}
GEOGRAPHIES = sorted(_ALIASES.items(), key=lambda kv: -len(kv[0]))

CATEGORIES = [("food and beverages", "01"), ("food", "01"), ("paan", "02"), ("tobacco", "02"),
              ("clothing and footwear", "03"), ("clothing", "03"), ("footwear", "03"),
              ("housing", "04"), ("water, electricity", "04"), ("furnishings", "05"),
              ("household equipment", "05"), ("health", "06"), ("transport", "07"),
              ("information and communication", "08"), ("recreation", "09"),
              ("education", "10"), ("restaurants", "11"), ("personal care", "13"),
              ("general", "GEN"), ("headline", "GEN")]

# Informal/colloquial category phrases -> canonical classification codes.
COLLOQUIAL_CATEGORIES = [
    (r"\beating\s+out\b|\bdining\s+out\b|\brestaurants?\b|\bhotels?\b", "11",
     "Restaurants and accommodation services"),
    (r"\bveggies?\b|\bvegetables?\b", "01.1.7",
     "Vegetables, tubers, plantains, cooking bananas and pulses"),
    (r"\bpulses?\b", "01.1.7.6", "Pulses"),
    (r"\bspices?\b", "01.1.9.4", "Spices, culinary herbs and seeds"),
    (r"\bfuel(?:s)?(?:\s+and\s+light)?\b", "04.5", "Electricity, gas and other fuels"),
]
SECTOR_ALIASES = {
    "Rural": (r"\brural\b", r"\bvillages?\b", r"\bcountryside\b"),
    "Urban": (r"\burban\b", r"\bcities\b", r"\bcity\b", r"\btowns?\b"),
    "Combined": (r"\bcombined\b",),
}

INTENTS = [
    ("HIERARCHY", ["directly above", "sits above", "belong under", "hierarchy", "parent categor", "how many divisions", "how many categories", "which category", "items under", "subcategories"]),
    ("METHODOLOGY", ["how is", "how do you calculate", "calculated", "methodology", "formula", "base year", "what does"]),
    ("DATA_QUALITY", ["provisional", "final or", "release status", "next release", "release due", "cpi release", "imputation", "quality"]),
    ("AVAILABILITY", ["available", "coverage", "which months", "do you have", "dataset exists"]),
    ("PREDICTION", ["will ", "forecast", "predict", "next month's inflation", "expected to"]),
    ("CAUSAL_ANALYSIS", ["why did", "why has", "what caused", "caused by", "led to", "contributed", "factors", "driver", "reason for"]),
    ("EXPLANATION", ["explain", "what happened", "contributed the most"]),
    ("COMPARISON", ["compare", "versus", " vs ", "difference between", "higher than"]),
    ("TREND", ["trend", "over time", "monthly", "highest", "lowest", "show the", "from ", "between", "increase", "decrease", "rise", "fall", "associated", "supported predictive", "supported contemporaneous", "temporal precedence"])
]


class ParsedQuery(BaseModel):
    question: str
    intent: str = "LOOKUP"
    indicator: str | None = None       # CPI_INDEX | CPI_INFLATION_YOY (CPI hints)
    indicator_hint: str | None = None  # generic hint, planner validates vs catalogue
    measurement: str | None = None     # INDEX | YOY_INFLATION | MOM_CHANGE
    geography_code: str = "ALL_INDIA"
    geography_name: str = "All India"
    sector: str = "Combined"
    category_code: str | None = None
    category_name: str | None = None
    period_code: str | None = None     # single month lookup
    period_start: str | None = None
    period_end: str | None = None
    comparison_geography: str | None = None
    wants_absolute_price: bool = False  # 'average price', 'price per kg' — NOT an inflation rate
    ambiguities: list[str] = Field(default_factory=list)
    analysis: str | None = None
    geography_codes: list[str] = Field(default_factory=list)
    category_codes: list[str] = Field(default_factory=list)
    top_n: int | None = None
    threshold: float | None = None
    level_filter: str | None = None
    list_all_periods: bool = False
    relative_period: str | None = None


def _periods_in(text: str) -> list[str]:
    out = []
    for mname, mnum in MONTHS.items():
        for mm in re.finditer(rf"\b{mname}\b(\s+\d{{4}})?", text):
            out.append((mm.start(), mname, mnum, mm.group(1)))
    # year attached after month name; bare years handled by caller ranges
    res = []
    for pos, mname, mnum, yr in out:
        year = int(yr) if yr else None
        res.append((pos, mnum, year, mname))
    return res


def parse_question(question: str, context: dict | None = None) -> ParsedQuery:
    ctx = context or {}
    t = normalize_question(question).lower()
    pq = ParsedQuery(question=question)

    # intent
    for intent, kws in INTENTS:
        if any(k in t for k in kws):
            pq.intent = intent
            break
    # causal-ish phrasing layered on trend
    if any(k in t for k in ("why", "caused", "contributed", "factors")) and pq.intent in ("TREND", "LOOKUP"):
        pq.intent = "CAUSAL_ANALYSIS"
    if any(k in t for k in ("association", "predictive relationship", "temporal precedence", "granger", "evidence status", "evidence label", "temporal scope", "supported relationships", "would be affected", "with what lag")):
        pq.intent = "CAUSAL_ANALYSIS"

    # geography (collect all mentions; primary remains the longest alias match)
    geos_found: list[str] = []
    for name, code in GEOGRAPHIES:
        if name in t:
            if pq.geography_code == "ALL_INDIA" and not geos_found:
                pq.geography_code = code
                pq.geography_name = name.title() if code != "ALL_INDIA" else "All India"
            if code not in geos_found:
                geos_found.append(code)
    if pq.geography_code == "ALL_INDIA" and geos_found:
        pq.geography_code = geos_found[0]
        if pq.geography_code != "ALL_INDIA":
            pq.geography_name = next((name.title() for name, code in GEOGRAPHIES
                                      if code == pq.geography_code), pq.geography_code)
    # comparison geography (second geography mention)
    if pq.intent == "COMPARISON" and len(geos_found) > 1:
        pq.comparison_geography = next((g for g in geos_found if g != pq.geography_code), None)
        if pq.geography_code == "ALL_INDIA" and pq.comparison_geography:
            pq.geography_code, pq.comparison_geography = pq.comparison_geography, "ALL_INDIA"
    pq.geography_codes = geos_found or [pq.geography_code]

    # sector (canonical words plus rural/urban synonyms)
    for sec, patterns in SECTOR_ALIASES.items():
        if any(re.search(pat, t) for pat in patterns):
            pq.sector = sec
            break

    # category (longest canonical match wins; collect every mention)
    canonical_matches = []
    for name, code in CATEGORIES:
        for m in re.finditer(rf"\b{re.escape(name)}\b", t):
            canonical_matches.append((m.start(), m.end() - m.start(), code, name))
    best = max(canonical_matches, key=lambda x: (x[1], -x[0]), default=None)

    colloquial_matches = []
    for pat, code, name in COLLOQUIAL_CATEGORIES:
        for m in re.finditer(pat, t):
            colloquial_matches.append((m.start(), m.end() - m.start(), code, name))

    explicit_matches = []
    for m in re.finditer(r"\bdivision\s+code\s*['\"]?(\d{2})['\"]?", t):
        explicit_matches.append((m.start(), 2, m.group(1), f"Division {m.group(1)}"))

    all_cat_matches = sorted(canonical_matches + colloquial_matches + explicit_matches,
                             key=lambda x: (x[0], -x[1]))
    category_codes: list[str] = []
    name_by_code: dict[str, str] = {}
    for _, _, code, name in all_cat_matches:
        if code not in category_codes:
            category_codes.append(code)
        name_by_code.setdefault(code, name)

    if explicit_matches:
        chosen = explicit_matches[0][2]
    elif best:
        chosen = best[2]
    elif colloquial_matches:
        # If a broad phrase is combined with a narrower child (veggies + pulses),
        # answer the broad parent rather than the narrower child.
        c_codes = [x[2] for x in sorted(colloquial_matches, key=lambda x: x[0])]
        parents = [c for c in c_codes
                   if all(o == c or o.startswith(c + ".") for o in c_codes)]
        chosen = (parents[0] if parents else c_codes[0])
    else:
        chosen = None
    if chosen:
        pq.category_code = chosen
        pq.category_name = (name_by_code.get(chosen) or
                            ("CPI (General)" if chosen == "GEN" else chosen)).title()
        if chosen == "GEN":
            pq.category_name = "CPI (General)"
        elif chosen == "01" and name_by_code.get(chosen) == "food and beverages":
            pq.category_name = "Food and beverages"
    elif "cpi" in t:
        pq.category_code, pq.category_name = "GEN", "CPI (General)"
    pq.category_codes = category_codes or ([pq.category_code] if pq.category_code else [])

    # measurement / indicator
    if "month-on-month" in t or "mom" in t or "month over month" in t:
        pq.measurement, pq.indicator = "MOM_CHANGE", "CPI_INDEX"
    elif ("inflation" in t or "year-over-year" in t or "year over year" in t
          or "yoy" in t or "price surge" in t):
        pq.measurement, pq.indicator = "YOY_INFLATION", "CPI_INFLATION_YOY"
    elif "index" in t:
        pq.measurement, pq.indicator = "INDEX", "CPI_INDEX"

    # periods (a Base Year mention is classification metadata, not a query period)
    period_text = re.sub(r"\bbase\s+year\s*[:=]?\s*\(?\s*20\d{2}\)?", " ", t)
    period_text = re.sub(r"\b20\d{2}\s+base\s+year\b", " ", period_text)
    found = _periods_in(period_text)
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", period_text)]
    resolved = []
    for pos, mnum, yr, mname in found:
        y = yr or (years[0] if years else None)
        if y:
            resolved.append((pos, mnum, y))
    codes = [f"{y:04d}-{m:02d}" for _, m, y in resolved]

    normalized = re.sub(r"[–—−]", "-", t)
    qm = re.search(r"\bq([1-4])\s*(?:-|to|through)\s*q([1-4])\b", normalized)
    if not qm:
        qm = re.search(r"\bq([1-4])\b", normalized)
    quarter_range = None
    quarter_rel = None
    if qm:
        qs = int(qm.group(1))
        has_range = qm.lastindex and qm.lastindex >= 2 and qm.group(2)
        qe = int(qm.group(2)) if has_range else qs
        quarter_rel = f"quarter:{qs}-{qe}" if has_range else f"quarter:{qs}"
        if years and qe >= qs:
            quarter_range = (f"{years[0]:04d}-{(qs - 1) * 3 + 1:02d}",
                             f"{years[0]:04d}-{qe * 3:02d}")

    if quarter_range:
        pq.period_start, pq.period_end = quarter_range
        pq.period_code = pq.period_end
        if pq.intent in ("LOOKUP", "COMPARISON"):
            pq.intent = "TREND"
    elif len(codes) >= 2:
        pq.period_start, pq.period_end = codes[0], codes[-1]
        pq.period_code = pq.period_end
        if codes[0] != codes[-1] and pq.intent == "LOOKUP":
            pq.intent = "TREND"
    elif len(codes) == 1:
        pq.period_code = pq.period_start = pq.period_end = codes[0]
    elif years:
        # Year-only question ("inflation rate of India in 2025") is a full-year
        # trend, not a clarification case.
        pq.period_start, pq.period_end = f"{years[0]}-01", f"{years[0]}-12"
        pq.period_code = pq.period_end
        if pq.intent in ("LOOKUP", "COMPARISON"):
            pq.intent = "TREND"
    else:
        # No explicit year/month resolved: detect relative period phrases.
        relative = None
        lm = re.search(
            rf"\b(?:last|past|previous|preceding|recent)\s+(?:a\s+)?"
            rf"({NUMBER_TOKEN_RE})(?:\s+of)?\s+months?\b", t)
        if lm:
            n = parse_int(lm.group(1))
            if n and n >= 1:
                relative = f"latest:{n}"
        if relative is None and re.search(r"\b(?:year[\s-]*to[\s-]*date|ytd)\b", t):
            relative = "ytd"
        if relative is None and re.search(r"\b(?:last|previous|prior)\s+year\b", t):
            relative = "prev-year"
        if relative is None and quarter_rel:
            relative = quarter_rel
        if relative is None and found:
            ordered = sorted(found, key=lambda x: x[0])
            distinct_nums = []
            for _, mnum, _, _ in ordered:
                if mnum not in distinct_nums:
                    distinct_nums.append(mnum)
            if len(distinct_nums) == 1:
                relative = f"month:{distinct_nums[0]}"
            elif len(distinct_nums) >= 2:
                relative = f"months:{distinct_nums[0]}-{distinct_nums[-1]}"
        if relative:
            pq.relative_period = relative
            if relative.startswith("latest:") and (parse_int(relative.split(":", 1)[1]) or 0) > 1 \
                    and pq.intent == "LOOKUP":
                pq.intent = "TREND"
            elif relative.startswith("months:"):
                a, _, b = relative.split(":", 1)[1].partition("-")
                if a != b and pq.intent == "LOOKUP":
                    pq.intent = "TREND"
            elif relative.startswith("quarter:") and pq.intent == "LOOKUP":
                pq.intent = "TREND"

    # Special deterministic analyses (derived from the query shape, without
    # calling any model). These enrich the parsed intent for the answer layer.
    _core_excl = (
        re.search(r"\b(?:exclud\w*|excl\.?|less|minus|without)\b", t)
        or re.search(r"\b(?:strip(?:ping|ped|s)?|remov(?:e|ing|ed)|leav(?:e|ing))\s+out\b", t)
    )
    if re.search(r"\bcore\b", t) and _core_excl:
        pq.analysis = "core_inflation"
    tm = re.search(rf"\btop\s+({NUMBER_TOKEN_RE})\b", t)
    top_n = parse_int(tm.group(1)) if tm else None
    if tm and top_n and ("state" in t or "union territor" in t):
        pq.analysis = "top_n_ranking"
        pq.top_n = top_n
    if ((re.search(r"\b(?:exceed(?:s|ed|ing)?|beat(?:s|ing)?|surpass(?:es|ed|ing)?|"
                   r"outperform(?:s|ed|ing)?|above|higher than|greater than)\b", t))
            and ("all india" in t or "all-india" in t or "national" in t)
            and ("state" in t or "union territor" in t)):
        pq.analysis = "benchmark_exceedance"
    if ("division" in t and "urban" in t and "rural" in t
            and re.search(r"\b(?:difference|differ|spread|gap)\b", t)):
        pq.analysis = "sector_spread"
        pq.intent = "COMPARISON"
    if (re.search(r"\b(?:show|list)\b", t) and "monthly" in t
            and re.search(r"\b(?:from|through|between)\b", t)):
        pq.analysis = "monthly_listing"
        pq.list_all_periods = True
    threshold_match = re.search(
        rf"\b(?:above|over|greater than|more than|exceeding)\s+"
        rf"({NUMBER_TOKEN_RE})\s*(?:%|percent\b)", t)
    threshold_val = parse_number(threshold_match.group(1)) if threshold_match else None
    if threshold_match and threshold_val is not None and ("item" in t or "items" in t) \
            and ("division" in t or "under" in t):
        pq.analysis = "leaf_item_threshold"
        pq.threshold = float(threshold_val)
        pq.level_filter = "item"
    if (re.search(r"\bsub[\s-]?class(?:es)?\b", t)
            and ("how many" in t or "distinct" in t) and "division" in t):
        pq.analysis = "distinct_subclass_counts"
        pq.intent = "HIERARCHY"
        pq.period_start = pq.period_end = pq.period_code = None
    if ((re.search(r"\btrend(?:ing)?\b", t))
            and ("socioeconomic" in t or "weather" in t or "mandi" in t)):
        pq.analysis = "trend_external_context"
    if ((re.search(r"\bquarters?\b", t) or re.search(r"\bq[1-4]\b", normalized))
            and ("imput" in t or "flagged" in t)):
        pq.analysis = "quarterly_comparison_imputation"

    # Ambiguity policy: never silently assume, but rarely block. Directional
    # questions are answered with BOTH labelled measures (published YoY
    # inflation + MoM index change) instead of a clarification round-trip.
    # A missing period defaults (explicitly, in the answer) to the latest
    # loaded month. Clarify only when nothing at all is specified.
    if pq.intent == "LOOKUP" and not codes and not years and pq.indicator is None \
            and pq.category_code is None and pq.analysis is None:
        pq.ambiguities.append("please specify a measure (e.g. CPI inflation or CPI index) and, "
                              "if you can, a period — otherwise I will use the latest loaded month")
    # (Missing period alone is NOT an ambiguity: the answer layer defaults to
    # the latest loaded month and says so explicitly.)

    # absolute-price intent: "average onion price", "price per kg", "rs/kg".
    # CPI publishes an index, not ₹/kg — flagging this prevents silently
    # substituting an inflation rate for a price level. "price surge" is a
    # change/rate phrasing, not an absolute price request.
    price_request = re.search(r"\b(price|prices|per kg|per kilo|rs\.?|rupees)\b", t)
    rate_wording = re.search(
        r"\b(?:year[- ]over[- ]year|yoy|price\s+(?:surge|rise|increase|change|growth|trend|index))\b", t)
    if price_request and "inflation" not in t and not rate_wording:
        pq.wants_absolute_price = True

    # generic indicator hints (planner validates against loaded catalogue)
    if "rain" in t:
        pq.indicator_hint = "RAINFALL_MM"
    if "temperature" in t:
        pq.indicator_hint = pq.indicator_hint or "TEMPERATURE"

    # context overrides (follow-up resolution)
    if ctx.get("measurement"):
        pq.measurement = ctx["measurement"]; pq.ambiguities = [a for a in pq.ambiguities if "measurement unspecified" not in a]
        pq.indicator = "CPI_INFLATION_YOY" if pq.measurement == "YOY_INFLATION" else pq.indicator
    for k in ("geography_code", "category_code", "sector", "period_code"):
        if ctx.get(k):
            setattr(pq, k, ctx[k])
    if ctx.get("period_code"):
        pq.relative_period = None
    if ctx.get("geography_code"):
        pq.geography_codes = [ctx["geography_code"]]
    return pq
