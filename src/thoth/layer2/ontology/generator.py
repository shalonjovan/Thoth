"""Deterministic ontology generation from canonical metadata (§13 steps 1-8).

This mirrors the *shape* of the NVIDIA Auto Ontology output (concepts,
attributes/metrics, hierarchies, physical mappings) with rules over the
canonical model, so the slice runs offline and reproducibly. The
`AutoOntologyAdapter` (auto_ontology_adapter.py) is the boundary where the
real NVIDIA generator plugs in when available; its output must pass the
same validation here before publication.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from thoth.canonical.models import (
    ClassificationNode, Dataset, Geography, Indicator, Observation,
)
from thoth.canonical.store import latest_observations
from thoth.layer2.ontology.models import (
    Concept, ConceptMapping, OntologyArtifact, OntologyArtifactRow, OntologyRelation,
)

GENERATOR_VERSION = "thoth-ontology-rules-1.0"

METRIC_DEFINITIONS = {
    "CPI_INFLATION_YOY": "Year-on-year percentage change of the CPI index vs the same month previous year: 100*(idx_t/idx_t-12 - 1).",
    "CPI_INDEX": "CPI index level, base 2024=100.",
    "RAINFALL_MM": "Total rainfall in the month, millimetres (fixture series — not official).",
}


def _cid(kind: str, key: str) -> str:
    return f"cpt:{kind}:{key}"


class OntologyBuilder:
    def __init__(self, client=None):
        self._client = client  # injectable Auto Ontology client (tests/fakes)

    def _client_or_default(self):
        if self._client is not None:
            return self._client
        from thoth.layer2.ontology.auto_client import AutoOntologyClient
        return AutoOntologyClient()

    def build_auto(self, session: Session, dataset_code: str,
                   database_name: str | None = None,
                   compile_if_stale: bool = False) -> OntologyArtifact:
        """Component A via NVIDIA Auto Ontology: export the compiled
        semantic layer for the mapped catalog database and convert it.
        Raises AutoOntologyUnavailable when the stack is unreachable."""
        from thoth.layer2.ontology.auto_client import AutoOntologyUnavailable
        client = self._client_or_default()
        if compile_if_stale:
            _st = client.semantic_status()
            if not _st.get("calculated") or _st.get("running"):
                client.trigger_compilation()
                _st = client.wait_until_calculated()
            # even when calculated, a running compile is awaited by wait above
            elif _st.get("running"):
                _st = client.wait_until_calculated()
        db_name = database_name or {"mospi_cpi": "mospi_ab"}.get(dataset_code, dataset_code)
        db = client.find_database(db_name)
        if db is None:
            raise AutoOntologyUnavailable(
                f"Auto Ontology catalog has no database '{db_name}' "
                f"(available: {[d.get('name') for d in client.list_databases()]})")
        doc, digest = client.export_model(db["id"])
        from thoth.layer2.ontology.convert import export_to_artifact
        art = export_to_artifact(doc, dataset_code, database_id=db["id"],
                                 database_name=db.get("name", db_name), export_sha256=digest)
        n_existing = session.query(OntologyArtifactRow).filter_by(dataset_code=dataset_code).count()
        art.version = f"{dataset_code}-v{n_existing + 1}"
        art.artifact_id = "ont-" + __import__("hashlib").sha256(
            f"{art.version}|{digest}".encode()).hexdigest()[:12]
        art.validation = validate_ontology(art)
        art.status = "published" if art.validation["valid"] else "needs_review"
        art.provenance["database_name"] = db.get("name", db_name)
        return art

    def build(self, session: Session, dataset_code: str,
              existing: OntologyArtifact | None = None,
              engine: str = "rules", fallback: str = "raise",
              compile_if_stale: bool = False) -> OntologyArtifact:
        if engine == "auto":
            try:
                return self.build_auto(session, dataset_code, compile_if_stale=compile_if_stale)
            except Exception as e:
                if fallback != "rules":
                    raise
                art = self._build_rules(session, dataset_code, existing)
                art.provenance["fallback_from"] = "nvidia-auto-ontology"
                art.provenance["fallback_reason"] = str(e)[:300]
                return art
        return self._build_rules(session, dataset_code, existing)

    def _build_rules(self, session: Session, dataset_code: str,
                     existing: OntologyArtifact | None = None) -> OntologyArtifact:
        ds = session.scalar(select(Dataset).where(Dataset.code == dataset_code))
        if ds is None:
            raise ValueError(f"unknown dataset: {dataset_code}")
        concepts: dict[str, Concept] = {c.concept_id: c for c in (existing.concepts if existing else [])}
        mappings: dict[str, ConceptMapping] = {m.concept_id: m for m in (existing.mappings if existing else [])}
        relations: dict[tuple, OntologyRelation] = {
            (r.source_id, r.target_id, r.relation_type): r for r in (existing.relations if existing else [])}

        def add_concept(c: Concept):
            concepts.setdefault(c.concept_id, c)

        def add_mapping(m: ConceptMapping):
            mappings.setdefault(m.concept_id, m)

        def add_rel(r: OntologyRelation):
            relations.setdefault((r.source_id, r.target_id, r.relation_type), r)

        ds_cpt = _cid("dataset", dataset_code)
        add_concept(Concept(concept_id=ds_cpt, kind="dataset", label=ds.title,
                            definition=ds.description,
                            properties={"frequency": ds.frequency, "official": ds.official,
                                        "domain": ds.domain}))
        add_mapping(ConceptMapping(concept_id=ds_cpt, table="observation", column="release_id",
                                   note="observations join via dataset_release.dataset_id"))

        obs = latest_observations(session, dataset_code=dataset_code)
        ind_ids = sorted({o.indicator_id for o in obs})
        for ind in session.scalars(select(Indicator).where(Indicator.indicator_id.in_(ind_ids))).all():
            c = _cid("indicator", ind.code)
            add_concept(Concept(concept_id=c, kind="indicator", label=ind.name,
                                definition=METRIC_DEFINITIONS.get(ind.code, ind.definition),
                                properties={"unit": ind.unit_code, "base_year": ind.base_year,
                                            "measurement_type": ind.measurement_type}))
            add_mapping(ConceptMapping(concept_id=c, table="observation", column="value_numeric",
                                       note=f"indicator_id -> indicator.code='{ind.code}'"))
            add_rel(OntologyRelation(source_id=c, target_id=ds_cpt, relation_type="MEASURED_IN"))
            u = _cid("unit", ind.unit_code)
            add_concept(Concept(concept_id=u, kind="unit", label=ind.unit_code,
                                properties={"dimension": ind.unit_code}))
            add_rel(OntologyRelation(source_id=c, target_id=u, relation_type="HAS_UNIT"))

        period_cpt = _cid("period", "month")
        add_concept(Concept(concept_id=period_cpt, kind="period", label="Reference period (month)",
                            definition="Observation reference month; see time_period table."))
        add_mapping(ConceptMapping(concept_id=period_cpt, table="observation", column="period_id"))
        for gcode in sorted({o.geography_id for o in obs}):
            g = session.scalar(select(Geography).where(Geography.code == gcode))
            gc = _cid("geography", gcode)
            add_concept(Concept(concept_id=gc, kind="geography",
                                label=g.name if g else gcode,
                                definition=f"Geography level: {g.level if g else 'unknown'}."))
            add_mapping(ConceptMapping(concept_id=gc, table="observation", column="geography_id",
                                       note=f"value='{gcode}'"))
            if g and g.parent_code:
                pc = _cid("geography", g.parent_code)
                add_concept(Concept(concept_id=pc, kind="geography", label=g.parent_code))
                # parent geographies (e.g. ALL_INDIA for state-only datasets)
                # map to the same column even without direct observations
                add_mapping(ConceptMapping(concept_id=pc, table="observation", column="geography_id",
                                           note=f"parent geography '{g.parent_code}'"))
                add_rel(OntologyRelation(source_id=gc, target_id=pc, relation_type="PART_OF"))

        # Classification hierarchy (CPI item hierarchy in the full API; division level in fixtures)
        # Classification nodes are loaded catalogue-wide (CPI hierarchy);
        # non-CPI datasets simply find no matching codes.
        nodes = session.scalars(select(ClassificationNode)).all()
        seen_codes = sorted({o.category_code for o in obs if o.category_code})
        node_by_code = {n.code: n for n in nodes}
        for code in seen_codes:
            n = node_by_code.get(code)
            cc = _cid("category", code)
            add_concept(Concept(concept_id=cc, kind="category",
                                label=n.name if n else code,
                                properties={"level": n.level if n else "unknown", "system": "cpi_item"}))
            add_mapping(ConceptMapping(concept_id=cc, table="observation", column="category_code",
                                       note=f"value='{code}'"))
            if n and n.parent_code:
                pc = _cid("category", n.parent_code)
                add_concept(Concept(concept_id=pc, kind="category", label=n.parent_code))
                add_rel(OntologyRelation(source_id=cc, target_id=pc, relation_type="PART_OF"))

        # Variable concepts: (indicator x category) combos actually present —
        # these are the canonical endpoints causal artifacts attach to (§15).
        ind_by_id = {i.indicator_id: i for i in session.scalars(select(Indicator)).all()}
        combos = sorted({(ind_by_id[o.indicator_id].code, o.category_code)
                         for o in obs if o.indicator_id in ind_by_id and o.category_code})
        for ind_code, cat_code in combos:
            vc = _cid("variable", f"{ind_code}:{cat_code}")
            cat_name = node_by_code[cat_code].name if cat_code in node_by_code else cat_code
            ind_name = next(i.name for i in ind_by_id.values() if i.code == ind_code)
            add_concept(Concept(concept_id=vc, kind="variable",
                                label=f"{cat_name} — {ind_name}",
                                properties={"indicator": ind_code, "category": cat_code}))
            add_mapping(ConceptMapping(concept_id=vc, table="observation", column="value_numeric",
                                       note=f"indicator.code='{ind_code}' AND category_code='{cat_code}'"))
            add_rel(OntologyRelation(source_id=vc, target_id=_cid("indicator", ind_code),
                                     relation_type="MEASURED_BY"))
            if cat_code in node_by_code or True:
                add_rel(OntologyRelation(source_id=vc, target_id=_cid("category", cat_code),
                                         relation_type="MEASURED_FOR"))

        n_existing = session.query(OntologyArtifactRow).filter_by(dataset_code=dataset_code).count()
        version = f"{dataset_code}-v{n_existing + 1}"
        artifact_id = "ont-" + hashlib.sha256(
            f"{version}|{sorted(concepts)}".encode()).hexdigest()[:12]
        artifact = OntologyArtifact(
            artifact_id=artifact_id, version=version, dataset_code=dataset_code,
            concepts=sorted(concepts.values(), key=lambda c: c.concept_id),
            mappings=sorted(mappings.values(), key=lambda m: m.concept_id),
            relations=sorted(relations.values(), key=lambda r: (r.source_id, r.target_id, r.relation_type)),
            provenance={"engine": "thoth-rules", "dataset_code": dataset_code, "generator": GENERATOR_VERSION,
                        "generated_at": datetime.now(timezone.utc).isoformat(),
                        "existing_version": existing.version if existing else None,
                        "observations_mapped": len(obs)})
        artifact.validation = validate_ontology(artifact)
        artifact.status = "published" if artifact.validation["valid"] else "needs_review"
        return artifact

    def publish(self, session: Session, artifact: OntologyArtifact) -> OntologyArtifactRow:
        row = OntologyArtifactRow(artifact_id=artifact.artifact_id, version=artifact.version,
                                  dataset_code=artifact.dataset_code,
                                  payload=artifact.model_dump(), status=artifact.status)
        session.add(row); session.commit()
        return row

    def latest_by_engine(self, session: Session, dataset_code: str, engine: str) -> OntologyArtifact | None:
        """Latest artifact for a dataset from a specific engine
        ('nvidia-auto-ontology' | 'thoth-rules') — incremental graph
        building needs both (AO terms + canonical variables)."""
        rows = session.scalars(select(OntologyArtifactRow).where(
            OntologyArtifactRow.dataset_code == dataset_code).order_by(
            OntologyArtifactRow.created_at.desc())).all()
        for r in rows:
            _eng = (r.payload.get("provenance") or {}).get("engine")
            # legacy rules artifacts predate the engine stamp (engine=None)
            if _eng == engine or (engine == "thoth-rules" and _eng is None):
                return OntologyArtifact(**r.payload)
        return None

    def latest(self, session: Session, dataset_code: str) -> OntologyArtifact | None:
        row = session.scalars(select(OntologyArtifactRow).where(
            OntologyArtifactRow.dataset_code == dataset_code).order_by(
            OntologyArtifactRow.created_at.desc())).first()
        return OntologyArtifact(**row.payload) if row else None


def validate_ontology(a: OntologyArtifact) -> dict:
    """§13 step 6-7: missing concepts, broken mappings, dangling parents."""
    issues: list[str] = []
    ids = [c.concept_id for c in a.concepts]
    if len(ids) != len(set(ids)):
        issues.append("duplicate canonical concept IDs")
    idset = set(ids)
    mapped = {m.concept_id for m in a.mappings}
    for c in a.concepts:
        if c.kind in ("indicator", "geography", "category", "period") and c.concept_id not in mapped:
            issues.append(f"concept without physical mapping: {c.concept_id}")
    for r in a.relations:
        if r.source_id not in idset or r.target_id not in idset:
            issues.append(f"relation endpoint not a concept: {r.source_id} -> {r.target_id}")
    return {"valid": not issues, "issues": issues, "concepts": len(ids),
            "mappings": len(mapped), "relations": len(a.relations)}
