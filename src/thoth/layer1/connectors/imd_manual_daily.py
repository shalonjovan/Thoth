"""IMD manual-daily station rainfall connector (historical backfill).

NWIC per-state packages publish daily station rainfall in period chunks
(e.g. Tamil Nadu 2015-2019 / 2020-2024 / 2025-2026). Aggregation:
per station-month SUM daily mm -> state monthly MEAN across stations.
Chunk payloads are aggregated streaming-style (one chunk in memory at a
time); the ingestion snapshot stores the aggregated CSV plus a source
manifest (url/sha256/bytes per chunk) instead of ~100MB raw files.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import urllib.error
from datetime import datetime

from thoth.canonical.geographies import BY_CODE
from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus
from .imd_rainfall import _geo_code

transform_note = ("IMD manual daily stations -> state monthly: sum daily mm per "
                  "station-month, mean across stations; source manifest recorded")


def _parse_day(s: str):
    s = (s or "").strip()
    for fmt in ("%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _station_month_total(pairs: list[tuple]) -> float:
    """pairs: [(datetime, value)] for one station-month (deduped by timestamp).
    Cumulative telemetry counters (monotonic series) -> last value;
    true daily/hourly increments -> sum."""
    if not pairs:
        return 0.0
    pairs = sorted(pairs)
    vals = [v for _dt, v in pairs]
    if len(vals) >= 5:
        ups = sum(1 for a, b in zip(vals, vals[1:]) if b >= a - 1e-9)
        if ups >= 0.9 * (len(vals) - 1) and vals[-1] > 0:
            return vals[-1]
    return sum(vals)


def aggregate_manual_daily(csv_texts: list[str], since: str = "2015-01") -> list[dict]:
    """Pure aggregation over chunk texts (testable without network).

    Per station-month: dedupe retransmitted timestamps, cumulative
    detection (monotonic -> last), else sum. Station-months >6000mm
    (physically implausible in India; telemetry glitches) are excluded
    from the state mean and counted in dimensions."""
    station_month: dict[tuple[str, str], dict] = {}  # (station,period) -> {dt: val}
    station_state: dict[str, str] = {}
    for text in csv_texts:
        reader = csv.DictReader(io.StringIO(text))
        cols = {c.lower(): c for c in (reader.fieldnames or [])}
        rain_col = next((cols[c] for c in cols if "rainfall" in c), None)
        date_col = next((cols[c] for c in cols if "date" in c or "time" in c), None)
        station_col = next((cols[c] for c in cols
                            if c in ("station code", "station", "location name", "station name")), None)
        if not rain_col or not date_col:
            continue
        for row in reader:
            dt = _parse_day(row.get(date_col, ""))
            if dt is None:
                continue
            period = dt.strftime("%Y-%m")
            if period < since:
                continue
            station = ((row.get(station_col, "") if station_col else "")
                       or row.get(cols.get("station name", ""), "")).strip()
            district = (row.get(cols.get("district", "")) or "").strip()
            if district and station:
                station = f"{station}|{district}"
            state = (row.get(cols.get("state", "")) or "").strip()
            if not station or not state:
                continue
            raw = re.sub(r"[^0-9.\-]", "", row.get(rain_col) or "")
            if not raw:
                continue
            try:
                val = float(raw)
            except ValueError:
                continue
            if val < 0 or val > 2000:  # single-report sanity (hourly/daily mm)
                continue
            slot = station_month.setdefault((station, period), {})
            slot[dt] = val  # dedupe retransmissions (last wins)
            station_state[station] = state
    # group by NORMALIZED geography code (raw state-name variants like
    # "Dadra..." vs "Daman & Diu" map to one UT geography -> one record)
    by_state_period: dict[tuple[str, str], list[float]] = {}
    excluded: dict[tuple[str, str], int] = {}
    for (station, period), slot in station_month.items():
        total = _station_month_total(sorted(slot.items()))
        code = _geo_code(station_state[station])
        if total > 6000:
            excluded[(code, period)] = excluded.get((code, period), 0) + 1
            continue
        by_state_period.setdefault((code, period), []).append(total)
    records = []
    for (code, period), vals in sorted(by_state_period.items()):
        if not vals:
            continue
        state = BY_CODE.get(code, (None, code.title(), None))[1]
        records.append({
            "geography_code": code, "geography_name": state.title() if code not in BY_CODE else BY_CODE[code][1],
            "geography_level": "state", "period_code": period,
            "category_code": "TOTAL", "category_name": "Total", "category_level": "aggregate",
            "dimensions": {"sector": None, "source": "imd_nwic_manual_daily_stations",
                           "aggregation": "mean_of_station_monthly_totals",
                           "stations": len(vals), "stations_excluded_outlier": excluded.get((code, period), 0)},
            "measures": {"RAINFALL_MM": round(sum(vals) / len(vals), 1)},
            "quality_flags": [],
            "source_record_id": f"imd-manual|{code}|{period}",
        })
    return records


class ImdManualDailyConnector(Connector):
    name = "imd_manual_daily"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get
        self.source_manifest: list[dict] = []

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        urls = params.get("urls") or (spec.params or {}).get("urls") or ([spec.endpoint] if spec.endpoint else [])
        since = params.get("since") or (spec.params or {}).get("since", "2015-01")
        if not urls:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=["no IMD chunk URLs configured"])
        self.source_manifest = []
        texts = []
        for url in urls:
            try:
                if self._http_get is not None:
                    payload = self._http_get(url)
                else:
                    payload = guarded_urlopen(url, timeout=300, max_bytes=300_000_000)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    return FetchResult(FetchStatus.ACCESS_DENIED, errors=[f"{e.code} on {url}"])
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)])
            except Exception as e:
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)])
            self.source_manifest.append({
                "url": url, "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest()[:32]})
            texts.append(payload.decode("utf-8", "replace"))
            del payload
        try:
            records = aggregate_manual_daily(texts, since=since)
        except Exception as e:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[f"IMD manual-daily parse failed: {e}"])
        # snapshot payload = aggregated CSV (small); source manifest has chunk hashes
        agg = io.StringIO()
        w = csv.writer(agg)
        w.writerow(["period_code", "geography_code", "geography_name", "category_code", "RAINFALL_MM"])
        for r in records:
            w.writerow([r["period_code"], r["geography_code"], r["geography_name"],
                        r["category_code"], r["measures"]["RAINFALL_MM"]])
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=agg.getvalue().encode(),
                               source_url=";".join(urls))
        return FetchResult(FetchStatus.SUCCESS, records=records,
                           raw_payload=agg.getvalue().encode(), source_url=";".join(urls))
