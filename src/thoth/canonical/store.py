"""Store: engine/session management + release-vintage views (§8.6)."""
from __future__ import annotations

import os
from datetime import date, datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from .models import (
    Base,
    DatasetRelease,
    IngestionRun,
    Observation,
    PublicationState,
)

DEFAULT_URL = "sqlite:///./thoth.db"


def database_url() -> str:
    return os.environ.get("THOTH_DATABASE_URL", DEFAULT_URL)


def make_engine(url: str | None = None):
    url = url or database_url()
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    return create_engine(url, future=True, **kwargs)


def init_db(engine=None) -> sessionmaker:
    engine = engine or make_engine()
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def session_factory(url: str | None = None) -> sessionmaker:
    return init_db(make_engine(url))


def published_release_ids(session: Session) -> list[str]:
    """Releases visible in the current/latest-approved view."""
    rows = session.scalars(
        select(DatasetRelease).where(
            DatasetRelease.state.in_(
                [PublicationState.published, PublicationState.approved]
            )
        )
    ).all()
    # Latest release wins per dataset in periods it covers; superseded vintages
    # remain stored but are replaced by their revision for the same period.
    return [r.release_id for r in rows]


def as_of_release_ids(session: Session, as_of: date) -> list[str]:
    """Point-in-time view: releases published on/before `as_of` (§8.6)."""
    rows = session.scalars(
        select(DatasetRelease).where(DatasetRelease.publication_date <= as_of)
    ).all()
    return [r.release_id for r in rows]


def _run_time_key(value: datetime | None) -> datetime:
    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_revision_descendant(
    candidate_id: str,
    ancestor_id: str,
    releases_by_id: dict[str, DatasetRelease],
) -> bool:
    current = releases_by_id.get(candidate_id)
    visited = set()
    while current is not None and current.revision_of:
        parent_id = current.revision_of
        if parent_id == ancestor_id:
            return True
        if parent_id in visited:
            return False
        visited.add(parent_id)
        current = releases_by_id.get(parent_id)
    return False


def release_precedes(
    candidate: DatasetRelease,
    candidate_started_at: datetime | None,
    incumbent: DatasetRelease,
    incumbent_started_at: datetime | None,
    releases_by_id: dict[str, DatasetRelease],
) -> bool:
    """Whether `candidate` is the preferred current version over `incumbent`.

    Explicit revision ancestry takes precedence over publication timestamps.
    Unrelated releases are ranked by publication date, ingestion time, then a
    stable release identifier.
    """
    if candidate.release_id == incumbent.release_id:
        return False
    if _is_revision_descendant(candidate.release_id, incumbent.release_id, releases_by_id):
        return True
    if _is_revision_descendant(incumbent.release_id, candidate.release_id, releases_by_id):
        return False

    candidate_rank = (
        candidate.publication_date or date.min,
        _run_time_key(candidate_started_at),
        candidate.release_id,
    )
    incumbent_rank = (
        incumbent.publication_date or date.min,
        _run_time_key(incumbent_started_at),
        incumbent.release_id,
    )
    return candidate_rank > incumbent_rank


def latest_observations(
    session: Session,
    *,
    dataset_code: str | None = None,
    indicator_id: str | None = None,
    geography_ids: list[str] | set[str] | None = None,
    period_ids: list[str] | set[str] | None = None,
    category_codes: list[str] | set[str] | None = None,
    non_null: bool = False,
) -> list[Observation]:
    """Current view: for each logical key, the observation from the newest
    published release covering it. Revisions supersede, never erase."""
    from .models import Dataset

    q = select(Observation, DatasetRelease, IngestionRun.started_at)
    if dataset_code:
        q = q.join(DatasetRelease, Observation.release_id == DatasetRelease.release_id).join(
            Dataset, DatasetRelease.dataset_id == Dataset.dataset_id
        ).where(Dataset.code == dataset_code)
    else:
        q = q.join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
    q = q.where(DatasetRelease.state.in_([PublicationState.published, PublicationState.approved]))
    if indicator_id is not None:
        q = q.where(Observation.indicator_id == indicator_id)
    if geography_ids is not None:
        geo_list = list(geography_ids)
        if not geo_list:
            return []
        q = q.where(Observation.geography_id.in_(geo_list))
    if period_ids is not None:
        per_list = list(period_ids)
        if not per_list:
            return []
        q = q.where(Observation.period_id.in_(per_list))
    if category_codes is not None:
        cat_list = list(category_codes)
        if not cat_list:
            return []
        q = q.where(Observation.category_code.in_(cat_list))
    if non_null:
        q = q.where(Observation.value_numeric.is_not(None))
    q = q.outerjoin(IngestionRun, DatasetRelease.ingestion_run_id == IngestionRun.run_id)
    rows = session.execute(q).all()
    if not rows:
        return []
    releases = session.scalars(select(DatasetRelease)).all()
    releases_by_id = {release.release_id: release for release in releases}
    best: dict[tuple, tuple[Observation, DatasetRelease, datetime | None]] = {}
    import json as _json
    for obs, rel, started_at in rows:
        key = (obs.indicator_id, obs.geography_id, obs.period_id, obs.category_code,
               tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                            for k, v in (obs.dimensions or {}).items())))
        incumbent = best.get(key)
        if incumbent is None or release_precedes(
            rel, started_at, incumbent[1], incumbent[2], releases_by_id
        ):
            best[key] = (obs, rel, started_at)
    return [row[0] for row in best.values()]
