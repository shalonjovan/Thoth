"""Unified Knowledge Graph storage (§15): one graph, typed edges.

Ontology relations (PART_OF etc.) and causal relations (INFLUENCES,
PREDICTS...) coexist as DISTINCT typed edges between the same nodes.
Conflicting evidence is preserved in the edge's evidence list — never
silently overwritten."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thoth.canonical.models import Base


def _now():
    return datetime.now(timezone.utc)


class KgNode(Base):
    __tablename__ = "kg_node"
    __table_args__ = (UniqueConstraint("graph_version", "node_id", name="uq_kg_node"),)
    row_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    graph_version: Mapped[str] = mapped_column(String(64), index=True)
    node_id: Mapped[str] = mapped_column(String(255), index=True)  # canonical concept id
    kind: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(255), default="")
    properties: Mapped[dict] = mapped_column(JSON, default=dict)


class KgEdge(Base):
    __tablename__ = "kg_edge"
    __table_args__ = (UniqueConstraint("graph_version", "source_id", "target_id", "relation_type", name="uq_kg_edge"),)
    row_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    graph_version: Mapped[str] = mapped_column(String(64), index=True)
    source_id: Mapped[str] = mapped_column(String(255), index=True)
    target_id: Mapped[str] = mapped_column(String(255), index=True)
    relation_type: Mapped[str] = mapped_column(String(64), index=True)
    evidence_status: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    properties: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)      # all provenance records preserved
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    causal_claim_allowed: Mapped[bool] = mapped_column(String(8), default="false")  # sqlite-friendly bool-as-text


class KgVersion(Base):
    __tablename__ = "kg_version"
    version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    ontology_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    causal_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    parent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    validation: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="published")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
