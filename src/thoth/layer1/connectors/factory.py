"""Connector factory: select by the source spec's declared access method —
callers never hardcode dataset codes to pick a connector."""
from __future__ import annotations

from pathlib import Path

from .agmarknet import AgmarknetConnector
from .datagov_mandi import DatagovMandiConnector
from .download_csv import DownloadCsvConnector
from .imd_manual_daily import ImdManualDailyConnector
from .imd_gridded import ImdGriddedConnector
from .imd_subdivision import ImdSubdivisionConnector
from .imd_rainfall import ImdRainfallConnector
from .manual_csv import ManualCsvConnector
from .rbi_dbie import RbiDbieConnector
from .mospi_cpi import MospiCpiConnector


def make_connector(spec, *, live: bool = True, cache_dir: str | Path | None = None,
                   fixture_path: str | Path | None = None):
    method = (spec.access_method or "").lower()
    if method == "api":
        if cache_dir:
            return MospiCpiConnector(cache_dir=cache_dir)
        return MospiCpiConnector(live=live, fixture_path=fixture_path)
    if method == "imd_subdivision":
        return ImdSubdivisionConnector()
    if method == "imd_gridded":
        return ImdGriddedConnector()
    if method == "imd_manual_daily":
        return ImdManualDailyConnector()
    if method == "imd_download":
        return ImdRainfallConnector()
    if method == "datagov_mandi":
        return DatagovMandiConnector()
    if method == "agmarknet_api":
        return AgmarknetConnector()
    if method == "rbi_dbie":
        return RbiDbieConnector()
    if method == "download":
        return DownloadCsvConnector()
    return ManualCsvConnector()  # manual / file upload
