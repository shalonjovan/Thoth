"""Ingest the broad MoSPI cache (data/cache, from fetch_mospi_broad.py)
into the canonical store. One release per (geography-set) run is avoided:
releases are per-slice-group so provenance stays honest — slices are grouped
by (state, sector) so each release is one geography-sector series.
"""
from __future__ import annotations

import argparse
from thoth.canonical.store import session_factory
from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
from thoth.layer1.ingestion import IngestionService
from thoth.registry.spec import load_specs


def plan_slices(*, start_period=None, end_period=None, coverage_end=None, spec=None):
    spec = spec or {
        item.dataset_code: item
        for item in load_specs("configs/sources")
    }["mospi_cpi"]
    from thoth.layer1.connectors.mospi_cpi import live_slices
    return live_slices(
        spec,
        broad=True,
        start_period=start_period,
        end_period=end_period,
        coverage_end=coverage_end,
    )


def groups_from_slices(slices):
    return sorted({(state, sector) for state, sector, _, _ in slices})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-period", dest="start_period", metavar="YYYY-MM")
    parser.add_argument("--through-period", dest="end_period", metavar="YYYY-MM")
    parser.add_argument("--coverage-end", metavar="YYYY-MM")
    parser.add_argument("--cache-dir", default="data/cache")
    parser.add_argument("--db", default=None)
    args = parser.parse_args(argv)
    spec = {s.dataset_code: s for s in load_specs("configs/sources")}["mospi_cpi"]
    slices_to_ingest = plan_slices(
        start_period=args.start_period,
        end_period=args.end_period,
        coverage_end=args.coverage_end,
        spec=spec,
    )
    session = session_factory(args.db)()
    svc = IngestionService(session, raw_dir="data/raw")
    groups = groups_from_slices(slices_to_ingest)
    conn = MospiCpiConnector(cache_dir=args.cache_dir)
    for (state, sector) in groups:
        slices = [
            sl for sl in slices_to_ingest
            if sl[0] == state and sl[1] == sector
        ]
        run = svc.run(spec, conn, params={"slices": slices})
        print(f"state={state} sector={sector}: {run.status} fetched={run.fetched} "
              f"accepted={run.accepted} rejected={run.rejected}", flush=True)
        if run.errors:
            print("  first errors:", run.errors[:3], flush=True)
    session.close()


if __name__ == "__main__":
    main()
