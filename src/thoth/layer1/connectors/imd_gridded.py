"""IMD Pune 0.25° gridded daily rainfall connector (historical UT coverage).

Verified live 2026-12-11: POST https://imdpune.gov.in/cmpg/Griddata/
rainfall.php with form field rain=YYYY returns the IMD 0.25° daily
gridded binary (float32 little-endian, 135 lon x 129 lat, records per
day south->north, west->east; lat0=6.5 lon0=66.5 step 0.25; -999 undef).

UTs without station-package coverage on NWIC (Andaman & Nicobar,
Ladakh, Lakshadweep) are aggregated as bounding-box grid means:
monthly UT value = sum over days of the daily mean across grid cells
whose centers fall in the UT bounding box. This is an areal estimate
over the box (ocean-inclusive for island UTs) — recorded openly in
dimensions/method, NOT an official UT station series.
"""
from __future__ import annotations

import hashlib
import struct
import urllib.parse
from datetime import date, timedelta

from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus

transform_note = ("IMD Pune 0.25deg gridded daily binary -> UT bounding-box areal "
                  "monthly mean (ocean-inclusive box, method labelled per record)")

GRID_NX, GRID_NY = 135, 129
LAT0, LON0, STEP = 6.5, 66.5, 0.25
UNDEF = -999.0

# UT bounding boxes (lat_min, lat_max, lon_min, lon_max) — grid-cell centers inside
UT_BOXES = {
    "ANDAMAN_AND_NICOBAR_ISLANDS": (6.75, 13.6, 92.0, 94.0),
    "LAKSHADWEEP": (8.0, 12.5, 71.0, 74.0),
}


def _monthly_means(data: bytes, year: int, box: tuple[float, float, float, float]) -> dict[str, float]:
    """Parse one year binary -> {YYYY-MM: monthly areal total mm}."""
    import numpy as np
    arr = np.frombuffer(data, dtype="<f4")
    per_day = GRID_NX * GRID_NY
    if arr.size % per_day:
        raise ValueError(f"gridded file size {arr.size} not a multiple of {per_day}")
    ndays = arr.size // per_day
    # file layout (verified against live 2024 file): per day, lon-major
    # blocks — axis1 = longitude (135), axis2 = latitude (129)
    arr = arr.reshape(ndays, GRID_NX, GRID_NY)
    lat_min, lat_max, lon_min, lon_max = box
    js = [j for j in range(GRID_NY) if lat_min <= LAT0 + j * STEP <= lat_max]
    is_ = [i for i in range(GRID_NX) if lon_min <= LON0 + i * STEP <= lon_max]
    if not js or not is_:
        return {}
    sub = arr[:, is_][:, :, js]
    sub = np.where(sub == UNDEF, np.nan, sub)
    daily_mean = np.nanmean(sub, axis=(1, 2))
    out: dict[str, float] = {}
    d0 = date(year, 1, 1)
    for k in range(ndays):
        d = d0 + timedelta(days=k)
        key = d.strftime("%Y-%m")
        if np.isnan(daily_mean[k]):
            continue
        out[key] = out.get(key, 0.0) + float(daily_mean[k])
    return {k: round(v, 1) for k, v in sorted(out.items())}


class ImdGriddedConnector(Connector):
    name = "imd_gridded"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_post=None):
        self._http_post = http_post  # callable(url, data_bytes) -> bytes (tests)
        self.source_manifest: list[dict] = []

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        geo = params.get("geography") or (spec.params or {}).get("geography")
        box = UT_BOXES.get(geo)
        if box is None:
            return FetchResult(FetchStatus.SCHEMA_CHANGE,
                               errors=[f"no bounding box configured for geography {geo!r}"])
        years = params.get("years") or (spec.params or {}).get("years") or [2024]
        since = params.get("since") or (spec.params or {}).get("since", "2015-01")
        endpoint = params.get("url") or spec.endpoint
        self.source_manifest = []
        records = []
        for year in years:
            body = urllib.parse.urlencode({"rain": str(year)}).encode()
            try:
                if self._http_post is not None:
                    payload = self._http_post(endpoint, body)
                else:
                    payload = guarded_urlopen(endpoint, timeout=300, data=body,
                                              method="POST", max_bytes=60_000_000)
            except Exception as e:
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[f"{year}: {e}"])
            self.source_manifest.append({"url": endpoint, "year": year, "bytes": len(payload),
                                         "sha256": hashlib.sha256(payload).hexdigest()[:32]})
            try:
                monthly = _monthly_means(payload, int(year), box)
            except Exception as e:
                return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[f"{year} parse failed: {e}"])
            for period, value in monthly.items():
                if period < since:
                    continue
                records.append({
                    "geography_code": geo, "geography_name": geo.title(),
                    "geography_level": "state", "period_code": period,
                    "category_code": "TOTAL", "category_name": "Total", "category_level": "aggregate",
                    "dimensions": {"sector": None, "source": "imd_pune_gridded_0.25",
                                   "aggregation": "bounding_box_grid_mean_ocean_inclusive",
                                   "box": list(box)},
                    "measures": {"RAINFALL_MM": value},
                    "quality_flags": ["gridded_areal_estimate"],
                    "source_record_id": f"imd-gridded|{geo}|{period}",
                })
            del payload
        raw = __import__("json").dumps({"source_manifest": self.source_manifest,
                                        "records": len(records)}).encode()
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=raw, source_url=endpoint)
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=raw, source_url=endpoint)
