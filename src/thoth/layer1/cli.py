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


def ingest_all(session, live: bool = False) -> list[dict]:
    svc = IngestionService(session, raw_dir="data/raw")
    specs = _specs()
    results = []
    cpi = MospiCpiConnector(live=live)
    specs_cpi = specs["mospi_cpi"]
    slices = None
    if live:
        slices = [(1, 3, y, m) for (y, m) in [(2025, i) for i in range(1, 13)] + [(2026, i) for i in range(1, 11)]]
    run = svc.run(specs_cpi, cpi, params={"slices": slices} if slices else {})
    results.append({"dataset": "mospi_cpi", "status": run.status, "fetched": run.fetched,
                    "accepted": run.accepted, "rejected": run.rejected, "errors": run.errors[:5]})
    if "demo_rainfall_monthly" in specs:
        run2 = svc.run(specs["demo_rainfall_monthly"], ManualCsvConnector())
        results.append({"dataset": "demo_rainfall_monthly", "status": run2.status,
                        "fetched": run2.fetched, "accepted": run2.accepted,
                        "rejected": run2.rejected, "errors": run2.errors[:5]})
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="thoth-ingest")
    ap.add_argument("command", choices=["ingest-fixture", "ingest-live"])
    ap.add_argument("--db", default=None)
    args = ap.parse_args(argv)
    factory = session_factory(args.db)
    session = factory()
    try:
        results = ingest_all(session, live=args.command == "ingest-live")
        print(json.dumps(results, indent=2))
        return 0 if all(r["status"] in ("SUCCESS", "NO_NEW_RELEASE") for r in results) else 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
