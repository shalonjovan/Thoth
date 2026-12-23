"""Ingest the broad MoSPI cache (data/cache, from fetch_mospi_broad.py)
into the canonical store. One release per (geography-set) run is avoided:
releases are per-slice-group so provenance stays honest — slices are grouped
by (state, sector) so each release is one geography-sector series.
"""
from __future__ import annotations

import json

from thoth.canonical.store import session_factory
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.registry.spec import load_specs

MONTHS = [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 11)]
GROUPS = [(s, sec) for s in range(1, 38) for sec in (1, 2, 3)]


def main():
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    session = session_factory()()
    svc = IngestionService(session, raw_dir="data/raw")
    groups = GROUPS
    conn = MospiCpiConnector(cache_dir="data/cache")
    for (state, sector) in groups:
        slices = [(state, sector, y, m) for (y, m) in MONTHS]
        run = svc.run(spec, conn, params={"slices": slices})
        print(f"state={state} sector={sector}: {run.status} fetched={run.fetched} "
              f"accepted={run.accepted} rejected={run.rejected}", flush=True)
        if run.errors:
            print("  first errors:", run.errors[:3], flush=True)
    session.close()


if __name__ == "__main__":
    main()
