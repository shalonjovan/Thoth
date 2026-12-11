"""IMD Pune subdivision monthly rainfall connector (HTML tables).

Source: https://imdpune.gov.in/cmpg/subdivrainfall/{slug}.html — official
IMD subdivision monthly ACTL series 1901-present (area-weighted, mm).
Pages verified live 2026-12-11 (lakshadweep.html, jammu&kashmir.html,
punjab.html, telangana.html...). This is the official subdivision series,
superior to bounding-box gridded estimates where a subdivision page exists.
Andaman & Nicobar's page slug could not be located (index 403, slug probes
404 — recorded in suitability.md); its gridded estimate remains in use.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from thoth.security import guarded_urlopen

from .base import Connector, FetchResult, FetchStatus

transform_note = ("IMD Pune subdivision HTML ACTL monthly tables -> long records; "
                  "NORM rows skipped; values mm")

_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class _TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_subdivision_html(html_text: str, geography_code: str, geography_name: str,
                           subdivision_label: str, since: str = "1901-01") -> list[dict]:
    """Pure parser (testable): ACTL rows -> monthly records."""
    parser = _TableParser()
    parser.feed(html_text)
    records = []
    for cells in parser.rows:
        if len(cells) < 14:
            continue
        year_txt = cells[0].replace("\\", "").strip()
        kind = cells[1].replace("\\", "").strip().upper() if len(cells) > 1 else ""
        if kind != "ACTL" or not re.fullmatch(r"\d{4}", year_txt):
            continue
        year = int(year_txt)
        for mi,cell in enumerate(cells[2:14]):
            period = f"{year:04d}-{mi+1:02d}"
            if period < since:
                continue
            raw = cell.replace("\\", "").replace(",", "").strip()
            if not raw or raw in ("-", "NA", "N/A"):
                continue
            try:
                val = float(raw)
            except ValueError:
                continue
            records.append({
                "geography_code": geography_code, "geography_name": geography_name,
                "geography_level": "state", "period_code": period,
                "category_code": "TOTAL", "category_name": "Total", "category_level": "aggregate",
                "dimensions": {"sector": None, "source": "imd_pune_subdivision_html",
                               "subdivision": subdivision_label,
                               "aggregation": "imd_official_subdivision_area_weighted"},
                "measures": {"RAINFALL_MM": val},
                "quality_flags": [],
                "source_record_id": f"imd-subdiv|{geography_code}|{period}",
            })
    return records


class ImdSubdivisionConnector(Connector):
    name = "imd_subdivision"
    version = "1.0"
    transform_note = transform_note

    def __init__(self, http_get=None):
        self._http_get = http_get  # callable(url) -> bytes (tests)

    def fetch(self, spec, params: dict | None = None) -> FetchResult:
        params = params or {}
        url = params.get("url") or spec.endpoint
        geo = params.get("geography") or (spec.params or {}).get("geography", "ALL_INDIA")
        label = params.get("subdivision") or (spec.params or {}).get("subdivision", geo.title())
        since = params.get("since") or (spec.params or {}).get("since", "1901-01")
        if not url:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, errors=["subdivision page URL not configured"])
        try:
            if self._http_get is not None:
                payload = self._http_get(url)
            else:
                payload = guarded_urlopen(
                    url, timeout=120, max_bytes=10_000_000,
                    headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"})
        except Exception as e:
            return FetchResult(FetchStatus.RETRYABLE_FAILURE, errors=[str(e)][:300])
        records = parse_subdivision_html(payload.decode("utf-8", "replace"), geo,
                                         geo.replace("_", " ").title(), label, since=since)
        if not records:
            return FetchResult(FetchStatus.SCHEMA_CHANGE, raw_payload=payload[:200000],
                               source_url=url, errors=["no ACTL rows parsed from subdivision page"])
        return FetchResult(FetchStatus.SUCCESS, records=records, raw_payload=payload[:2_000_000],
                           source_url=url)
