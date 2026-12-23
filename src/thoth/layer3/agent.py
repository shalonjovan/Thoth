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
import math
import re
import time

from sqlalchemy.orm import Session

from thoth.layer1.catalogue import catalogue as catalogue_fn, category_hierarchy
from thoth.layer3.agent_client import AgentUnavailable, SandbaseClient
from thoth.layer3.query_normalize import (
    MONTH_NAMES, NUMBER_TOKEN_RE, normalize_question, parse_number,
)
from thoth.layer3.understanding import ParsedQuery, parse_question
from thoth.layer3.validation import validate_claims

ALLOWED_INTENTS = {"LOOKUP", "COMPARISON", "TREND", "EXPLANATION", "CAUSAL_ANALYSIS",
                   "PREDICTION", "METHODOLOGY", "DATA_QUALITY", "AVAILABILITY", "HIERARCHY"}
ALLOWED_ANALYSES = {
    "core_inflation", "top_n_ranking", "benchmark_exceedance", "sector_spread",
    "monthly_listing", "leaf_item_threshold", "distinct_subclass_counts",
    "trend_external_context", "quarterly_comparison_imputation",
}
ALLOWED_LEVEL_FILTERS = {"aggregate", "division", "group", "class", "sub_class", "item"}
_PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")
_RELATIVE_RE = re.compile(
    r"^(?:latest:[1-9]\d{0,2}|month:(?:1[0-2]|[1-9])|"
    r"months:(?:1[0-2]|[1-9])-(?:1[0-2]|[1-9])|"
    r"quarter:[1-4](?:-[1-4])?|ytd|prev-year)$")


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


_MONTH_LOWER = [m.lower() for m in MONTH_NAMES]


def _period_mentioned(sv: str, ql: str, nq: str, context: dict | None) -> bool:
    """True only when the normalized question/context actually mentions that
    exact year-month, not merely the same year (prevents silently swapping in
    an unmentioned month)."""
    if sv in ql or sv in nq:
        return True
    ctx = context or {}
    for key in ("period_code", "period_start", "period_end"):
        if ctx.get(key) == sv:
            return True
    year, _, month_s = sv.partition("-")
    try:
        month = int(month_s)
    except ValueError:
        return False
    if not (1 <= month <= 12) or not re.search(rf"\b{re.escape(year)}\b", nq):
        return False
    return bool(re.search(rf"\b{_MONTH_LOWER[month - 1]}\b", nq))


def _relative_mentioned(sv: str, nq: str) -> bool:
    kind, _, arg = sv.partition(":")
    if kind in ("month", "months"):
        try:
            nums = [int(x) for x in arg.split("-")]
        except ValueError:
            return False
        if not nums or any(not (1 <= n <= 12) for n in nums):
            return False
        return all(re.search(rf"\b{_MONTH_LOWER[n - 1]}\b", nq) for n in nums)
    if kind == "quarter":
        return bool(re.search(r"\bq[1-4]\b|\b(?:first|1st|second|2nd|third|3rd|fourth|4th)\s+quarters?\b", nq))
    if kind == "latest":
        return bool(re.search(
            rf"\b(?:last|past|previous|preceding|recent)\s+(?:a\s+)?"
            rf"(?:{NUMBER_TOKEN_RE})(?:\s+of)?\s+months?\b", nq)
            or re.search(r"\b(?:last|past|previous|recent)\s+months?\b", nq))
    if kind == "ytd":
        return bool(re.search(r"\b(?:ytd|year[\s-]*to[\s-]*date)\b", nq))
    if kind == "prev-year":
        return bool(re.search(r"\b(?:last|previous|prior)\s+year\b", nq))
    return False


class UnderstandAgent:
    name = "understand"

    def __init__(self, client):
        self.client = client

    def parse(self, session: Session, question: str, context: dict | None) -> tuple[ParsedQuery, dict]:
        deterministic = parse_question(question, context)
        cat = catalogue_fn(session)
        geos = sorted({g for c in cat for g in (c.get("geographies") or [])})
        geo_set = set(geos)
        geo_names = {g.replace("_", " ").title().lower(): g for g in geos}
        geo_names.setdefault("all india", "ALL_INDIA")
        indicators = sorted({i for c in cat for i in (c.get("indicators") or [])})
        ind_set = set(indicators)
        hierarchy = category_hierarchy(session)
        code_to_name = {n["code"]: n["name"] for n in hierarchy if n.get("code")}
        name_to_code = {str(n["name"]).strip().lower(): n["code"]
                        for n in hierarchy if n.get("code") and n.get("name")}
        cat_summary = "; ".join(f"{code}={name}"
                                for code, name in sorted(code_to_name.items()))
        system = (
            "You are the query-understanding agent of a statistical intelligence system. "
            "Parse the user's question into structured JSON ONLY (no prose). Fields: "
            "intent (one of LOOKUP, COMPARISON, TREND, EXPLANATION, CAUSAL_ANALYSIS, "
            "PREDICTION, METHODOLOGY, DATA_QUALITY, AVAILABILITY, HIERARCHY), "
            "analysis (one of " + ", ".join(sorted(ALLOWED_ANALYSES)) + " or null), "
            "geography_code (one of the catalogue geographies or ALL_INDIA), "
            "geography_codes (list of catalogue geography codes), "
            "comparison_geography (catalogue geography code or null), "
            "sector (Rural|Urban|Combined), period_code (YYYY-MM or null), "
            "period_start, period_end (YYYY-MM or null), "
            "relative_period (latest:N|month:M|months:A-B|quarter:N|quarter:A-B|ytd|prev-year or null), "
            "measurement (INDEX|YOY_INFLATION|MOM_CHANGE or null), "
            "indicator (one of the catalogue indicators or null), "
            "category_code, category_name, category_codes (loaded hierarchy code/name/list), "
            "top_n (integer or null), threshold (number or null), "
            "level_filter (one of aggregate, division, group, class, sub_class, item or null), "
            "wants_absolute_price (bool: true only if the user asks for a price in "
            "rupees/currency, not a percentage change), "
            "clarification_needed (list of concise clarification questions; empty if unambiguous). "
            f"Catalogue geographies: {geos}. Catalogue indicators: {indicators}. "
            f"Loaded hierarchy categories: {cat_summary}. "
            "Use only periods/geographies/categories/analyses actually mentioned or clearly "
            "supported by the question.")
        msg = self.client.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ])
        data = _extract_json(msg.get("content") or "")
        if data is None:
            raise AgentUnavailable("understand: response was not JSON")
        merged = deterministic.model_copy(deep=True)
        notes: list[str] = []
        ql = question.lower()
        nq = normalize_question(question).lower()

        def resolve_geo(token) -> str | None:
            if token is None:
                return None
            s = str(token).strip()
            if not s:
                return None
            if s in geo_set:
                return s
            if s.upper() in geo_set:
                return s.upper()
            return geo_names.get(s.lower())

        def geo_display(code: str) -> str:
            return "All India" if code == "ALL_INDIA" else code.replace("_", " ").title()

        def resolve_category(token) -> str | None:
            if token is None:
                return None
            s = str(token).strip()
            if not s:
                return None
            if s in code_to_name:
                return s
            if s.upper() in code_to_name:
                return s.upper()
            return name_to_code.get(s.lower())

        intent = str(data.get("intent") or "").upper()
        if intent in ALLOWED_INTENTS:
            merged.intent = intent
        elif data.get("intent") not in (None, ""):
            notes.append(f"intent {data.get('intent')} rejected (unsupported)")

        # analysis routing (validated whitelist; deterministic analysis ownership
        # is enforced at the end of parse)
        analysis_val = data.get("analysis")
        if analysis_val not in (None, ""):
            av = str(analysis_val).strip()
            if av in ALLOWED_ANALYSES:
                merged.analysis = av
            else:
                notes.append(f"analysis {analysis_val} rejected (not supported)")

        # geographies (single, comparison, and multi-geography lists)
        geo_accepted = None
        geo_val = data.get("geography_code")
        if geo_val not in (None, ""):
            code = resolve_geo(geo_val)
            if code:
                merged.geography_code = code
                merged.geography_name = geo_display(code)
                geo_accepted = code
            else:
                notes.append(f"geography_code {geo_val} rejected (not in catalogue)")
        raw_geos = data.get("geography_codes")
        if isinstance(raw_geos, list):
            valid_geos: list[str] = []
            for item in raw_geos:
                code = resolve_geo(item)
                if code:
                    if code not in valid_geos:
                        valid_geos.append(code)
                else:
                    notes.append(f"geography_codes entry {item} rejected (not in catalogue)")
            if valid_geos:
                if geo_accepted:
                    if geo_accepted not in valid_geos:
                        valid_geos.insert(0, geo_accepted)
                    merged.geography_codes = valid_geos
                else:
                    merged.geography_code = valid_geos[0]
                    merged.geography_name = geo_display(valid_geos[0])
                    merged.geography_codes = valid_geos
        elif raw_geos not in (None, "", []):
            notes.append(f"geography_codes {raw_geos} rejected (must be a list)")
        comp_val = data.get("comparison_geography")
        if comp_val not in (None, ""):
            code = resolve_geo(comp_val)
            if code and code != merged.geography_code:
                merged.comparison_geography = code
            elif code == merged.geography_code:
                notes.append(f"comparison_geography {comp_val} rejected (same as geography)")
            else:
                notes.append(f"comparison_geography {comp_val} rejected (not in catalogue)")
        if deterministic.geography_code != "ALL_INDIA" \
                and merged.geography_code != deterministic.geography_code:
            attempted = merged.geography_code
            notes.append(f"geography_code {attempted} rejected "
                         f"(overrides parsed geography {deterministic.geography_code})")
            merged.geography_code = deterministic.geography_code
            merged.geography_name = deterministic.geography_name
            merged.geography_codes = list(deterministic.geography_codes)

        # categories (codes, names, multi-category lists) against loaded hierarchy
        cat_accepted = None
        cat_val = data.get("category_code")
        if cat_val not in (None, ""):
            code = resolve_category(cat_val)
            if code:
                merged.category_code = code
                merged.category_name = code_to_name.get(code, merged.category_name)
                cat_accepted = code
            else:
                notes.append(f"category_code {cat_val} rejected (not in loaded hierarchy)")
        name_val = data.get("category_name")
        if name_val not in (None, ""):
            code = resolve_category(name_val)
            if code:
                if cat_accepted and code != cat_accepted:
                    notes.append(f"category_name {name_val} rejected "
                                 f"(does not match category_code {cat_accepted})")
                elif not cat_accepted:
                    merged.category_code = code
                    merged.category_name = code_to_name.get(code, str(name_val))
                    cat_accepted = code
                else:
                    merged.category_name = code_to_name.get(code, merged.category_name)
            else:
                notes.append(f"category_name {name_val} rejected (not in loaded hierarchy)")
        raw_cats = data.get("category_codes")
        if isinstance(raw_cats, list):
            valid_cats: list[str] = []
            for item in raw_cats:
                code = resolve_category(item)
                if code:
                    if code not in valid_cats:
                        valid_cats.append(code)
                else:
                    notes.append(f"category_codes entry {item} rejected "
                                 "(not in loaded hierarchy)")
            if valid_cats:
                if cat_accepted:
                    if cat_accepted not in valid_cats:
                        valid_cats.insert(0, cat_accepted)
                    merged.category_codes = valid_cats
                else:
                    merged.category_codes = valid_cats
                    merged.category_code = valid_cats[0]
                    merged.category_name = code_to_name.get(valid_cats[0], merged.category_name)
                    cat_accepted = valid_cats[0]
        elif raw_cats not in (None, "", []):
            notes.append(f"category_codes {raw_cats} rejected (must be a list)")
        if cat_accepted and not isinstance(raw_cats, list):
            if not merged.category_codes or cat_accepted not in merged.category_codes:
                merged.category_codes = [cat_accepted] + [
                    c for c in merged.category_codes if c != cat_accepted]
        # A confidently parsed category (non-default) is owned by the
        # deterministic parser: the LLM may agree but may not silently swap in
        # a different/narrower series the question did not establish.
        if deterministic.category_code not in (None, "GEN") \
                and merged.category_code != deterministic.category_code:
            attempted = merged.category_code
            notes.append(f"category_code {attempted} rejected "
                         f"(overrides parsed category {deterministic.category_code})")
            merged.category_code = deterministic.category_code
            merged.category_name = deterministic.category_name
            merged.category_codes = list(deterministic.category_codes)

        # query parameters
        top_val = data.get("top_n")
        if top_val not in (None, ""):
            n = None
            if not isinstance(top_val, bool):
                if isinstance(top_val, int):
                    n = top_val
                elif isinstance(top_val, float) and top_val.is_integer():
                    n = int(top_val)
                elif isinstance(top_val, str) and re.fullmatch(r"\d+", top_val.strip()):
                    n = int(top_val.strip())
            if n is not None and 1 <= n <= 100:
                merged.top_n = n
            else:
                notes.append(f"top_n {top_val} rejected (must be an integer 1..100)")
        threshold_val = data.get("threshold")
        if threshold_val not in (None, ""):
            tval = None
            if isinstance(threshold_val, (int, float)) and not isinstance(threshold_val, bool):
                tval = float(threshold_val)
            elif isinstance(threshold_val, str):
                tval = parse_number(threshold_val)
            if tval is not None and math.isfinite(tval):
                merged.threshold = float(tval)
            else:
                notes.append(f"threshold {threshold_val} rejected (must be numeric)")
        level_val = data.get("level_filter")
        if level_val not in (None, ""):
            lv = str(level_val).strip().lower()
            if lv in ALLOWED_LEVEL_FILTERS:
                merged.level_filter = lv
            else:
                notes.append(f"level_filter {level_val} rejected (unsupported level)")

        # periods (validated against the normalized question/context mention)
        for field in ("period_code", "period_start", "period_end"):
            v = data.get(field)
            if v in (None, ""):
                continue
            sv = str(v)
            if not _PERIOD_RE.match(sv):
                notes.append(f"{field} {v} rejected (not YYYY-MM)")
                continue
            if _period_mentioned(sv, ql, nq, context):
                setattr(merged, field, sv)
            else:
                notes.append(f"{field} {v} rejected (not mentioned in question)")
        rp_val = data.get("relative_period")
        if rp_val not in (None, ""):
            sv = str(rp_val).strip()
            if not _RELATIVE_RE.match(sv):
                notes.append(f"relative_period {rp_val} rejected (unsupported form)")
            elif deterministic.relative_period:
                if sv != deterministic.relative_period:
                    notes.append(f"relative_period {rp_val} rejected "
                                 "(differs from parsed relative period)")
                else:
                    merged.relative_period = sv
            elif deterministic.period_start or deterministic.period_end:
                notes.append(f"relative_period {rp_val} rejected "
                             "(explicit period present)")
            elif _relative_mentioned(sv, nq):
                merged.relative_period = sv
            else:
                notes.append(f"relative_period {rp_val} rejected "
                             "(not mentioned in question)")

        # measurement / indicator (catalogue-validated and kept consistent)
        meas_raw = data.get("measurement")
        meas = str(meas_raw).strip().upper() if meas_raw not in (None, "") else None
        meas_provided = meas in ("INDEX", "YOY_INFLATION", "MOM_CHANGE")
        if meas_provided:
            merged.measurement = meas
            merged.indicator = {"INDEX": "CPI_INDEX", "YOY_INFLATION": "CPI_INFLATION_YOY",
                                "MOM_CHANGE": "CPI_INDEX"}.get(meas, merged.indicator)
        elif meas_raw not in (None, ""):
            notes.append(f"measurement {meas_raw} rejected (unsupported)")
        ind_val = data.get("indicator")
        if ind_val not in (None, ""):
            iv = str(ind_val).strip()
            if iv not in ind_set and iv.upper() in ind_set:
                iv = iv.upper()
            if iv in ind_set:
                if meas_provided and merged.indicator != iv:
                    notes.append(f"indicator {ind_val} rejected "
                                 f"(does not match measurement {meas})")
                else:
                    merged.indicator = iv
                    if not meas_provided:
                        merged.measurement = {"CPI_INFLATION_YOY": "YOY_INFLATION",
                                              "CPI_INDEX": "INDEX"}.get(iv, merged.measurement)
            else:
                notes.append(f"indicator {ind_val} rejected (not in catalogue)")
        if isinstance(data.get("wants_absolute_price"), bool) and re.search(r"\bprice", ql):
            merged.wants_absolute_price = data["wants_absolute_price"]
        sector_val = data.get("sector")
        if sector_val not in (None, ""):
            sector_map = {"rural": "Rural", "urban": "Urban", "combined": "Combined"}
            sec = sector_map.get(str(sector_val).strip().lower())
            if sec:
                merged.sector = sec
            else:
                notes.append(f"sector {sector_val} rejected (must be Rural|Urban|Combined)")
        if not deterministic.analysis and merged.analysis == "leaf_item_threshold" \
                and merged.threshold is None:
            notes.append("analysis leaf_item_threshold rejected (threshold required)")
            merged.analysis = deterministic.analysis
        clar_val = data.get("clarification_needed")
        if clar_val is None:
            clar_val = data.get("ambiguities")
        if clar_val not in (None, ""):
            if not isinstance(clar_val, list):
                notes.append(f"clarification_needed {clar_val} rejected (must be a list)")
            else:
                extra: list[str] = []
                for item in clar_val:
                    if isinstance(item, str) and item.strip():
                        s = item.strip()[:300]
                        if s not in extra and s not in merged.ambiguities:
                            extra.append(s)
                    else:
                        notes.append("clarification_needed entry rejected (must be text)")
                merged.ambiguities = list(merged.ambiguities) + extra[:5]

        if deterministic.analysis:
            # The deterministic parser owns dedicated analysis routing and
            # field extraction. The LLM may cross-check but cannot replace
            # those fields (e.g. misclassifying core_inflation as AVAILABILITY).
            fields = ("intent", "analysis", "geography_code", "geography_name",
                      "geography_codes", "comparison_geography",
                      "period_code", "period_start", "period_end", "relative_period",
                      "measurement", "indicator", "wants_absolute_price", "sector",
                      "category_code", "category_name", "category_codes",
                      "top_n", "threshold", "level_filter", "ambiguities")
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
