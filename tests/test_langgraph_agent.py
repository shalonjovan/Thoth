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


def test_chat_model_wraps_sandbase_client(monkeypatch):
    from thoth.layer3.graph_agent import SandbaseChatModel
    from thoth.layer3.agent_client import SandbaseClient

    monkeypatch.delenv("THOTH_AGENT_MODEL", raising=False)
    monkeypatch.delenv("THOTH_AGENT_URL", raising=False)
    monkeypatch.delenv("THOTH_SANDBASE_URL", raising=False)

    def transport(payload):
        assert payload["model"] == "deepseek/deepseek-v4.1-flash-1214:free"
        assert payload["reasoning"] == {"enabled": True}
        return {"choices": [{"message": {"content": "ok-7.29",
                                         "reasoning_details": [{"type": "x"}]}}]}

    client = SandbaseClient(api_key="test", transport=transport)
    assert client.model == "deepseek/deepseek-v4.1-flash-1214:free"
    assert client.endpoint == "https://api.sandbase.ai/v1/chat/completions"
    model = SandbaseChatModel(client=client)
    from langchain_core.messages import HumanMessage
    out = model.invoke([HumanMessage(content="hi")])
    assert out.content == "ok-7.29"
    assert out.additional_kwargs.get("reasoning_details")


def test_agent_client_uses_sandbase_defaults(monkeypatch):
    import thoth.layer1.envfile as envfile
    from thoth.layer3.agent_client import SandbaseClient

    monkeypatch.setattr(envfile, "load_env_file", lambda: {})
    monkeypatch.delenv("THOTH_AGENT_MODEL", raising=False)
    monkeypatch.delenv("THOTH_AGENT_URL", raising=False)
    monkeypatch.delenv("THOTH_SANDBASE_URL", raising=False)
    monkeypatch.delenv("SANDBASE_API_KEYS", raising=False)
    monkeypatch.setenv("SANDBASE_API_KEY", "test-sandbase-key")

    client = SandbaseClient(transport=lambda payload: {})
    assert client.api_key == "test-sandbase-key"
    assert client.api_keys == ["test-sandbase-key"]
    assert client.model == "deepseek/deepseek-v4.1-flash-1214:free"
    assert client.endpoint == "https://api.sandbase.ai/v1/chat/completions"


def test_agent_client_uses_ordered_sandbase_key_list(monkeypatch):
    import thoth.layer1.envfile as envfile
    from thoth.layer3.agent_client import SandbaseClient

    monkeypatch.setattr(envfile, "load_env_file", lambda: {})
    monkeypatch.delenv("SANDBASE_API_KEY", raising=False)
    monkeypatch.setenv("SANDBASE_API_KEYS", "first-key, second-key")

    client = SandbaseClient(transport=lambda payload: {})
    assert getattr(client, "api_keys", None) == ["first-key", "second-key"]
    assert client.api_key == "first-key"
    assert client.available() is True


def test_agent_client_accepts_comma_separated_single_key_var(monkeypatch):
    import thoth.layer1.envfile as envfile
    from thoth.layer3.agent_client import SandbaseClient

    monkeypatch.setattr(envfile, "load_env_file", lambda: {})
    monkeypatch.delenv("SANDBASE_API_KEYS", raising=False)
    monkeypatch.setenv("SANDBASE_API_KEY", "first-key,second-key")

    client = SandbaseClient(transport=lambda payload: {})
    assert getattr(client, "api_keys", None) == ["first-key", "second-key"]


def test_agent_client_falls_back_to_next_sandbase_key(monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request
    import thoth.layer1.envfile as envfile
    from thoth.layer3.agent_client import SandbaseClient

    monkeypatch.setattr(envfile, "load_env_file", lambda: {})
    monkeypatch.delenv("SANDBASE_API_KEY", raising=False)
    monkeypatch.setenv("SANDBASE_API_KEYS", "first-key,second-key")
    monkeypatch.delenv("THOTH_AGENT_MODEL", raising=False)
    monkeypatch.delenv("THOTH_AGENT_URL", raising=False)
    monkeypatch.delenv("THOTH_SANDBASE_URL", raising=False)

    seen = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()

    def fake_urlopen(req, timeout=None):
        auth = req.get_header("Authorization")
        seen.append(auth)
        if auth == "Bearer first-key":
            raise urllib.error.HTTPError(
                req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error":"bad key"}'))
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = SandbaseClient()
    msg = client.chat([{"role": "user", "content": "hi"}])
    assert msg["content"] == "ok"
    assert seen == ["Bearer first-key", "Bearer second-key"]
