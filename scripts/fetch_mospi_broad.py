"""Fetch broad MoSPI CPI coverage into a resumable on-disk cache.

Slices: all 37 geographies (state_code 1..37) x Combined x Jan2025-Oct2026,
plus All India x Rural/Urban. Each slice is the full paged API response
(division/group/class/sub-class/item rows), cached as
data/cache/{state}_{sector}_{year}_{month:02d}.json — re-runs skip cached
slices. Ingest afterwards with scripts/ingest_broad.py.
"""
from __future__ import annotations

import concurrent.futures
import json
import pathlib
import time
import urllib.parse
import urllib.error
import urllib.request

API = "https://api.mospi.gov.in/api/cpi/getCPIData"
CACHE = pathlib.Path("data/cache")
MONTHS = [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 11)]
SLICES = (
    [(s, 3, y, m) for s in range(1, 38) for (y, m) in MONTHS]
    + [(1, sec, y, m) for sec in (1, 2) for (y, m) in MONTHS]
)


def fetch_slice(args):
    state, sector, year, month = args
    cf = CACHE / f"{state}_{sector}_{year}_{month:02d}.json"
    if cf.exists():
        return args, "cached"
    rows, page, total_pages = [], 1, 1
    while page <= total_pages:
        p = {"base_year": "2024", "series": "Current", "year": str(year),
             "month_code": str(month), "state_code": str(state), "sector_code": str(sector),
             "limit": "100", "page": str(page), "Format": "JSON"}
        url = API + "?" + urllib.parse.urlencode(p)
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
    CACHE.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(rows))
    return args, f"ok {len(rows)}"


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    done, failed = 0, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for args, status in ex.map(fetch_slice, SLICES):
            done += 1
            if status.startswith("FAIL"):
                failed.append((args, status))
            if done % 50 == 0 or status.startswith("FAIL"):
                print(f"{done}/{len(SLICES)} last={args} {status}", flush=True)
    print(f"DONE {done} slices, failures={len(failed)}")
    for a, s in failed[:20]:
        print("FAIL", a, s)


if __name__ == "__main__":
    main()
