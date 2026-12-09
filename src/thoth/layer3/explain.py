"""Deterministic plain-language explanations for lay readers.

The answer pipeline is template-based (the optional LLM phraser only
rewords validated output when THOTH_LLM_* is configured — it is OFF by
default). These explainers run always, offline, and return every derived
number they state so the claim validator can check them."""
from __future__ import annotations


def explain_indicator(*, indicator_code: str, unit_code: str, unit_label: str,
                      measurement_type: str, value: float, category_name: str,
                      period: str | None = None) -> tuple[str, list[float]]:
    """Returns (text, extra_numbers_to_validate)."""
    cat = category_name or "this item"
    is_percent = unit_code == "percent" or "INFLATION" in indicator_code
    if is_percent:
        direction = "higher" if value >= 0 else "lower"
        example = 100.0 * (1 + value / 100.0)
        text = (f"In simple terms: for {cat}, prices were {abs(value):.2f}% {direction} than in the "
                f"same month a year earlier"
                f"{f' ({period})' if period else ''}. For example, something costing ₹100 a year ago "
                f"costs about ₹{example:.2f} now, on average across this basket. This is a percentage "
                f"change over one year — not a price in rupees.")
        return text, [example]
    if unit_code == "index_points" or measurement_type == "index":
        diff = value - 100.0
        relation = "higher" if diff >= 0 else "lower"
        text = (f"In simple terms: the index sets the average price level in 2024 to 100. "
                f"A value of {value:.2f} for {cat} means prices are about {abs(diff):.2f}% {relation} "
                f"than in 2024. It is a relative measure for tracking change — not a rupee amount.")
        return text, [abs(diff)]
    if unit_code == "mm":
        text = (f"In simple terms: {value:.2f} mm is the total rainfall depth recorded"
                f"{f' for {period}' if period else ''} — roughly how deep the water would stand "
                f"if it all stayed where it fell.")
        return text, []
    unit_txt = unit_label or unit_code or "units"
    text = (f"In simple terms: {value:.2f} {unit_txt} is the measured value for {cat}"
            f"{f' in {period}' if period else ''}.")
    return text, []


def explain_difference(*, unit_code: str, v1: float, v2: float, diff: float) -> tuple[str, list[float]]:
    if unit_code == "percent":
        return ("In simple terms: the gap between two percentages is counted in "
                "percentage points — for example, 7% versus 6% differ by 1 percentage point, "
                "which is not the same as a 1% rise."), []
    return "", []
