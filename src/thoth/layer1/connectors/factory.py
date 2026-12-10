"""Connector factory: select by the source spec's declared access method —
callers never hardcode dataset codes to pick a connector."""
from __future__ import annotations

from pathlib import Path

from .download_csv import DownloadCsvConnector
from .imd_rainfall import ImdRainfallConnector
from .manual_csv import ManualCsvConnector
from .mospi_cpi import MospiCpiConnector


def make_connector(spec, *, live: bool = False, cache_dir: str | Path | None = None,
                   fixture_path: str | Path | None = None):
    method = (spec.access_method or "").lower()
    if method == "api":
        if cache_dir:
            return MospiCpiConnector(cache_dir=cache_dir)
        return MospiCpiConnector(live=live, fixture_path=fixture_path)
    if method == "imd_download":
        return ImdRainfallConnector()
    if method == "download":
        return DownloadCsvConnector()
    return ManualCsvConnector()  # manual / file upload
