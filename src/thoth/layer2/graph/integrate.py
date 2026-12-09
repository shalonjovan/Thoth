"""Component C — Knowledge Graph Integration (§15, §16).

Ontology artifacts + causal artifacts in; one versioned Unified Knowledge
Graph out. Same-meaning edges merge with ALL evidence preserved; different
meanings stay distinct typed edges; unresolved references and conflicts are
reported in validation, never silently dropped or overwritten."""
from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.layer2.causal.models import RelationshipArtifact
from thoth.layer2.graph.models import KgEdge, KgNode, KgVersion
from thoth.layer2.ontology.models import OntologyArtifact


def _rid(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:20]


def integrate(session: Session, ontologies: list[OntologyArtifact],
              causal_artifacts: list[RelationshipArtifact] | None = None,
              parent_version: str | None = None) -> KgVersion:
    causal_artifacts = causal_artifacts or []
    n_existing = session.query(KgVersion).count()
    version = f"kg-v{n_existing + 1}"
    version_id = "kgver-" + _rid(version, sorted(o.artifact_id for o in ontologies))

    nodes: dict[str, dict] = {}
    edges: dict[tuple, dict] = {}
    conflicts: list[str] = []
    unresolved: list[str] = []

    def add_node(cid, kind, label, props=None):
        if cid not in nodes:
            nodes[cid] = {"kind": kind, "label": label, "properties": props or {}}

    def add_edge(src, tgt, rtype, status, props, evidence_item, provenance):
        key = (src, tgt, rtype)
        if key in edges:
            prev = edges[key]
            if status and prev.get("evidence_status") and status != prev["evidence_status"]:
                conflicts.append(f"{src} -{rtype}-> {tgt}: {prev['evidence_status']} vs {status} (both preserved)")
            prev["evidence"].append(evidence_item)
            # keep the conservative status (least claim) when merging conflicts
            order = {"REJECTED": 0, "ASSOCIATION_SUPPORTED": 1, "CAUSAL_HYPOTHESIS": 2,
                     "CAUSAL_EFFECT_SUPPORTED": 3}
            if status and prev.get("evidence_status"):
                if order.get(status, 1) < order.get(prev["evidence_status"], 1):
                    prev["evidence_status"] = status
            elif status:
                prev["evidence_status"] = status
            return
        edges[key] = {"evidence_status": status, "properties": props,
                      "evidence": [evidence_item], "provenance": provenance}

    # ontology concepts + relations
    for ont in ontologies:
        for c in ont.concepts:
            add_node(c.concept_id, c.kind, c.label, c.properties)
        for r in ont.relations:
            for endpoint in (r.source_id, r.target_id):
                if endpoint not in nodes and all(endpoint != c.concept_id for o in ontologies for c in o.concepts):
                    unresolved.append(endpoint)
            add_edge(r.source_id, r.target_id, r.relation_type, None,
                     {"note": r.note},
                     {"kind": "ontology", "ontology_version": ont.version},
                     {"ontology_version": ont.version, "dataset": ont.dataset_code})

    # causal artifacts
    for a in causal_artifacts:
        for endpoint in (a.source, a.target):
            if endpoint not in nodes:
                unresolved.append(endpoint)
                add_node(endpoint, "variable", endpoint, {"unresolved": True})
        claim = "true" if (a.constraints or {}).get("causal_claim_allowed") else "false"
        add_edge(a.source, a.target, a.relation_type, a.evidence_status,
                 {**a.properties, "causal_claim_allowed": claim == "true"},
                 {"kind": "causal", "artifact_id": a.artifact_id,
                  "evidence_status": a.evidence_status,
                  "assessment": a.evidence_assessment.model_dump(),
                  "statistics": a.statistics,
                  "constraints": a.constraints},
                 a.provenance)

    validation = {
        "valid": not unresolved,
        "unresolved_references": sorted(set(unresolved)),
        "conflicts": conflicts,
        "nodes": len(nodes), "edges": len(edges),
        "ontology_versions": [o.version for o in ontologies],
        "causal_artifacts": len(causal_artifacts),
    }
    changes = {"nodes_added": len(nodes), "edges_added": len(edges),
               "parent_version": parent_version,
               "incremental": parent_version is not None}

    kv = KgVersion(version_id=version_id, version=version,
                   ontology_version=",".join(o.version for o in ontologies) or None,
                   causal_version=",".join(sorted({a.provenance.get("run_id", "") for a in causal_artifacts if a.provenance.get("run_id")})) or None,
                   parent_version=parent_version, changes=changes,
                   validation=validation,
                   status="published" if validation["valid"] else "needs_review")
    session.add(kv)
    for node_id, n in nodes.items():
        session.add(KgNode(row_id=_rid(version, node_id), graph_version=version,
                           node_id=node_id, kind=n["kind"], label=n["label"],
                           properties=n["properties"]))
    for (src, tgt, rtype), e in edges.items():
        claim = "true" if (e["properties"] or {}).get("causal_claim_allowed") else "false"
        session.add(KgEdge(row_id=_rid(version, src, tgt, rtype), graph_version=version,
                           source_id=src, target_id=tgt, relation_type=rtype,
                           evidence_status=e["evidence_status"], properties=e["properties"],
                           evidence=e["evidence"], provenance=e["provenance"],
                           causal_claim_allowed=claim))
    session.commit()
    return kv


def latest_version(session: Session) -> KgVersion | None:
    return session.scalars(select(KgVersion).order_by(KgVersion.created_at.desc())).first()


def incremental_update(session: Session, *, new_ontology: OntologyArtifact,
                       prior_ontologies: list[OntologyArtifact],
                       causal_artifacts: list[RelationshipArtifact]) -> KgVersion:
    """§15.1: new dataset D -> integrate D's ontology + new-involving causal
    artifacts on top of the prior graph version. Old-old edges are carried
    forward via the prior ontologies; rediscovery is the caller's choice
    (only edges touching D's concepts should be newly supplied)."""
    parent = latest_version(session)
    # carry forward prior causal edges by re-supplying them is caller-controlled;
    # here we merge prior ontologies + new ontology + supplied causal artifacts.
    return integrate(session, prior_ontologies + [new_ontology], causal_artifacts,
                     parent_version=parent.version if parent else None)
