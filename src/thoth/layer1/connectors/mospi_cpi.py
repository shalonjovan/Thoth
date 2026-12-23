"""MoSPI eSankhyiki CPI connector (§7.1).

Mirrors the verified paging behaviour of ontology/ingest/load_mospi_cpi.py:
GET https://api.mospi.gov.in/api/cpi/getCPIData with base_year/series/year/
month_code/state_code/sector_code, limit=100, meta_data.totalPages paging.

Live mode fetches requested/current slices from the API. Offline mode reads a
recorded source snapshot for connector and ingestion smoke tests.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from .base import Connector, FetchResult, FetchStatus

from thoth.canonical.constants import MONTH_NAMES as _MN
from thoth.canonical.geographies import BY_CODE, BY_NAME as GEO_CODES, GEOGRAPHIES

MONTHS = {m: i + 1 for i, m in enumerate(_MN)}

def _previous_month(today: date) -> str:
    year, month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return f"{year:04d}-{month:02d}"


def _next_month(period: str) -> str:
    year, month = _parse_period(period)
    year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return f"{year:04d}-{month:02d}"


def _parse_period(period: str) -> tuple[int, int]:
    try:
        year_text, month_text = period.split("-", 1)
        year, month = int(year_text), int(month_text)
        if year < 1 or month not in range(1, 13):
            raise ValueError
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"period must use YYYY-MM format: {period!r}") from exc
    return year, month


def _period_range(start_period: str, end_period: str) -> list[tuple[int, int]]:
    year, month = _parse_period(start_period)
    end_year, end_month = _parse_period(end_period)
    if (year, month) > (end_year, end_month):
        return []
    periods = []
    while (year, month) <= (end_year, end_month):
        periods.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return periods


def live_slices(
    spec,
    broad: bool = False,
    *,
    geography_codes: list[str] | None = None,
    sector_names: list[str] | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    coverage_end: str | None = None,
    today: date | None = None,
) -> list[tuple[int, int, int, int]]:
    """Build API slices from source metadata and caller/data-derived coverage.

    By default, fetch the latest completed month. Pass `coverage_end` to
    continue an existing store, or explicit period bounds for a backfill.
    Geography and sector identifiers come from the canonical geography registry
    and source specification rather than a benchmark-specific anchor set.
    """
    today = today or date.today()
    end_period = end_period or _previous_month(today)
    if start_period is None:
        start_period = _next_month(coverage_end) if coverage_end else end_period
    periods = _period_range(start_period, end_period)
    if not periods:
        return []

    if geography_codes is None:
        selected_geographies = (
            GEOGRAPHIES
            if broad
            else [row for row in GEOGRAPHIES if row[3] == "country"]
        )
    else:
        unknown = set(geography_codes) - set(BY_CODE)
        if unknown:
            raise ValueError(f"unknown canonical geography codes: {sorted(unknown)}")
        selected_geographies = [
            (BY_CODE[code][0], code, code, BY_CODE[code][2])
            for code in geography_codes
        ]

    source_sectors = (getattr(spec, "source_dimensions", {}) or {}).get("sector", {})
    if sector_names is None:
        default_sector = (getattr(spec, "default_source_dimensions", {}) or {}).get("sector")
        sector_names = list(source_sectors) if broad or not default_sector else [default_sector]
    unknown_sectors = set(sector_names) - set(source_sectors)
    if unknown_sectors:
        raise ValueError(f"unknown source sector names: {sorted(unknown_sectors)}")

    return [
        (state_code, int(source_sectors[sector_name]), year, month)
        for state_code, _, _, _ in selected_geographies
        for sector_name in sector_names
        for year, month in periods
    ]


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
                with urllib.request.urlopen(url, timeout=15) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise PermissionError(f"access denied: {url}") from e
                last = e
                if e.code == 429:
                    # Throttled: back off seconds, capped (bounded startup).
                    self._sleep(min(2.0 * (attempt + 1), 8.0))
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
                d = self._fetch_page(url, retries=max(int(spec.retries or 3), 3))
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
                slices = params.get("slices") if params.get("slices") is not None else []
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
                slices = (
                    params["slices"]
                    if params.get("slices") is not None
                    else live_slices(
                        spec,
                        broad=bool(params.get("broad")),
                        geography_codes=params.get("geography_codes"),
                        sector_names=params.get("sector_names"),
                        start_period=params.get("start_period"),
                        end_period=params.get("end_period"),
                        coverage_end=params.get("coverage_end"),
                    )
                )
                workers = max(1, int(params.get("workers") or 4))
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
