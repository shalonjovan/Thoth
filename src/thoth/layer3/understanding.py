"""IR Component 1 — Query Understanding (§19.1).

Deterministic parser (LLM adapter may enrich later; core must run offline).
Ambiguity is surfaced, never silently resolved: "did inflation increase in
June?" without YoY/MoM specification is a clarification case (§19.1)."""
from __future__ import annotations

import re
from datetime import date
from typing import Literal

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

SECTOR_ALIASES = {
    "Rural": (r"\brural\b", r"\bvillages?\b", r"\bcountryside\b"),
    "Urban": (r"\burban\b", r"\bcities\b", r"\bcity\b", r"\btowns?\b"),
    "Combined": (r"\bcombined\b",),
}

INTENTS = [
    ("HIERARCHY", ["directly above", "sits above", "belong under", "hierarchy", "parent categor", "how many divisions", "how many categories", "which category", "items under", "subcategories"]),
    ("METHODOLOGY", ["how is", "how do you calculate", "calculated", "methodology", "formula", "what does"]),
    ("DATA_QUALITY", ["provisional", "final or", "release status", "next release", "release due", "cpi release", "imputation", "quality"]),
    ("AVAILABILITY", ["available", "coverage", "which months", "do you have", "dataset exists"]),
    ("PREDICTION", ["will ", "forecast", "predict", "next month's inflation", "expected to"]),
    ("CAUSAL_ANALYSIS", ["why did", "why has", "what caused", "caused by", "led to", "contributed", "factors", "driver", "reason for"]),
    ("EXPLANATION", ["explain", "what happened", "contributed the most"]),
    ("COMPARISON", ["compare", "versus", " vs ", "difference between", "higher than"]),
    ("TREND", ["trend", "over time", "monthly", "highest", "lowest", "show the", "from ", "between", "increase", "decrease", "rise", "fall", "associated", "supported predictive", "supported contemporaneous", "temporal precedence"])
]


class StatisticalRequest(BaseModel):
    """Data-independent specification for a deterministic statistical operation."""

    operation: Literal[
        "lookup", "series", "rank", "compare",
        "threshold", "group_count", "period_aggregate", "weighted",
    ]
    dimensions: dict[str, object] = Field(default_factory=dict)
    filters: dict[str, object] = Field(default_factory=dict)
    group_by: str | list[str] | None = None
    aggregation: str | None = None
    comparator: str | None = None
    threshold: float | None = None
    excluded_codes: list[str] = Field(default_factory=list)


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
    statistical_request: StatisticalRequest | None = None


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
    if re.search(
        r"\b(?:what is|what's|explain|describe|define)\s+(?:the\s+)?"
        r"(?:cpi\s+)?base year\b",
        t,
    ):
        pq.intent = "METHODOLOGY"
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

    # Only explicit classification codes can be parsed without a catalogue.
    # Names and synonyms are resolved against the loaded hierarchy later.
    explicit_matches = []
    for m in re.finditer(r"\bdivision\s+code\s*['\"]?(\d{2})['\"]?", t):
        explicit_matches.append((m.start(), 2, m.group(1), f"Division {m.group(1)}"))

    all_cat_matches = sorted(explicit_matches,
                             key=lambda x: (x[0], -x[1]))
    category_codes: list[str] = []
    name_by_code: dict[str, str] = {}
    for _, _, code, name in all_cat_matches:
        if code not in category_codes:
            category_codes.append(code)
        name_by_code.setdefault(code, name)

    if explicit_matches:
        chosen = explicit_matches[0][2]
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

    # Resolve weighted measures, which require validated source weights and
    # therefore have a dedicated calculation path.
    _core_excl = (
        re.search(r"\b(?:exclud\w*|excl\.?|less|minus|without)\b", t)
        or re.search(r"\b(?:strip(?:ping|ped|s)?|remov(?:e|ing|ed)|leav(?:e|ing))\s+out\b", t)
    )
    if re.search(r"\bcore\b", t) and (
            _core_excl
            or re.search(r"\bcore\s+(?:cpi\s+)?inflation\b", t)
            or ("core cpi" in t and "inflation" in t)):
        pq.analysis = "core_inflation"

    tm = re.search(rf"\btop\s+({NUMBER_TOKEN_RE})\b", t)
    top_n = parse_int(tm.group(1)) if tm else None
    if top_n is not None and top_n > 0:
        pq.top_n = top_n

    threshold_match = re.search(
        rf"\b(?:above|over|greater than|more than|exceeding)\s+"
        rf"({NUMBER_TOKEN_RE})\s*(?:%|percent\b)", t)
    threshold_val = parse_number(threshold_match.group(1)) if threshold_match else None
    if threshold_val is not None:
        pq.threshold = float(threshold_val)
        if re.search(r"\bitems?\b", t):
            pq.level_filter = "item"

    _inflation_context = (
        "inflation" in t or "cpi" in t or "price" in t)
    _contrib_noun = re.search(r"\bcontribut(?:ion|ions)\b", t)
    _contrib_verb = re.search(r"\bcontribut(?:e|ed|es|ing)\b", t)
    _contrib_causal = re.search(
        r"\b(?:why|caused?|factors?|drivers?|reasons?)\b", t)
    _contrib_subject = re.search(
        r"\b(?:divisions?|categories|groups?|items?|components?|sectors?)\b", t)
    _contrib_rank = re.search(
        r"\b(?:most|largest|highest|top|biggest|greatest|major|main)\b", t)
    if _inflation_context and (
            _contrib_noun or (
                _contrib_verb and not _contrib_causal
                and (_contrib_rank or _contrib_subject))):
        change_words = re.search(
            r"\b(?:change|changes|changed|difference|shift|movement|moved|move|between)\b", t)
        if change_words and "inflation" in t:
            pq.analysis = "contribution_to_change_in_inflation"
        else:
            pq.analysis = "contribution_to_inflation"

    operation = "weighted" if pq.analysis in {
        "core_inflation",
        "contribution_to_inflation",
        "contribution_to_change_in_inflation",
    } else None
    if operation is None:
        if re.search(r"\b(?:rank|ranking|top|highest|lowest)\b", t):
            operation = "rank"
        elif pq.threshold is not None:
            operation = "threshold"
        elif re.search(r"\b(?:count|how many)\b", t) \
                and re.search(r"\b(?:each|per|by|distinct)\b", t):
            operation = "group_count"
        elif len(pq.category_codes) > 1 and re.search(
            r"\bquarters\b|\bq[1-4]\s*(?:-|to|through)\s*q[1-4]\b",
            normalized,
        ):
            operation = "period_aggregate"
        elif re.search(
            r"\b(?:compare|versus|vs\.?|difference|spread|gap|higher than|"
            r"lower than|exceed\w*|surpass\w*|outperform\w*|beat\w*|above|below|"
            r"greater than|less than)\b",
            t,
        ):
            operation = "compare"
        elif re.search(r"\b(?:average|mean|aggregate)\b", t) \
                and re.search(r"\b(?:quarter|month|year|period)\b", t):
            operation = "period_aggregate"
        elif re.search(
            r"\b(?:series|monthly|quarterly|trend|over time|from .+ to|"
            r"through|between .+ and)\b",
            t,
        ) or pq.intent == "TREND":
            operation = "series"

    if operation:
        filters: dict[str, object] = {}
        dimensions: dict[str, object] = {}
        if pq.period_code and operation not in ("series", "period_aggregate"):
            filters["period_code"] = pq.period_code
        if pq.period_start:
            filters["period_start"] = pq.period_start
        if pq.period_end:
            filters["period_end"] = pq.period_end
        if operation not in ("group_count", "threshold") and pq.category_code:
            filters["category_code"] = pq.category_code
        if operation in ("series", "period_aggregate") and len(pq.category_codes) > 1:
            filters.pop("category_code", None)
            filters["category_codes"] = list(pq.category_codes)

        national_reference = bool(re.search(
            r"\b(?:all india|all-india|national|nationwide)\b", t))
        if operation == "compare" and national_reference and re.search(
            r"\b(?:exceed\w*|surpass\w*|outperform\w*|beat\w*|higher than|"
            r"lower than|greater than|less than|above|below)\b",
            t,
        ):
            filters["reference_geography"] = "ALL_INDIA"
        if operation not in ("group_count",) and not (
                operation == "rank" and re.search(
                    r"\b(?:states?|union territories|regions?)\b", t)
                or operation == "compare" and filters.get("reference_geography")):
            if len(pq.geography_codes) > 1:
                filters["geography_codes"] = list(pq.geography_codes)
            elif geos_found:
                filters["geography_code"] = pq.geography_code

        sector_mentions = []
        for sector, patterns in SECTOR_ALIASES.items():
            for pattern in patterns:
                sector_mentions.extend(
                    (match.start(), sector) for match in re.finditer(pattern, t)
                )
        mentioned_sectors = []
        for _, sector in sorted(sector_mentions):
            if sector not in mentioned_sectors:
                mentioned_sectors.append(sector)
        if len(mentioned_sectors) == 1 and operation not in ("group_count",):
            dimensions["sector"] = mentioned_sectors[0]

        group_by: str | list[str] | None = None
        aggregation = None
        comparator = None
        if operation == "rank":
            group_by = "geography"
            aggregation = "mean"
            if pq.top_n is not None:
                filters["limit"] = pq.top_n
            if re.search(r"\b(?:states?|union territories)\b", t):
                filters["geography_level"] = "state"
        elif operation == "compare":
            if len(mentioned_sectors) > 1 and re.search(r"\bdivision", t):
                group_by = ["category", "sector"]
                filters["comparison_values"] = mentioned_sectors
                filters["category_level"] = "division"
                filters.pop("category_code", None)
            elif len(mentioned_sectors) > 1:
                group_by = "sector"
                filters["comparison_values"] = mentioned_sectors
            else:
                group_by = "geography"
            aggregation = "mean"
            if filters.get("reference_geography"):
                if re.search(r"\b(?:below|lower than|less than)\b", t):
                    comparator = "lt"
                else:
                    comparator = "gt"
        elif operation == "series":
            group_dimensions = []
            if len(pq.geography_codes) > 1:
                group_dimensions.append("geography")
            if len(pq.category_codes) > 1 or re.search(r"\b(?:each|per)\s+division\b", t):
                group_dimensions.append("category")
            group_dimensions.append("period")
            group_by = group_dimensions if len(group_dimensions) > 1 else "period"
            aggregation = "mean"
        elif operation == "threshold":
            group_by = "observation"
            comparator = "gt"
            if pq.level_filter:
                filters["category_level"] = pq.level_filter
            if pq.category_code:
                filters["category_parent"] = pq.category_code
        elif operation == "group_count":
            group_by = "parent"
            level_matches = []
            level_patterns = {
                "sub_class": r"\bsub[\s-]?classes?\b",
                "division": r"\bdivisions?\b",
                "group": r"\bgroups?\b",
                "class": r"\bclasses\b",
                "item": r"\bitems?\b",
            }
            for level, pattern in level_patterns.items():
                level_matches.extend(
                    (match.start(), level) for match in re.finditer(pattern, t)
                )
            ordered_levels = [level for _, level in sorted(level_matches)]
            if len(ordered_levels) > 1:
                filters["parent_level"] = ordered_levels[-1]
                filters["child_level"] = ordered_levels[0]
        elif operation == "period_aggregate":
            period_dimension = (
                "quarter" if re.search(r"\bquarters?\b|\bq[1-4]\b", t)
                else "year" if re.search(r"\byears?\b", t)
                else "period"
            )
            group_by = (
                ["category", period_dimension]
                if len(pq.category_codes) > 1 else period_dimension
            )
            aggregation = "mean"
        if operation == "series" and re.search(r"\b(?:show|list)\b", t):
            pq.list_all_periods = True
        pq.statistical_request = StatisticalRequest(
            operation=operation,
            dimensions=dimensions,
            filters=filters,
            group_by=group_by,
            aggregation=aggregation,
            comparator=comparator,
            threshold=pq.threshold,
        )

    # Ambiguity policy: never silently assume, but rarely block. Directional
    # questions are answered with BOTH labelled measures (published YoY
    # inflation + MoM index change) instead of a clarification round-trip.
    # A missing period defaults (explicitly, in the answer) to the latest
    # loaded month. Clarify only when nothing at all is specified.
    if pq.intent == "LOOKUP" and not codes and not years and pq.indicator is None \
            and pq.category_code is None and pq.analysis is None \
            and not (
                pq.statistical_request
                and pq.statistical_request.operation == "group_count"
            ):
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
    if pq.statistical_request and (
        pq.wants_absolute_price
        or (pq.intent == "HIERARCHY"
            and pq.statistical_request.operation != "threshold")
        or (pq.intent in ("CAUSAL_ANALYSIS", "EXPLANATION")
            and pq.statistical_request.operation == "series"
            and len(pq.geography_codes) <= 1 and len(pq.category_codes) <= 1)
        or (pq.statistical_request.operation == "series"
            and pq.period_start == pq.period_end
            and not pq.list_all_periods)
    ):
        pq.statistical_request = None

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
