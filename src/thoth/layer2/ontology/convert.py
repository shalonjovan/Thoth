"""Convert an Auto Ontology model export (YAML) into a Thoth
OntologyArtifact (§13 output shape): AO terms -> concepts, column
attributes -> attribute concepts + physical mappings, semantic FKs ->
typed relations. Provenance records engine + export hash so the artifact
is reproducible and clearly attributed to NVIDIA Auto Ontology."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from thoth.layer2.ontology.models import (
    Concept, ConceptMapping, OntologyArtifact, OntologyRelation,
)


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "x"


def export_to_artifact(doc: dict, dataset_code: str, *,
                       database_id: str = "", database_name: str = "",
                       export_sha256: str = "") -> OntologyArtifact:
    sl = doc.get("semantic_layer") or {}
    terms = sl.get("terms") or []
    # column_id -> (table, column)
    colmap: dict[str, tuple[str, str]] = {}
    table_ids: dict[str, str] = {}
    for db in (doc.get("data_layer") or {}).get("databases") or []:
        for schema in db.get("schemas") or []:
            for table in schema.get("tables") or []:
                table_ids[table.get("id", "")] = table.get("name", "")
                for col in table.get("columns") or []:
                    colmap[col.get("id", "")] = (table.get("name", ""), col.get("name", ""))

    concepts: dict[str, Concept] = {}
    mappings: dict[str, ConceptMapping] = {}
    relations: dict[tuple, OntologyRelation] = {}
    attr_by_id: dict[str, str] = {}   # AO attribute uuid -> our concept id
    term_by_table: dict[str, str] = {}

    def add_concept(c: Concept):
        concepts.setdefault(c.concept_id, c)

    for term in terms:
        tcid = f"cpt:term:{_slug(term.get('name', ''))}"
        add_concept(Concept(
            concept_id=tcid, kind="term", label=term.get("name", ""),
            definition=term.get("description", "") or "",
            properties={"generation_status": term.get("generation_status"),
                        "tables": [table_ids.get(tid, tid) for tid in term.get("represents") or []]}))
        for tid in term.get("represents") or []:
            table_name = table_ids.get(tid)
            if table_name:
                term_by_table[table_name] = tcid
        for attr in term.get("columns_attributes") or []:
            acid = f"cpt:attribute:{_slug(term.get('name', ''))}.{_slug(attr.get('name', ''))}"
            add_concept(Concept(
                concept_id=acid, kind="attribute", label=attr.get("name", ""),
                definition=attr.get("description", "") or "",
                properties={"term": term.get("name")}))
            attr_by_id[attr.get("id", "")] = acid
            relations[(acid, tcid, "ATTRIBUTE_OF")] = OntologyRelation(
                source_id=acid, target_id=tcid, relation_type="ATTRIBUTE_OF")
            table, column = colmap.get(attr.get("column_id", ""), ("", ""))
            if table and column:
                mappings[acid] = ConceptMapping(
                    concept_id=acid, table=table, column=column,
                    note="Auto Ontology column attribute binding")

    unresolved = 0
    for fk in sl.get("semantic_fks") or []:
        src = attr_by_id.get(fk.get("column_attribute_id", ""))
        table, _col = colmap.get(fk.get("column_id", ""), ("", ""))
        tgt = term_by_table.get(table)
        if src and tgt:
            relations[(src, tgt, "SEMANTIC_FK")] = OntologyRelation(
                source_id=src, target_id=tgt, relation_type="SEMANTIC_FK",
                note="semantic join path (use_in_join_paths=%s)" % fk.get("use_in_join_paths"))
        else:
            unresolved += 1

    version = f"{dataset_code}-auto-v1"  # builder.publish path re-versions on publish
    artifact_id = "ont-" + hashlib.sha256(
        f"{dataset_code}|{export_sha256}|{sorted(concepts)}".encode()).hexdigest()[:12]
    return OntologyArtifact(
        artifact_id=artifact_id, version=version, dataset_code=dataset_code,
        concepts=sorted(concepts.values(), key=lambda c: c.concept_id),
        mappings=sorted(mappings.values(), key=lambda m: (m.concept_id, m.table, m.column)),
        relations=sorted(relations.values(), key=lambda r: (r.source_id, r.target_id, r.relation_type)),
        provenance={"engine": "nvidia-auto-ontology", "database_id": database_id,
                    "database_name": database_name, "export_sha256": export_sha256,
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "terms": len(terms), "attributes": len(attr_by_id),
                    "unresolved_semantic_fks": unresolved})
