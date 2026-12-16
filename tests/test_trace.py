"""Layer trace contract: every answer carries a compact, safe record of the
three-layer path that produced it (understand/plan -> semantics -> data)."""
import pytest

from tests.test_ir import session  # noqa: F401  (seeded session fixture)
from tests.test_agent import FakeClient, Q, session as agent_session  # noqa: F401
from thoth.layer3.answer import ask

CPI_Q = "What was the CPI inflation for All India, Combined sector, in October 2026?"
ABSENT_Q = "What was the GDP of India in 2025?"
CLARIFY_Q = "Tell me about the economy"


def _layers(result):
    return [event["layer"] for event in result["layer_trace"]]


def test_answer_carries_ordered_layer_trace(session):
    result = ask(session, CPI_Q)
    assert result["status"] == "ANSWERED"
    trace = result["layer_trace"]
    reachable = [event for event in trace if event.get("layer")]
    assert reachable
    layers = [event["layer"] for event in reachable]
    assert layers[0] == "layer3"
    assert "layer2" in layers
    assert "layer1" in layers
    assert "validation" in layers
    assert layers.index("layer3") < layers.index("layer1")


def test_trace_events_have_required_fields(session):
    result = ask(session, CPI_Q)
    for event in result["layer_trace"]:
        assert {"layer", "step", "title", "status"} <= set(event)
        assert event["layer"] in ("layer3", "layer2", "layer1", "validation")
        assert event["status"] in ("ok", "warn", "error", "info")


def test_layer1_records_dataset_filters_and_observation_count(session):
    result = ask(session, CPI_Q)
    layer1 = [e for e in result["layer_trace"] if e["layer"] == "layer1"]
    assert layer1
    retrieval = next((e for e in layer1 if e.get("detail", {}).get("dataset")), None)
    assert retrieval is not None
    detail = retrieval["detail"]
    assert detail["dataset"] == "mospi_cpi"
    assert detail.get("filters")
    assert detail.get("observations", 0) >= 1


def test_layer2_records_semantic_nodes(session):
    result = ask(session, CPI_Q)
    layer2 = [e for e in result["layer_trace"] if e["layer"] == "layer2"]
    assert layer2
    summaries = [e.get("title", "") for e in layer2]
    assert any("semantic" in s.lower() or "variable" in s.lower() for s in summaries)


def test_layer3_records_understanding_and_plan(session):
    result = ask(session, CPI_Q)
    layer3 = [e for e in result["layer_trace"] if e["layer"] == "layer3"]
    steps = [e["step"] for e in layer3]
    assert "understood" in steps
    assert "plan" in steps


def test_abstain_answer_still_traces_handoff(session):
    result = ask(session, ABSENT_Q)
    assert result["status"] == "ABSTAIN"
    assert result["layer_trace"]
    terminal = result["layer_trace"][-1]
    assert terminal["status"] in ("warn", "error", "info")


def test_clarify_answer_still_has_trace(session):
    result = ask(session, CLARIFY_Q)
    assert result["status"] == "CLARIFY"
    assert result["layer_trace"]


def test_trace_contains_no_secret_like_keys(session):
    result = ask(session, CPI_Q)
    blob = str(result["layer_trace"]).lower()
    for needle in ("api_key", "password", "secret", "authorization", "bearer"):
        assert needle not in blob


def test_trace_serialises_unusual_values_without_raising():
    from thoth.layer3.trace import TraceRecorder, attach

    class Weird:
        def __repr__(self):
            return "<weird>"

    recorder = TraceRecorder()
    recorder.add("layer1", "retrieval", "Weird", status="ok",
                 detail={"value": Weird(), "long": "x" * 5000})
    result = {"status": "ANSWERED"}
    attach(result, recorder)
    assert result["layer_trace"]
    assert len(result["layer_trace"][0]["detail"]["long"]) <= 400


def test_agent_steps_merge_into_layer_trace(agent_session):
    result = ask(agent_session, Q, {"agent": True, "_agent_client": FakeClient(),
                                     "agent_engine": "custom"})
    steps = [event["step"] for event in result["layer_trace"]]
    assert "agent:understand" in steps
    assert "agent:evaluate" in steps
    assert steps[-1] == "terminal"
    assert len(steps) == len(set(steps))
