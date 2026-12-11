"""Demo graph wiring — now delegated to the Semantic Orchestrator agent
(layer2/orchestrator.py): Component A (Auto Ontology + rules) -> Component B
(screening) -> Component C (unified KG), one control path."""
from __future__ import annotations

from sqlalchemy.orm import Session

from thoth.layer2.orchestrator import SemanticOrchestrator


def build_demo_graph(session: Session) -> dict:
    result = SemanticOrchestrator().run(session, mode="full")
    return {"graph_version": result.get("graph_version"),
            "validation": result.get("graph_validation") or {},
            "status": result.get("status"),
            "causal_run": result.get("causal_run_id"),
            "causal_artifacts": result.get("causal_artifacts", 0),
            "rejected": result.get("causal_rejected", 0),
            "diagnostics": result.get("causal_diagnostics") or {},
            "trace": result.get("trace") or []}


build_graph = build_demo_graph  # production entry name (alias)
