"""IMD rainfall connector (real complementary dataset).

Source: National Water Data Portal (NWIC, gov.in) hosting IMD
district-wise daily rainfall CSV (CKAN resource verified 2026-12-11):
  https://nwdp.nwic.gov.in/.../rainfall_districtwise_daily_imd.csv

Aggregation (recorded in ingestion lineage): for each district and
calendar month take the LAST row's "Monthly Acutual" (cumulative
month-to-date total on the final day), then the state value is the
mean across districts reporting that month. Native geography is the
state; no spatial/grid interpolation is performed.
"""
from __future__ import annotations

import csv
import io
import re
import urllib.error
import urllib.parse

from thoth.canonical.geographies import BY_CODE
from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus

transform_note = ("IMD NWIC district daily CSV -> state monthly: last 'Monthly Acutual' "
                  "per district-month, averaged across districts; months >= since filter")


def _geo_code(state_raw: str) -> str:
    s = re.sub(r"[^A-Z0-9]+", "_", (state_raw or "").upper().replace("&", " AND ")).strip("_")
    aliases = {
        "CHHATISGARH": "CHHATTISGARH",  # source spelling variant in NWIC file
        "TAMILNADU": "TAMIL_NADU",
        "ANDAMAN_AND_NICOBAR": "ANDAMAN_AND_NICOBAR_ISLANDS",
        "DELHI": "NCT_OF_DELHI",
        "DADRA_AND_NAGAR_HAVELI": "THE_DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU",
        "DAMAN_AND_DIU": "THE_DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU",
        "JAMMU_KASHMIR": "JAMMU_AND_KASHMIR",
        "UTTARAKHAND": "UTTARAKHAND",
        "CHHATTISGARH": "CHHATTISGARH",
        "TELANGANA": "TELANGANA",
    }
    if s in aliases:
        return aliases[s]
    if s.startswith("DADRA") or s.startswith("DAMAN"):
        return "THE_DADRA_AND_NAGAR_HAVELI_AND_DAMAN_AND_DIU"
    return s


def aggregate_monthly(csv_text: str, since: str = "2024-01") -> list[dict]:
    """Pure aggregation (testable): district daily rows -> state monthly records."""
    reader = csv.DictReader(io.StringIO(csv_text))
    # district-month -> last Monthly Acutual seen (rows are chronological per district block)
    dist_month: dict[tuple[str, str, str], float] = {}
    for row in reader:
        date = (row.get("Date") or "").strip()
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", date)
        if not m:
            continue
        period = f"{m.group(1)}-{m.group(2)}"
        if period < since:
            continue
        raw = re.sub(r"[^0-9.\-]", "", row.get("Monthly Acutual") or "")
        if not raw:
            continue
        try:
            val = float(raw)
        except ValueError:
            continue
        dist_month[(row.get("State", ""), row.get("District", ""), period)] = val
    # state-month: mean across districts
    by_state: dict[tuple[str, str], list[float]] = {}
    for (state, _district, period), val in dist_month.items():
        by_state.setdefault((state, period), []).append(val)
    records = []
    for (state, period), vals in sorted(by_state.items()):
        if not vals:
            continue
        code = _geo_code(state)
        name = BY_CODE.get(code, (None, state.title(), None))[1]
        records.append({
            "geography_code": code, "geography_name": name, "geography_level": "state",
            "period_code": period, "category_code": "TOTAL",
            "category_name": "Total", "category_level": "aggregate",
            "dimensions": {"sector": None, "source": "imd_nwic_district_daily",
                           "aggregation": "mean_of_district_monthly_totals",
                           "districts": len(vals)},
            "measures": {"RAINFALL_MM": round(sum(vals) / len(vals), 1)},
            "quality_flags": [],
            "source_record_id": f"imd|{code}|{period}",
        })
    return records


class ImdRainfallConnector(Connector):
    name = "imd_rainfall"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get  # injectable: callable(url, timeout=) -> bytes

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        url = (params or {}).get("url") or spec.endpoint
        if not url:
            return FetchResult(FetchStatus.SCHEMA_CHANGE,
                               errors=["IMD rainfall endpoint not configured"])
        since = (params or {}).get("since") or (spec.params or {}).get("since", "2024-01")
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
        try:
            records = aggregate_monthly(payload.decode("utf-8", "replace"), since=since)
        except Exception as e:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[f"IMD CSV unparsable: {e}"])
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=payload,
                               source_url=url, errors=["no monthly rows >= " + since])
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=payload,
                           source_url=url)
