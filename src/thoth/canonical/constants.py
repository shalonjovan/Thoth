"""Single-sourced platform constants (no per-module copies).

Release-status knowledge is NOT hard-coded here: ingestion marks a
release's newest month provisional (unless declared final), and the
catalogue derives provisional periods from dataset releases in the DB
(catalogue.provisional_periods)."""
from __future__ import annotations

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]
MONTH_TO_NUM = {m.lower(): i + 1 for i, m in enumerate(MONTH_NAMES)}
MONTH_TO_NUM["sept"] = 9

NEXT_RELEASE_DUE = "14 Dec 2026"
