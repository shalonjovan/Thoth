"""Refresh evaluation (§7.3): decide whether a dataset is due a re-check
from its publication cadence and loaded coverage. Pure evaluation — the
caller decides whether to actually fetch (API POST /refresh or CLI)."""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from thoth.layer1.catalogue import catalogue


def _prev_month(today: date) -> str:
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return f"{y:04d}-{m:02d}"


def slices_until(today: date):
    """Monthly (state=1, sector=3) slices Jan-2025 .. last completed month."""
    out = []
    y, m = 2025, 1
    end = _prev_month(today)
    while f"{y:04d}-{m:02d}" <= end:
        out.append((1, 3, y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class RefreshService:
    def __init__(self, session: Session):
        self.session = session

    def evaluate(self, dataset_code: str, today: date | None = None) -> dict:
        today = today or date.today()
        entry = next((c for c in catalogue(self.session)
                      if c["dataset_code"] == dataset_code), None)
        if entry is None:
            return {"dataset": dataset_code, "due": True, "checked_on": today.isoformat(),
                    "reason": "dataset not in catalogue (never loaded)", "coverage_end": None}
        cov_end = entry["coverage"].get("period_end")
        if entry["frequency"] == "monthly":
            expected = _prev_month(today)
            due = cov_end is None or cov_end < expected
            reason = (f"monthly cadence: latest complete month is {expected}, loaded through {cov_end}"
                      if due else f"up to date through {cov_end} (expected latest {expected})")
        else:
            due = cov_end is None
            reason = (f"non-monthly dataset ({entry['frequency']}); re-check on its release "
                      "calendar, not by polling" if not due else "no data loaded yet")
        return {"dataset": dataset_code, "due": bool(due), "checked_on": today.isoformat(),
                "reason": reason, "coverage_end": cov_end,
                "frequency": entry["frequency"]}
