"""Question-run persistence and replay queries.

History is a side channel: a persisted snapshot of the exact answer,
evidence and traversal returned by Layer 3. Saving must never alter answer
values or fail an /ask request, and request context is sanitized before use.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import QuestionRun

_SECRET_KEY_PARTS = ("token", "secret", "password", "api_key", "authorization")


def _safe_context(value: Any) -> Any:
    """JSON-safe copy of user context without internal or secret-like keys."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        out: dict = {}
        for key, item in value.items():
            key_str = str(key)
            lowered = key_str.lower()
            if key_str.startswith("_") or any(part in lowered for part in _SECRET_KEY_PARTS):
                continue
            cleaned = _safe_context(item)
            if cleaned is not None or item is None:
                out[key_str] = cleaned
        return out
    if isinstance(value, (list, tuple, set)):
        return [_safe_context(item) for item in value
                if _safe_context(item) is not None or item is None]
    try:
        import json
        json.dumps(value)
        if isinstance(value, (int, float, bool, str)):
            return value
    except Exception:
        pass
    return None


def _jsonable(value: Any) -> Any:
    """Convert nested values to JSON-compatible primitives, defensive on odd objects."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        return str(value)
    except Exception:
        return ""


def _iso_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _record_to_dict(row: QuestionRun) -> dict:
    return {
        "run_id": row.run_id,
        "question_id": row.run_id,
        "question": row.question,
        "status": row.status,
        "answer": row.answer,
        "engine": row.engine,
        "duration_ms": row.duration_ms or 0,
        "created_at": _iso_dt(row.created_at),
        "context": row.context or {},
        "parsed_query": row.parsed_query or {},
        "plan": row.plan or {},
        "evidence_bundle": row.evidence_bundle or {},
        "layer_trace": row.layer_trace or [],
    }


def record_question_run(session: Session, question: str, context: dict | None,
                        result: dict, duration_ms: int = 0) -> str | None:
    """Persist one answer snapshot. Returns run_id or None on any failure."""
    try:
        bundle = result.get("evidence_bundle") or {}
        engine = "agent" if (bundle.get("agent_trace") or result.get("agent_trace")) else "deterministic"
        row = QuestionRun(
            question=str(question or ""),
            status=str(result.get("status") or ""),
            answer=str(result.get("answer") or ""),
            engine=engine,
            duration_ms=int(duration_ms or 0),
            context=_jsonable(_safe_context(context or {})),
            parsed_query=_jsonable(result.get("parsed_query") or {}),
            plan=_jsonable(result.get("plan") or {}),
            evidence_bundle=_jsonable(bundle),
            layer_trace=_jsonable(result.get("layer_trace") or []),
        )
        session.add(row)
        session.commit()
        return row.run_id
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
        return None


def list_question_runs(session: Session, limit: int = 50, offset: int = 0) -> list[dict]:
    rows = session.scalars(
        select(QuestionRun).order_by(QuestionRun.created_at.desc())
        .limit(max(1, int(limit))).offset(max(0, int(offset)))
    ).all()
    out = []
    for row in rows:
        trace = row.layer_trace or []
        bundle = row.evidence_bundle or {}
        out.append({
            "run_id": row.run_id,
            "question_id": row.run_id,
            "question": row.question,
            "status": row.status,
            "engine": row.engine,
            "duration_ms": row.duration_ms or 0,
            "created_at": _iso_dt(row.created_at),
            "layer_count": len(trace) if isinstance(trace, list) else 0,
            "answer_preview": (row.answer or "")[:240],
            "has_agent_trace": bool(bundle.get("agent_trace")),
        })
    return out


def get_question_run(session: Session, run_id: str) -> dict | None:
    row = session.get(QuestionRun, run_id)
    return _record_to_dict(row) if row is not None else None
