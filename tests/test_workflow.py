"""Agent workflow visibility: topology, per-node outputs and semantic pipeline."""
from __future__ import annotations

import json

import pytest

from tests.test_agent import FakeClient, Q
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer3.agent_client import AgentUnavailable
from thoth.layer3.answer import ask
from thoth.layer3.history import get_question_run
from thoth.layer3.workflow import (
    build_question_workflow, build_semantic_workflow, topology,
)


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    from tests.support.recorded_data import seed_recorded_tn_imd
    from thoth.layer2.graph.build import build_graph
    seed_recorded_tn_imd(s)
    build_graph(s)
    yield s
    s.close()


def _record_for(result, session):
    return get_question_run(session, result["question_id"])


def test_topology_lists_agents_connections_and_semantic_pipeline():
    topo = topology()
    assert set(topo) == {"layer3", "layer2"}
    l3 = topo["layer3"]
    node_ids = {n["id"] for n in l3["nodes"]}
    assert node_ids == {"understand", "tools", "answer", "validate",
                        "evaluate", "accept", "fallback"}
    for node in l3["nodes"]:
        assert {"id", "label", "kind", "layer", "role", "llm"} <= set(node)
        assert node["layer"] == "layer3"
    assert {n["id"] for n in l3["nodes"] if n["llm"]} == {
        "understand", "answer", "evaluate"}
    assert {n["id"] for n in topo["layer3"]["nodes"] if n["id"] == "tools"} == {"tools"}
    edges = {(e["source"], e["target"], e["label"]) for e in l3["edges"]}
    assert ("understand", "tools", "parsed query") in edges
    assert ("tools", "answer", "answerable draft") in edges
    assert ("tools", "fallback", "not answerable / no rewrite") in edges
    assert ("answer", "validate", "rewrite text") in edges
    assert ("answer", "fallback", "agent unavailable") in edges
    assert ("validate", "evaluate", "claims valid") in edges
    assert ("validate", "fallback", "claim mismatch") in edges
    assert ("evaluate", "accept", "accepted") in edges
    assert ("evaluate", "fallback", "rejected") in edges
    assert len(l3["edges"]) == 9

    l2 = topo["layer2"]
    assert [n["id"] for n in l2["nodes"]] == [
        "ontology", "causal", "graph", "semantic_validate"]
    assert all(n["layer"] == "layer2" for n in l2["nodes"])
    assert [(e["source"], e["target"]) for e in l2["edges"]] == [
        ("ontology", "causal"), ("causal", "graph"),
        ("graph", "semantic_validate")]


def test_accepted_agent_question_workflow_exposes_each_output(session):
    r = ask(session, Q, {"agent": True, "_agent_client": FakeClient(),
                         "agent_engine": "custom"})
    record = _record_for(r, session)
    wf = build_question_workflow(record)
    assert wf["run_id"] == record["run_id"]
    assert wf["question"] == Q
    assert wf["status"] == "ANSWERED"
    assert wf["engine"] == "agent"
    assert wf["answer"] == r["answer"]
    assert wf["path"] == ["understand", "tools", "answer", "validate",
                          "evaluate", "accept"]
    assert wf["edges_taken"] == [["understand", "tools"], ["tools", "answer"],
                                 ["answer", "validate"], ["validate", "evaluate"],
                                 ["evaluate", "accept"]]
    nodes = wf["nodes"]
    assert set(nodes) == {"understand", "tools", "answer", "validate",
                          "evaluate", "accept", "fallback"}
    u = nodes["understand"]
    assert u["ran"] is True and u["status"] == "ok"
    assert isinstance(u["duration_ms"], int)
    assert u["output"]["parsed_query"]["geography_code"] == "TAMIL_NADU"
    assert u["output"]["source"] == "llm"
    assert isinstance(u["output"]["notes"], list)
    tools = nodes["tools"]
    assert tools["ran"] is True and tools["status"] == "ok"
    assert tools["output"]["status"] == "ANSWERED"
    assert tools["output"]["primary_dataset"]
    assert tools["output"]["observations"] >= 1
    assert isinstance(tools["output"]["calculations"], list)
    assert tools["output"]["draft_answer"]
    assert tools["output"]["claim_validation"]["valid"] is True
    a = nodes["answer"]
    assert a["ran"] is True and a["status"] == "ok"
    assert a["output"]["text"] == r["answer"]
    assert a["output"]["chars"] == len(r["answer"])
    v = nodes["validate"]
    assert v["ran"] is True and v["status"] == "ok"
    assert v["output"] == {"valid": True, "issues": []}
    e = nodes["evaluate"]
    assert e["ran"] is True and e["status"] == "ok"
    assert e["output"]["overall_ok"] is True
    acc = nodes["accept"]
    assert acc["ran"] is True and acc["status"] == "ok"
    assert acc["output"]["mode"] == "rewrite"
    assert acc["output"]["final_answer"] == r["answer"]
    fb = nodes["fallback"]
    assert fb["ran"] is False and fb["status"] == "skipped"
    assert fb["output"] == {}
    assert fb["summary"]


def test_evaluator_rejection_workflow_falls_back(session):
    fake = FakeClient(evaluator_ok=False)
    r = ask(session, Q, {"agent": True, "_agent_client": fake,
                         "agent_engine": "custom"})
    wf = build_question_workflow(_record_for(r, session))
    assert wf["path"] == ["understand", "tools", "answer", "validate",
                          "evaluate", "fallback"]
    assert wf["edges_taken"][-1] == ["evaluate", "fallback"]
    nodes = wf["nodes"]
    assert nodes["evaluate"]["status"] == "warn"
    assert nodes["evaluate"]["output"]["overall_ok"] is False
    assert nodes["accept"]["ran"] is False
    assert nodes["accept"]["status"] == "skipped"
    fb = nodes["fallback"]
    assert fb["ran"] is True and fb["status"] == "warn"
    assert "evaluator" in fb["summary"].lower()
    assert "evaluator" in fb["output"]["reason"].lower()
    assert fb["output"]["final_answer"] == r["answer"]


def test_validation_rejection_workflow_falls_back(session):
    fake = FakeClient(rewrite_text="Inflation was 99.99% in October 2026.")
    r = ask(session, Q, {"agent": True, "_agent_client": fake,
                         "agent_engine": "custom"})
    wf = build_question_workflow(_record_for(r, session))
    assert wf["path"] == ["understand", "tools", "answer", "validate", "fallback"]
    assert wf["edges_taken"][-1] == ["validate", "fallback"]
    nodes = wf["nodes"]
    assert nodes["validate"]["status"] == "warn"
    assert nodes["validate"]["output"]["valid"] is False
    assert nodes["validate"]["output"]["issues"]
    assert nodes["evaluate"]["ran"] is False
    assert nodes["accept"]["ran"] is False
    assert "claim validation" in nodes["fallback"]["output"]["reason"].lower()
    assert "99.99" in nodes["answer"]["output"]["text"]


def test_answer_failure_workflow_preserves_error(session):
    class FailAnswerClient(FakeClient):
        def chat(self, messages, **kw):
            system = messages[0].get("content", "") if messages else ""
            if "answer-writing agent" in system:
                self.calls.append(messages)
                raise AgentUnavailable("answer outage")
            return super().chat(messages, **kw)

    r = ask(session, Q, {"agent": True, "_agent_client": FailAnswerClient(),
                         "agent_engine": "custom"})
    wf = build_question_workflow(_record_for(r, session))
    assert wf["path"] == ["understand", "tools", "answer", "fallback"]
    assert wf["edges_taken"][-1] == ["answer", "fallback"]
    nodes = wf["nodes"]
    assert nodes["answer"]["status"] == "error"
    assert "answer outage" in nodes["answer"]["output"]["error"]
    assert nodes["validate"]["ran"] is False
    assert nodes["evaluate"]["ran"] is False
    assert "answer outage" in nodes["fallback"]["output"]["reason"]


def test_non_answered_agent_workflow_falls_back_without_rewrite(session):
    r = ask(session, "Tell me about the economy",
            {"agent": True, "_agent_client": FakeClient(), "agent_engine": "custom"})
    assert r["status"] == "CLARIFY"
    wf = build_question_workflow(_record_for(r, session))
    assert wf["path"] == ["understand", "tools", "fallback"]
    nodes = wf["nodes"]
    assert nodes["understand"]["ran"] is True
    assert nodes["tools"]["ran"] is True and nodes["tools"]["status"] == "warn"
    assert nodes["answer"]["ran"] is False
    assert nodes["validate"]["ran"] is False
    assert nodes["evaluate"]["ran"] is False
    assert nodes["accept"]["ran"] is False
    assert nodes["fallback"]["ran"] is True
    assert "CLARIFY" in nodes["fallback"]["output"]["reason"]
    assert nodes["fallback"]["output"]["draft_kept"] is True


def test_deterministic_only_question_workflow_skips_llm_agents(session):
    r = ask(session, Q, {"agent": False})
    wf = build_question_workflow(_record_for(r, session))
    assert wf["path"] == ["tools", "fallback"]
    assert wf["edges_taken"] == [["tools", "fallback"]]
    nodes = wf["nodes"]
    for skipped in ("understand", "answer", "validate", "evaluate", "accept"):
        assert nodes[skipped]["ran"] is False
        assert nodes[skipped]["status"] == "skipped"
        assert nodes[skipped]["summary"]
        assert nodes[skipped]["output"] == {}
    assert nodes["tools"]["ran"] is True and nodes["tools"]["status"] == "ok"
    assert nodes["tools"]["output"]["status"] == "ANSWERED"
    assert nodes["tools"]["output"]["draft_answer"] == r["answer"]
    assert nodes["tools"]["output"]["claim_validation"]["valid"] is True
    assert nodes["tools"]["output"]["observations"] >= 1
    fb = nodes["fallback"]
    assert fb["ran"] is True
    assert "deterministic" in fb["output"]["reason"].lower()
    assert fb["output"]["final_answer"] == r["answer"]


def test_legacy_agent_record_without_new_trace_fields_still_builds():
    old_record = {
        "run_id": "q-legacy",
        "question": Q,
        "status": "ANSWERED",
        "answer": "Legacy accepted rewrite with 4.21%.",
        "engine": "agent",
        "duration_ms": 1234,
        "created_at": "2026-12-20T10:00:00+00:00",
        "context": {"agent": True},
        "parsed_query": {"geography_code": "TAMIL_NADU", "intent": "LOOKUP"},
        "plan": {"intent": "LOOKUP", "primary_dataset": "mospi_cpi",
                 "operations": ["retrieve"]},
        "evidence_bundle": {
            "observations": [{"period": "2038-04", "value": 4.21}],
            "calculations": ["4.21% YoY"],
            "claim_validation": {"valid": True, "issues": []},
            "agent_evaluation": {
                "numbers_ok": True, "causal_language_ok": True,
                "labels_preserved": True, "overall_ok": True,
            },
            "agent_trace": [
                {"step": "understand", "ok": True,
                 "detail": {"source": "llm", "notes": []}},
                {"step": "answer", "ok": True},
                {"step": "answer_validation", "ok": True, "detail": []},
                {"step": "evaluate", "ok": True,
                 "detail": {"numbers_ok": True, "causal_language_ok": True,
                            "labels_preserved": True, "overall_ok": True}},
            ],
        },
        "layer_trace": [],
    }
    wf = build_question_workflow(old_record)
    assert wf["path"] == ["understand", "tools", "answer", "validate",
                          "evaluate", "accept"]
    nodes = wf["nodes"]
    assert nodes["tools"]["output"]["observations"] == 1
    assert nodes["tools"]["output"]["primary_dataset"] == "mospi_cpi"
    assert nodes["validate"]["output"] == {"valid": True, "issues": []}
    assert nodes["evaluate"]["output"]["overall_ok"] is True
    assert nodes["accept"]["ran"] is True
    assert nodes["accept"]["output"]["final_answer"] == old_record["answer"]
    assert nodes["fallback"]["ran"] is False
    # No internal context is surfaced by the workflow payload.
    assert "_agent_client" not in json.dumps(wf)
    assert "context" not in wf


def test_semantic_workflow_reflects_latest_stored_pipeline(session):
    from thoth.layer2.graph.integrate import latest_version

    kv = latest_version(session)
    wf = build_semantic_workflow(session)
    assert wf["status"] in ("published", "needs_review")
    assert wf["path"] == ["ontology", "causal", "graph", "semantic_validate"]
    assert wf["edges_taken"] == [["ontology", "causal"], ["causal", "graph"],
                                 ["graph", "semantic_validate"]]
    nodes = wf["nodes"]
    assert set(nodes) == {"ontology", "causal", "graph", "semantic_validate"}
    onto = nodes["ontology"]
    assert onto["ran"] is True
    assert onto["output"]["artifacts"] >= 1
    assert onto["output"]["datasets"]
    assert onto["output"]["validation_valid"] is True
    causal = nodes["causal"]
    assert causal["ran"] is True
    assert causal["output"]["run_id"]
    assert "artifacts" in causal["output"]
    graph = nodes["graph"]
    assert graph["ran"] is True
    assert graph["output"]["version"] == kv.version
    assert graph["output"]["nodes"] >= 1
    assert graph["output"]["edges"] >= 1
    validate = nodes["semantic_validate"]
    assert validate["ran"] is True
    assert validate["output"]["graph_valid"] is True
    assert validate["output"]["ontology_valid"] is True
    assert validate["output"]["causal_compatible"] is True
    assert validate["output"]["status"] == "published"


def test_semantic_workflow_degrades_when_no_graph_exists():
    import thoth.layer2.causal.models  # noqa: F401
    import thoth.layer2.graph.models  # noqa: F401
    import thoth.layer2.ontology.models  # noqa: F401

    s = session_factory("sqlite://")()
    try:
        wf = build_semantic_workflow(s)
    finally:
        s.close()
    assert wf["path"] == []
    assert wf["edges_taken"] == []
    assert wf["status"] == "not_run"
    for node in wf["nodes"].values():
        assert node["ran"] is False
        assert node["status"] == "skipped"
        assert node["output"] == {}
        assert node["summary"]
