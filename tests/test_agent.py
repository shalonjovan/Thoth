"""Agent layer tests with a fake OpenAI-compatible client.
No network: FakeClient implements chat() by inspecting the system prompt."""
import json

import pytest

import thoth.layer2.graph.models  # noqa: F401
import thoth.layer2.ontology.models  # noqa: F401
from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer3.agent_client import AgentUnavailable
from thoth.layer3.answer import ask


class FakeClient:
    name = "fake"

    def __init__(self, understand_period="2026-10", evaluator_ok=True,
                 rewrite_text=None, fail_understand=False, understand_intent="LOOKUP"):
        self.understand_period = understand_period
        self.evaluator_ok = evaluator_ok
        self.rewrite_text = rewrite_text
        self.fail_understand = fail_understand
        self.understand_intent = understand_intent
        self.calls = []

    def chat(self, messages, **kw):
        self.calls.append(messages)
        system = messages[0].get("content", "") if messages else ""
        last = messages[-1].get("content", "") if messages else ""
        if "query-understanding agent" in system:
            if self.fail_understand:
                raise AgentUnavailable("fake outage")
            payload = {"intent": self.understand_intent, "geography_code": "TAMIL_NADU",
                       "sector": "Combined", "period_code": self.understand_period,
                       "period_start": self.understand_period,
                       "period_end": self.understand_period,
                       "measurement": "YOY_INFLATION", "wants_absolute_price": False}
            return {"content": json.dumps(payload),
                    "reasoning_details": [{"type": "reasoning.encrypted", "data": "x"}]}
        if "Evaluate your draft" in last:
            # evaluator follow-up must carry the assistant turn + reasoning_details
            assert any(m.get("reasoning_details") for m in messages if m.get("role") == "assistant")
            verdict = {"numbers_ok": self.evaluator_ok, "causal_language_ok": True,
                       "labels_preserved": True, "overall_ok": self.evaluator_ok}
            return {"content": json.dumps(verdict), "reasoning_details": []}
        if "answer-writing agent" in system:
            text = self.rewrite_text or "In Tamil Nadu, CPI inflation was 7.29% in October 2026 (provisional)."
            return {"content": text, "reasoning_details": [{"type": "reasoning.encrypted", "data": "y"}]}
        raise AssertionError(f"unexpected agent call: {system[:60]}")


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    from thoth.layer2.graph.build import build_graph
    build_graph(s)
    yield s
    s.close()


Q = "What was the CPI inflation for Tamil Nadu, Combined sector, in October 2026?"


def test_agent_happy_path_understand_answer_evaluate(session):
    fake = FakeClient()
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["answer"].startswith("In Tamil Nadu, CPI inflation was 7.29%")
    trace = r["evidence_bundle"]["agent_trace"]
    steps = [t["step"] for t in trace]
    assert steps[:2] == ["understand", "answer"] or "understand" in steps
    assert r["evidence_bundle"]["agent_evaluation"]["overall_ok"] is True
    assert r["parsed_query"]["geography_code"] == "TAMIL_NADU"


def test_agent_bad_period_rejected_by_sanity(session):
    fake = FakeClient(understand_period="2030-05")
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert "7.29" in r["answer"]  # deterministic period (2026-10) retained
    notes = str(r["evidence_bundle"]["agent_trace"])
    assert "rejected" in notes


def test_agent_understand_failure_falls_back(session):
    fake = FakeClient(fail_understand=True)
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED" and "7.29" in r["answer"]
    assert any(t["step"] == "understand" and not t["ok"] for t in r["evidence_bundle"]["agent_trace"])


def test_evaluator_rejection_keeps_deterministic_draft(session):
    fake = FakeClient(evaluator_ok=False)
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert "In simple terms" in r["answer"]  # deterministic draft (with explainer), not the rewrite
    assert not r["answer"].startswith("In Tamil Nadu, CPI inflation was 7.29% in October 2026 (provisional).")


def test_invented_number_in_rewrite_rejected(session):
    fake = FakeClient(rewrite_text="Inflation was 99.99% in October 2026.")
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert "99.99" not in r["answer"]
    assert "7.29" in r["answer"]


def test_agent_allowed_numbers_include_integers_from_draft(session):
    fake = FakeClient()
    ask(session, Q, {"agent": True, "_agent_client": fake})
    eval_call = [c for c in fake.calls
                 if c and "Evaluate your draft" in (c[-1].get("content") or "")][-1]
    prompt = eval_call[-1]["content"]
    allowed = prompt.split("Numbers allowed (from evidence/draft): ", 1)[1] \
                    .split(". Return ONLY JSON", 1)[0]
    assert "2026" in allowed


def test_agent_special_analysis_intent_override_rejected(session):
    from thoth.layer3.agent import UnderstandAgent
    fake = FakeClient(understand_intent="AVAILABILITY")
    q = ("Calculate the core inflation rate (excluding food and fuel) at the "
         "national level for September 2026.")
    parsed, detail = UnderstandAgent(fake).parse(session, q, {})
    assert parsed.analysis == "core_inflation"
    assert parsed.intent == "LOOKUP"
    assert any("override rejected" in n for n in detail["notes"])


def test_no_agent_by_default(session):
    r = ask(session, Q)
    assert "agent_trace" not in r["evidence_bundle"]
