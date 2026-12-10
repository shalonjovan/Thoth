"""Scheduled file-download connector (§7.2): GET a declared CSV URL from the
source spec, then reuse the manual-CSV parsing. For official periodic
file releases (CSV/Excel-as-CSV) where no stable API exists. An empty or
unverified endpoint fails honestly as SCHEMA_CHANGE — never guessed."""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from pathlib import Path

from .base import FetchResult, FetchStatus
from .manual_csv import ManualCsvConnector, _parse_csv_bytes


class DownloadCsvConnector(ManualCsvConnector):
    name = "download_csv"
    version = "1.0"

    def __init__(self, http_get=None, sleep=time.sleep):
        self._http_get = http_get
        self._sleep = sleep

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        url = (params or {}).get("url") or spec.endpoint
        if not url:
            return FetchResult(FetchStatus.SCHEMA_CHANGE,
                               errors=[f"dataset {spec.dataset_code}: no endpoint configured "
                                       "(verify the official download URL and set it in the source spec)"])
        last = None
        for attempt in range(spec.retries or 3):
            try:
                if self._http_get is not None:
                    payload = self._http_get(url)
                else:
                    from thoth.security import guarded_urlopen
                    payload = guarded_urlopen(url, timeout=60, max_bytes=50_000_000)
                break
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    return FetchResult(FetchStatus.ACCESS_DENIED, errors=[f"{e.code} on {url}"])
                last = e
                self._sleep(2.0 * (attempt + 1) if e.code == 429 else 0.5 * (attempt + 1))
            except (urllib.error.URLError, TimeoutError) as e:
                last = e
                self._sleep(0.5 * (attempt + 1))
        else:
            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[f"download failed: {last}"])
        records, err = _parse_csv_bytes(payload, source_label=url)
        if err:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, raw_payload=payload, errors=[err])
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=payload, source_url=url)
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=payload, source_url=url)
