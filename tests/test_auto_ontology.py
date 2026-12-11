"""Component A via NVIDIA Auto Ontology: converter + builder engine wiring.
Live-stack test is opt-in (THOTH_AUTO_ONTOLOGY_LIVE=1) and skips cleanly."""
import os

import pytest
import yaml

import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer2.ontology.auto_client import AutoOntologyUnavailable
from thoth.layer2.ontology.convert import export_to_artifact
from thoth.layer2.ontology.generator import OntologyBuilder

SAMPLE_DOC = {
    "data_layer": {"databases": [{
        "id": "db-1", "dialect": "postgres",
        "schemas": [{"name": "public", "tables": [
            {"id": "t1", "name": "fact_cpi_observation", "columns": [
                {"id": "c1", "name": "index_value"}, {"id": "c2", "name": "month_code"}]},
            {"id": "t2", "name": "dim_item", "columns": [
                {"id": "c3", "name": "item_name"}]},
        ]}]}]},
    "semantic_layer": {
        "terms": [
            {"id": "term1", "name": "CPI Observation",
             "description": "One CPI observation record.", "generation_status": "generated",
             "represents": ["t1"],
             "columns_attributes": [
                 {"id": "a1", "name": "Index Value", "description": "CPI index level.", "column_id": "c1"},
                 {"id": "a2", "name": "Month", "description": "Observation month.", "column_id": "c2"}]},
            {"id": "term2", "name": "CPI Item", "description": "CPI classification item.",
             "generation_status": "generated", "represents": ["t2"],
             "columns_attributes": [
                 {"id": "a3", "name": "Item Name", "description": "Item label.", "column_id": "c3"}]},
        ],
        "semantic_fks": [{"column_attribute_id": "a2", "column_id": "c3", "use_in_join_paths": True}],
    },
}


class _StubClient:
    def find_database(self, name):
        return {"id": "db-1", "name": name} if name == "mospi_ab" else None

    def list_databases(self):
        return [{"id": "db-1", "name": "mospi_ab"}]

    def export_model(self, db_id):
        return SAMPLE_DOC, "deadbeef" * 8


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, include_fixture=True)
    yield s
    s.close()


def test_converter_maps_terms_attributes_fks():
    art = export_to_artifact(SAMPLE_DOC, "mospi_cpi", database_id="db-1",
                             database_name="mospi_ab", export_sha256="abc123")
    ids = {c.concept_id for c in art.concepts}
    assert "cpt:term:cpi-observation" in ids
    assert "cpt:attribute:cpi-observation.index-value" in ids
    m = {(x.concept_id, x.table, x.column) for x in art.mappings}
    assert ("cpt:attribute:cpi-observation.index-value", "fact_cpi_observation", "index_value") in m
    rels = {(r.source_id, r.relation_type, r.target_id) for r in art.relations}
    assert any(r[1] == "SEMANTIC_FK" for r in rels)
    assert art.provenance["engine"] == "nvidia-auto-ontology"
    assert art.provenance["terms"] == 2 and art.provenance["attributes"] == 3


def test_builder_auto_engine_with_stub_client(session):
    b = OntologyBuilder(client=_StubClient())
    art = b.build(session, "mospi_cpi", engine="auto")
    assert art.provenance["engine"] == "nvidia-auto-ontology"
    assert art.provenance["database_name"] == "mospi_ab"
    assert any(c.kind == "term" for c in art.concepts)


def test_builder_auto_fallback_to_rules(session):
    class _Down:
        def find_database(self, name):
            raise AutoOntologyUnavailable("stack down (test)")
        def list_databases(self):
            raise AutoOntologyUnavailable("stack down (test)")

    b = OntologyBuilder(client=_Down())
    art = b.build(session, "mospi_cpi", engine="auto", fallback="rules")
    assert art.provenance.get("fallback_from") == "nvidia-auto-ontology"
    assert "stack down" in art.provenance.get("fallback_reason", "")
    assert art.concepts  # rules artifact still produced


def test_builder_auto_raise_without_fallback(session):
    class _Down:
        def find_database(self, name):
            raise AutoOntologyUnavailable("stack down (test)")
        def list_databases(self):
            raise AutoOntologyUnavailable("stack down (test)")

    with pytest.raises(AutoOntologyUnavailable):
        OntologyBuilder(client=_Down()).build(session, "mospi_cpi", engine="auto", fallback="raise")


@pytest.mark.skipif(os.environ.get("THOTH_AUTO_ONTOLOGY_LIVE") != "1",
                    reason="live Auto Ontology stack test (set THOTH_AUTO_ONTOLOGY_LIVE=1)")
def test_live_auto_ontology_export():
    from thoth.layer2.ontology.auto_client import AutoOntologyClient
    client = AutoOntologyClient()
    dbs = client.list_databases()
    assert dbs, "no catalog databases"
    status = client.semantic_status()
    assert status.get("calculated") is True


def test_builder_compile_if_stale_triggers_before_export(session):
    calls = []

    class _SeqClient(_StubClient):
        def __init__(self):
            self._status_calls = 0

        def semantic_status(self):
            self._status_calls += 1
            return {"calculated": self._status_calls > 2, "running": False}

        def trigger_compilation(self):
            calls.append("trigger")
            return {"status": "accepted"}

        def wait_until_calculated(self, timeout_s=900.0, poll_s=10.0):
            calls.append("wait")
            return {"calculated": True, "running": False}

        def export_model(self, db_id):
            calls.append("export")
            return _StubClient().export_model(db_id)

    b = OntologyBuilder(client=_SeqClient())
    art = b.build(session, "mospi_cpi", engine="auto", compile_if_stale=True)
    assert art.provenance["engine"] == "nvidia-auto-ontology"
    assert calls[0] == "trigger" and "export" in calls
