"""DB-backed async job queue (single-process worker thread).

Jobs execute the same services as the synchronous endpoints
(ingest / semantic / acquire) off the request path. Stale 'running'
jobs (worker died mid-flight) are reclaimed back to 'queued' on startup
and during the poll loop. Multi-process deployments should swap the
poll loop for an external broker — the Job table contract stays.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import sessionmaker

from thoth.canonical.models import Job

KINDS = ("ingest", "semantic", "acquire")
STALE_AFTER = timedelta(minutes=20)


def enqueue(factory: sessionmaker, kind: str, params: dict) -> dict:
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind!r} (expected one of {KINDS})")
    s = factory()
    try:
        job = Job(job_id="job-" + uuid.uuid4().hex[:16], kind=kind, params=params)
        s.add(job); s.commit()
        return _pub(job)
    finally:
        s.close()


def _pub(job: Job) -> dict:
    return {"job_id": job.job_id, "kind": job.kind, "status": job.status,
            "params": job.params, "result": job.result, "error": job.error,
            "attempts": job.attempts, "created_at": str(job.created_at),
            "started_at": str(job.started_at) if job.started_at else None,
            "finished_at": str(job.finished_at) if job.finished_at else None}


def get_job(factory: sessionmaker, job_id: str) -> dict | None:
    s = factory()
    try:
        job = s.get(Job, job_id)
        return _pub(job) if job else None
    finally:
        s.close()


def list_jobs(factory: sessionmaker, status: str | None = None, limit: int = 50) -> list[dict]:
    from sqlalchemy import select
    s = factory()
    try:
        q = select(Job).order_by(Job.created_at.desc()).limit(limit)
        if status:
            q = q.where(Job.status == status)
        return [_pub(j) for j in s.scalars(q).all()]
    finally:
        s.close()


def reclaim_stale(factory: sessionmaker) -> int:
    """Running jobs whose worker died (started_at older than STALE_AFTER)
    go back to queued. Returns count reclaimed."""
    s = factory()
    try:
        cutoff = datetime.now(timezone.utc) - STALE_AFTER
        stale = s.query(Job).filter(Job.status == "running",
                                    Job.started_at < cutoff).all()
        for j in stale:
            j.status = "queued"; j.started_at = None
        s.commit()
        return len(stale)
    finally:
        s.close()


def _execute(job: Job, factory: sessionmaker) -> dict:
    s = factory()
    try:
        p = job.params or {}
        if job.kind == "ingest":
            from thoth.layer1.cli import _specs
            from thoth.layer1.connectors.factory import make_connector
            from thoth.layer1.ingestion import IngestionService
            from thoth.layer1.cli import _mospi_live_params
            specs = _specs()
            code = p["dataset_code"]
            if code not in specs:
                raise ValueError(f"unknown dataset {code}")
            spec = specs[code]
            if not spec.endpoint:
                raise ValueError(f"dataset {code} has no verified endpoint configured")
            conn = make_connector(spec, live=bool(p.get("live", True)))
            params = {}
            if spec.access_method == "api" and p.get("live", True) and code == "mospi_cpi":
                params = _mospi_live_params(
                    s,
                    broad=bool(p.get("broad")),
                    start_period=p.get("start_period"),
                    end_period=p.get("end_period"),
                    geography_codes=p.get("geography_codes"),
                    sector_names=p.get("sector_names"),
                )
            run = IngestionService(s, raw_dir="data/raw").run(
                spec, conn, params=params, operator=p.get("operator", "job"),
                publish=bool(p.get("publish", True)))
            return {"dataset": code, "status": run.status, "fetched": run.fetched,
                    "accepted": run.accepted, "rejected": run.rejected}
        if job.kind == "semantic":
            from thoth.layer2.orchestrator import SemanticOrchestrator
            return SemanticOrchestrator().run(
                s, dataset_code=p.get("dataset_code"), mode=p.get("mode", "full"),
                ontology_engine=p.get("engine", "auto"))
        if job.kind == "acquire":
            from thoth.layer1.external import AcquisitionTrigger, ExternalAcquisitionService
            trig = AcquisitionTrigger(
                topic=p["topic"], geography=p.get("geography", "ALL_INDIA"),
                period=p.get("period"), unit_kind=p.get("unit_kind", "money"),
                keywords=p.get("keywords") or [], reason=p.get("reason", "job"),
                indicator_code="EXTERNAL_" + (p.get("unit_kind", "money")).upper(),
                max_results=int(p.get("max_results", 6)))
            return ExternalAcquisitionService(s).run(trig)
        raise ValueError(f"unknown kind {job.kind}")
    finally:
        s.close()


def run_pending_once(factory: sessionmaker) -> dict | None:
    """Claim and execute the oldest queued job synchronously (testable)."""
    reclaim_stale(factory)
    s = factory()
    try:
        job = s.query(Job).filter(Job.status == "queued").order_by(Job.created_at).first()
        if job is None:
            return None
        job_id, kind = job.job_id, job.kind
        job.status = "running"; job.attempts += 1
        job.started_at = datetime.now(timezone.utc)
        s.commit()
    finally:
        s.close()
    s = factory()
    try:
        job = s.get(Job, job_id)
        try:
            result = _execute(job, factory)
            job.status = "done"; job.result = result; job.error = None
        except Exception as e:
            job.status = "failed"; job.error = f"{type(e).__name__}: {e}"[:1000]
            import logging
            logging.getLogger("thoth.jobs").exception("job %s failed", job_id)
        job.finished_at = datetime.now(timezone.utc)
        s.commit()
        return _pub(job)
    finally:
        s.close()


_stop = threading.Event()
_thread: threading.Thread | None = None


def start_worker(factory: sessionmaker) -> threading.Thread:
    global _thread
    if _thread is not None and _thread.is_alive():
        return _thread
    _stop.clear()

    def _loop():
        while not _stop.wait(1.0):
            try:
                run_pending_once(factory)
            except Exception:
                pass

    reclaim_stale(factory)
    _thread = threading.Thread(target=_loop, name="thoth-jobs", daemon=True)
    _thread.start()
    return _thread


def stop_worker() -> None:
    _stop.set()
