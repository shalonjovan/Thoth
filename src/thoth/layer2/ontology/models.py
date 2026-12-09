"""Layer 2A ontology artifact models (§13).

Component A output (Ontology Graph) is a *validated ontology model*:
concepts with canonical IDs, physical mappings, semantic relations and
provenance. Ontology structure is NOT economic causality (§13)."""
from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thoth.canonical.models import Base


def _now():
    return datetime.now(timezone.utc)


class Concept(BaseModel):
    concept_id: str          # canonical, e.g. cpt:indicator:CPI_INDEX
    kind: str                # dataset|indicator|geography|period|category|metric|unit
    label: str
    definition: str = ""
    properties: dict = Field(default_factory=dict)


class ConceptMapping(BaseModel):
    concept_id: str
    table: str               # physical table in canonical store
    column: str              # physical column / key
    note: str = ""


class OntologyRelation(BaseModel):
    source_id: str
    target_id: str
    relation_type: str       # PART_OF | HAS_INDICATOR | MEASURED_IN | ...
    note: str = ""


class OntologyArtifact(BaseModel):
    artifact_id: str
    version: str
    dataset_code: str
    concepts: list[Concept] = Field(default_factory=list)
    mappings: list[ConceptMapping] = Field(default_factory=list)
    relations: list[OntologyRelation] = Field(default_factory=list)
    provenance: dict = Field(default_factory=dict)
    validation: dict = Field(default_factory=dict)
    status: str = "published"  # published | needs_review


# --- persistence -------------------------------------------------------
class OntologyArtifactRow(Base):
    __tablename__ = "ontology_artifact"
    artifact_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), index=True)
    dataset_code: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="published")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
