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


def ingest_all(session, live: bool = True, include_downloads: bool = False,
               only_codes=None, mospi_broad: bool = False) -> list[dict]:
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
                # Preserve the assignment golden fixture as its own pinned
                # release BEFORE the live refresh (brief §4.3): the live
                # source may revise values, but both versions are kept.
                from thoth.layer1.golden import seed_assignment_fixture
                try:
                    seed_assignment_fixture(session)
                except Exception as e:  # never block live ingest on fixture seed
                    print(f"[thoth] golden assignment fixture seed skipped: {e}", flush=True)
                # Anchor slices (All India + Tamil Nadu, Combined) by default;
                # --broad covers all 37 geographies + All India Rural/Urban.
                params = {"broad": mospi_broad, "workers": 4}
            else:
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
    ap.add_argument("command", choices=["ingest-live", "refresh-check", "seed-golden"])
    ap.add_argument("--db", default=None)
    ap.add_argument("--dataset", action="append", dest="datasets", metavar="CODE",
                    help="ingest only this dataset_code (repeatable); default: all specs")
    ap.add_argument("--broad", action="store_true",
                    help="MoSPI CPI: all 37 geographies x Combined + All India Rural/Urban "
                         "(default: anchor slices All India + Tamil Nadu x Combined)")
    args = ap.parse_args(argv)
    factory = session_factory(args.db)
    session = factory()
    try:
        if args.command == "seed-golden":
            from thoth.layer1.golden import GOLDEN_LABEL, seed_assignment_fixture
            rid = seed_assignment_fixture(session)
            print(json.dumps({"golden_release_id": rid, "label": GOLDEN_LABEL}))
            return 0
        if args.command == "refresh-check":
            print(json.dumps(refresh_check(session), indent=2))
            return 0
        results = ingest_all(session, live=True, include_downloads=True,
                             only_codes=set(args.datasets) if args.datasets else None,
                             mospi_broad=args.broad)
        print(json.dumps(results, indent=2))
        return 0 if all(r["status"] in ("SUCCESS", "NO_NEW_RELEASE", "SKIPPED_UNVERIFIED_ENDPOINT", "SKIPPED_DOWNLOAD", "SKIPPED_FILTER") for r in results) else 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
