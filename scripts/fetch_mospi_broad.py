"""Fetch requested broad MoSPI CPI coverage into a resumable on-disk cache.

Geography and sector slices come from canonical/source metadata. Specify a
period range for a backfill; without one, the script requests the latest
completed month. Each response is cached by source slice and can be ingested
with scripts/ingest_broad.py.
"""
from __future__ import annotations

import concurrent.futures
import argparse
import json
import pathlib
import time
import urllib.parse
import urllib.error
import urllib.request

CACHE = pathlib.Path("data/cache")
from thoth.layer1.connectors.mospi_cpi import live_slices
from thoth.registry.spec import load_specs


def _spec():
    return {
        item.dataset_code: item
        for item in load_specs("configs/sources")
    }["mospi_cpi"]


def plan_slices(*, start_period=None, end_period=None, coverage_end=None, spec=None):
    return live_slices(
        spec or _spec(),
        broad=True,
        start_period=start_period,
        end_period=end_period,
        coverage_end=coverage_end,
    )


def fetch_slice(args, spec=None, cache_dir=CACHE):
    spec = spec or _spec()
    cache_dir = pathlib.Path(cache_dir)
    state, sector, year, month = args
    cf = cache_dir / f"{state}_{sector}_{year}_{month:02d}.json"
    if cf.exists():
        return args, "cached"
    rows, page, total_pages = [], 1, 1
    while page <= total_pages:
        p = {**(spec.params or {}), "year": str(year),
             "month_code": str(month), "state_code": str(state), "sector_code": str(sector),
             "limit": "100", "page": str(page)}
        url = spec.endpoint + "?" + urllib.parse.urlencode(p)
        last = None
        for attempt in range(8):
            try:
                with urllib.request.urlopen(url, timeout=30) as r:
                    d = json.load(r)
                break
            except urllib.error.HTTPError as e:
                last = e
                time.sleep((6.0 if e.code == 429 else 1.0) * (attempt + 1))
            except Exception as e:  # noqa: BLE001
                last = e; time.sleep(1.0 * (attempt + 1))
        else:
            return args, f"FAIL {last}"
        rows.extend(d["data"])
        total_pages = int((d.get("meta_data") or {}).get("totalPages") or 1)
        page += 1
        time.sleep(0.05)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(rows))
    return args, f"ok {len(rows)}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-period", dest="start_period", metavar="YYYY-MM")
    parser.add_argument("--through-period", dest="end_period", metavar="YYYY-MM")
    parser.add_argument("--coverage-end", metavar="YYYY-MM")
    parser.add_argument("--cache-dir", default=str(CACHE))
    args = parser.parse_args(argv)
    spec = _spec()
    slices = plan_slices(
        start_period=args.start_period,
        end_period=args.end_period,
        coverage_end=args.coverage_end,
        spec=spec,
    )
    cache_dir = pathlib.Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    done, failed = 0, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futures = [
            ex.submit(fetch_slice, item, spec, cache_dir)
            for item in slices
        ]
        for future in concurrent.futures.as_completed(futures):
            item, status = future.result()
            done += 1
            if status.startswith("FAIL"):
                failed.append((item, status))
            if done % 50 == 0 or status.startswith("FAIL"):
                print(f"{done}/{len(slices)} last={item} {status}", flush=True)
    print(f"DONE {done} slices, failures={len(failed)}")
    for a, s in failed[:20]:
        print("FAIL", a, s)


if __name__ == "__main__":
    main()
