"""AGMARKNET 2.0 connector (DMI, Govt of India) — mandi modal prices.

API (verified live 2026-12-11 against api.agmarknet.gov.in/v1):
  GET /location/state?page=N                    (public, 36 states)
  GET /commodities?page=N&page_size=N           (public, 609 commodities)
  GET /prices-and-arrivals/date-wise/specific-commodity
      ?year=&month=&stateId=&commodityId=       (captcha-token gated:
        HTTP 400 TOKEN_OR_CAPTCHA_REQUIRED without AGMARKNET_CAPTCHA_TOKEN;
        data.gov.in api-key variant also supported via env)

Structure is complete and key-swappable: set AGMARKNET_API_KEY
(data.gov.in) and/or AGMARKNET_CAPTCHA_TOKEN in env/.env later and the
same connector activates. Until then price fetches fail honestly as
ACCESS_DENIED with the upstream reason recorded.

Aggregation: per state-month, arrival-weighted mean of modal prices
(₹/quintal → ₹/kg), matching the AGMARKNET/scraper convention.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse

from thoth.canonical.geographies import BY_NAME
from thoth.layer1.envfile import load_env_file
from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus

transform_note = ("AGMARKNET 2.0 mandi prices: arrival-weighted modal price per "
                  "state-month (₹/quintal/100 -> ₹/kg)")

_STATE_ALIASES = {
    "chattisgarh": "CHHATTISGARH", "pondicherry": "PUDUCHERRY",
    "nct of delhi": "NCT_OF_DELHI", "uttrakhand": "UTTARAKHAND",
    "jammu and kashmir": "JAMMU_AND_KASHMIR",
}


def _geo_code(state_name: str) -> str:
    key = (state_name or "").strip().lower()
    if key in _STATE_ALIASES:
        return _STATE_ALIASES[key]
    by_name = {k.lower(): v for k, v in BY_NAME.items()}
    if key in by_name:
        return by_name[key]
    return "_".join(w for w in key.upper().replace("&", "AND").split() if w)


class AgmarknetConnector(Connector):
    name = "agmarknet"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get  # callable(url, headers) -> bytes (tests)

    def _get(self, url: str) -> bytes:
        if self._http_get is not None:
            return self._http_get(url)
        return guarded_urlopen(url, timeout=120, max_bytes=60_000_000,
                               headers={"User-Agent": "Mozilla/5.0 (Thoth agmarknet connector)",
                                        "Accept": "application/json"})

    def _key_params(self) -> dict:
        env = load_env_file()
        params = {}
        key = os.environ.get("DATA_GOV_IN_API_KEY") or env.get("DATA_GOV_IN_API_KEY", "")
        if key:
            params["api-key"] = key
        cap = os.environ.get("AGMARKNET_CAPTCHA_TOKEN") or env.get("AGMARKNET_CAPTCHA_TOKEN", "")
        if cap:
            params["captchaToken"] = cap
        return params

    def _list_states(self, base: str) -> dict[str, tuple[int, str]]:
        out = {}
        page = 1
        while page <= 10:
            data = json.loads(self._get(f"{base}/location/state?page={page}"))
            for s in data.get("states") or []:
                out[s["state_name"]] = (s["id"], s["state_name"])
            if not (data.get("pagination") or {}).get("next_page"):
                break
            page += 1
        return out

    def _find_commodity(self, base: str, want: str) -> tuple[int, str] | None:
        page = 1
        while page <= 15:
            data = json.loads(self._get(f"{base}/commodities?page={page}&page_size=100"))
            for c in data.get("data") or []:
                if c["cmdt_name"].strip().lower() == want.lower():
                    return c["id"], c["cmdt_name"]
            if not (data.get("pagination") or {}).get("next_page"):
                break
            page += 1
        return None

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        base = (params.get("url") or spec.endpoint or "https://api.agmarknet.gov.in/v1").rstrip("/")
        if base.endswith("/specific-commodity"):
            base = base[: -len("/specific-commodity")]
        commodities = params.get("commodities") or (spec.params or {}).get("commodities") or ["Onion"]
        since = params.get("since") or (spec.params or {}).get("since", "2024-01")
        yrs = params.get("years") or (spec.params or {}).get("years") or [2025]
        try:
            states = self._list_states(base)
        except Exception as e:
            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[f"state list failed: {e}"])
        records: list[dict] = []
        raw_parts = []
        for cmdt_name in commodities:
            found = self._find_commodity(base, cmdt_name)
            if not found:
                return FetchResult(FetchStatus.SCHEMA_CHANGE,
                                   errors=[f"commodity {cmdt_name!r} not in AGMARKNET catalog"])
            cmdt_id, cmdt_label = found
            ind_code = "AGMKT_" + "".join(c if c.isalnum() else "_" for c in cmdt_label.upper()).strip("_") + "_MODAL_INR_KG"
            for state_name, (state_id, _sn) in states.items():
                geo = _geo_code(state_name)
                for year in yrs:
                    for month in range(1, 13):
                        period = f"{year:04d}-{month:02d}"
                        if period < since:
                            continue
                        q = {"year": year, "month": month, "stateId": state_id,
                             "commodityId": cmdt_id, **self._key_params()}
                        url = f"{base}/prices-and-arrivals/date-wise/specific-commodity?" + urllib.parse.urlencode(q)
                        try:
                            payload = self._get(url)
                        except urllib.error.HTTPError as e:
                            body = ""
                            try:
                                body = e.read().decode("utf-8", "replace")[:300]
                            except Exception:
                                pass
                            if e.code in (400, 401, 403) and ("CAPTCHA" in body.upper() or "TOKEN" in body.upper() or e.code == 403):
                                return FetchResult(FetchStatus.ACCESS_DENIED, source_url=url,
                                                   errors=[f"AGMARKNET price endpoint gated ({e.code}): {body[:200]} "
                                                           "— set DATA_GOV_IN_API_KEY / AGMARKNET_CAPTCHA_TOKEN to activate"])
                            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[f"{e.code} {body[:200]}"])
                        except Exception as e:
                            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)][:300])
                        raw_parts.append(payload[:200000])
                        data = json.loads(payload.decode("utf-8", "replace"))
                        wsum = arr_sum = 0.0
                        n_obs = 0
                        for mkt in data.get("markets") or []:
                            for day in mkt.get("dates") or []:
                                for obs in day.get("data") or []:
                                    modal = obs.get("modalPrice")
                                    arr = obs.get("arrivals") or 0.0
                                    if modal is None:
                                        continue
                                    try:
                                        wsum += float(modal) * float(arr); arr_sum += float(arr); n_obs += 1
                                    except (TypeError, ValueError):
                                        continue
                        if arr_sum > 0 and n_obs:
                            records.append({
                                "geography_code": geo, "geography_name": state_name,
                                "geography_level": "state", "period_code": period,
                                "category_code": "MODAL", "category_name": "Modal",
                                "category_level": "aggregate",
                                "dimensions": {"sector": None, "source": "agmarknet_2.0_api",
                                               "commodity": cmdt_label,
                                               "aggregation": "arrival_weighted_modal_mean",
                                               "n_obs": n_obs},
                                "measures": {ind_code: round(wsum / arr_sum / 100.0, 2)},
                                "measure_units": {ind_code: "inr_per_kg"},
                                "measure_names": {ind_code: f"{cmdt_label} modal price (₹/kg, arrival-weighted)"},
                                "quality_flags": [],
                                "source_record_id": f"agmarknet|{geo}|{ind_code}|{period}",
                            })
        raw = b"\n".join(raw_parts)
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=raw, source_url=base)
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=raw, source_url=base)
