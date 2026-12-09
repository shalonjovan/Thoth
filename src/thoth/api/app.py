"""FastAPI service (§28): catalogue, ingestion, graph, /ask.

Auth: documented header-ready stub (X-Thoth-User); local demo runs open.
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

app = FastAPI(title="Thoth — AI-First Statistical Intelligence Platform", version="0.1.0")

_factory = None
_bootstrapped = False


def get_factory():
    global _factory
    if _factory is None:
        _factory = session_factory()
    return _factory


def bootstrap():
    """Load fixture data + demo graph on first use if the store is empty."""
    global _bootstrapped
    if _bootstrapped:
        return
    _bootstrapped = True
    session = get_factory()()
    try:
        if not catalogue_fn(session):
            from thoth.layer1.cli import ingest_all
            from thoth.layer2.graph.demo import build_demo_graph
            ingest_all(session)
            build_demo_graph(session)
    finally:
        session.close()


class AskRequest(BaseModel):
    question: str
    context: dict | None = None


class IngestRequest(BaseModel):
    live: bool = False


@app.on_event("startup")
def _startup():
    bootstrap()


@app.get("/health")
def health():
    return {"status": "ok", "service": "thoth"}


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
              x_thoth_user: str | None = Header(default=None)):
    bootstrap()
    s = get_factory()()
    try:
        from thoth.layer1.cli import _specs, ingest_all
        from thoth.layer1.connectors.manual_csv import ManualCsvConnector
        from thoth.layer1.connectors.mospi_cpi import MospiCpiConnector
        from thoth.layer1.ingestion import IngestionService
        specs = _specs()
        if dataset_code not in specs:
            return JSONResponse(status_code=404, content={"error": f"unknown dataset {dataset_code}"})
        svc = IngestionService(s, raw_dir="data/raw")
        conn = MospiCpiConnector(live=bool(body and body.live)) if dataset_code == "mospi_cpi" else ManualCsvConnector()
        run = svc.run(specs[dataset_code], conn, operator=x_thoth_user or "api")
        return {"dataset": dataset_code, "status": run.status, "fetched": run.fetched,
                "accepted": run.accepted, "rejected": run.rejected, "errors": run.errors[:10]}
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


ONTOLOGY_EDGE_TYPES = {"PART_OF", "MEASURED_BY", "MEASURED_FOR", "MEASURED_IN", "HAS_UNIT"}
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


@app.get("/evals/latest")
def evals_latest():
    p = Path("evals/latest_results.json")
    if not p.exists():
        return {"available": False, "note": "run: python -m thoth.evals.runner"}
    import json
    return {"available": True, "results": json.loads(p.read_text())}


@app.get("/", response_class=HTMLResponse)
def ui():
    html = Path(__file__).parent / "static" / "index.html"
    return HTMLResponse(html.read_text() if html.exists() else "<h1>Thoth</h1>")


def run():
    import uvicorn
    uvicorn.run(app, host=os.environ.get("THOTH_HOST", "127.0.0.1"),
                port=int(os.environ.get("THOTH_PORT", "8000")))


if __name__ == "__main__":
    run()
