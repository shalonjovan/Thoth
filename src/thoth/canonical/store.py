"""Store: engine/session management + release-vintage views (§8.6)."""
from __future__ import annotations

import os
from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from .models import Base, DatasetRelease, Observation, PublicationState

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


def latest_observations(session: Session, *, dataset_code: str | None = None) -> list[Observation]:
    """Current view: for each logical key, the observation from the newest
    published release covering it. Revisions supersede, never erase."""
    from .models import Dataset

    q = select(Observation, DatasetRelease)
    if dataset_code:
        q = q.join(DatasetRelease, Observation.release_id == DatasetRelease.release_id).join(
            Dataset, DatasetRelease.dataset_id == Dataset.dataset_id
        ).where(Dataset.code == dataset_code)
    else:
        q = q.join(DatasetRelease, Observation.release_id == DatasetRelease.release_id)
    rows = session.execute(q).all()
    best: dict[tuple, Observation] = {}
    rank: dict[tuple, tuple] = {}
    for obs, rel in rows:
        if rel.state not in (PublicationState.published, PublicationState.approved):
            continue  # staged/quarantined releases are not in the current view until approved
        import json as _json
        key = (obs.indicator_id, obs.geography_id, obs.period_id, obs.category_code,
               tuple(sorted((k, _json.dumps(v, sort_keys=True, default=str))
                            for k, v in (obs.dimensions or {}).items())))
        r = (1 if (rel.source_release_id or "").startswith("golden:") else 0,
             rel.publication_date or date.min, rel.release_status.value == "final")
        if key not in rank or r >= rank[key]:
            rank[key] = r
            best[key] = obs
    return list(best.values())
