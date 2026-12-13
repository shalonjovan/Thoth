"""MoSPI eSankhyiki CPI connector (§7.1).

Mirrors the verified paging behaviour of ontology/ingest/load_mospi_cpi.py:
GET https://api.mospi.gov.in/api/cpi/getCPIData with base_year/series/year/
month_code/state_code/sector_code, limit=100, meta_data.totalPages paging.

Two modes:
- live=True: fetch from the API (opt-in; needs network).
- live=True (production default): fetch from the MoSPI API.
  live=False (explicit, tests only): read the recorded API fixture
  (tests/fixtures/mospi_cpi_fixture.json, recorded live 2026-12-09).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .base import Connector, FetchResult, FetchStatus

from thoth.canonical.constants import MONTH_NAMES as _MN
from thoth.canonical.geographies import BY_NAME as GEO_CODES

MONTHS = {m: i + 1 for i, m in enumerate(_MN)}

# Live slice coverage. The assignment check values (3 Dec 2026) include
# Tamil Nadu (state_code 31), so a live ingest of All India alone cannot
# reproduce them — the anchor set is the minimum live-complete set.
ANCHOR_MONTHS = [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 11)]
ANCHOR_STATES = (1, 31)  # 1 = All India, 31 = Tamil Nadu (verified vs fixture/API)


def live_slices(broad: bool = False) -> list[tuple]:
    """(state_code, sector_code, year, month_code) slices for a live fetch.

    anchor (default): All India + Tamil Nadu x Combined x Jan2025-Oct2026
    (44 slices, reproduces all four assignment check values live).
    broad: all 37 geographies x Combined (state_code 1..37, as in
    scripts/fetch_mospi_broad.py) plus All India Rural/Urban (858 slices).
    """
    if broad:
        return ([(s, 3, y, m) for s in range(1, 38) for (y, m) in ANCHOR_MONTHS]
                + [(1, sec, y, m) for sec in (1, 2) for (y, m) in ANCHOR_MONTHS])
    return [(st, 3, y, m) for st in ANCHOR_STATES for (y, m) in ANCHOR_MONTHS]


class _PartialLoad(Exception):
    def __init__(self, rows, cause):
        super().__init__(cause)
        self.rows = rows


def _to_float(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def normalise_row(row: dict) -> dict | None:
    """API row -> canonical record. Division-level rows only in fixtures;
    live mode returns all rows and normalise handles item-level too."""
    month = MONTHS.get(row.get("month") or "")
    if month is None or row.get("year") is None:
        return None
    code = row.get("code") or "GEN"
    level = "aggregate" if code == "GEN" else (
        "item" if row.get("item") else "sub_class" if row.get("sub_class")
        else "class" if row.get("class") else "group" if row.get("group") else "division")
    name = (row.get("item") or row.get("sub_class") or row.get("class")
            or row.get("group") or row.get("division") or "CPI (General)")
    state = row.get("state") or "All India"
    return {
        "geography_code": GEO_CODES.get(state, state.upper().replace(" ", "_")),
        "geography_name": state,
        "geography_level": "country" if state == "All India" else "state",
        "period_code": f"{int(row['year']):04d}-{month:02d}",
        "category_code": str(code),
        "category_name": name,
        "category_level": level,
        "dimensions": {"sector": row.get("sector"), "series": row.get("series"),
                       "state_code": row.get("state_code")},
        "measures": {"CPI_INDEX": _to_float(row.get("index")),
                     "CPI_INFLATION_YOY": _to_float(row.get("inflation"))},
        "quality_flags": (["imputed"] if row.get("imputation") == "Y" else []),
        "source_record_id": f"{state}|{row.get('sector')}|{row['year']}-{month:02d}|{code}",
    }


class MospiCpiConnector(Connector):
    name = "mospi_cpi"
    version = "1.0"

    def __init__(self, fixture_path: str | Path | None = None, live: bool = True,
                 http_get=None, sleep=time.sleep, cache_dir: str | Path | None = None):
        self.fixture_path = Path(fixture_path) if fixture_path else (
            Path(__file__).resolve().parents[4] / "tests" / "fixtures" / "mospi_cpi_fixture.json")
        self.live = live
        self.cache_dir = Path(cache_dir) if cache_dir else None  # recorded slice files {state}_{sector}_{y}_{m}.json
        self._http_get = http_get  # injectable for failure-injection tests
        self._sleep = sleep

    # -- live ----------------------------------------------------------
    def _fetch_page(self, url: str, retries: int = 3):
        last = None
        for attempt in range(retries):
            try:
                if self._http_get is not None:
                    return self._http_get(url)
                with urllib.request.urlopen(url, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise PermissionError(f"access denied: {url}") from e
                last = e
                if e.code == 429:
                    # Throttled: back off seconds, capped (bounded startup).
                    self._sleep(min(3.0 * (attempt + 1), 12.0))
                    continue
                self._sleep(min(0.5 * (attempt + 1), 2.0))
            except (urllib.error.URLError, TimeoutError) as e:
                # Connection resets are transient per-request (probed live):
                # short retry wins; long sleeps just burn the time budget.
                last = e
                self._sleep(min(0.5 * (attempt + 1), 2.0))
        raise RuntimeError(f"API failed after retries: {url}: {last}")

    def _live_slice(self, spec, state_code, sector_code, year, month_code):
        rows, page, total_pages = [], 1, 1
        while page <= total_pages:
            params = {**(spec.params or {}), "year": str(year), "month_code": str(month_code),
                      "state_code": str(state_code), "sector_code": str(sector_code),
                      "limit": "100", "page": str(page)}
            url = spec.endpoint + "?" + urllib.parse.urlencode(params)
            try:
                d = self._fetch_page(url, retries=max(int(spec.retries or 3), 4))
            except Exception as e:
                if rows:  # some pages succeeded: partial load, not a clean retryable failure
                    raise _PartialLoad(rows, str(e)) from e
                raise
            if not isinstance(d, dict) or "data" not in d:
                raise ValueError(f"unexpected API envelope: {str(d)[:200]}")
            rows.extend(d["data"])
            total_pages = int((d.get("meta_data") or {}).get("totalPages") or 1)
            page += 1
            self._sleep(0.05)
        return rows

    # -- fetch ----------------------------------------------------------
    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        try:
            if self.cache_dir is not None:
                slices = params.get("slices") or []
                raw_rows, payloads = [], []
                for (st, sec, y, m) in slices:
                    cf = self.cache_dir / f"{st}_{sec}_{y}_{m:02d}.json"
                    if not cf.exists():
                        return FetchResult(FetchStatus.SCHEMA_CHANGE,
                                           errors=[f"cache slice missing: {cf} (run scripts/fetch_mospi_broad.py)"])
                    chunk = cf.read_bytes()
                    payloads.append(chunk)
                    raw_rows.extend(json.loads(chunk))
                payload = b"\n".join(payloads)
                source_url = f"cache:{self.cache_dir}"
            elif self.live:
                slices = params.get("slices") or live_slices(broad=bool(params.get("broad")))
                workers = max(1, int(params.get("workers") or 2))
                rows_by_slice: list[list] = [[] for _ in slices]
                slice_errors: dict[int, str] = {}
                access_denied = False

                def _one(idx_sl):
                    idx, (st, sec, y, m) = idx_sl
                    return idx, self._live_slice(spec, st, sec, y, m)

                def _record(i, fn):
                    nonlocal access_denied
                    try:
                        rows_by_slice[i] = fn()
                    except _PartialLoad as e:
                        rows_by_slice[i] = e.rows
                        slice_errors[i] = f"slice {slices[i]}: {e}"
                    except PermissionError as e:
                        access_denied = True
                        slice_errors[i] = f"slice {slices[i]}: {e}"
                    except Exception as e:
                        slice_errors[i] = f"slice {slices[i]}: {e}"

                if workers > 1 and len(slices) > 1:
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                        futs = {ex.submit(_one, (i, sl)): i for i, sl in enumerate(slices)}
                        for fut in concurrent.futures.as_completed(futs):
                            i = futs[fut]
                            _record(i, lambda fut=fut: fut.result()[1])
                else:
                    for i, sl in enumerate(slices):
                        _record(i, lambda sl=sl: self._live_slice(spec, *sl))
                # One sequential retry pass for slices that failed or came
                # back partial (throttling is usually transient); a retry
                # only replaces rows when it returns more complete data.
                for i in sorted(slice_errors):
                    try:
                        rows = self._live_slice(spec, *slices[i])
                        rows_by_slice[i] = rows
                        del slice_errors[i]
                    except _PartialLoad as e:
                        if len(e.rows) > len(rows_by_slice[i]):
                            rows_by_slice[i] = e.rows
                    except PermissionError:
                        access_denied = True
                    except Exception:
                        pass
                raw_rows = [r for rows in rows_by_slice for r in rows]
                err_list = [slice_errors[i] for i in sorted(slice_errors)]
                if err_list and not raw_rows:
                    return FetchResult(FetchStatus.ACCESS_DENIED if access_denied
                                       else FetchStatus.RETRYABLE_FAILURE,
                                       errors=err_list[:5])
                if err_list:
                    records = [r for r in (normalise_row(x) for x in raw_rows) if r]
                    return FetchResult(FetchStatus.PARTIAL_LOAD, records=records,
                                       raw_payload=json.dumps(raw_rows).encode(),
                                       source_url=spec.endpoint,
                                       errors=[f"{len(err_list)} slice(s) failed: {err_list[0]}"],
                                       complete=False)
                payload = json.dumps(raw_rows).encode()
                source_url = spec.endpoint
            else:
                payload = self.fixture_path.read_bytes()
                data = json.loads(payload)
                raw_rows = []
                wanted = params.get("slices")  # list of (state,sector,year,month) or None=all
                for sl in data.get("slices", []):
                    key = (sl["state_code"], sl["sector_code"], sl["year"], sl["month_code"])
                    if wanted is None or key in [tuple(w) for w in wanted]:
                        raw_rows.extend(sl["rows"])
                source_url = f"fixture:{self.fixture_path}"
        except _PartialLoad as e:
            records = [r for r in (normalise_row(x) for x in e.rows) if r]
            return FetchResult(FetchStatus.PARTIAL_LOAD, records=records,
                               raw_payload=json.dumps(e.rows).encode(),
                               source_url=spec.endpoint, errors=[f"partial pages: {e}"],
                               complete=False)
        except PermissionError as e:
            return FetchResult(FetchStatus.ACCESS_DENIED, errors=[str(e)])
        except FileNotFoundError as e:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=[f"fixture missing: {e}"])
        except Exception as e:  # retryable transport failure
            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)])

        records = [r for r in (normalise_row(x) for x in raw_rows) if r]
        if not records:
            return FetchResult(FetchStatus.NO_NEW_RELEASE, raw_payload=payload, source_url=source_url)
        # Schema sanity: required API fields present on (nearly) all rows
        keys = set()
        for x in raw_rows[:50]:
            keys |= set(x.keys())
        if not {"index", "inflation", "month", "year"} <= keys:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, raw_payload=payload, source_url=source_url,
                               errors=[f"unexpected API fields: {sorted(keys)}"])
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=payload,
                           source_url=source_url)
