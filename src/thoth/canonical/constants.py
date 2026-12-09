"""Single-sourced platform constants (no per-module copies).

PROVISIONAL_PERIODS is the *fallback* release-status knowledge for the
loaded CPI data (assignment §2.4: Oct-2026 provisional at 3 Dec 2026).
The catalogue derives provisional periods from dataset releases at query
time when a session is available (catalogue.provisional_periods); this
constant is only the offline default."""
from __future__ import annotations

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]
MONTH_TO_NUM = {m.lower(): i + 1 for i, m in enumerate(MONTH_NAMES)}
MONTH_TO_NUM["sept"] = 9

PROVISIONAL_PERIODS = {"2026-10"}
NEXT_RELEASE_DUE = "14 Dec 2026"
