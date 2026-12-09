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

# longest alias first so "nct of delhi" beats "delhi", "uttar pradesh" beats "pradesh" fragments
GEOGRAPHIES = sorted(TEXT_ALIASES.items(), key=lambda kv: -len(kv[0]))

CATEGORIES = [("food and beverages", "01"), ("food", "01"), ("paan", "02"), ("tobacco", "02"),
              ("clothing and footwear", "03"), ("clothing", "03"), ("footwear", "03"),
              ("housing", "04"), ("water, electricity", "04"), ("furnishings", "05"),
              ("household equipment", "05"), ("health", "06"), ("transport", "07"),
              ("information and communication", "08"), ("recreation", "09"),
              ("education", "10"), ("restaurants", "11"), ("personal care", "13"),
              ("general", "GEN"), ("headline", "GEN")]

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
    t = question.lower()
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

    # geography
    for name, code in GEOGRAPHIES:
        if name in t:
            pq.geography_code = code
            pq.geography_name = name.title() if code != "ALL_INDIA" else "All India"
            break
    # comparison geography (second geography mention)
    geos_found = [code for name, code in GEOGRAPHIES if name in t]
    if pq.intent == "COMPARISON" and len(set(geos_found)) > 1:
        pq.comparison_geography = [g for g in geos_found if g != pq.geography_code][0]
        if pq.geography_code == "ALL_INDIA" and pq.comparison_geography:
            pq.geography_code, pq.comparison_geography = pq.comparison_geography, "ALL_INDIA"

    # sector
    for sec in ("rural", "urban", "combined"):
        if sec in t:
            pq.sector = sec.title(); break

    # category (longest match wins)
    best = None
    for name, code in CATEGORIES:
        if name in t and (best is None or len(name) > len(best[0])):
            best = (name, code)
    if best:
        pq.category_name, pq.category_code = best[0].title(), best[1]
    if pq.category_code is None and "cpi" in t:
        pq.category_code, pq.category_name = "GEN", "CPI (General)"

    # measurement / indicator
    if "month-on-month" in t or "mom" in t or "month over month" in t:
        pq.measurement, pq.indicator = "MOM_CHANGE", "CPI_INDEX"
    elif "index" in t and "inflation" not in t:
        pq.measurement, pq.indicator = "INDEX", "CPI_INDEX"
    elif "inflation" in t or "inflation rate" in t:
        pq.measurement, pq.indicator = "YOY_INFLATION", "CPI_INFLATION_YOY"
    elif "index" in t:
        pq.measurement, pq.indicator = "INDEX", "CPI_INDEX"

    # periods
    found = _periods_in(t)
    # resolve years: "January and June 2025" -> year carries to earlier month
    resolved = []
    last_year = None
    # find explicit year near a month mention, else context year
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", question)]
    for pos, mnum, yr, mname in found:
        y = yr or (years[0] if years else None)
        if y: last_year = y
        resolved.append((pos, mnum, y))
    codes = [f"{y:04d}-{m:02d}" for _, m, y in resolved if y]
    # range forms: "from January 2025 to October 2026" handled by order above;
    # "in 2026" alone -> whole-year trend
    if len(codes) >= 2:
        pq.period_start, pq.period_end = codes[0], codes[-1]
        pq.period_code = pq.period_end
    elif len(codes) == 1:
        pq.period_code = pq.period_start = pq.period_end = codes[0]
    elif years:
        # Year-only question ("inflation rate of India in 2025") is a full-year
        # trend, not a clarification case.
        pq.period_start, pq.period_end = f"{years[0]}-01", f"{years[0]}-12"
        pq.period_code = pq.period_end
        if pq.intent in ("LOOKUP", "COMPARISON"):
            pq.intent = "TREND"

    # Ambiguity policy: never silently assume, but rarely block. Directional
    # questions are answered with BOTH labelled measures (published YoY
    # inflation + MoM index change) instead of a clarification round-trip.
    # A missing period defaults (explicitly, in the answer) to the latest
    # loaded month. Clarify only when nothing at all is specified.
    if pq.intent == "LOOKUP" and not codes and not years and pq.indicator is None \
            and pq.category_code is None:
        pq.ambiguities.append("please specify a measure (e.g. CPI inflation or CPI index) and, "
                              "if you can, a period — otherwise I will use the latest loaded month")
    # (Missing period alone is NOT an ambiguity: the answer layer defaults to
    # the latest loaded month and says so explicitly.)

    # absolute-price intent: "average onion price", "price per kg", "rs/kg".
    # CPI publishes an index, not ₹/kg — flagging this prevents silently
    # substituting an inflation rate for a price level.
    if re.search(r"\b(price|prices|per kg|per kilo|rs\.?|rupees)\b", t) and "inflation" not in t:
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
    return pq
