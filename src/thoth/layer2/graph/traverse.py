"""Graph traversal for Layer 3 (§19.4): neighbours + paths with the evidence
status of EVERY hop returned — a path is never presented as proof (§5.3)."""
from __future__ import annotations

from collections import deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.layer2.graph.integrate import latest_version
from thoth.layer2.graph.models import KgEdge, KgNode


def _edge_dict(e: KgEdge) -> dict:
    return {"source": e.source_id, "target": e.target_id, "relation_type": e.relation_type,
            "evidence_status": e.evidence_status, "properties": e.properties,
            "causal_claim_allowed": e.causal_claim_allowed == "true",
            "evidence": e.evidence, "provenance": e.provenance}


def nodes(session: Session, graph_version: str | None = None) -> list[dict]:
    v = graph_version or (latest_version(session).version if latest_version(session) else None)
    if not v: return []
    return [{"node_id": n.node_id, "kind": n.kind, "label": n.label, "properties": n.properties}
            for n in session.scalars(select(KgNode).where(KgNode.graph_version == v)).all()]


def edges(session: Session, graph_version: str | None = None,
          relation_types: list[str] | None = None) -> list[dict]:
    v = graph_version or (latest_version(session).version if latest_version(session) else None)
    if not v: return []
    q = select(KgEdge).where(KgEdge.graph_version == v)
    if relation_types:
        q = q.where(KgEdge.relation_type.in_(relation_types))
    return [_edge_dict(e) for e in session.scalars(q).all()]


def neighbors(session: Session, concept_id: str, graph_version: str | None = None,
              relation_types: list[str] | None = None) -> list[dict]:
    es = edges(session, graph_version, relation_types)
    return [e for e in es if e["source"] == concept_id or e["target"] == concept_id]


def paths(session: Session, source: str, target: str, *,
          max_depth: int = 3, graph_version: str | None = None,
          relation_types: list[str] | None = None) -> list[dict]:
    """Directed BFS paths; each hop carries its relation_type + evidence_status."""
    es = edges(session, graph_version, relation_types)
    adj: dict[str, list[dict]] = {}
    for e in es:
        adj.setdefault(e["source"], []).append(e)
    out, queue = [], deque([(source, [])])
    seen_depth = {source: 0}
    while queue:
        node, path = queue.popleft()
        if len(path) >= max_depth:
            continue
        for e in adj.get(node, []):
            new_path = path + [e]
            if e["target"] == target:
                out.append({"nodes": [new_path[0]["source"]] + [h["target"] for h in new_path],
                            "edges": new_path})
            elif e["target"] not in seen_depth or seen_depth[e["target"]] < len(new_path):
                seen_depth[e["target"]] = len(new_path)
                queue.append((e["target"], new_path))
    return out
