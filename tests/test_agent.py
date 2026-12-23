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
            evidence = json.loads(last.split("\nEvidence:\n", 1)[1])
            observations = evidence.get("observations") or []
            value = observations[0]["value"] if observations else None
            text = self.rewrite_text or (
                f"In Tamil Nadu, CPI inflation was {value:.2f}% in October 2026 (provisional)."
                if value is not None else "No source observation was available."
            )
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


def _recorded_answer_value(session):
    from thoth.layer1.catalogue import find_observation
    observation = find_observation(
        session, dataset_code="mospi_cpi", indicator_code="CPI_INFLATION_YOY",
        geography_code="TAMIL_NADU", period_code="2026-10",
        category_code="GEN", sector="Combined")
    assert observation is not None
    return f"{observation.value_numeric:.2f}"


def test_agent_happy_path_understand_answer_evaluate(session):
    fake = FakeClient()
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED", r["answer"]
    assert r["answer"].startswith(f"In Tamil Nadu, CPI inflation was {_recorded_answer_value(session)}%")
    trace = r["evidence_bundle"]["agent_trace"]
    steps = [t["step"] for t in trace]
    assert steps[:2] == ["understand", "answer"] or "understand" in steps
    assert r["evidence_bundle"]["agent_evaluation"]["overall_ok"] is True
    assert r["parsed_query"]["geography_code"] == "TAMIL_NADU"


def test_agent_bad_period_rejected_by_sanity(session):
    fake = FakeClient(understand_period="2030-05")
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert _recorded_answer_value(session) in r["answer"]
    notes = str(r["evidence_bundle"]["agent_trace"])
    assert "rejected" in notes


def test_agent_understand_failure_falls_back(session):
    fake = FakeClient(fail_understand=True)
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED" and _recorded_answer_value(session) in r["answer"]
    assert any(t["step"] == "understand" and not t["ok"] for t in r["evidence_bundle"]["agent_trace"])


def test_evaluator_rejection_keeps_deterministic_draft(session):
    fake = FakeClient(evaluator_ok=False)
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert "In simple terms" in r["answer"]  # deterministic draft (with explainer), not the rewrite
    assert not r["answer"].startswith(
        f"In Tamil Nadu, CPI inflation was {_recorded_answer_value(session)}% in October 2026 (provisional).")


def test_invented_number_in_rewrite_rejected(session):
    fake = FakeClient(rewrite_text="Inflation was 99.99% in October 2026.")
    r = ask(session, Q, {"agent": True, "_agent_client": fake})
    assert r["status"] == "ANSWERED"
    assert "99.99" not in r["answer"]
    assert _recorded_answer_value(session) in r["answer"]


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


def _agent_steps(result):
    return result["evidence_bundle"]["agent_trace"]


def _agent_step(result, name):
    return next(s for s in _agent_steps(result) if s["step"] == name)


def test_custom_agent_trace_captures_each_agent_output(session):
    fake = FakeClient()
    r = ask(session, Q, {"agent": True, "_agent_client": fake,
                         "agent_engine": "custom"})
    trace = _agent_steps(r)
    assert [s["step"] for s in trace] == [
        "understand", "tools", "answer", "answer_validation", "evaluate", "accept"]
    answer = _agent_step(r, "answer")
    assert answer["ok"] is True
    assert answer["detail"]["text"] == r["answer"]
    assert answer["detail"]["chars"] == len(r["answer"])
    tools = _agent_step(r, "tools")
    assert tools["detail"]["status"] == "ANSWERED"
    assert tools["detail"]["primary_dataset"]
    assert tools["detail"]["observations"] >= 1
    assert tools["detail"]["draft_answer"]
    assert tools["detail"]["calculations"]
    validation = _agent_step(r, "answer_validation")
    assert validation["ok"] is True
    assert validation["detail"]["valid"] is True
    assert "issues" in validation["detail"]
    evaluate = _agent_step(r, "evaluate")
    assert evaluate["detail"]["overall_ok"] is True
    assert evaluate["detail"]["numbers_ok"] is True
    assert _agent_step(r, "accept")["detail"] == {"mode": "rewrite"}


def test_custom_agent_trace_evaluator_rejection(session):
    fake = FakeClient(evaluator_ok=False)
    r = ask(session, Q, {"agent": True, "_agent_client": fake,
                         "agent_engine": "custom"})
    trace = _agent_steps(r)
    steps = [s["step"] for s in trace]
    assert "accept" not in steps
    assert steps[-2:] == ["evaluate", "evaluate_fallback"]
    answer = _agent_step(r, "answer")
    assert f'{_recorded_answer_value(session)}%' in answer["detail"]["text"]
    fallback = _agent_step(r, "evaluate_fallback")
    assert "evaluator rejected" in fallback["detail"]


def test_custom_agent_trace_validation_rejection(session):
    fake = FakeClient(rewrite_text="Inflation was 99.99% in October 2026.")
    r = ask(session, Q, {"agent": True, "_agent_client": fake,
                         "agent_engine": "custom"})
    trace = _agent_steps(r)
    steps = [s["step"] for s in trace]
    assert "accept" not in steps and "evaluate" not in steps
    assert steps[-2:] == ["answer_validation", "evaluate_fallback"]
    validation = _agent_step(r, "answer_validation")
    assert validation["ok"] is False
    assert validation["detail"]["valid"] is False
    assert validation["detail"]["issues"]
    assert "99.99" in _agent_step(r, "answer")["detail"]["text"]
    assert "claim validation" in _agent_step(r, "evaluate_fallback")["detail"]


def test_custom_agent_trace_answer_failure(session):
    class FailAnswerClient(FakeClient):
        def chat(self, messages, **kw):
            system = messages[0].get("content", "") if messages else ""
            if "answer-writing agent" in system:
                self.calls.append(messages)
                raise AgentUnavailable("answer outage")
            return super().chat(messages, **kw)

    r = ask(session, Q, {"agent": True, "_agent_client": FailAnswerClient(),
                         "agent_engine": "custom"})
    assert r["status"] == "ANSWERED"
    trace = _agent_steps(r)
    steps = [s["step"] for s in trace]
    assert steps == ["understand", "tools", "answer"]
    assert _agent_step(r, "answer")["ok"] is False
    assert "answer outage" in _agent_step(r, "answer")["error"]


def test_custom_agent_trace_non_answered_tools_only(session):
    r = ask(session, "Tell me about the economy",
            {"agent": True, "_agent_client": FakeClient(), "agent_engine": "custom"})
    assert r["status"] == "CLARIFY"
    trace = _agent_steps(r)
    assert [s["step"] for s in trace] == ["understand", "tools"]
    assert _agent_step(r, "tools")["detail"]["status"] == "CLARIFY"
