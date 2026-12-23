"""Question history contract: every ask is persisted with full replay data."""
from __future__ import annotations

import pytest

from thoth.canonical.store import session_factory
from thoth.layer1.cli import ingest_all
from thoth.layer3.answer import ask


@pytest.fixture(scope="module")
def session():
    factory = session_factory("sqlite://")
    s = factory()
    ingest_all(s, live=False)
    yield s
    s.close()


class _FakeClient:
    name = "fake"

    def chat(self, messages, **kw):
        system = messages[0].get("content", "") if messages else ""
        last = messages[-1].get("content", "") if messages else ""
        if "answer-writing agent" in system:
            return {"content": "Rewritten: 6.09% CPI inflation for All India in October 2026."}
        if "Evaluate your draft" in last:
            return {"content": '{"numbers_ok": true, "causal_language_ok": true, '
                               '"labels_preserved": true, "overall_ok": true}'}
        if "query-understanding agent" in system:
            import json
            return {"content": json.dumps({
                "intent": "LOOKUP", "geography_code": "ALL_INDIA", "sector": "Combined",
                "period_code": "2026-10", "period_start": "2026-10",
                "period_end": "2026-10", "measurement": "YOY_INFLATION",
                "wants_absolute_price": False,
            })}
        raise AssertionError(f"unexpected agent call: {system[:60]}")


def test_record_question_run_saves_answer_and_evidence(session):
    from thoth.layer3.history import get_question_run, record_question_run

    result = ask(session, "What was the CPI inflation for All India, Combined sector, in October 2026?")
    run_id = result["question_id"]
    saved = get_question_run(session, run_id)
    assert saved["question"] == ("What was the CPI inflation for All India, "
                                 "Combined sector, in October 2026?")
    assert saved["status"] == "ANSWERED"
    assert saved["answer"] == result["answer"]
    assert saved["parsed_query"] == result["parsed_query"]
    assert saved["plan"] == result["plan"]
    assert saved["evidence_bundle"] == result["evidence_bundle"]
    assert saved["layer_trace"] == result["layer_trace"]
    assert saved["engine"] == "deterministic"


def test_record_question_run_strips_internal_and_secret_context(session):
    from thoth.layer3.history import get_question_run, record_question_run

    class Client:
        pass

    rid = record_question_run(
        session, "q", {"agent": True, "_agent_client": Client(), "api_token": "x",
                       "password": "y", "safe": 1,
                       "nested": {"secret": "z", "ok": 2, "fn": lambda: 1}},
        {"status": "ABSTAIN", "answer": "no", "parsed_query": {}, "plan": {},
         "evidence_bundle": {}, "layer_trace": []},
    )
    saved = get_question_run(session, rid)
    assert saved["context"] == {"agent": True, "safe": 1, "nested": {"ok": 2}}
    assert saved["layer_trace"] == []
    assert saved["status"] == "ABSTAIN"


def test_record_question_run_returns_none_on_db_failure():
    from thoth.layer3.history import record_question_run

    class BadSession:
        rolled = False

        def add(self, obj):
            raise RuntimeError("disk full")

        def commit(self):
            raise AssertionError("commit must not run after add failure")

        def rollback(self):
            self.rolled = True

    bad = BadSession()
    assert record_question_run(bad, "q", {}, {"status": "ANSWERED", "answer": "x",
                                             "evidence_bundle": {}, "layer_trace": []}) is None
    assert bad.rolled is True


def test_list_and_get_question_runs_newest_first_and_paginates(session):
    from thoth.layer3.history import get_question_run, list_question_runs, record_question_run

    first = record_question_run(session, "first question", {}, {
        "status": "ANSWERED", "answer": "first answer",
        "parsed_query": {}, "plan": {}, "evidence_bundle": {}, "layer_trace": []})
    second = record_question_run(session, "second question", {}, {
        "status": "CLARIFY", "answer": "second answer",
        "parsed_query": {}, "plan": {}, "evidence_bundle": {}, "layer_trace": []})

    rows = list_question_runs(session, limit=50)
    ids = [r["run_id"] for r in rows]
    assert ids.index(second) < ids.index(first)
    row = next(r for r in rows if r["run_id"] == second)
    assert row["question"] == "second question"
    assert row["status"] == "CLARIFY"
    assert row["layer_count"] == 0
    assert row["has_agent_trace"] is False
    assert "evidence_bundle" not in row and "layer_trace" not in row
    assert row["answer_preview"].startswith("second answer")
    assert row["created_at"]

    page = list_question_runs(session, limit=1, offset=0)
    assert len(page) == 1 and page[0]["run_id"] == rows[0]["run_id"]
    page2 = list_question_runs(session, limit=1, offset=1)
    assert len(page2) == 1 and page2[0]["run_id"] == rows[1]["run_id"]
    assert get_question_run(session, "q-does-not-exist") is None
    assert get_question_run(session, second)["question_id"] == second


def test_ask_returns_question_id_and_records_agent_run(session):
    from thoth.layer3.history import get_question_run

    result = ask(session, "What was the CPI inflation for All India, Combined sector, in October 2026?",
                 {"agent": True, "_agent_client": _FakeClient(), "agent_engine": "custom"})
    assert result["question_id"].startswith("q-")
    saved = get_question_run(session, result["question_id"])
    assert saved["engine"] == "agent"
    assert saved["context"]["agent"] is True
    assert "_agent_client" not in saved["context"]
    assert saved["evidence_bundle"]["agent_trace"]


def test_ask_records_clarify_status(session):
    from thoth.layer3.history import get_question_run

    result = ask(session, "Tell me about the economy")
    assert result["status"] == "CLARIFY"
    saved = get_question_run(session, result["question_id"])
    assert saved["status"] == "CLARIFY"
    assert saved["layer_trace"]


def test_record_failure_never_breaks_answer(session, monkeypatch):
    import thoth.layer3.answer as answer_mod

    def boom(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(answer_mod, "record_question_run", boom)
    result = ask(session, "What was the CPI inflation for All India, Combined sector, in October 2026?")
    assert result["status"] == "ANSWERED"
    assert "6.09" in result["answer"]
    assert "question_id" not in result


def test_ask_records_error_when_pipeline_raises(session, monkeypatch):
    from thoth.layer3.history import list_question_runs

    monkeypatch.setattr("thoth.layer3.answer._ask_result",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("pipeline boom")))
    with pytest.raises(RuntimeError, match="pipeline boom"):
        ask(session, "explode this question")
    latest = list_question_runs(session, limit=1)[0]
    assert latest["question"] == "explode this question"
    assert latest["status"] == "ERROR"
