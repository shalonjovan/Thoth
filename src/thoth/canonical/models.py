"""Canonical statistical data model (handbook §8).

Generic observation model usable by any source/frequency/geography.
Release identity is kept separate from logical observation dimensions so
provisional/final/revised vintages coexist; nothing is overwritten."""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, Enum, Float, ForeignKey, Integer, String,
    Text, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class ReleaseStatus(str, enum.Enum):
    provisional = "provisional"
    final = "final"
    revised = "revised"
    scheduled = "scheduled"


class PublicationState(str, enum.Enum):
    staged = "staged"
    approved = "approved"
    published = "published"
    quarantined = "quarantined"
    rejected = "rejected"


class DataSource(Base):
    __tablename__ = "data_source"
    source_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    organisation: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    access_method: Mapped[str] = mapped_column(String(64), default="api")  # api|download|manual
    licence: Mapped[str | None] = mapped_column(Text, nullable=True)
    auth_ref_env: Mapped[str | None] = mapped_column(String(128), nullable=True)  # env var NAME only
    trust_status: Mapped[str] = mapped_column(String(32), default="registered")
    datasets: Mapped[list["Dataset"]] = relationship(back_populates="source")


class Dataset(Base):
    __tablename__ = "dataset"
    dataset_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_source.source_id"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(64), default="prices")
    frequency: Mapped[str] = mapped_column(String(32), default="monthly")
    geography_level: Mapped[str] = mapped_column(String(64), default="country")
    update_schedule: Mapped[str | None] = mapped_column(String(128), nullable=True)
    access_method: Mapped[str] = mapped_column(String(64), default="api")
    spec_version: Mapped[str] = mapped_column(String(32), default="1.0")
    status: Mapped[str] = mapped_column(String(32), default="active")
    official: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped["DataSource"] = relationship(back_populates="datasets")
    releases: Mapped[list["DatasetRelease"]] = relationship(back_populates="dataset")


class DatasetRelease(Base):
    __tablename__ = "dataset_release"
    __table_args__ = (UniqueConstraint("dataset_id", "source_release_id", name="uq_release_source"),)
    release_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("dataset.dataset_id"), index=True)
    source_release_id: Mapped[str] = mapped_column(String(255))
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reference_period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    reference_period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    release_status: Mapped[ReleaseStatus] = mapped_column(Enum(ReleaseStatus), default=ReleaseStatus.final)
    revision_of: Mapped[str | None] = mapped_column(ForeignKey("dataset_release.release_id"), nullable=True)
    raw_snapshot_id: Mapped[str | None] = mapped_column(ForeignKey("raw_snapshot.snapshot_id"), nullable=True)
    ingestion_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[PublicationState] = mapped_column(Enum(PublicationState), default=PublicationState.staged)
    dataset: Mapped["Dataset"] = relationship(back_populates="releases")


class Indicator(Base):
    __tablename__ = "indicator"
    indicator_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    definition: Mapped[str] = mapped_column(Text, default="")
    measurement_type: Mapped[str] = mapped_column(String(64), default="index")  # index|rate|price|quantity|share|rainfall_mm...
    unit_code: Mapped[str] = mapped_column(String(64))
    base_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_codes: Mapped[dict] = mapped_column(JSON, default=dict)


class Geography(Base):
    __tablename__ = "geography"
    geography_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    level: Mapped[str] = mapped_column(String(32), default="country")  # country|state|district|market
    parent_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    external_codes: Mapped[dict] = mapped_column(JSON, default=dict)


class TimePeriod(Base):
    __tablename__ = "time_period"
    period_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # 2026-10
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    frequency: Mapped[str] = mapped_column(String(32), default="monthly")
    label: Mapped[str] = mapped_column(String(64), default="")


class Unit(Base):
    __tablename__ = "unit"
    unit_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(128))
    dimension: Mapped[str] = mapped_column(String(64))  # index_points|percent|inr_per_kg|mm|count...
    symbol: Mapped[str] = mapped_column(String(32), default="")


class ClassificationNode(Base):
    """Classification system node (e.g. CPI item hierarchy)."""
    __tablename__ = "classification_node"
    __table_args__ = (UniqueConstraint("system", "system_version", "code", name="uq_class_node"),)
    node_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    system: Mapped[str] = mapped_column(String(64), index=True)
    system_version: Mapped[str] = mapped_column(String(32), default="1")
    code: Mapped[str] = mapped_column(String(128), index=True)
    name: Mapped[str] = mapped_column(String(255))
    level: Mapped[str] = mapped_column(String(64), default="item")
    parent_code: Mapped[str | None] = mapped_column(String(128), nullable=True)


class Observation(Base):
    """One canonical observation. Grain = (release, indicator, geography, period, dimensions-json)."""
    __tablename__ = "observation"
    observation_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    release_id: Mapped[str] = mapped_column(ForeignKey("dataset_release.release_id"), index=True)
    indicator_id: Mapped[str] = mapped_column(ForeignKey("indicator.indicator_id"), index=True)
    geography_id: Mapped[str] = mapped_column(String(128), index=True)
    period_id: Mapped[str] = mapped_column(ForeignKey("time_period.period_id"), index=True)
    category_code: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_code: Mapped[str] = mapped_column(String(64))
    dimensions: Mapped[dict] = mapped_column(JSON, default=dict)  # sector, series, ...
    # None means "absent" — missing_reason distinguishes unknown/na/not_released/zero (§5.9)
    missing_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quality_flags: Mapped[list] = mapped_column(JSON, default=list)
    source_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True)


class IngestionRun(Base):
    __tablename__ = "ingestion_run"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    dataset_code: Mapped[str] = mapped_column(String(64), index=True)
    connector_version: Mapped[str] = mapped_column(String(32), default="1.0")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(64), index=True)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    operator: Mapped[str] = mapped_column(String(64), default="system")


class RawSnapshot(Base):
    __tablename__ = "raw_snapshot"
    snapshot_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # sha256
    location: Mapped[str] = mapped_column(String(512))
    format: Mapped[str] = mapped_column(String(32), default="json")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)


class Transformation(Base):
    __tablename__ = "transformation"
    transformation_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(255))
    version: Mapped[str] = mapped_column(String(32), default="1.0")
    input_release_ids: Mapped[list] = mapped_column(JSON, default=list)
    output_release_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    assumptions: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Approval(Base):
    __tablename__ = "approval"
    approval_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    entity_kind: Mapped[str] = mapped_column(String(64))  # release|source|mapping
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    reviewer: Mapped[str] = mapped_column(String(128))
    decision: Mapped[str] = mapped_column(String(32))  # approved|rejected|needs_review
    comments: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DatasetRelation(Base):
    __tablename__ = "dataset_relation"
    relation_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    from_dataset: Mapped[str] = mapped_column(String(64), index=True)
    to_dataset: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64))  # crosswalk|derived_from|complements
    method: Mapped[str] = mapped_column(String(128), default="")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)


class ExternalObservation(Base):
    """Web-acquired candidate observation (§ external collection path).

    Deliberately separate from Observation: official and external data never
    mix. External rows always carry credibility + corroboration metadata
    and are labelled unverified in every answer that cites them."""
    __tablename__ = "external_observation"
    ext_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    dataset_code: Mapped[str] = mapped_column(String(128), index=True)  # web_<topic_slug>
    topic: Mapped[str] = mapped_column(String(255))
    geography_code: Mapped[str] = mapped_column(String(128), index=True)
    period_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    indicator_code: Mapped[str] = mapped_column(String(128))
    value_numeric: Mapped[float] = mapped_column(Float)
    unit_raw: Mapped[str] = mapped_column(String(64), default="")
    unit_code: Mapped[str] = mapped_column(String(64), default="")
    source_url: Mapped[str] = mapped_column(String(1024))
    source_domain: Mapped[str] = mapped_column(String(255), index=True)
    snippet: Mapped[str] = mapped_column(Text, default="")
    extractor: Mapped[str] = mapped_column(String(64), default="regex")  # regex | jev
    extractor_confidence: Mapped[float] = mapped_column(Float, default=0.5)
    base_score: Mapped[float] = mapped_column(Float, default=0.3)
    credibility_score: Mapped[float] = mapped_column(Float, default=0.0)
    corroboration_count: Mapped[int] = mapped_column(Integer, default=1)  # distinct agreeing domains
    status: Mapped[str] = mapped_column(String(32), default="single_source")  # single_source|weak|corroborated
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ExternalAcquisitionRun(Base):
    __tablename__ = "external_acquisition_run"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    topic: Mapped[str] = mapped_column(String(255))
    geography_code: Mapped[str] = mapped_column(String(128), default="")
    period_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    unit_kind: Mapped[str] = mapped_column(String(32), default="money")
    status: Mapped[str] = mapped_column(String(32), index=True)  # corroborated|weak|none|search_failed
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class QuestionRun(Base):
    """Immutable record of one question asked of Layer 3.

    Stores the exact answer snapshot shown to the caller: parsed query,
    plan, evidence bundle and layer trace. Kept as a read-only audit trail;
    history replay must never re-run retrieval or recompute values."""
    __tablename__ = "question_run"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True,
                                        default=lambda: "q-" + _id()[:16])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), index=True, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    engine: Mapped[str] = mapped_column(String(32), default="deterministic")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    parsed_query: Mapped[dict] = mapped_column(JSON, default=dict)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_bundle: Mapped[dict] = mapped_column(JSON, default=dict)
    layer_trace: Mapped[list] = mapped_column(JSON, default=list)


class Job(Base):
    """Async job queue row (ingest | semantic | acquire)."""
    __tablename__ = "job"
    job_id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
