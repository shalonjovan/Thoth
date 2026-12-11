"""Validation & quality engine (§9.6, §31): schema/value/grain/coverage
checks over normalised records before anything is published."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ValidationReport:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    accepted: int = 0
    rejected: int = 0


def _num(rec, measure):
    return (rec.get("measures") or {}).get(measure)


def validate_records(records: list[dict], spec) -> ValidationReport:
    rep = ValidationReport(passed=True)
    required_measures = set(getattr(spec, "required_measures", []) or []) or None
    grain: set[tuple] = set()
    for r in records:
        errs: list[str] = []
        if not r.get("period_code") or not r.get("geography_code"):
            errs.append(f"missing period/geography: {r.get('source_record_id')}")
        measures = r.get("measures") or {}
        if required_measures and not required_measures <= set(measures):
            errs.append(f"missing measures {required_measures - set(measures)}: {r.get('source_record_id')}")
        if "CPI_INDEX" in measures or "CPI_INFLATION_YOY" in measures:
            idx, infl = _num(r, "CPI_INDEX"), _num(r, "CPI_INFLATION_YOY")
            if idx is not None and not (0 < idx < 1000):
                errs.append(f"CPI index out of range ({idx}): {r['source_record_id']}")
            if infl is not None and not (-90 <= infl <= 1000):  # item-level inflation can exceed 100% (e.g. onion)
                errs.append(f"inflation out of range ({infl}): {r['source_record_id']}")
        if spec.validation:
            for rule in spec.validation:
                if rule.kind == "range":
                    fld = rule.params.get("field")
                    key = {"index_value": "CPI_INDEX", "inflation": "CPI_INFLATION_YOY",
                           "rainfall_mm": "RAINFALL_MM"}.get(fld, fld)
                    v = measures.get(key)
                    if v is not None and not (rule.params.get("min", -1e18) <= v <= rule.params.get("max", 1e18)):
                        errs.append(f"{fld}={v} outside [{rule.params.get('min')},{rule.params.get('max')}]: {r.get('source_record_id')}")
        import json as _json
        key = (r.get("geography_code"), r.get("period_code"), r.get("category_code"),
               tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                            for k, v in (r.get("dimensions") or {}).items())))
        if key in grain:
            errs.append(f"duplicate grain key: {key}")
        grain.add(key)
        if errs:
            rep.errors.extend(errs)
            rep.rejected += 1
        else:
            rep.accepted += 1
    # A small number of bad rows quarantines the whole release (never publish partial truth silently)
    rep.passed = rep.rejected == 0
    return rep
