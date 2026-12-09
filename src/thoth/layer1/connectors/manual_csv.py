"""Controlled manual-upload connector (§7.2): reads a declared CSV file
endpoint from the source spec. Used for the labelled demo rainfall fixture."""
from __future__ import annotations

import csv
import io
from pathlib import Path

from .base import Connector, FetchResult, FetchStatus


def _parse_csv_bytes(payload: bytes, source_label: str = ""):
    """Shared CSV -> canonical records parsing (manual + download connectors).
    Returns (records, error_or_None)."""
    try:
        rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8"))))
    except Exception as e:
        return [], f"unparsable CSV: {e}"
    if not rows or "period_code" not in rows[0]:
        return [], "CSV must have period_code column"
    records = []
    for r in rows:
        measures = {k: float(v) for k, v in r.items()
                    if k not in ("period_code", "geography_code", "geography_name",
                                 "category_code", "sector") and _is_num(v)}
        records.append({
            "geography_code": r.get("geography_code") or "ALL_INDIA",
            "geography_name": r.get("geography_name") or "All India",
            "geography_level": "country",
            "period_code": r["period_code"],
            "category_code": r.get("category_code") or "TOTAL",
            "category_name": r.get("category_code") or "Total",
            "category_level": "aggregate",
            "dimensions": {"sector": r.get("sector"), "source_file": source_label},
            "measures": measures,
            "quality_flags": [],
            "source_record_id": f"{r.get('geography_code')}|{r['period_code']}",
        })
    return records, None


class ManualCsvConnector(Connector):
    name = "manual_csv"
    version = "1.0"

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        path = (params or {}).get("path") or spec.endpoint
        try:
            payload = Path(path).read_bytes()
        except FileNotFoundError as e:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[str(e)])
        records, err = _parse_csv_bytes(payload, source_label=str(path))
        if err:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, raw_payload=payload, errors=[err])
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=payload, source_url=str(path))
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=payload,
                           source_url=str(path))


def _is_num(v) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False
