"""Layer 1 CLI: ingest-live (MoSPI API + downloads) / refresh-check."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from thoth.canonical.store import session_factory
from thoth.layer1.connectors.manual_csv import ManualCsvConnector
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.registry.spec import load_specs


def _specs():
    return {s.dataset_code: s for s in load_specs("configs/sources")}


def _mospi_live_params(session, *, broad=False, start_period=None, end_period=None,
                       geography_codes=None, sector_names=None):
    from thoth.layer1.catalogue import catalogue

    entry = next(
        (item for item in catalogue(session) if item["dataset_code"] == "mospi_cpi"),
        None,
    )
    params = {"broad": broad}
    coverage_end = (entry or {}).get("coverage", {}).get("period_end")
    if coverage_end:
        params["coverage_end"] = coverage_end
    if start_period:
        params["start_period"] = start_period
    if end_period:
        params["end_period"] = end_period
    if geography_codes is not None:
        params["geography_codes"] = geography_codes
    if sector_names is not None:
        params["sector_names"] = sector_names
    return params


def ingest_all(session, live: bool = True, include_downloads: bool = False,
               only_codes=None, mospi_broad: bool = False,
               start_period: str | None = None,
               end_period: str | None = None) -> list[dict]:
    from thoth.layer1.connectors.factory import make_connector
    svc = IngestionService(session, raw_dir="data/raw")
    results = []
    for code, spec in _specs().items():
        if only_codes is not None and code not in only_codes:
            results.append({"dataset": code, "status": "SKIPPED_FILTER",
                            "fetched": 0, "accepted": 0, "rejected": 0,
                            "errors": ["excluded by dataset filter"]})
            continue
        # Download-based specs (large files) only on explicit request/live runs
        if spec.access_method in ("imd_download", "imd_manual_daily", "imd_gridded", "imd_subdivision", "download", "rbi_dbie", "agmarknet_api", "datagov_mandi") and not live and not include_downloads:
            results.append({"dataset": code, "status": "SKIPPED_DOWNLOAD",
                            "fetched": 0, "accepted": 0, "rejected": 0,
                            "errors": ["download dataset skipped (pass include_downloads=True or --live)"]})
            continue
        # Only specs with a verified endpoint are ingested; unverified
        # candidate sources (endpoint="") are reported, never guessed.
        if not spec.endpoint:
            results.append({"dataset": code, "status": "SKIPPED_UNVERIFIED_ENDPOINT",
                            "fetched": 0, "accepted": 0, "rejected": 0,
                            "errors": ["no verified endpoint configured"]})
            continue
        conn = make_connector(spec, live=live)
        params = {}
        if live and spec.access_method == "api":
            if code == "mospi_cpi":
                params = _mospi_live_params(
                    session,
                    broad=mospi_broad,
                    start_period=start_period,
                    end_period=end_period,
                )
                params["workers"] = 4
        run = svc.run(spec, conn, params=params)
        results.append({"dataset": code, "status": run.status, "fetched": run.fetched,
                        "accepted": run.accepted, "rejected": run.rejected, "errors": run.errors[:5]})
    return results


def refresh_check(session, today=None) -> list[dict]:
    from thoth.layer1.refresh import RefreshService
    svc = RefreshService(session)
    return [svc.evaluate(spec.dataset_code, today=today) for spec in _specs().values()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="thoth-ingest")
    ap.add_argument("command", choices=["ingest-live", "refresh-check"])
    ap.add_argument("--db", default=None)
    ap.add_argument("--dataset", action="append", dest="datasets", metavar="CODE",
                    help="ingest only this dataset_code (repeatable); default: all specs")
    ap.add_argument("--broad", action="store_true",
                    help="MoSPI CPI: all configured geographies and sectors "
                         "(default: configured country geography and sector)")
    ap.add_argument("--from-period", dest="start_period", metavar="YYYY-MM",
                    help="MoSPI CPI start period; defaults from loaded coverage or latest complete month")
    ap.add_argument("--through-period", dest="end_period", metavar="YYYY-MM",
                    help="MoSPI CPI end period; defaults to the latest complete month")
    args = ap.parse_args(argv)
    factory = session_factory(args.db)
    session = factory()
    try:
        if args.command == "refresh-check":
            print(json.dumps(refresh_check(session), indent=2))
            return 0
        results = ingest_all(session, live=True, include_downloads=True,
                             only_codes=set(args.datasets) if args.datasets else None,
                             mospi_broad=args.broad,
                             start_period=args.start_period,
                             end_period=args.end_period)
        print(json.dumps(results, indent=2))
        return 0 if all(r["status"] in ("SUCCESS", "NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT", "SKIPPED_DOWNLOAD", "SKIPPED_FILTER") for r in results) else 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
