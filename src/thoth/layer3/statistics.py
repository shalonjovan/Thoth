"""Deterministic statistical execution (§19.3): the LLM never invents numbers."""
from __future__ import annotations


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
