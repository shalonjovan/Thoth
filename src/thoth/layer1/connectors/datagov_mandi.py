"""data.gov.in Mandi Prices resource connector (Agmarknet via OGD API).

Resource: "Current Daily Price of Various Commodities from Various Markets
(Mandi)" — https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070
Verified live 2026-12-14 with a registered user API key (HTTP 200; the same
request without a key returns 400 "Authorization field missing"). The
Agmarknet 2.0 portal API (api.agmarknet.gov.in) ignores data.gov.in keys and
remains captcha-token gated — see connectors/agmarknet.py.

Semantics (honest): this resource is a rolling *current-day* snapshot
(~9k market records for the latest arrival_date), not a historical archive.
Each ingest publishes the snapshot month present in the resource; repeated
daily ingests accumulate months over time. Aggregation per
state x commodity x month is the unweighted mean of market modal prices
(the resource carries min/max/modal ₹/quintal but no arrival quantities),
converted ₹/quintal -> ₹/kg.
"""
from __future__ import annotations

import json
import os
import urllib.parse

from thoth.layer1.envfile import load_env_file
from thoth.security import guarded_urlopen

from .agmarknet import _geo_code
from .base import Connector, FetchResult, FetchStatus

transform_note = ("data.gov.in mandi resource: mean of market modal prices per "
                  "state-commodity-month (₹/quintal/100 -> ₹/kg); current-day snapshot")

RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
PAGE_SIZE = 500


def _indicator_code(commodity: str) -> str:
    slug = "".join(c if c.isalnum() else "_" for c in commodity.upper()).strip("_")
    while "__" in slug:
        slug = slug.replace("__", "_")
    return f"AGMKT_{slug}_MODAL_INR_KG"


def _period_from_arrival(arrival_date: str) -> str | None:
    """DD/MM/YYYY (resource format) -> YYYY-MM; tolerates ISO dates."""
    s = (arrival_date or "").strip()
    if "/" in s:
        dd, mm, yyyy = s.split("/")[:3]
        return f"{int(yyyy):04d}-{int(mm):02d}"
    if len(s) >= 7 and s[4] == "-":
        return s[:7]
    return None


class DatagovMandiConnector(Connector):
    name = "datagov_mandi"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get  # callable(url) -> bytes (tests)

    def _api_key(self) -> str:
        return os.environ.get("DATA_GOV_IN_API_KEY", "") or load_env_file().get("DATA_GOV_IN_API_KEY", "")

    def _get(self, url: str) -> bytes:
        if self._http_get is not None:
            return self._http_get(url)
        return guarded_urlopen(url, timeout=180, max_bytes=120_000_000,
                               headers={"User-Agent": "Mozilla/5.0 (Thoth datagov mandi connector)",
                                        "Accept": "application/json"})

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        base = (params.get("url") or spec.endpoint or
                f"https://api.data.gov.in/resource/{RESOURCE_ID}").rstrip("/")
        commodities = params.get("commodities") or (spec.params or {}).get("commodities")
        since = params.get("since") or (spec.params or {}).get("since", "0000-01")
        key = self._api_key()
        if not key and self._http_get is None:
            return FetchResult(FetchStatus.ACCESS_DENIED, source_url=base,
                               errors=["DATA_GOV_IN_API_KEY not set (register at data.gov.in -> "
                                       "My Account -> API Key; see .env.example)"])
        # Paginate the whole current snapshot.
        records_raw: list[dict] = []
        raw_parts = []
        offset = 0
        total = None
        while total is None or offset < total:
            q = {"api-key": key, "format": "json", "limit": PAGE_SIZE, "offset": offset}
            url = f"{base}?" + urllib.parse.urlencode(q)
            try:
                payload = self._get(url)
            except Exception as e:
                return FetchResult(FetchStatus.RETRYABLE_FAILURE, source_url=url,
                                   errors=[f"mandi resource fetch failed at offset {offset}: {str(e)[:250]}"])
            raw_parts.append(payload[:2_000_000])
            try:
                data = json.loads(payload.decode("utf-8", "replace"))
            except Exception as e:
                return FetchResult(FetchStatus.SCHEMA_CHANGE, source_url=url,
                                   errors=[f"mandi resource returned non-JSON: {str(e)[:200]}"])
            if isinstance(data, dict) and data.get("error"):
                return FetchResult(FetchStatus.ACCESS_DENIED, source_url=url,
                                   errors=[f"data.gov.in API error: {str(data)[:250]}"])
            page = data.get("records") or []
            if total is None:
                total = int(data.get("total") or 0)
            records_raw.extend(page)
            offset += len(page)
            if not page:
                break
        wanted = {c.strip().lower() for c in commodities} if commodities else None
        # Aggregate: (geo, state_name, commodity_label, period) -> modal prices
        groups: dict[tuple, list[float]] = {}
        order: list[tuple] = []
        for rec in records_raw:
            commodity = (rec.get("commodity") or "").strip()
            if not commodity or (wanted is not None and commodity.lower() not in wanted):
                continue
            period = _period_from_arrival(rec.get("arrival_date", ""))
            if not period or period < since:
                continue
            try:
                modal = float(rec.get("modal_price"))
            except (TypeError, ValueError):
                continue
            state_name = (rec.get("state") or "").strip()
            gkey = (_geo_code(state_name), state_name, commodity, period)
            if gkey not in groups:
                groups[gkey] = []
                order.append(gkey)
            groups[gkey].append(modal)
        out = []
        for geo, state_name, commodity, period in order:
            vals = groups[(geo, state_name, commodity, period)]
            ind = _indicator_code(commodity)
            out.append({
                "geography_code": geo, "geography_name": state_name,
                "geography_level": "state", "period_code": period,
                "category_code": "MODAL", "category_name": "Modal",
                "category_level": "aggregate",
                "dimensions": {"sector": None, "source": "datagov_mandi_resource",
                               "commodity": commodity,
                               "aggregation": "mean_of_market_modal_prices",
                               "n_markets": len(vals)},
                "measures": {ind: round(sum(vals) / len(vals) / 100.0, 2)},
                "measure_units": {ind: "inr_per_kg"},
                "measure_names": {ind: f"{commodity} modal price (₹/kg, mean across markets)"},
                "quality_flags": [],
                "source_record_id": f"datagov-mandi|{geo}|{ind}|{period}",
            })
        raw = b"\n".join(raw_parts)
        if not out:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=raw, source_url=base,
                               errors=["no mandi records matched commodities/since in current snapshot"])
        return FetchResult(FetchStatus.SUCCESS, records=out, raw_payload=raw, source_url=base)
