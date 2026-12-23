"""Source-spec schemas. Secrets are referenced by env-var name only — a
literal secret value in a spec file is a validation error (§11)."""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class MappingRule(BaseModel):
    source_field: str
    canonical_field: str


class ValidationRule(BaseModel):
    name: str
    kind: str  # required|range|unique_grain|allowed_values
    params: dict = Field(default_factory=dict)


class SourceSpec(BaseModel):
    spec_version: str = "1.0"
    source_code: str
    organisation: str
    source_name: str
    url: str = ""
    access_method: str = "api"  # api|download|manual
    licence: str = ""
    auth_ref_env: str | None = None
    trust_status: str = "registered"
    dataset_code: str
    dataset_title: str
    description: str = ""
    domain: str = "prices"
    frequency: str = "monthly"
    geography_level: str = "state"
    update_schedule: str = ""
    endpoint: str = ""
    method: str = "GET"
    params: dict = Field(default_factory=dict)
    source_dimensions: dict[str, dict[str, int]] = Field(default_factory=dict)
    default_source_dimensions: dict[str, str] = Field(default_factory=dict)
    pagination: dict = Field(default_factory=dict)  # {param, page_size, total_pages_key}
    rate_limit_per_sec: float = 2.0
    retries: int = 3
    official: bool = True
    required_measures: list[str] = Field(default_factory=list)
    classification_system: str = ""
    indicator_units: dict = Field(default_factory=dict)  # measure code -> unit code for new indicators
    refresh_cadence_days: int | None = None
    mapping: list[MappingRule] = Field(default_factory=list)
    validation: list[ValidationRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _no_literal_secrets(self):
        blob = self.model_dump_json()
        if re.search(r"(sk-[A-Za-z0-9]|api[_-]?key\s*[:=]\s*['\"][^'\"]+|Bearer\s+\S+)", blob):
            raise ValueError("source spec must not embed literal secrets; use auth_ref_env")
        return self


def load_spec(path: str | Path) -> SourceSpec:
    data = yaml.safe_load(Path(path).read_text())
    return SourceSpec(**data)


def load_specs(directory: str | Path) -> list[SourceSpec]:
    return [load_spec(p) for p in sorted(Path(directory).glob("*.yaml"))]
