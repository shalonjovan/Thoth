"""Per-question layer trace.

The trace is a side channel: it records what the answer pipeline did
(understanding -> plan -> semantic graph -> retrieval -> validation)
without changing any answer value or control-flow decision.

Events are deliberately small JSON-safe dicts. Anything that cannot be
serialised is coerced to a short string, and long values are truncated so
a trace can never make an answer response fail or balloon.
"""
from __future__ import annotations

from typing import Any

MAX_TEXT = 400
MAX_LIST = 40
MAX_DETAIL_DEPTH = 4


def _short(value: Any, depth: int = 0) -> Any:
    if depth > MAX_DETAIL_DEPTH:
        return "…"
    if isinstance(value, str):
        return value if len(value) <= MAX_TEXT else value[:MAX_TEXT - 1] + "…"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        items = list(value.items())[:MAX_LIST]
        return {str(k): _short(v, depth + 1) for k, v in items}
    if isinstance(value, (list, tuple, set)):
        items = list(value)[:MAX_LIST]
        return [_short(v, depth + 1) for v in items]
    try:
        return _short(str(value), depth + 1)
    except Exception:
        return "…"


class TraceRecorder:
    """Ordered trace events for one question. Never raises on add()."""

    LAYERS = ("layer3", "layer2", "layer1", "validation")

    def __init__(self) -> None:
        self.events: list[dict] = []

    def add(self, layer: str, step: str, title: str, *,
            status: str = "ok", detail: dict | None = None,
            refs: dict | None = None) -> dict | None:
        try:
            event = {
                "layer": layer if layer in self.LAYERS else "validation",
                "step": str(step)[:80],
                "title": str(title)[:160],
                "status": status if status in ("ok", "warn", "error", "info") else "info",
            }
            if detail:
                event["detail"] = _short(detail)
            if refs:
                event["refs"] = _short(refs)
            self.events.append(event)
            return event
        except Exception:
            return None


def attach(result: dict, recorder: "TraceRecorder | list | None") -> dict:
    """Attach the trace to a result without disturbing existing keys."""
    try:
        events = recorder.events if isinstance(recorder, TraceRecorder) else recorder
        result["layer_trace"] = events if isinstance(events, list) else []
    except Exception:
        result["layer_trace"] = []
    return result


def merge_agent_trace(result: dict) -> dict:
    """Merge ``evidence_bundle.agent_trace`` into the layer trace.

    Agent steps are Layer 3 activity. They are inserted before the terminal
    event when one exists, and duplicate step ids are skipped."""
    try:
        events = result.get("layer_trace")
        if not isinstance(events, list):
            events = []
            result["layer_trace"] = events
        agent = ((result.get("evidence_bundle") or {}).get("agent_trace") or [])
        existing = {e.get("step") for e in events if isinstance(e, dict)}
        merged = []
        for step in agent:
            if not isinstance(step, dict):
                continue
            name = str(step.get("step") or "agent")[:60]
            step_id = f"agent:{name}"
            if step_id in existing:
                continue
            merged.append({
                "layer": "layer3",
                "step": step_id,
                "title": f"Agent step: {name}",
                "status": "ok" if step.get("ok") else "error",
                "detail": _short({k: v for k, v in step.items() if k != "step"}),
            })
            existing.add(step_id)
        if not merged:
            return result
        terminal = next((i for i in range(len(events) - 1, -1, -1)
                         if isinstance(events[i], dict) and events[i].get("step") == "terminal"),
                        None)
        if terminal is None:
            events.extend(merged)
        else:
            events[terminal:terminal] = merged
    except Exception:
        pass
    return result
