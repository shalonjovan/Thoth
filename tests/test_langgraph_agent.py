"""LangGraph engine tests: StateGraph routing, engine selection, fallback."""
import pytest

from tests.test_agent import FakeClient, Q, session  # noqa: F401  (session fixture)
from thoth.layer3.agent import make_orchestrator
from thoth.layer3.answer import ask


def test_langgraph_engine_explicit(session):
    fake = FakeClient()
    r = ask(session, Q, {"agent": True, "_agent_client": fake, "agent_engine": "langgraph"})
    assert r["status"] == "ANSWERED"
    assert r["answer"].startswith("In Tamil Nadu, CPI inflation was 7.29%")
    steps = [t["step"] for t in r["evidence_bundle"]["agent_trace"]]
    assert "evaluate" in steps


def test_custom_engine_still_works(session):
    fake = FakeClient()
    r = ask(session, Q, {"agent": True, "_agent_client": fake, "agent_engine": "custom"})
    assert r["status"] == "ANSWERED"
    assert r["answer"].startswith("In Tamil Nadu, CPI inflation was 7.29%")


def test_make_orchestrator_engine_selection(monkeypatch):
    monkeypatch.setenv("THOTH_AGENT_ENGINE", "langgraph")
    orch = make_orchestrator(client=FakeClient())
    assert type(orch).__name__ == "LangGraphAgentOrchestrator"
    monkeypatch.setenv("THOTH_AGENT_ENGINE", "custom")
    orch2 = make_orchestrator(client=FakeClient())
    assert type(orch2).__name__ == "CustomAgentOrchestrator"


def test_langgraph_evaluator_reject_falls_back_to_draft(session):
    fake = FakeClient(evaluator_ok=False)
    r = ask(session, Q, {"agent": True, "_agent_client": fake, "agent_engine": "langgraph"})
    assert r["status"] == "ANSWERED"
    assert "In simple terms" in r["answer"]  # deterministic draft kept
    assert r["evidence_bundle"]["agent_evaluation"]["overall_ok"] is False


def test_chat_model_wraps_openrouter_client():
    from thoth.layer3.graph_agent import OpenRouterChatModel
    from thoth.layer3.agent_client import OpenRouterClient

    def transport(payload):
        assert payload["model"] == "meta/muse-ember-1.1:free"
        return {"choices": [{"message": {"content": "ok-7.29",
                                         "reasoning_details": [{"type": "x"}]}}]}

    client = OpenRouterClient(api_key="test", transport=transport)
    model = OpenRouterChatModel(client=client)
    from langchain_core.messages import HumanMessage
    out = model.invoke([HumanMessage(content="hi")])
    assert out.content == "ok-7.29"
    assert out.additional_kwargs.get("reasoning_details")
