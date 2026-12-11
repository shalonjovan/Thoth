"""Layer 1 CLI: ingest-fixture (offline demo) / ingest-live (MoSPI API)."""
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


def ingest_all(session, live: bool = False, include_fixture: bool = False,
               include_downloads: bool = False) -> list[dict]:
    from thoth.layer1.connectors.factory import make_connector
    svc = IngestionService(session, raw_dir="data/raw")
    results = []
    for code, spec in _specs().items():
        # Fixture datasets are test/demo-only: excluded from production
        # ingest unless explicitly requested (include_fixture=True).
        if spec.trust_status == "fixture" and not include_fixture:
            results.append({"dataset": code, "status": "SKIPPED_FIXTURE",
                            "fetched": 0, "accepted": 0, "rejected": 0,
                            "errors": ["fixture dataset excluded from production ingest "
                                       "(pass include_fixture=True for tests/demo)"]})
            continue
        # Download-based specs (large files) only on explicit request/live runs
        if spec.access_method in ("imd_download", "imd_manual_daily", "download", "rbi_dbie") and not live and not include_downloads:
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
            params = {"slices": [(1, 3, y, m) for (y, m) in
                                  [(2025, i) for i in range(1, 13)] + [(2026, i) for i in range(1, 11)]]}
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
    ap.add_argument("command", choices=["ingest-fixture", "ingest-live", "refresh-check"])
    ap.add_argument("--db", default=None)
    args = ap.parse_args(argv)
    factory = session_factory(args.db)
    session = factory()
    try:
        if args.command == "refresh-check":
            print(json.dumps(refresh_check(session), indent=2))
            return 0
        results = ingest_all(session, live=args.command == "ingest-live")
        print(json.dumps(results, indent=2))
        return 0 if all(r["status"] in ("SUCCESS", "NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT", "SKIPPED_FIXTURE", "SKIPPED_DOWNLOAD") for r in results) else 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
