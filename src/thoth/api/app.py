"""FastAPI service (§28): catalogue, ingestion, graph, /ask.

Auth: token middleware when THOTH_API_TOKEN set (X-Thoth-Token); open only when unset (dev).
Secrets live only in env vars (THOTH_DATABASE_URL, THOTH_LLM_*)."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Header
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from thoth.canonical.store import session_factory
from thoth.layer1.catalogue import catalogue as catalogue_fn
from thoth.layer2.graph.integrate import latest_version
from thoth.layer2.graph.traverse import edges as graph_edges, nodes as graph_nodes
from thoth.layer3.history import get_question_run, list_question_runs
from thoth.layer3.workflow import (
    build_question_workflow, build_semantic_workflow, topology,
)

app = FastAPI(title="Thoth — AI-First Statistical Intelligence Platform", version="0.1.0")

from fastapi.staticfiles import StaticFiles as _StaticFiles
_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/static", _StaticFiles(directory=str(_static_dir)), name="static")

_factory = None
_bootstrapped = False


def get_factory():
    global _factory
    if _factory is None:
        from thoth.config import get_settings
        _factory = session_factory(get_settings().database_url)
    return _factory


def bootstrap():
    """Bootstrap an empty store per THOTH_BOOTSTRAP_MODE (live|none; default none).

    Live startup requests the latest completed MoSPI slice through the regular
    connector defaults. Broader and historical backfills remain operator-
    initiated so startup stays bounded.
    """
    global _bootstrapped
    if _bootstrapped:
        return
    _bootstrapped = True
    session = get_factory()()
    try:
        if not catalogue_fn(session):
            from thoth.layer1.cli import ingest_all
            _mode = os.environ.get("THOTH_BOOTSTRAP_MODE", "none").lower()
            if _mode == "live":
                # Bounded startup: normal connector defaults request the
                # latest completed slice and retry transient throttling.
                # Result is logged; an empty catalogue after this means the
                # upstream was unreachable — rerun ingest-live, do not hang.
                results = ingest_all(session, live=True, include_downloads=False,
                                     only_codes={"mospi_cpi"})
                print(f"[thoth] bootstrap ingest: "
                      f"{[(r['dataset'], r['status']) for r in results if r['status'] != 'SKIPPED_FILTER']}",
                      flush=True)
                if not catalogue_fn(session):
                    print("[thoth] ERROR bootstrap ingest published nothing — "
                          "check MoSPI reachability, then rerun: "
                          "python -m thoth.layer1.cli ingest-live --dataset mospi_cpi", flush=True)
            # mode=none (production default): start empty, operator ingests explicitly
        if latest_version(session) is None:
            try:
                from thoth.layer2.graph.build import build_graph
                build_graph(session)
            except Exception as e:  # graph build must never block the API
                print(f"[thoth] graph build skipped: {e}")
    finally:
        session.close()


class AskRequest(BaseModel):
    question: str
    context: dict | None = None


class IngestRequest(BaseModel):
    live: bool = True
    publish: bool = True
    broad: bool = False
    start_period: str | None = None
    end_period: str | None = None
    geography_codes: list[str] | None = None
    sector_names: list[str] | None = None


def _require_token(x_thoth_token: str | None):
    """Optional write-token guard: active only when THOTH_API_TOKEN is set.
    Local/demo deployments without the env var stay open (documented)."""
    expected = os.environ.get("THOTH_API_TOKEN")
    if expected and x_thoth_token != expected:
        from fastapi import HTTPException
        raise HTTPException(status_code=401, detail="valid X-Thoth-Token header required")


@app.on_event("startup")
def _startup():
    from thoth.config import get_settings
    from thoth.logging_setup import configure_logging
    configure_logging(get_settings().log_level)
    bootstrap()
    if os.environ.get("THOTH_JOBS_WORKER", "1") != "0":
        from thoth.jobs import start_worker
        start_worker(get_factory())


import time as _time

_rate_buckets: dict[str, list[float]] = {}
_PUBLIC_PATHS = {"/health", "/health/live", "/ready", "/", "/history", "/agents"}
_PUBLIC_DEMO_READ_EXACT = {
    "/catalogue",
    "/discover",
    "/refresh-status",
    "/releases",
    "/questions",
    "/agent-workflow",
    "/ontology-graph",
    "/causal-graph",
    "/unified-graph",
    "/semantic/status",
    "/evals/latest",
}
_PUBLIC_DEMO_READ_PREFIXES = ("/datasets/", "/graph/", "/questions/", "/external/")


def _is_public_demo_request(method: str, path: str) -> bool:
    if os.environ.get("THOTH_PUBLIC_DEMO", "") != "1":
        return False
    if method == "POST" and path == "/ask":
        return True
    if method != "GET":
        return False
    return path in _PUBLIC_DEMO_READ_EXACT or path.startswith(_PUBLIC_DEMO_READ_PREFIXES)


@app.middleware("http")
async def _security_middleware(request, call_next):
    """Token auth (when THOTH_API_TOKEN set), per-IP rate limiting, headers.
    Reads fresh env each request so config applies without restart of
    the module cache in tests; production sets env at deploy time.
    Set THOTH_PUBLIC_DEMO=1 to expose read/graph/Q&A endpoints publicly while
    keeping mutating admin endpoints (ingest/refresh/approve/acquire/jobs)
    protected by THOTH_API_TOKEN."""
    path = request.url.path
    token = os.environ.get("THOTH_API_TOKEN", "")
    if (token and path not in _PUBLIC_PATHS and not path.startswith("/static/")
            and not _is_public_demo_request(request.method, path)):
        if request.headers.get("x-thoth-token") != token:
            return JSONResponse(status_code=401, content={"error": "authentication required"})
    # rate limit (in-process token bucket; multi-worker deployments should
    # move this to the gateway/redis — documented limitation)
    if path not in ("/health/live", "/ready"):
        try:
            limit = int(os.environ.get("THOTH_RATE_LIMIT_PER_MINUTE", "120") or 120)
        except ValueError:
            limit = 120
        now = _time.time()
        bucket = [ts for ts in _rate_buckets.get(request.client.host if request.client else "?", [])
                  if now - ts < 60]
        key = request.client.host if request.client else "?"
        if len(bucket) >= limit:
            return JSONResponse(status_code=429, content={"error": "rate limit exceeded"})
        bucket.append(now)
        _rate_buckets[key] = bucket
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.get("/health")
def health():
    return {"status": "ok", "service": "thoth"}


@app.get("/health/live")
def health_live():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness: DB must answer; Auto Ontology reachability reported."""
    import socket
    from sqlalchemy import text as _text
    checks = {"database": "down", "auto_ontology": "skipped"}
    try:
        s = get_factory()()
        try:
            s.execute(_text("SELECT 1"))
            checks["database"] = "ok"
        finally:
            s.close()
    except Exception:
        pass
    try:
        from urllib.parse import urlparse
        from thoth.config import get_settings
        u = urlparse(get_settings().auto_ontology_url)
        with socket.create_connection((u.hostname or "127.0.0.1", u.port or 80), timeout=2):
            checks["auto_ontology"] = "ok"
    except Exception:
        checks["auto_ontology"] = "unreachable"
    code = 200 if checks["database"] == "ok" else 503
    return JSONResponse(status_code=code, content={"ready": code == 200, "checks": checks})


@app.get("/catalogue")
def catalogue_ep():
    bootstrap()
    s = get_factory()()
    try:
        return {"datasets": catalogue_fn(s)}
    finally:
        s.close()


@app.get("/datasets/{dataset_code}")
def dataset_ep(dataset_code: str):
    bootstrap()
    s = get_factory()()
    try:
        for c in catalogue_fn(s):
            if c["dataset_code"] == dataset_code:
                return c
        return JSONResponse(status_code=404, content={"error": f"unknown dataset {dataset_code}"})
    finally:
        s.close()


@app.post("/ingest/{dataset_code}")
def ingest_ep(dataset_code: str, body: IngestRequest | None = None,
              x_thoth_user: str | None = Header(default=None),
              x_thoth_token: str | None = Header(default=None)):
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.cli import _specs
        from thoth.layer1.cli import _mospi_live_params
        from thoth.layer1.connectors.factory import make_connector
        from thoth.layer1.ingestion import IngestionService
        specs = _specs()
        if dataset_code not in specs:
            return JSONResponse(status_code=404, content={"error": f"unknown dataset {dataset_code}"})
        spec = specs[dataset_code]
        if not spec.endpoint:
            return JSONResponse(status_code=400, content={
                "error": f"dataset {dataset_code} has no verified endpoint configured",
                "status": "SKIPPED_UNVERIFIED_ENDPOINT"})
        svc = IngestionService(s, raw_dir="data/raw")
        conn = make_connector(spec, live=bool(body and body.live))
        params = {}
        if dataset_code == "mospi_cpi" and body and body.live:
            params = _mospi_live_params(
                s,
                broad=body.broad,
                start_period=body.start_period,
                end_period=body.end_period,
                geography_codes=body.geography_codes,
                sector_names=body.sector_names,
            )
        run = svc.run(spec, conn, params=params, operator=x_thoth_user or "api",
                      publish=body.publish if body else True)
        out = {"dataset": dataset_code, "status": run.status, "fetched": run.fetched,
               "accepted": run.accepted, "rejected": run.rejected, "errors": run.errors[:10],
               "semantic_trigger": {"dataset": dataset_code, "mode": "incremental",
                                    "endpoint": "POST /semantic/run"}}
        if run.status == "SUCCESS" and os.environ.get("THOTH_SEMANTIC_AUTO", "").lower() in ("1", "true"):
            from thoth.layer2.orchestrator import SemanticOrchestrator
            out["semantic_run"] = SemanticOrchestrator().run(s, dataset_code=dataset_code, mode="incremental")
        return out
    finally:
        s.close()


@app.get("/discover")
def discover_ep(q: str = "", domain: str | None = None, geography: str | None = None,
                period: str | None = None):
    """Dataset Discovery Service (§9.9): rank catalogue datasets for a query."""
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.catalogue import discover_datasets
        return {"query": q, "datasets": discover_datasets(
            s, q, domain=domain, geography=geography, period=period)}
    finally:
        s.close()


@app.get("/refresh-status")
def refresh_status_ep():
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.cli import _specs
        from thoth.layer1.refresh import RefreshService
        svc = RefreshService(s)
        return {"datasets": [svc.evaluate(c) for c in _specs()]}
    finally:
        s.close()


class RefreshRequest(BaseModel):
    force: bool = False
    live: bool = False
    broad: bool = False
    start_period: str | None = None
    end_period: str | None = None


@app.post("/refresh/{dataset_code}")
def refresh_ep(dataset_code: str, body: RefreshRequest | None = None,
               x_thoth_token: str | None = Header(default=None)):
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.refresh import RefreshService
        ev = RefreshService(s).evaluate(dataset_code)
        if not ev["due"] and not (body and body.force):
            return {"dataset": dataset_code, "status": "NOT_DUE", "evaluation": ev}
        r = ingest_ep(dataset_code, IngestRequest(
            live=bool(body and body.live),
            broad=bool(body and body.broad),
            start_period=body.start_period if body else None,
            end_period=body.end_period if body else None,
        ))
        return {"dataset": dataset_code, "status": "REFRESHED", "evaluation": ev, "ingest": r}
    finally:
        s.close()


@app.get("/releases")
def releases_ep(dataset_code: str | None = None):
    bootstrap()
    s = get_factory()()
    try:
        from sqlalchemy import select as _sel
        from thoth.canonical.models import Dataset, DatasetRelease
        q = _sel(DatasetRelease)
        if dataset_code:
            q = q.join(Dataset, DatasetRelease.dataset_id == Dataset.dataset_id).where(Dataset.code == dataset_code)
        rows = s.scalars(q.order_by(DatasetRelease.publication_date.desc())).all()
        return {"releases": [{"release_id": r.release_id, "dataset_id": r.dataset_id,
                              "source_release_id": r.source_release_id,
                              "status": r.release_status.value, "state": r.state.value,
                              "period_start": str(r.reference_period_start),
                              "period_end": str(r.reference_period_end)} for r in rows]}
    finally:
        s.close()


class ApproveRequest(BaseModel):
    decision: str  # approved | rejected | needs_review
    reviewer: str = "api"
    comments: str = ""


@app.post("/approve/{release_id}")
def approve_ep(release_id: str, body: ApproveRequest,
               x_thoth_token: str | None = Header(default=None)):
    """Human approval workflow (§11/§8 Approval): approve -> published,
    reject/needs_review -> quarantined (excluded from latest view)."""
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        from thoth.canonical.models import Approval, DatasetRelease, PublicationState
        rel = s.get(DatasetRelease, release_id)
        if rel is None:
            return JSONResponse(status_code=404, content={"error": f"unknown release {release_id}"})
        if body.decision not in ("approved", "rejected", "needs_review"):
            return JSONResponse(status_code=400, content={"error": "decision must be approved|rejected|needs_review"})
        s.add(Approval(entity_kind="release", entity_id=release_id, reviewer=body.reviewer,
                       decision=body.decision, comments=body.comments))
        rel.state = (PublicationState.published if body.decision == "approved"
                     else PublicationState.quarantined)
        s.commit()
        return {"release_id": release_id, "decision": body.decision, "state": rel.state.value}
    finally:
        s.close()


@app.get("/graph/{version}")
def graph_ep(version: str):
    bootstrap()
    s = get_factory()()
    try:
        kv = latest_version(s)
        if kv is None or (version not in ("latest", kv.version) and version != kv.version):
            # serve requested version if present
            from sqlalchemy import select
            from thoth.layer2.graph.models import KgVersion
            row = s.scalar(select(KgVersion).where(KgVersion.version == version))
            if row is None:
                return JSONResponse(status_code=404, content={"error": f"unknown graph version {version}"})
            kv = row
        return {"version": kv.version, "ontology_version": kv.ontology_version,
                "causal_version": kv.causal_version, "parent_version": kv.parent_version,
                "validation": kv.validation, "nodes": graph_nodes(s, kv.version),
                "edges": graph_edges(s, kv.version)}
    finally:
        s.close()


@app.post("/ask")
def ask_ep(body: AskRequest):
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer3.answer import ask
        return ask(s, body.question, body.context)
    finally:
        s.close()


@app.get("/questions")
def questions_ep(limit: int = 50, offset: int = 0):
    s = get_factory()()
    try:
        return {"questions": list_question_runs(
            s, limit=min(max(int(limit), 1), 200), offset=max(int(offset), 0))}
    finally:
        s.close()


@app.get("/questions/{run_id}")
def question_detail_ep(run_id: str):
    s = get_factory()()
    try:
        record = get_question_run(s, run_id)
        if record is None:
            return JSONResponse(status_code=404, content={"error": f"unknown question {run_id}"})
        return record
    finally:
        s.close()


@app.get("/agent-workflow")
def agent_workflow_ep(run_id: str | None = None):
    """Agent workflow visibility: static topology, one recorded run's node
    outputs (latest by default) and the latest Layer-2 semantic stage."""
    bootstrap()
    s = get_factory()()
    try:
        if run_id:
            record = get_question_run(s, run_id)
            if record is None:
                return JSONResponse(status_code=404, content={"error": f"unknown question {run_id}"})
        else:
            latest = list_question_runs(s, limit=1)
            record = get_question_run(s, latest[0]["run_id"]) if latest else None
        run = build_question_workflow(record) if record is not None else None
        return {"topology": topology(), "run": run,
                "semantic": build_semantic_workflow(s)}
    finally:
        s.close()


ONTOLOGY_EDGE_TYPES = {"PART_OF", "MEASURED_BY", "MEASURED_FOR", "MEASURED_IN", "HAS_UNIT",
                       "ATTRIBUTE_OF", "SEMANTIC_FK"}
CAUSAL_EDGE_TYPES = {"CORRELATED_WITH", "PREDICTS", "INFLUENCES", "CAUSES"}


def _graph_payload(session, graph_type: str, version: str = "latest") -> dict:
    kv = latest_version(session)
    if kv is None:
        return {"graph_type": graph_type, "available": False, "note": "no graph built yet"}
    if version != "latest" and version != kv.version:
        from sqlalchemy import select as _sel
        from thoth.layer2.graph.models import KgVersion as _Kv
        row = session.scalar(_sel(_Kv).where(_Kv.version == version))
        if row is None:
            return {"graph_type": graph_type, "available": False, "error": f"unknown version {version}"}
        kv = row
    all_edges = graph_edges(session, kv.version)
    if graph_type == "ontology":
        keep = [e for e in all_edges if e["relation_type"] in ONTOLOGY_EDGE_TYPES]
    elif graph_type == "causal":
        keep = [e for e in all_edges if e["relation_type"] in CAUSAL_EDGE_TYPES]
    else:
        keep = all_edges
    keep_ids = {e["source"] for e in keep} | {e["target"] for e in keep}
    ns = [n for n in graph_nodes(session, kv.version) if n["node_id"] in keep_ids]
    tidy_edges = []
    for e in keep:
        ev0 = (e.get("evidence") or [{}])[0]
        tidy_edges.append({
            "source": e["source"], "target": e["target"], "relation_type": e["relation_type"],
            "evidence_status": e["evidence_status"], "properties": e["properties"],
            "causal_claim_allowed": e["causal_claim_allowed"],
            "statistics": ev0.get("statistics") if isinstance(ev0, dict) else None,
            "evidence_count": len(e.get("evidence") or []),
        })
    return {"graph_type": graph_type, "available": True, "version": kv.version,
            "ontology_version": kv.ontology_version, "causal_version": kv.causal_version,
            "parent_version": kv.parent_version, "validation": kv.validation,
            "stats": {"nodes": len(ns), "edges": len(tidy_edges)},
            "nodes": ns, "edges": tidy_edges}


@app.get("/ontology-graph")
def ontology_graph(version: str = "latest"):
    bootstrap()
    s = get_factory()()
    try:
        return _graph_payload(s, "ontology", version)
    finally:
        s.close()


@app.get("/causal-graph")
def causal_graph(version: str = "latest"):
    bootstrap()
    s = get_factory()()
    try:
        return _graph_payload(s, "causal", version)
    finally:
        s.close()


@app.get("/unified-graph")
def unified_graph(version: str = "latest"):
    bootstrap()
    s = get_factory()()
    try:
        return _graph_payload(s, "unified", version)
    finally:
        s.close()


class AcquireRequest(BaseModel):
    topic: str
    geography: str = "ALL_INDIA"
    period: str | None = None
    unit_kind: str = "money"
    keywords: list[str] = []
    reason: str = "manual API trigger"
    max_results: int = 6


@app.post("/acquire")
def acquire_ep(body: AcquireRequest, x_thoth_token: str | None = Header(default=None)):
    """External acquisition trigger (§23 loop): search the web, extract
    candidates (Jev when TYPESAFE_API_KEY set, else regex), score by
    corroboration across independent domains. Results are stored as
    external (unverified) observations — never official data."""
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.external import AcquisitionTrigger, ExternalAcquisitionService
        trig = AcquisitionTrigger(topic=body.topic, geography=body.geography,
                                  period=body.period, unit_kind=body.unit_kind,
                                  keywords=body.keywords, reason=body.reason,
                                  indicator_code="EXTERNAL_" + body.unit_kind.upper(),
                                  max_results=body.max_results)
        return ExternalAcquisitionService(s).run(trig)
    finally:
        s.close()


@app.get("/external/{dataset_code}")
def external_ep(dataset_code: str):
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.external import ExternalAcquisitionService
        return {"dataset_code": dataset_code,
                "observations": ExternalAcquisitionService(s).observations(dataset_code)}
    finally:
        s.close()


class OntologyBuildRequest(BaseModel):
    dataset_code: str
    engine: str = "auto"       # auto (NVIDIA Auto Ontology) | rules
    fallback: str = "rules"    # rules | raise
    compile_if_stale: bool = False


@app.post("/ontology/build")
def ontology_build_ep(body: OntologyBuildRequest,
                      x_thoth_token: str | None = Header(default=None)):
    """Component A build: engine=auto exports the compiled Auto Ontology
    semantic layer for the mapped catalog database and publishes it as a
    validated ontology artifact (provenance records the engine)."""
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer2.ontology.generator import OntologyBuilder
        builder = OntologyBuilder()
        try:
            art = builder.build(s, body.dataset_code, engine=body.engine, fallback=body.fallback,
                                compile_if_stale=body.compile_if_stale)
        except Exception as e:
            return JSONResponse(status_code=502, content={"error": str(e)[:400]})
        builder.publish(s, art)
        return {"dataset_code": body.dataset_code, "version": art.version,
                "engine": art.provenance.get("engine"), "status": art.status,
                "validation": art.validation,
                "counts": {"concepts": len(art.concepts), "mappings": len(art.mappings),
                           "relations": len(art.relations)},
                "provenance": art.provenance}
    finally:
        s.close()


class SemanticRunRequest(BaseModel):
    dataset_code: str | None = None
    mode: str = "full"        # full | incremental
    engine: str = "auto"      # ontology engine: auto (NVIDIA AO) | rules


@app.post("/semantic/run")
def semantic_run_ep(body: SemanticRunRequest,
                    x_thoth_token: str | None = Header(default=None)):
    """Semantic Orchestrator agent: Component A -> B -> C with gates.
    Returns versions, gate results and the step trace."""
    _require_token(x_thoth_token)
    bootstrap()
    s = get_factory()()
    try:
        if body.mode == "incremental" and not body.dataset_code:
            return JSONResponse(status_code=400, content={"error": "incremental mode requires dataset_code"})
        from thoth.layer2.orchestrator import SemanticOrchestrator
        orch = SemanticOrchestrator()
        # engine param is realised inside builder via env-independent path:
        # ontology node tries Auto Ontology first, rules artifact always added.
        result = orch.run(s, dataset_code=body.dataset_code, mode=body.mode,
                          ontology_engine=body.engine)
        return result
    finally:
        s.close()


@app.get("/semantic/status")
def semantic_status_ep():
    from thoth.layer2.causal.models import CausalAnalysisRow
    from thoth.layer2.graph.integrate import latest_version
    from thoth.layer2.ontology.generator import OntologyBuilder
    bootstrap()
    s = get_factory()()
    try:
        from sqlalchemy import select as _sel
        kv = latest_version(s)
        caus = s.scalars(_sel(CausalAnalysisRow).order_by(CausalAnalysisRow.created_at.desc())).first()
        return {"graph_version": kv.version if kv else None,
                "graph_status": kv.status if kv else None,
                "ontology_version": kv.ontology_version if kv else None,
                "causal_run_id": caus.run_id if caus else None,
                "causal_artifacts": len((caus.payload or {}).get("artifacts") or []) if caus else 0}
    finally:
        s.close()


class JobRequest(BaseModel):
    kind: str
    params: dict = {}


@app.post("/jobs", status_code=202)
def create_job_ep(body: JobRequest):
    """Enqueue async work (ingest|semantic|acquire). Poll GET /jobs/{id}."""
    try:
        from thoth.jobs import enqueue
        return enqueue(get_factory(), body.kind, body.params)
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": str(e)})


@app.get("/jobs/{job_id}")
def get_job_ep(job_id: str):
    from thoth.jobs import get_job
    job = get_job(get_factory(), job_id)
    if job is None:
        return JSONResponse(status_code=404, content={"error": f"unknown job {job_id}"})
    return job


@app.get("/jobs")
def list_jobs_ep(status: str | None = None, limit: int = 50):
    from thoth.jobs import list_jobs
    return {"jobs": list_jobs(get_factory(), status=status, limit=min(limit, 200))}


@app.get("/evals/latest")
def evals_latest():
    p = Path("evals/latest_results.json")
    if not p.exists():
        return {"available": False, "note": "run: python -m thoth.evals.runner"}
    import json
    return {"available": True, "results": json.loads(p.read_text())}


def _ui_html() -> HTMLResponse:
    html = Path(__file__).parent / "static" / "index.html"
    return HTMLResponse(html.read_text() if html.exists() else "<h1>Thoth</h1>")


@app.get("/", response_class=HTMLResponse)
def ui():
    return _ui_html()


@app.get("/history", response_class=HTMLResponse)
def history_page():
    return _ui_html()


@app.get("/agents", response_class=HTMLResponse)
def agents_page():
    return _ui_html()


def run():
    import uvicorn
    uvicorn.run(app, host=os.environ.get("THOTH_HOST", "127.0.0.1"),
                port=int(os.environ.get("THOTH_PORT", "8000")))


if __name__ == "__main__":
    run()
