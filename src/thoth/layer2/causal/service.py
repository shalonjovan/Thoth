"""Persist causal runs and expose the latest accepted artifacts to Layer 2C."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.layer2.causal.discovery import AlignedSeries, discover
from thoth.layer2.causal.models import CausalAnalysisRow, RelationshipArtifact


def run_and_persist(session: Session, series_map: dict[str, AlignedSeries], **kw) -> dict:
    result = discover(series_map, **kw)
    payload = {"run_id": result["run_id"], "version": result["version"],
               "artifacts": [a.model_dump() for a in result["artifacts"]],
               "rejected": [a.model_dump() for a in result["rejected"]],
               "diagnostics": result["diagnostics"], "provenance": result["provenance"]}
    row = CausalAnalysisRow(run_id=result["run_id"], version=result["version"], payload=payload)
    session.merge(row)
    session.commit()
    return result


def latest_artifacts(session: Session) -> list[RelationshipArtifact]:
    row = session.scalars(select(CausalAnalysisRow).order_by(
        CausalAnalysisRow.created_at.desc())).first()
    if row is None:
        return []
    return [RelationshipArtifact(**a) for a in row.payload.get("artifacts", [])]
