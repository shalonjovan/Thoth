"""Connector framework (§7.2, §10): federated connectors publish into the
common raw/validation/canonical workflow. Status vocabulary is shared —
"nothing new" (NO_NEW_RELEASE) is never an ingestion failure (§7.3)."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field


class FetchStatus(str, enum.Enum):
    SUCCESS = "SUCCESS"
    NO_NEW_RELEASE = "NO_NEW_RELEASE"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    SCHEMA_CHANGE = "SCHEMA_CHANGE"
    QUALITY_FAILURE = "QUALITY_FAILURE"
    ACCESS_DENIED = "ACCESS_DENIED"
    PARTIAL_LOAD = "PARTIAL_LOAD"


@dataclass
class FetchResult:
    status: FetchStatus
    records: list[dict] = field(default_factory=list)
    raw_payload: bytes = b""
    source_url: str = ""
    errors: list[str] = field(default_factory=list)
    complete: bool = True  # False on PARTIAL_LOAD (some pages succeeded)


class Connector:
    """Base connector. Subclasses implement fetch(); the ingestion service
    handles snapshots, idempotency, validation, staging and publication."""

    name = "base"
    version = "1.0"

    def fetch(self, spec, params: dict | None = None) -> FetchResult:  # pragma: no cover
        raise NotImplementedError
