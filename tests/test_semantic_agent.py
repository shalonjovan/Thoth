"""Semantic Orchestrator agent: A -> B -> C control flow, gates, incremental."""
import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer2.graph.traverse import edges, nodes
from thoth.layer2.ontology.auto_client import AutoOntologyUnavailable
from thoth.layer2.ontology.generator import OntologyBuilder
from thoth.layer2.orchestrator import SemanticOrchestrator


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    from tests.support.recorded_data import seed_recorded_tn_imd
    seed_recorded_tn_imd(s)
    yield s
    s.close()


class _StubAOClient:
    """Minimal Auto Ontology client stub (no network)."""
    def find_database(self, name):
        return {"id": "db-1", "name": "mospi_ab"} if name == "mospi_ab" else None

    def list_databases(self):
        return [{"id": "db-1", "name": "mospi_ab"}]

    def export_model(self, db_id):
        from tests.test_auto_ontology import SAMPLE_DOC
        return SAMPLE_DOC, "deadbeef" * 8


class _DownAOClient:
    def find_database(self, name):
        raise AutoOntologyUnavailable("stack down (test)")

    def list_databases(self):
        raise AutoOntologyUnavailable("stack down (test)")


def test_full_run_orchestrates_abc_with_gates(session):
    orch = SemanticOrchestrator(builder=OntologyBuilder(client=_StubAOClient()))
    res = orch.run(session, mode="full")
    steps = [t["step"] for t in res["trace"]]
    assert steps == ["ontology", "causal", "graph", "validate"]
    assert all(t["ok"] for t in res["trace"])
    assert res["graph_version"]
    assert res["gates"]["ontology_valid"] is True
    assert res["gates"]["graph_valid"] is True
    assert res["status"] == "published"
    # AO terms present in unified graph via ontology artifact
    ns = nodes(session, res["graph_version"])
    assert any(n["kind"] == "term" for n in ns)
    assert any(n["kind"] == "variable" for n in ns)  # canonical variables retained


def test_incremental_run_new_dataset_only(session):
    orch = SemanticOrchestrator(builder=OntologyBuilder(client=_StubAOClient()))
    r1 = orch.run(session, mode="full")
    r2 = orch.run(session, dataset_code="imd_rainfall_tn_monthly", mode="incremental")
    assert r2["graph_version"] != r1["graph_version"]
    assert r2["status"] == "published", r2["gates"]
    # prior causal edges carried forward (not collapsed): GEN variable still in graph
    ns = nodes(session, r2["graph_version"])
    assert any(n["node_id"] == "cpt:variable:CPI_INDEX:GEN" for n in ns)
    es = edges(session, r2["graph_version"])
    causal_es = [e for e in es if e["relation_type"] in ("CORRELATED_WITH", "PREDICTS", "INFLUENCES", "CAUSES")]
    assert len(causal_es) >= 1


def test_auto_unavailable_falls_back_to_rules(session):
    orch = SemanticOrchestrator(builder=OntologyBuilder(client=_DownAOClient()))
    res = orch.run(session, mode="full")
    assert res["graph_version"]
    assert any("rules" in str(e) for e in res["ontology_engines"])


def test_unknown_incremental_dataset_degrades_gracefully(session):
    orch = SemanticOrchestrator(builder=OntologyBuilder(client=_StubAOClient()))
    res = orch.run(session, dataset_code="nonexistent_dataset_xyz", mode="incremental")
    # ontology step fails for unknown dataset -> traced, run completes degraded
    onto = [t for t in res["trace"] if t["step"] == "ontology"][0]
    assert onto["ok"] is False
    assert res["status"] == "needs_review"
