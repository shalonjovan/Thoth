"""LangGraph/LangChain implementation of the Layer-3 agent workflow.

Structure (StateGraph):
  START -> understand -> tools -> [answered?] --no--> fallback -> END
                                  |yes
                                  v
                               answer -> validate --invalid--> fallback
                                          |valid
                                          v
                                      evaluate --reject--> fallback
                                          |accept
                                          v
                                        accept -> END

- The LLM is exposed as a LangChain chat model (SandbaseChatModel
  wrapping the Sandbase DeepSeek client) — messages, reasoning_details
  memory and streaming-compatible interfaces follow LangChain conventions.
- Deterministic tools (planner/retrieval/statistics/validators) are graph
  nodes; ALL numbers originate there. The model only understands,
  rewrites and evaluates.
- LangSmith: when LANGCHAIN_TRACING_V2 / LANGSMITH_API_KEY is set, a
  LangChainTracer callback is attached and the run is traceable;
  without keys tracing is a no-op and behaviour is identical.
- No checkpointer: nodes close over a live DB session (not serializable
  state). Add a session factory + serde-friendly state to checkpoint.
"""
from __future__ import annotations

import os
import re
import time
from typing import Any, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.graph import END, START, StateGraph
from pydantic import PrivateAttr

from thoth.layer3.agent import (
    AnswerAgent, EvaluatorAgent, UnderstandAgent, _all_numbers, _bundle_numbers,
)
from thoth.layer3.validation import validate_claims


def _to_dict(m) -> dict:
    if isinstance(m, SystemMessage):
        return {"role": "system", "content": m.content}
    if isinstance(m, AIMessage):
        d = {"role": "assistant", "content": m.content}
        rd = (m.additional_kwargs or {}).get("reasoning_details")
        if rd:
            d["reasoning_details"] = rd
        return d
    return {"role": "user", "content": m.content}


def _to_lc(d: dict):
    role = d.get("role", "user")
    if role == "system":
        return SystemMessage(content=d.get("content", ""))
    if role == "assistant":
        kw = {}
        if d.get("reasoning_details"):
            kw["reasoning_details"] = d["reasoning_details"]
        return AIMessage(content=d.get("content") or "", additional_kwargs=kw)
    return HumanMessage(content=d.get("content", ""))


class SandbaseChatModel(BaseChatModel):
    """LangChain chat model backed by the Sandbase DeepSeek client."""
    _client: Any = PrivateAttr()

    def __init__(self, client, **kwargs):
        super().__init__(**kwargs)
        self._client = client

    @property
    def _llm_type(self) -> str:
        return "sandbase-deepseek"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        msg = self._client.chat([_to_dict(m) for m in messages])
        ai = AIMessage(content=msg.get("content") or "",
                       additional_kwargs={"reasoning_details": msg.get("reasoning_details")})
        return ChatResult(generations=[ChatGeneration(message=ai)])


# Backwards-compatible alias for callers importing the old class name.
OpenRouterChatModel = SandbaseChatModel


class _ModelAdapter:
    """Lets the existing Understand/Answer/Evaluator agents (which speak
    plain dict messages via client.chat) run unchanged on a LangChain model."""

    def __init__(self, model):
        self.model = model

    def chat(self, messages, **kw):
        res = self.model.invoke([_to_lc(m) for m in messages])
        return {"content": res.content,
                "reasoning_details": (res.additional_kwargs or {}).get("reasoning_details")}


class _State(TypedDict, total=False):
    question: str
    context: dict
    parsed_override: Any
    draft: dict
    rewrite: Any          # (text, messages) tuple
    validation: dict
    verdict: dict
    _computed: Any
    _allowed_numbers: Any
    trace: list
    final: dict


def _tracer_callbacks() -> list:
    enabled = os.environ.get("LANGCHAIN_TRACING_V2", "").lower() in ("true", "1") or bool(
        os.environ.get("LANGSMITH_API_KEY") or os.environ.get("LANGCHAIN_API_KEY"))
    if not enabled:
        return []
    try:
        from langchain_core.tracers import LangChainTracer
        return [LangChainTracer()]
    except Exception:
        return []


class LangGraphAgentOrchestrator:
    """StateGraph implementation of the same agent contract as
    agent.AgentOrchestrator (custom fallback engine)."""

    def __init__(self, client=None, session=None):
        from thoth.layer3.agent_client import SandbaseClient
        self.client = client or SandbaseClient()
        self.model = SandbaseChatModel(client=self.client)
        self.adapter = _ModelAdapter(self.model)
        self.session = session

    # -- nodes ----------------------------------------------------------
    def _n_understand(self, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        t0 = time.time()
        try:
            parsed, detail = UnderstandAgent(self.adapter).parse(
                self.session, state["question"], state.get("context"))
            trace.append({"step": "understand", "ok": True,
                          "ms": round((time.time() - t0) * 1000), "detail": detail})
            return {"parsed_override": parsed, "trace": trace}
        except Exception as e:
            trace.append({"step": "understand", "ok": False,
                          "ms": round((time.time() - t0) * 1000), "error": str(e)[:200]})
            return {"parsed_override": None, "trace": trace}

    def _n_tools(self, state: _State) -> dict:
        from thoth.layer3.answer import _deterministic_ask
        trace = list(state.get("trace") or [])
        t0 = time.time()
        draft = _deterministic_ask(self.session, state["question"], state.get("context"),
                                   parsed_override=state.get("parsed_override"))
        bundle = draft.get("evidence_bundle") or {}
        plan = draft.get("plan") or {}
        trace.append({
            "step": "tools",
            "ok": draft.get("status") != "ERROR",
            "ms": round((time.time() - t0) * 1000),
            "detail": {
                "status": draft.get("status"),
                "primary_dataset": plan.get("primary_dataset"),
                "observations": len(bundle.get("observations") or []),
                "calculations": bundle.get("calculations") or [],
                "draft_answer": draft.get("answer") or "",
            },
        })
        return {"draft": draft, "trace": trace}

    def _n_answer(self, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        t0 = time.time()
        try:
            text, messages = AnswerAgent(self.adapter).rewrite(state["question"], state["draft"])
            trace.append({"step": "answer", "ok": True, "ms": round((time.time() - t0) * 1000),
                          "detail": {"text": text, "chars": len(text)}})
            return {"rewrite": (text, messages), "trace": trace}
        except Exception as e:
            trace.append({"step": "answer", "ok": False,
                          "ms": round((time.time() - t0) * 1000), "error": str(e)[:200]})
            return {"rewrite": None, "trace": trace}

    def _n_validate(self, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        text, _messages = state["rewrite"]
        bundle = state["draft"].get("evidence_bundle") or {}
        computed = _bundle_numbers(bundle)
        computed += [float(x) for x in re.findall(r"-?\d+\.\d{2}", state["draft"].get("answer") or "")]
        vals = validate_claims(text, bundle.get("graph_evidence") or [], computed)
        allowed = computed + _all_numbers(state["draft"].get("answer") or "")
        issues = vals.get("issues") or []
        trace.append({"step": "answer_validation", "ok": bool(vals.get("valid")),
                      "detail": {"valid": bool(vals.get("valid")), "issues": issues}})
        return {"validation": vals, "trace": trace, "_computed": computed,
                "_allowed_numbers": allowed}

    def _n_evaluate(self, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        _text, messages = state["rewrite"]
        try:
            verdict = EvaluatorAgent(self.adapter).evaluate(
                messages, allowed_numbers=state.get("_allowed_numbers") or state.get("_computed"))
            trace.append({"step": "evaluate", "ok": True, "detail": verdict})
            return {"verdict": verdict, "trace": trace}
        except Exception as e:
            trace.append({"step": "evaluate", "ok": False, "error": str(e)[:200]})
            return {"verdict": None, "trace": trace}

    def _n_accept(self, state: _State) -> dict:
        draft = dict(state["draft"])
        text, _m = state["rewrite"]
        trace = list(state.get("trace") or [])
        trace.append({"step": "accept", "ok": True, "detail": {"mode": "rewrite"}})
        bundle = {**(draft.get("evidence_bundle") or {}), "agent_trace": trace,
                  "agent_evaluation": state.get("verdict")}
        return {"final": {**draft, "answer": text, "evidence_bundle": bundle}, "trace": trace}

    def _n_fallback(self, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        note = "draft kept"
        if state.get("verdict") is not None and not (state.get("verdict") or {}).get("overall_ok"):
            note = "draft kept (evaluator rejected rewrite)"
        elif state.get("validation") is not None and not (state.get("validation") or {}).get("valid"):
            note = "draft kept (rewrite failed claim validation)"
        elif state.get("rewrite") is None:
            note = "draft kept (answer agent unavailable)"
        trace.append({"step": "evaluate_fallback", "ok": True, "detail": note})
        draft = dict(state["draft"])
        bundle = {**(draft.get("evidence_bundle") or {}), "agent_trace": trace}
        if state.get("verdict"):
            bundle["agent_evaluation"] = state["verdict"]
        return {"final": {**draft, "evidence_bundle": bundle}, "trace": trace}

    # -- routing ----------------------------------------------------------
    @staticmethod
    def _route_after_tools(state: _State) -> str:
        return "answer" if (state.get("draft") or {}).get("status") in ("ANSWERED", "ANSWERED_EXTERNAL") else "fallback"

    @staticmethod
    def _route_after_answer(state: _State) -> str:
        return "validate" if state.get("rewrite") else "fallback"

    @staticmethod
    def _route_after_validate(state: _State) -> str:
        return "evaluate" if (state.get("validation") or {}).get("valid") else "fallback"

    @staticmethod
    def _route_after_evaluate(state: _State) -> str:
        return "accept" if (state.get("verdict") or {}).get("overall_ok") else "fallback"

    def build_graph(self):
        g = StateGraph(_State)
        g.add_node("understand", self._n_understand)
        g.add_node("tools", self._n_tools)
        g.add_node("answer", self._n_answer)
        g.add_node("validate", self._n_validate)
        g.add_node("evaluate", self._n_evaluate)
        g.add_node("accept", self._n_accept)
        g.add_node("fallback", self._n_fallback)
        g.add_edge(START, "understand")
        g.add_edge("understand", "tools")
        g.add_conditional_edges("tools", self._route_after_tools,
                                {"answer": "answer", "fallback": "fallback"})
        g.add_conditional_edges("answer", self._route_after_answer,
                                {"validate": "validate", "fallback": "fallback"})
        g.add_conditional_edges("validate", self._route_after_validate,
                                {"evaluate": "evaluate", "fallback": "fallback"})
        g.add_conditional_edges("evaluate", self._route_after_evaluate,
                                {"accept": "accept", "fallback": "fallback"})
        g.add_edge("accept", END)
        g.add_edge("fallback", END)
        return g.compile()

    def ask(self, session: Session, question: str, context: dict | None = None) -> dict:  # noqa: F821
        self.session = session
        graph = self.build_graph()
        callbacks = _tracer_callbacks()
        config = {"callbacks": callbacks, "run_name": "thoth-agent-ask"} if callbacks else {}
        out = graph.invoke({"question": question, "context": dict(context or {}),
                            "trace": []}, config=config or None)
        final = out.get("final")
        if final is None:  # defensive: deterministic draft always available
            from thoth.layer3.answer import _deterministic_ask
            final = _deterministic_ask(session, question, context)
            final.setdefault("evidence_bundle", {})["agent_trace"] = out.get("trace") or []
        return final
