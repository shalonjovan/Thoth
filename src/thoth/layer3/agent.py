"""Agent orchestration for Layer 3 (understand -> tools -> answer -> evaluate).

Two engines implement the same contract:
  - CustomAgentOrchestrator (this module, explicit step sequence)
  - LangGraphAgentOrchestrator (layer3/graph_agent.py, StateGraph)
make_orchestrator() selects LangGraph when importable unless
THOTH_AGENT_ENGINE=custom.

Architecture (handbook §20/§29 model boundary preserved):
  UnderstandAgent   LLM parses the question into a typed ParsedQuery
                    (Pydantic-validated + sanity-checked against the
                    catalogue and the question text; deterministic parser
                    is the fallback and the cross-check).
  [deterministic tools] planner / retrieval / statistics / graph reasoning
                    / claim validators — ALL numbers come from here.
  AnswerAgent       LLM rewrites the validated draft into plain language
                    using ONLY bundle numbers (re-validated afterwards).
  EvaluatorAgent    follow-up turn (reasoning_details preserved) judges
                    the rewrite; any failure reverts to the draft.

Every step degrades to the deterministic draft on failure.
"""
from __future__ import annotations

import json
import re
import time

from sqlalchemy.orm import Session

from thoth.layer1.catalogue import catalogue as catalogue_fn
from thoth.layer3.agent_client import AgentUnavailable, SandbaseClient
from thoth.layer3.understanding import ParsedQuery, parse_question
from thoth.layer3.validation import validate_claims

ALLOWED_INTENTS = {"LOOKUP", "COMPARISON", "TREND", "EXPLANATION", "CAUSAL_ANALYSIS",
                   "PREDICTION", "METHODOLOGY", "DATA_QUALITY", "AVAILABILITY", "HIERARCHY"}
_PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


class UnderstandAgent:
    name = "understand"

    def __init__(self, client):
        self.client = client

    def parse(self, session: Session, question: str, context: dict | None) -> tuple[ParsedQuery, dict]:
        deterministic = parse_question(question, context)
        cat = catalogue_fn(session)
        geos = sorted({g for c in cat for g in (c.get("geographies") or [])})
        indicators = sorted({i for c in cat for i in (c.get("indicators") or [])})
        system = (
            "You are the query-understanding agent of a statistical intelligence system. "
            "Parse the user's question into structured JSON ONLY (no prose). Fields: "
            "intent (one of LOOKUP, COMPARISON, TREND, EXPLANATION, CAUSAL_ANALYSIS, "
            "PREDICTION, METHODOLOGY, DATA_QUALITY, AVAILABILITY, HIERARCHY), "
            "geography_code (one of the catalogue geographies or ALL_INDIA), "
            "sector (Rural|Urban|Combined), period_code (YYYY-MM or null), "
            "period_start, period_end (YYYY-MM or null), measurement "
            "(INDEX|YOY_INFLATION|MOM_CHANGE or null), wants_absolute_price (bool: "
            "true only if the user asks for a price in rupees/currency, not a percentage change). "
            f"Catalogue geographies: {geos}. Catalogue indicators: {indicators}. "
            "Use only periods/geographies actually mentioned in the question.")
        msg = self.client.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ])
        data = _extract_json(msg.get("content") or "")
        if data is None:
            raise AgentUnavailable("understand: response was not JSON")
        merged = deterministic.model_copy(deep=True)
        notes = []
        ql = question.lower()
        intent = str(data.get("intent") or "").upper()
        if intent in ALLOWED_INTENTS:
            merged.intent = intent
        geo = str(data.get("geography_code") or "")
        if geo in geos:
            merged.geography_code = geo
            merged.geography_name = geo.replace("_", " ").title()
        elif geo and geo != deterministic.geography_code:
            notes.append(f"geography {geo} rejected (not in catalogue)")
        for field in ("period_code", "period_start", "period_end"):
            v = data.get(field)
            if v and _PERIOD_RE.match(str(v)):
                # sanity: the month/year must be derivable from the question or context
                if str(v)[:4] in ql or str(v) in ql or (context or {}).get("period_code") == v:
                    setattr(merged, field, str(v))
                else:
                    notes.append(f"{field} {v} rejected (not mentioned in question)")
        meas = data.get("measurement")
        if meas in ("INDEX", "YOY_INFLATION", "MOM_CHANGE"):
            merged.measurement = meas
            merged.indicator = {"INDEX": "CPI_INDEX", "YOY_INFLATION": "CPI_INFLATION_YOY",
                                "MOM_CHANGE": "CPI_INDEX"}.get(meas, merged.indicator)
        if isinstance(data.get("wants_absolute_price"), bool) and re.search(r"\bprice", ql):
            merged.wants_absolute_price = data["wants_absolute_price"]
        if str(data.get("sector") or "") in ("Rural", "Urban", "Combined"):
            merged.sector = data["sector"]
        if deterministic.analysis:
            # The deterministic parser owns dedicated analysis routing and
            # field extraction. The LLM may cross-check but cannot replace
            # those fields (e.g. misclassifying core_inflation as AVAILABILITY).
            fields = ("intent", "geography_code", "geography_name",
                      "period_code", "period_start", "period_end",
                      "measurement", "indicator", "wants_absolute_price", "sector")
            for field in fields:
                if getattr(merged, field) != getattr(deterministic, field):
                    notes.append(f"{field} override rejected (deterministic analysis "
                                 f"{deterministic.analysis})")
            merged = deterministic.model_copy(deep=True)
        return merged, {"source": "llm", "notes": notes}


class AnswerAgent:
    name = "answer"

    def __init__(self, client):
        self.client = client

    def rewrite(self, question: str, draft: dict) -> tuple[str, list[dict]]:
        bundle = draft.get("evidence_bundle") or {}
        slim = {
            "status": draft.get("status"),
            "observations": (bundle.get("observations") or [])[:30],
            "calculations": bundle.get("calculations"),
            "external_estimate": bundle.get("external_estimate"),
            "graph_evidence": [{"relation_type": e.get("relation_type"),
                                "evidence_status": e.get("evidence_status"),
                                "causal_claim_allowed": e.get("causal_claim_allowed")}
                               for e in (bundle.get("graph_evidence") or [])[:10]],
            "missing_datasets": bundle.get("missing_datasets"),
        }
        system = (
            "You are the answer-writing agent of a statistical intelligence system. "
            "Rewrite the draft answer in clear plain language for a lay reader. "
            "STRICT RULES: (1) Use ONLY numbers that appear in the evidence JSON or draft; "
            "never invent or alter a value. (2) Preserve every caveat: provisional/final "
            "status, 'not official data' for external estimates, 'cannot establish causation' "
            "where present. (3) Never upgrade association/prediction language to causation. "
            "(4) Keep units exactly (%, index points, mm, INR). (5) Output only the answer text.")
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"Question: {question}\nDraft answer:\n{draft.get('answer', '')}\nEvidence:\n{json.dumps(slim, default=str)[:6000]}"},
        ]
        msg = self.client.chat(messages)
        text = (msg.get("content") or "").strip()
        if not text:
            raise AgentUnavailable("answer agent returned empty text")
        return text, messages + [{"role": "assistant", "content": msg.get("content"),
                                  "reasoning_details": msg.get("reasoning_details")}]


class EvaluatorAgent:
    name = "evaluate"

    def __init__(self, client):
        self.client = client

    def evaluate(self, messages: list[dict], allowed_numbers: list[float] | None = None) -> dict:
        follow = messages + [{
            "role": "user",
            "content": (f"Evaluate your draft answer above against the evidence. "
                        f"Numbers allowed (from evidence/draft): {allowed_numbers or []}. "
                        "Return ONLY JSON: "
                        "{\"numbers_ok\": bool, \"causal_language_ok\": bool, "
                        "\"labels_preserved\": bool, \"overall_ok\": bool}. "
                        "numbers_ok=false if any number is not in the evidence; "
                        "causal_language_ok=false if causal wording exceeds the evidence status; "
                        "labels_preserved=false if provisional/not-official caveats were dropped."),
        }]
        msg = self.client.chat(follow)
        data = _extract_json(msg.get("content") or "")
        if data is None:
            raise AgentUnavailable("evaluator: response was not JSON")
        return {"numbers_ok": bool(data.get("numbers_ok")), "causal_language_ok": bool(data.get("causal_language_ok")),
                "labels_preserved": bool(data.get("labels_preserved")),
                "overall_ok": bool(data.get("overall_ok"))}


def _all_numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]


def _bundle_numbers(bundle: dict) -> list[float]:
    nums: list[float] = []
    for o in bundle.get("observations") or []:
        try:
            nums.append(float(o["value"]))
        except Exception:
            pass
    est = bundle.get("external_estimate") or {}
    for k in ("value", "credibility"):
        if isinstance(est.get(k), (int, float)):
            nums.append(float(est[k]))
    if est:
        nums.append(1.0)
    return nums


class CustomAgentOrchestrator:
    """Explicit multi-agent loop: understand -> deterministic tools ->
    answer -> evaluate. Every LLM step falls back to deterministic output."""

    def __init__(self, client=None):
        self.client = client or SandbaseClient()

    def ask(self, session: Session, question: str, context: dict | None = None) -> dict:
        from thoth.layer3.answer import _deterministic_ask
        context = dict(context or {})
        trace: list[dict] = []

        def _step(name, fn):
            t0 = time.time()
            try:
                out = fn()
                trace.append({"step": name, "ok": True, "ms": round((time.time() - t0) * 1000)})
                return out
            except Exception as e:
                trace.append({"step": name, "ok": False, "ms": round((time.time() - t0) * 1000),
                              "error": str(e)[:200]})
                return None

        # 1) understand
        parsed = _step("understand", lambda: UnderstandAgent(self.client).parse(session, question, context))
        parsed_override = parsed[0] if parsed else None
        if parsed:
            trace[-1]["detail"] = parsed[1]

        # 2) deterministic tools do all retrieval/calculation/validation
        t_tools = time.time()
        result = _deterministic_ask(session, question, context, parsed_override=parsed_override)
        bundle = result.get("evidence_bundle") or {}
        plan = result.get("plan") or {}
        trace.append({
            "step": "tools",
            "ok": result.get("status") != "ERROR",
            "ms": round((time.time() - t_tools) * 1000),
            "detail": {
                "status": result.get("status"),
                "primary_dataset": plan.get("primary_dataset"),
                "observations": len(bundle.get("observations") or []),
                "calculations": bundle.get("calculations") or [],
                "draft_answer": result.get("answer") or "",
            },
        })
        result.setdefault("evidence_bundle", {})["agent_trace"] = trace

        if result.get("status") not in ("ANSWERED", "ANSWERED_EXTERNAL"):
            return result

        # 3) answer agent rewrite (validated) + 4) evaluator agent follow-up
        rewritten = _step("answer", lambda: AnswerAgent(self.client).rewrite(question, result))
        if rewritten:
            text, messages = rewritten
            trace[-1]["detail"] = {"text": text, "chars": len(text)}
            bundle = result.get("evidence_bundle") or {}
            computed = _bundle_numbers(bundle)
            draft_numbers = _all_numbers(result.get("answer") or "")
            # validator checks rewrite numbers against evidence numbers + draft numbers
            import re as _re
            computed += [float(x) for x in _re.findall(r"-?\d+\.\d{2}", result.get("answer") or "")]
            vals = validate_claims(text, bundle.get("graph_evidence") or [], computed)
            issues = vals.get("issues") or []
            trace.append({"step": "answer_validation", "ok": bool(vals.get("valid")),
                          "detail": {"valid": bool(vals.get("valid")), "issues": issues}})
            if vals.get("valid"):
                verdict = _step("evaluate", lambda: EvaluatorAgent(self.client).evaluate(
                    messages, allowed_numbers=computed + draft_numbers))
                if verdict:
                    trace[-1]["detail"] = verdict
                    result.setdefault("evidence_bundle", {})["agent_evaluation"] = verdict
                if verdict and verdict.get("overall_ok"):
                    trace.append({"step": "accept", "ok": True,
                                  "detail": {"mode": "rewrite"}})
                    result = dict(result)
                    result["answer"] = text
                    result["evidence_bundle"] = {**bundle, "agent_trace": trace,
                                                  "agent_evaluation": verdict}
                    return result
                trace.append({"step": "evaluate_fallback", "ok": True,
                              "detail": "draft kept (evaluator rejected rewrite)"})
            else:
                trace.append({"step": "evaluate_fallback", "ok": True,
                              "detail": "draft kept (rewrite failed claim validation)"})
        result.setdefault("evidence_bundle", {})["agent_trace"] = trace
        return result


AgentOrchestrator = CustomAgentOrchestrator


def make_orchestrator(client=None, context: dict | None = None):
    """Engine selection: THOTH_AGENT_ENGINE env or context agent_engine
    ('langgraph' default when importable, else 'custom' fallback)."""
    import os
    engine = ((context or {}).get("agent_engine")
              or os.environ.get("THOTH_AGENT_ENGINE", "langgraph")).lower()
    if engine == "langgraph":
        try:
            from thoth.layer3.graph_agent import LangGraphAgentOrchestrator
            return LangGraphAgentOrchestrator(client=client)
        except Exception:
            pass  # langgraph unavailable -> custom engine (same contract)
    return CustomAgentOrchestrator(client=client)
