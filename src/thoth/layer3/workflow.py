"""Agent workflow visibility: topology, node outputs and path taken.

Two observability surfaces over stored answers:
  * Layer 3: the per-question agent workflow (LLM agents + deterministic
    tools/gates). ``build_question_workflow`` turns one recorded
    ``QuestionRun`` into per-node outputs and the path actually taken.
  * Layer 2: the latest semantic pipeline (ontology -> causal -> graph ->
    semantic validation), derived from stored graph/causal/ontology rows.

Everything here is read-only and observational: it never runs an agent,
never changes an answer and only copies explicitly selected safe fields
(never request context or internal clients) into the workflow payload.
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thoth.layer2.causal.models import CausalAnalysisRow
from thoth.layer2.graph.integrate import latest_version
from thoth.layer2.graph.models import KgEdge, KgNode
from thoth.layer2.ontology.models import OntologyArtifactRow

LAYER3_NODES = [
    {"id": "understand", "label": "Understand agent", "kind": "agent", "layer": "layer3",
     "role": "LLM parses the question into a typed query (deterministic parser cross-checks)",
     "llm": True},
    {"id": "tools", "label": "Deterministic tools", "kind": "tool", "layer": "layer3",
     "role": "Planner, retrieval, statistics and claim validation — every number originates here",
     "llm": False},
    {"id": "answer", "label": "Answer agent", "kind": "agent", "layer": "layer3",
     "role": "LLM rewrites the validated draft using only bundle numbers",
     "llm": True},
    {"id": "validate", "label": "Claim validation", "kind": "gate", "layer": "layer3",
     "role": "Checks rewrite numbers and labels against the evidence bundle",
     "llm": False},
    {"id": "evaluate", "label": "Evaluator agent", "kind": "agent", "layer": "layer3",
     "role": "LLM follow-up turn judges the rewrite; any failure reverts to the draft",
     "llm": True},
    {"id": "accept", "label": "Accept rewrite", "kind": "gate", "layer": "layer3",
     "role": "Returns the validated, accepted rewrite",
     "llm": False},
    {"id": "fallback", "label": "Deterministic draft", "kind": "fallback", "layer": "layer3",
     "role": "Keeps the deterministic draft when the agent path does not accept a rewrite",
     "llm": False},
]

LAYER3_EDGES = [
    {"source": "understand", "target": "tools", "label": "parsed query"},
    {"source": "tools", "target": "answer", "label": "answerable draft"},
    {"source": "tools", "target": "fallback", "label": "not answerable / no rewrite"},
    {"source": "answer", "target": "validate", "label": "rewrite text"},
    {"source": "answer", "target": "fallback", "label": "agent unavailable"},
    {"source": "validate", "target": "evaluate", "label": "claims valid"},
    {"source": "validate", "target": "fallback", "label": "claim mismatch"},
    {"source": "evaluate", "target": "accept", "label": "accepted"},
    {"source": "evaluate", "target": "fallback", "label": "rejected"},
]

LAYER2_NODES = [
    {"id": "ontology", "label": "Ontology builder", "kind": "component", "layer": "layer2",
     "role": "Component A: canonical ontology artifacts and physical mappings per dataset",
     "llm": False},
    {"id": "causal", "label": "Causal screening", "kind": "component", "layer": "layer2",
     "role": "Component B: catalogue-driven screening; association is kept separate from causation",
     "llm": False},
    {"id": "graph", "label": "Graph integration", "kind": "component", "layer": "layer2",
     "role": "Component C: integrates ontology + causal artifacts into a versioned unified graph",
     "llm": False},
    {"id": "semantic_validate", "label": "Semantic gates", "kind": "gate", "layer": "layer2",
     "role": "Checks ontology, causal compatibility and graph validity before publishing",
     "llm": False},
]

LAYER2_EDGES = [
    {"source": "ontology", "target": "causal", "label": "variable endpoints"},
    {"source": "causal", "target": "graph", "label": "causal artifacts"},
    {"source": "graph", "target": "semantic_validate", "label": "graph version"},
]

TOPOLOGY = {
    "layer3": {"nodes": LAYER3_NODES, "edges": LAYER3_EDGES},
    "layer2": {"nodes": LAYER2_NODES, "edges": LAYER2_EDGES},
}


def topology() -> dict:
    """Static Layer-3 and Layer-2 workflow graphs (deep copy)."""
    return copy.deepcopy(TOPOLOGY)


# ---------------------------------------------------------------------------
# Safe JSON helpers
# ---------------------------------------------------------------------------

def _safe(value: Any, depth: int = 0) -> Any:
    """JSON-safe copy of workflow output values; never exposes odd objects."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if depth > 8:
        return str(value)[:400]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:120]:
            out[str(k)] = _safe(v, depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_safe(v, depth + 1) for v in list(value)[:120]]
    try:
        return str(value)[:400]
    except Exception:
        return ""


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _duration(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def _node(node_id: str, *, ran: bool, status: str, duration_ms: int | None = None,
          summary: str = "", output: dict | None = None) -> dict:
    return {
        "id": node_id,
        "status": status if status in ("ok", "warn", "error", "skipped") else "skipped",
        "ran": bool(ran),
        "duration_ms": duration_ms if isinstance(duration_ms, int) else None,
        "summary": str(summary or ("Ran" if ran else "Skipped")),
        "output": _safe(output) if output else {},
    }


def _skipped(node_id: str, summary: str) -> dict:
    return _node(node_id, ran=False, status="skipped", summary=summary, output={})


def _trace_steps(record: dict) -> dict[str, dict]:
    bundle = _as_dict(record.get("evidence_bundle"))
    raw = bundle.get("agent_trace")
    if not isinstance(raw, list):
        raw = record.get("agent_trace")
    steps: dict[str, dict] = {}
    if isinstance(raw, list):
        for step in raw:
            if isinstance(step, dict) and step.get("step"):
                # Keep the latest native record if a step name repeats.
                steps[str(step["step"])] = step
    return steps


def _accepted(record: dict, steps: dict[str, dict], has_agent: bool) -> bool:
    if not has_agent:
        return False
    accept = steps.get("accept")
    if accept is not None:
        return accept.get("ok", True) is not False
    # Older records predate the explicit accept step: trust an accepted
    # evaluator verdict only when the whole path completed without fallback.
    if "evaluate" in steps and "answer_validation" in steps:
        evaluate = steps["evaluate"]
        verdict = _as_dict(evaluate.get("detail"))
        if not verdict:
            verdict = _as_dict(_as_dict(record.get("evidence_bundle")).get("agent_evaluation"))
        if (evaluate.get("ok", True) is not False
                and verdict.get("overall_ok") is True
                and "evaluate_fallback" not in steps
                and record.get("status") in ("ANSWERED", "ANSWERED_EXTERNAL")):
            return True
    return False


def _fallback_reason(record: dict, steps: dict[str, dict], validate_output: dict,
                     answer_output: dict, has_agent: bool) -> str:
    explicit = steps.get("fallback")
    if explicit is not None:
        detail = explicit.get("detail")
        if isinstance(detail, dict):
            reason = detail.get("reason") or detail.get("message")
            if reason:
                return str(reason)
        elif isinstance(detail, str) and detail:
            return detail
        if explicit.get("error"):
            return str(explicit["error"])
    eval_fb = steps.get("evaluate_fallback")
    if eval_fb is not None:
        detail = eval_fb.get("detail")
        if isinstance(detail, str) and detail:
            return detail
        if isinstance(detail, dict):
            reason = detail.get("reason") or detail.get("message")
            if reason:
                return str(reason)
        if eval_fb.get("error"):
            return str(eval_fb["error"])
    validation = steps.get("answer_validation")
    if validation is not None and validate_output.get("valid") is False:
        issues = validate_output.get("issues") or []
        return "claim validation rejected rewrite: " + "; ".join(map(str, issues))
    evaluate = steps.get("evaluate")
    if evaluate is not None and _as_dict(evaluate.get("detail")).get("overall_ok") is False:
        return "evaluator rejected rewrite"
    answer = steps.get("answer")
    if answer is not None and answer.get("ok") is False:
        err = answer.get("error") or answer_output.get("error") or "answer agent failed"
        return f"answer agent unavailable — draft kept ({err})"
    status = str(record.get("status") or "UNKNOWN")
    if status not in ("ANSWERED", "ANSWERED_EXTERNAL"):
        if status == "ERROR":
            return "pipeline error — no validated answer was produced"
        return f"status {status}: deterministic draft kept"
    if not has_agent:
        return "deterministic answer path — LLM agents skipped"
    return "deterministic draft kept"


def build_question_workflow(record: dict) -> dict:
    """Normalize one stored QuestionRun into per-node workflow outputs."""
    record = record if isinstance(record, dict) else {}
    parsed = _as_dict(record.get("parsed_query"))
    plan = _as_dict(record.get("plan"))
    bundle = _as_dict(record.get("evidence_bundle"))
    answer_text = str(record.get("answer") or "")
    status = str(record.get("status") or "UNKNOWN")
    steps = _trace_steps(record)
    has_agent = bool(steps)
    accepted = _accepted(record, steps, has_agent)

    nodes: dict[str, dict] = {}

    # -- understand ---------------------------------------------------------
    u_step = steps.get("understand")
    if u_step is None:
        nodes["understand"] = _skipped(
            "understand",
            "Skipped — deterministic-only run (question handled by deterministic parser)."
            if not has_agent else "Skipped — no understanding step recorded.")
    elif u_step.get("ok") is False:
        nodes["understand"] = _node(
            "understand", ran=True, status="error", duration_ms=_duration(u_step.get("ms")),
            summary="Understand agent failed — deterministic parser used as fallback.",
            output={"error": str(u_step.get("error") or "understand agent failed"),
                    "parsed_query": parsed, "source": "fallback", "notes": []})
    else:
        detail = _as_dict(u_step.get("detail"))
        notes = detail.get("notes")
        nodes["understand"] = _node(
            "understand", ran=True, status="ok", duration_ms=_duration(u_step.get("ms")),
            summary=f"Parsed {parsed.get('intent', 'question')} · geography "
                    f"{parsed.get('geography_code', 'unknown')}",
            output={"parsed_query": parsed,
                    "source": detail.get("source") or "unknown",
                    "notes": notes if isinstance(notes, list) else []})

    # -- deterministic tools (always the source of values) ------------------
    t_step = steps.get("tools")
    t_detail = _as_dict(t_step.get("detail")) if t_step else {}
    tools_status_label = t_detail.get("status") if t_detail.get("status") is not None else status
    observations = t_detail.get("observations")
    if observations is None:
        observations = len(bundle.get("observations") or [])
    calculations = t_detail.get("calculations")
    if calculations is None:
        calculations = bundle.get("calculations") or []
    draft_answer = t_detail.get("draft_answer")
    if draft_answer is None:
        draft_answer = answer_text
    primary_dataset = (t_detail.get("primary_dataset")
                       if t_detail.get("primary_dataset") is not None
                       else plan.get("primary_dataset"))
    tools_output = {
        "status": tools_status_label,
        "primary_dataset": primary_dataset,
        "observations": observations,
        "calculations": calculations,
        "draft_answer": draft_answer,
        "claim_validation": _as_dict(bundle.get("claim_validation")),
    }
    if tools_status_label == "ERROR" or status == "ERROR":
        tools_node_status = "error"
        tools_summary = "Deterministic tools did not complete — pipeline error."
    elif tools_status_label in ("ANSWERED", "ANSWERED_EXTERNAL"):
        tools_node_status = "ok"
        tools_summary = (f"{tools_status_label} · {observations} observation"
                         f"{'' if observations == 1 else 's'} · {primary_dataset or 'no dataset'}")
    else:
        tools_node_status = "warn"
        tools_summary = f"{tools_status_label} · {primary_dataset or 'no dataset'}"
    nodes["tools"] = _node(
        "tools", ran=True, status=tools_node_status,
        duration_ms=_duration(t_step.get("ms")) if t_step else None,
        summary=tools_summary, output=tools_output)

    # -- answer rewrite -----------------------------------------------------
    a_step = steps.get("answer")
    answer_output: dict = {}
    if a_step is None:
        nodes["answer"] = _skipped("answer", "Skipped — no answer agent rewrite was produced.")
    elif a_step.get("ok") is False:
        answer_output = {"error": str(a_step.get("error") or "answer agent failed")}
        nodes["answer"] = _node(
            "answer", ran=True, status="error", duration_ms=_duration(a_step.get("ms")),
            summary="Answer agent unavailable — deterministic draft kept.",
            output=answer_output)
    else:
        detail = _as_dict(a_step.get("detail"))
        text = detail.get("text")
        if not isinstance(text, str) or not text:
            text = answer_text
        chars = detail.get("chars")
        if not isinstance(chars, int) or isinstance(chars, bool):
            chars = len(text)
        answer_output = {"text": text, "chars": chars}
        nodes["answer"] = _node(
            "answer", ran=True, status="ok", duration_ms=_duration(a_step.get("ms")),
            summary=f"Rewrote answer · {chars} chars", output=answer_output)

    # -- claim validation ---------------------------------------------------
    v_step = steps.get("answer_validation")
    validate_output: dict = {}
    if v_step is None:
        nodes["validate"] = _skipped(
            "validate",
            "Skipped — answer rewrite did not reach claim validation." if has_agent
            else "Skipped — deterministic-only run (claim validation ran inside deterministic tools).")
    else:
        detail = _as_dict(v_step.get("detail"))
        if "valid" in detail or "issues" in detail:
            valid = bool(detail.get("valid"))
            issues = detail.get("issues")
        else:
            cv = _as_dict(bundle.get("claim_validation"))
            valid = bool(cv.get("valid", v_step.get("ok", False)))
            issues = cv.get("issues")
        validate_output = {"valid": valid, "issues": _safe(issues if isinstance(issues, list) else [])}
        if v_step.get("error"):
            v_status = "error"
            v_summary = "Claim validation error."
        elif valid:
            v_status = "ok"
            v_summary = "Claim and number validation passed."
        else:
            v_status = "warn"
            v_summary = ("Claim validation rejected rewrite: "
                         + "; ".join(map(str, validate_output["issues"])))
        nodes["validate"] = _node(
            "validate", ran=True, status=v_status, duration_ms=_duration(v_step.get("ms")),
            summary=v_summary, output=validate_output)

    # -- evaluator ----------------------------------------------------------
    e_step = steps.get("evaluate")
    evaluate_output: dict = {}
    if e_step is None:
        nodes["evaluate"] = _skipped(
            "evaluate",
            "Skipped — evaluator was not called (rewrite did not pass claim validation)."
            if v_step is not None else "Skipped — no rewrite reached the evaluator.")
    elif e_step.get("ok") is False:
        evaluate_output = {"error": str(e_step.get("error") or "evaluator agent failed")}
        nodes["evaluate"] = _node(
            "evaluate", ran=True, status="error", duration_ms=_duration(e_step.get("ms")),
            summary="Evaluator agent failed — deterministic draft kept.", output=evaluate_output)
    else:
        detail = _as_dict(e_step.get("detail"))
        if not detail:
            detail = _as_dict(bundle.get("agent_evaluation"))
        evaluate_output = detail
        if detail.get("overall_ok") is True:
            e_status, e_summary = "ok", "Evaluator accepted rewritten answer."
        else:
            e_status, e_summary = "warn", "Evaluator rejected rewritten answer."
        nodes["evaluate"] = _node(
            "evaluate", ran=True, status=e_status, duration_ms=_duration(e_step.get("ms")),
            summary=e_summary, output=evaluate_output)

    # -- accept / fallback --------------------------------------------------
    acc_step = steps.get("accept") if has_agent else None
    if accepted:
        acc_detail = _as_dict(acc_step.get("detail")) if acc_step else {}
        nodes["accept"] = _node(
            "accept", ran=True, status="ok",
            duration_ms=_duration(acc_step.get("ms")) if acc_step else None,
            summary=f"Accepted rewrite · {len(answer_text)} chars",
            output={"mode": acc_detail.get("mode") or "rewrite", "final_answer": answer_text})
        nodes["fallback"] = _skipped(
            "fallback", "Not needed — rewritten answer was accepted.")
    else:
        if acc_step is not None and acc_step.get("ok") is False:
            nodes["accept"] = _node(
                "accept", ran=True, status="error", duration_ms=_duration(acc_step.get("ms")),
                summary="Accept step failed — deterministic draft kept.",
                output={"error": str(acc_step.get("error") or "accept failed")})
        else:
            nodes["accept"] = _skipped(
                "accept", "Skipped — no accepted rewrite; deterministic draft kept.")
        reason = _fallback_reason(record, steps, validate_output, answer_output, has_agent)
        if status == "ERROR":
            fb_status = "error"
        elif not has_agent and status in ("ANSWERED", "ANSWERED_EXTERNAL"):
            fb_status = "ok"
        else:
            fb_status = "warn"
        fallback_output = {
            "reason": reason,
            "final_answer": answer_text,
            "draft_kept": bool(answer_text),
        }
        nodes["fallback"] = _node(
            "fallback", ran=True, status=fb_status, summary=reason,
            output=fallback_output)

    # -- path & edges actually taken ---------------------------------------
    if not has_agent:
        path = ["tools", "fallback"]
    else:
        path = []
        if "understand" in steps:
            path.append("understand")
        path.append("tools")
        if "answer" in steps:
            path.append("answer")
        if "answer_validation" in steps:
            path.append("validate")
        if "evaluate" in steps:
            path.append("evaluate")
        path.append("accept" if accepted else "fallback")

    ordered_nodes = {node["id"]: nodes[node["id"]] for node in LAYER3_NODES}
    return {
        "run_id": record.get("run_id") or record.get("question_id"),
        "question": record.get("question") or "",
        "status": status,
        "engine": record.get("engine") or ("agent" if has_agent else "deterministic"),
        "created_at": record.get("created_at"),
        "duration_ms": int(record.get("duration_ms") or 0),
        "answer": answer_text,
        "path": path,
        "edges_taken": [[path[i], path[i + 1]] for i in range(len(path) - 1)],
        "nodes": ordered_nodes,
    }


# ---------------------------------------------------------------------------
# Layer-2 semantic pipeline (latest stored state)
# ---------------------------------------------------------------------------

def _semantic_skipped(reason: str) -> dict:
    nodes = {n["id"]: _skipped(n["id"], reason) for n in LAYER2_NODES}
    return {"status": "not_run", "graph_version": None,
            "path": [], "edges_taken": [], "nodes": nodes}


def build_semantic_workflow(session: Session) -> dict:
    """Latest stored Layer-2 semantic pipeline: ontology -> causal -> graph -> gates."""
    try:
        kv = latest_version(session)
        if kv is None:
            return _semantic_skipped("Not run — no knowledge graph has been built yet.")
        validation = _as_dict(kv.validation)

        # --- ontology artifacts that contributed to this graph -------------
        all_ont = session.scalars(
            select(OntologyArtifactRow).order_by(OntologyArtifactRow.created_at.desc())
        ).all()
        wanted_versions = [v for v in (validation.get("ontology_versions") or []) if v]
        if wanted_versions:
            ont_rows = [r for r in all_ont if r.version in set(wanted_versions)]
            # preserve deterministic ordering by version for display
            ont_rows.sort(key=lambda r: (r.dataset_code or "", r.version or ""))
        else:
            # legacy graph without version list: keep latest row per dataset
            seen_ds: set[str] = set()
            ont_rows = []
            for r in all_ont:
                if r.dataset_code in seen_ds:
                    continue
                seen_ds.add(r.dataset_code)
                ont_rows.append(r)
        ont_payloads = [_as_dict(r.payload) for r in ont_rows]
        onto_valid = bool(ont_rows) and all(
            bool(_as_dict(p.get("validation")).get("valid")) for p in ont_payloads)
        onto_output = {
            "artifacts": len(ont_rows),
            "datasets": sorted({r.dataset_code for r in ont_rows if r.dataset_code}),
            "versions": [r.version for r in ont_rows],
            "engines": sorted({str(_as_dict(p.get("provenance")).get("engine"))
                               for p in ont_payloads
                               if _as_dict(p.get("provenance")).get("engine")}),
            "concepts": sum(len(p.get("concepts") or []) for p in ont_payloads),
            "mappings": sum(len(p.get("mappings") or []) for p in ont_payloads),
            "relations": sum(len(p.get("relations") or []) for p in ont_payloads),
            "validation_valid": onto_valid,
        }
        if ont_rows:
            ontology_node = _node(
                "ontology", ran=True, status="ok" if onto_valid else "warn",
                summary=(f"{len(ont_rows)} artifact{'' if len(ont_rows) == 1 else 's'} · "
                         f"{len(onto_output['datasets'])} dataset"
                         f"{'' if len(onto_output['datasets']) == 1 else 's'} · "
                         f"{'valid' if onto_valid else 'validation issues'}"),
                output=onto_output)
        else:
            ontology_node = _skipped(
                "ontology",
                "No ontology artifacts recorded for the current graph version.")

        # --- latest causal screening run -----------------------------------
        causal_row = session.scalars(
            select(CausalAnalysisRow).order_by(CausalAnalysisRow.created_at.desc())
        ).first()
        causal_payload = _as_dict(causal_row.payload) if causal_row else {}
        causal_artifacts = causal_payload.get("artifacts") or []
        causal_rejected = causal_payload.get("rejected") or []
        causal_diag = _as_dict(causal_payload.get("diagnostics"))
        causal_compatible = bool(causal_row and causal_diag.get("compatible"))
        if causal_row is not None:
            causal_output = {
                "run_id": causal_row.run_id,
                "version": causal_row.version,
                "artifacts": len(causal_artifacts),
                "rejected": len(causal_rejected),
                "compatible": causal_compatible,
                "n_series": causal_diag.get("n_series"),
                "periods": causal_diag.get("periods") or [],
            }
            causal_status = "ok" if causal_artifacts else "warn"
            causal_node = _node(
                "causal", ran=True, status=causal_status,
                summary=(f"{len(causal_artifacts)} artifacts · "
                         f"{len(causal_rejected)} rejected · "
                         f"series compatible: {'yes' if causal_compatible else 'no'}"),
                output=causal_output)
        else:
            causal_node = _skipped("causal", "No causal screening run recorded.")

        # --- graph integration (current latest version) --------------------
        g_nodes = validation.get("nodes")
        if not isinstance(g_nodes, int):
            g_nodes = session.scalar(select(func.count()).select_from(KgNode)
                                     .where(KgNode.graph_version == kv.version)) or 0
        g_edges = validation.get("edges")
        if not isinstance(g_edges, int):
            g_edges = session.scalar(select(func.count()).select_from(KgEdge)
                                     .where(KgEdge.graph_version == kv.version)) or 0
        graph_valid = bool(validation.get("valid"))
        graph_output = {
            "version": kv.version,
            "status": kv.status,
            "nodes": g_nodes,
            "edges": g_edges,
            "valid": graph_valid,
            "parent_version": kv.parent_version,
            "conflicts": len(validation.get("conflicts") or []),
            "unresolved_references": len(validation.get("unresolved_references") or []),
            "causal_artifacts": validation.get("causal_artifacts"),
        }
        graph_node = _node(
            "graph", ran=True,
            status="ok" if (graph_valid and kv.status == "published") else "warn",
            summary=(f"{kv.version} · {g_nodes} nodes · {g_edges} edges · {kv.status}"),
            output=graph_output)

        # --- semantic validation gates ------------------------------------
        gate_status = ("published" if (graph_valid and onto_valid
                                       and kv.status != "needs_review") else "needs_review")
        gates_output = {
            "graph_valid": graph_valid,
            "ontology_valid": onto_valid,
            "causal_compatible": causal_compatible,
            "status": gate_status,
        }
        failed = [k for k in ("graph_valid", "ontology_valid", "causal_compatible")
                  if not gates_output[k]]
        validate_node = _node(
            "semantic_validate", ran=True,
            status="ok" if gate_status == "published" else "warn",
            summary=("Published — all semantic gates passed." if gate_status == "published"
                     else "Needs review — failed gates: " + ", ".join(failed or [kv.status])),
            output=gates_output)

        path = ["ontology", "causal", "graph", "semantic_validate"]
        return {
            "status": gate_status,
            "graph_version": kv.version,
            "path": path,
            "edges_taken": [[path[i], path[i + 1]] for i in range(len(path) - 1)],
            "nodes": {
                "ontology": ontology_node,
                "causal": causal_node,
                "graph": graph_node,
                "semantic_validate": validate_node,
            },
        }
    except Exception as exc:  # observability must never break the page/API
        degraded = _semantic_skipped(f"Semantic workflow unavailable: {exc}")
        return degraded
