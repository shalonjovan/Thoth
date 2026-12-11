"""RBI DBIE connector via the RBIH read-only data API.

Verified live 2026-12-11: https://data-api.dbie.rbihub.in/api/tables/
{sector}/{table}/rows?limit=&offset= returns paginated wide rows
(columns: src_file, tab, period, row_no, c1..cN). Header rows carry
group titles (row with "% Change"/"(%)" groups) and indicator labels;
data rows are year rows (c1=year) followed by month rows (c1=Jan..Dec).
We unpivot to long records: one observation per (period, indicator),
with per-measure units/names carried on the record for ingestion.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.parse

from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus

transform_note = ("RBI DBIE wide table unpivoted long; units from header groups "
                  "(% -> percent, else rbi_reported); periods YYYY-MM from year+month rows")


def unpivot(rows: list[list], columns: list[str]) -> tuple[list[dict], dict]:
    """Pure unpivot (testable). Returns (records, meta{labels, units})."""
    # column index of c1
    c1_idx = columns.index("c1") if "c1" in columns else 4
    # label row: max nonempty c-cells among rows BEFORE the first year row
    # (data rows are fuller than header rows and must not be mistaken for labels)
    _cut = next((i for i, r in enumerate(rows)
                 if c1_idx < len(r) and re.fullmatch(r"\d{4}", str(r[c1_idx] or "").strip())), 15)
    label_row, best = None, -1
    group_row = None
    for r in rows[:_cut]:
        cells = r[c1_idx:]
        n = sum(1 for c in cells if c not in (None, ""))
        if n > best:
            best, label_row = n, r
        if group_row is None and any(isinstance(c, str) and "%" in c for c in cells):
            group_row = r
    labels: dict[str, str] = {}
    units: dict[str, str] = {}
    if label_row:
        for j, cell in enumerate(label_row[c1_idx:], start=1):
            if cell not in (None, ""):
                labels[f"RBI_C{j:02d}"] = str(cell).strip()
    if group_row:
        # group boundaries: sorted positions of group header cells
        groups = [(i, str(c)) for i, c in enumerate(group_row[c1_idx:])
                  if c not in (None, "") and isinstance(c, str)]
        for j in range(1, len(columns) - c1_idx + 1):
            code = f"RBI_C{j:02d}"
            grp = ""
            for pos, txt in groups:
                if pos <= j - 1:
                    grp = txt
            units[code] = "percent" if "%" in grp else "rbi_reported"
    month_map = {m: i + 1 for i, m in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
    records_by_period: dict[str, dict] = {}
    year = None
    for r in rows:
        if c1_idx >= len(r):
            continue
        c1 = str(r[c1_idx] or "").strip()
        if re.fullmatch(r"\d{4}", c1):
            year = int(c1)
            continue
        if year is None or c1 not in month_map:
            continue
        period = f"{year:04d}-{month_map[c1]:02d}"
        measures, m_units, m_names = {}, {}, {}
        for j, cell in enumerate(r[c1_idx:], start=1):
            if cell in (None, ""):
                continue
            code = f"RBI_C{j:02d}"
            try:
                val = float(str(cell).replace(",", "").strip())
            except ValueError:
                continue
            measures[code] = val
            m_units[code] = units.get(code, "rbi_reported")
            if code in labels:
                m_names[code] = labels[code]
        if measures:
            records_by_period[period] = {
                "geography_code": "ALL_INDIA", "geography_name": "All India",
                "geography_level": "country", "period_code": period,
                "category_code": "TOTAL", "category_name": "Total",
                "category_level": "aggregate",
                "dimensions": {"sector": None, "source": "rbi_dbiah_r41", "table": "r41_select_economic_indicators"},
                "measures": measures, "measure_units": m_units, "measure_names": m_names,
                "quality_flags": [], "source_record_id": f"rbi-r41|{period}",
            }
    return sorted(records_by_period.values(), key=lambda x: x["period_code"]), {"labels": labels, "units": units}


class RbiDbieConnector(Connector):
    name = "rbi_dbie"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get  # callable(url) -> bytes (tests)
        self.source_manifest: list[dict] = []

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        base = (params or {}).get("url") or spec.endpoint
        if not base:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=["RBI DBIE endpoint not configured"])
        since = (params or {}).get("since") or (spec.params or {}).get("since", "2024-01")
        rows, columns, offset, limit = [], [], 0, 500
        self.source_manifest = []
        while True:
            url = base + ("&" if "?" in base else "?") + urllib.parse.urlencode({"limit": limit, "offset": offset})
            try:
                if self._http_get is not None:
                    payload = self._http_get(url)
                else:
                    payload = guarded_urlopen(url, timeout=120, max_bytes=60_000_000)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    return FetchResult(FetchStatus.ACCESS_DENIED, errors=[f"{e.code} on {url}"])
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)])
            except Exception as e:
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)])
            self.source_manifest.append({"url": url, "bytes": len(payload),
                                         "sha256": hashlib.sha256(payload).hexdigest()[:32]})
            try:
                data = json.loads(payload.decode("utf-8", "replace"))
            except Exception as e:
                return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[f"RBI JSON unparsable: {e}"])
            columns = data.get("columns") or columns
            batch = data.get("rows") or []
            rows.extend(batch)
            if len(batch) < limit:
                break
            offset += len(batch)
            if offset > 20000:
                break
        records, _meta = unpivot(rows, columns)
        records = [r for r in records if r["period_code"] >= since]
        raw = json.dumps({"source_manifest": self.source_manifest,
                          "records": len(records)}).encode()
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=raw, source_url=base)
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=raw, source_url=base)
