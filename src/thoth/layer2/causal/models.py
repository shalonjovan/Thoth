"""Layer 2B relationship artifacts (§14.4-14.7).

Relation TYPE and evidence STATUS are separate axes and never conflated:
Granger support yields PREDICTS, never CAUSES. A CAUSES /
CAUSAL_EFFECT_SUPPORTED label requires a recorded identification strategy
that passes diagnostics — association alone can never produce it."""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from thoth.canonical.models import Base


class RelationType(str, enum.Enum):
    PART_OF = "PART_OF"
    CORRELATED_WITH = "CORRELATED_WITH"
    PREDICTS = "PREDICTS"
    INFLUENCES = "INFLUENCES"
    CAUSES = "CAUSES"


class EvidenceStatus(str, enum.Enum):
    REJECTED = "REJECTED"
    ASSOCIATION_SUPPORTED = "ASSOCIATION_SUPPORTED"
    CAUSAL_HYPOTHESIS = "CAUSAL_HYPOTHESIS"
    CAUSAL_EFFECT_SUPPORTED = "CAUSAL_EFFECT_SUPPORTED"


class CausalEffect(BaseModel):
    estimated: bool = False
    reason: str = "Identification assumptions not established"
    method: str | None = None
    identification: str | None = None  # regression_adjustment|iv|did|rct_like|none
    estimate: float | None = None      # e.g. elasticity on log-changes
    ci_low: float | None = None
    ci_high: float | None = None
    diagnostics: dict = Field(default_factory=dict)


class EvidenceAssessment(BaseModel):
    statistical: str = "not_tested"        # supported|partial|not_supported|not_tested
    expert_knowledge: str = "unknown"      # supported|contradicted|unknown
    confounders: str = "not_assessed"      # unresolved|assessed_adjusted|none_found|not_assessed
    confounder_candidates: list[str] = Field(default_factory=list)
    mediator_candidates: list[str] = Field(default_factory=list)
    robustness: str = "not_tested"         # stable|partially_stable|unstable|not_tested
    robustness_detail: dict = Field(default_factory=dict)
    causal_effect: CausalEffect = Field(default_factory=CausalEffect)
    temporal: dict = Field(default_factory=dict)
    data_quality: dict = Field(default_factory=dict)


class RelationshipArtifact(BaseModel):
    artifact_id: str
    source: str                 # canonical concept id
    target: str
    relation_type: str
    evidence_status: str
    properties: dict = Field(default_factory=dict)   # lag{value,unit}, temporal_scope, geography, frequency
    evidence_assessment: EvidenceAssessment = Field(default_factory=EvidenceAssessment)
    constraints: dict = Field(default_factory=lambda: {"causal_claim_allowed": False})
    statistics: dict = Field(default_factory=dict)   # correlation, p, q, n, horizons...
    provenance: dict = Field(default_factory=dict)


class CausalAnalysisRow(Base):
    __tablename__ = "causal_analysis"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 default=lambda: datetime.now(timezone.utc))
