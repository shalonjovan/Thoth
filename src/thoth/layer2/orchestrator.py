"""Semantic Intelligence orchestrator — the specialized agent controlling
Component A (ontology) -> Component B (causal) -> Component C (unified KG).

This replaces the old demo-script glue with a single control path:
  ontology_agent  builds/publishes ontology artifacts per dataset
                  (NVIDIA Auto Ontology when reachable, rules fallback;
                  canonical variable concepts always included)
  causal_agent    Component B screening run (catalogue-driven series)
  graph_agent     Component C incremental integration + version publish
  validate_agent  gates: ontology valid? causal compatible? graph valid?
                  -> published | needs_review (never silently dropped)

Modes:
  full        rebuild ontologies for every catalogued dataset, screen all
              pairs, publish a new unified graph on the previous parent.
  incremental (§15.1) only the given new/changed dataset gets a fresh
              ontology; causal artifacts are filtered to pairs involving
              that dataset's variables (new-new + new-existing — old-old
              edges are NOT rediscovered); graph integrates prior latest
              ontologies + the new one on the parent version.

Engines: LangGraph StateGraph when importable (default), else the same
node functions run sequentially (custom). Every node failure is traced
and degrades the run instead of crashing it.
"""
from __future__ import annotations

import os
import time
from typing import Any, TypedDict

from sqlalchemy.orm import Session

from thoth.layer1.catalogue import catalogue as catalogue_fn
from thoth.layer2.causal.service import build_screening_series, run_and_persist
from thoth.layer2.graph.integrate import integrate, latest_version
from thoth.layer2.ontology.generator import OntologyBuilder


class _State(TypedDict, total=False):
    dataset_code: str
    mode: str
    ontologies: list
    causal_result: dict
    graph_version: str
    status: str
    trace: list
    result: dict
    _kv_status: Any
    _kv_validation: Any
    _prior_causal: Any
    _focus_vars: Any


class SemanticOrchestrator:
    def __init__(self, builder: OntologyBuilder | None = None):
        self.builder = builder or OntologyBuilder()

    # -- node helpers ----------------------------------------------------
    def _ontologies_for(self, session: Session, codes: list[str]) -> tuple[list, list[dict]]:
        arts, notes = [], []
        for code in codes:
            if getattr(self, "_ontology_engine", "auto") != "auto":
                notes.append({"dataset": code, "engine": "rules (requested)", "status": "skipped-auto"})
                art_r0 = self.builder.build(session, code, engine="rules")
                self.builder.publish(session, art_r0)
                arts.append(art_r0)
                continue
            try:
                art = self.builder.build(session, code, engine="auto", fallback="raise")
                self.builder.publish(session, art)
                arts.append(art)
                notes.append({"dataset": code, "engine": "nvidia-auto-ontology",
                              "version": art.version, "status": art.status})
            except Exception as e:
                notes.append({"dataset": code, "engine": "auto-unavailable",
                              "error": str(e)[:160]})
            # canonical rules artifact always (variable endpoints for causal)
            art_r = self.builder.build(session, code, engine="rules")
            self.builder.publish(session, art_r)
            arts.append(art_r)
        return arts, notes

    def _node_ontology(self, session, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        t0 = time.time()
        try:
            if state.get("mode") == "incremental":
                codes = [state["dataset_code"]]
                # prior latest ontologies for other datasets
                arts, notes = self._ontologies_for(session, codes)
                for c in catalogue_fn(session):
                    if c["dataset_code"] == state["dataset_code"]:
                        continue
                    for eng in ("nvidia-auto-ontology", "thoth-rules"):
                        prior = self.builder.latest_by_engine(session, c["dataset_code"], eng)
                        if prior and prior not in arts:
                            arts.append(prior)
            else:
                codes = [c["dataset_code"] for c in catalogue_fn(session)]
                arts, notes = self._ontologies_for(session, codes)
            trace.append({"step": "ontology", "ok": True, "ms": round((time.time() - t0) * 1000),
                          "detail": notes})
            return {"ontologies": arts, "trace": trace}
        except Exception as e:
            trace.append({"step": "ontology", "ok": False, "ms": round((time.time() - t0) * 1000),
                          "error": str(e)[:300]})
            return {"ontologies": [], "trace": trace}

    def _node_causal(self, session, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        t0 = time.time()
        try:
            focus = state.get("dataset_code") if state.get("mode") == "incremental" else None
            from thoth.layer2.causal.service import latest_artifacts as _prior_arts
            _prior = _prior_arts(session) if focus else []
            # multi-geography screening: every geography with a long enough
            # GEN series gets its own causal run (edges carry geography scope)
            merged_arts, merged_rej, runs, meta_all = [], [], [], {}
            primary_result = None
            _env_geos = [g.strip() for g in os.environ.get("THOTH_CAUSAL_GEOGRAPHIES", "").split(",") if g.strip()]
            if _env_geos:
                _geo_candidates = _env_geos
            else:
                _prim = next((c for c in catalogue_fn(session)
                              if c["domain"] == "prices"), None)
                _all_geos = (_prim or {}).get("geographies") or []
                _geo_candidates = (["ALL_INDIA"] if "ALL_INDIA" in _all_geos else []) + \
                    [g for g in _all_geos if g != "ALL_INDIA"][:4]
            for geo in _geo_candidates:
                smap, expert, g, meta = build_screening_series(session, geography=geo)
                meta_all.update(meta)
                if len(smap) < 2:
                    continue
                r = run_and_persist(session, smap, expert_constraints=expert, geography=geo)
                runs.append({"geography": geo, "run_id": r["run_id"],
                             "artifacts": len(r["artifacts"]), "rejected": len(r["rejected"])})
                merged_arts.extend(r["artifacts"])
                merged_rej.extend(r["rejected"])
                if geo == "ALL_INDIA":
                    primary_result = r
            if primary_result is None:
                trace.append({"step": "causal", "ok": False, "ms": round((time.time() - t0) * 1000),
                              "detail": "insufficient series for screening in any geography"})
                return {"causal_result": None, "trace": trace}
            result = {**primary_result, "artifacts": merged_arts, "rejected": merged_rej,
                      "runs": runs}
            if focus:
                focus_vars = {v for v, ds in meta_all.items() if ds == focus}
                arts = []
                for a in result["artifacts"]:
                    src = a.source.replace("cpt:variable:", "")
                    tgt = a.target.replace("cpt:variable:", "")
                    if src in focus_vars or tgt in focus_vars:
                        arts.append(a)
                result = {**result, "artifacts": arts,
                          "note": f"incremental: filtered to pairs involving {focus} ({sorted(focus_vars)})"}
            trace.append({"step": "causal", "ok": True, "ms": round((time.time() - t0) * 1000),
                          "detail": {"run_id": result["run_id"], "geographies": [r["geography"] for r in runs],
                                     "artifacts": len(result["artifacts"]),
                                     "rejected": len(result["rejected"]),
                                     "compatible": result["diagnostics"].get("compatible")}})
            return {"causal_result": result, "trace": trace, "_prior_causal": _prior,
                    "_focus_vars": [v for v, ds in meta_all.items() if ds == focus] if focus else []}
        except Exception as e:
            trace.append({"step": "causal", "ok": False, "ms": round((time.time() - t0) * 1000),
                          "error": str(e)[:300]})
            return {"causal_result": None, "trace": trace}

    def _node_graph(self, session, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        t0 = time.time()
        try:
            parent = latest_version(session)
            arts = (state.get("causal_result") or {}).get("artifacts") or []
            if state.get("mode") == "incremental":
                # carry forward prior edges; replace only pairs involving focus vars (§15.1)
                focus_vars = set(state.get("_focus_vars") or [])
                def _involves(a):
                    return (a.source.replace("cpt:variable:", "") in focus_vars
                            or a.target.replace("cpt:variable:", "") in focus_vars)
                kept = [a for a in (state.get("_prior_causal") or []) if not _involves(a)]
                seen = {(a.source, a.target, a.relation_type) for a in arts}
                arts = kept + [a for a in arts if (a.source, a.target, a.relation_type) not in
                               {(k.source, k.target, k.relation_type) for k in kept}]
            kv = integrate(session, state.get("ontologies") or [], arts,
                           parent_version=parent.version if parent else None)
            trace.append({"step": "graph", "ok": True, "ms": round((time.time() - t0) * 1000),
                          "detail": {"version": kv.version, "status": kv.status,
                                     "nodes": kv.validation.get("nodes"),
                                     "edges": kv.validation.get("edges")}})
            return {"graph_version": kv.version, "trace": trace,
                    "_kv_status": kv.status, "_kv_validation": kv.validation}
        except Exception as e:
            trace.append({"step": "graph", "ok": False, "ms": round((time.time() - t0) * 1000),
                          "error": str(e)[:300]})
            return {"graph_version": None, "trace": trace}

    def _node_validate(self, session, state: _State) -> dict:
        trace = list(state.get("trace") or [])
        _onts = state.get('ontologies') or []
        onto_valid = all(a.validation.get('valid') for a in _onts) if _onts else False
        causal = state.get("causal_result") or {}
        causal_ok = bool(causal and causal.get("diagnostics", {}).get("compatible"))
        graph_valid = bool((state.get("_kv_validation") or {}).get("valid"))
        gates = {"ontology_valid": onto_valid, "causal_compatible": causal_ok,
                 "graph_valid": graph_valid}
        status = "published" if (graph_valid and onto_valid) else "needs_review"
        if state.get("graph_version") and state.get("_kv_status") == "needs_review":
            status = "needs_review"
        trace.append({"step": "validate", "ok": True, "detail": {**gates, "status": status}})
        result = {
            "dataset_code": state.get("dataset_code"), "mode": state.get("mode"),
            "ontology_versions": [a.version for a in (state.get("ontologies") or [])],
            "ontology_engines": [a.provenance.get("engine") for a in (state.get("ontologies") or [])],
            "causal_run_id": causal.get("run_id") if causal else None,
            "causal_artifacts": len(causal.get("artifacts") or []) if causal else 0,
            "causal_rejected": len(causal.get("rejected") or []) if causal else 0,
            "causal_diagnostics": causal.get("diagnostics") if causal else None,
            "graph_version": state.get("graph_version"), "graph_status": state.get("_kv_status"),
            "graph_validation": state.get("_kv_validation"),
            "status": status, "gates": gates, "trace": trace,
        }
        return {"status": status, "result": result, "trace": trace}

    # -- execution ---------------------------------------------------------
    def _run_custom(self, session: Session, dataset_code: str | None, mode: str) -> dict:
        state: _State = {"dataset_code": dataset_code or "", "mode": mode, "trace": []}
        for node in (self._node_ontology, self._node_causal, self._node_graph, self._node_validate):
            state.update(node(session, state))
        return state.get("result") or {"status": "failed", "trace": state.get("trace") or []}

    def _run_langgraph(self, session: Session, dataset_code: str | None, mode: str) -> dict:
        from langgraph.graph import END, START, StateGraph

        def wrap(fn):
            return lambda st: fn(session, st)

        g = StateGraph(_State)
        g.add_node("ontology", wrap(self._node_ontology))
        g.add_node("causal", wrap(self._node_causal))
        g.add_node("graph", wrap(self._node_graph))
        g.add_node("validate", wrap(self._node_validate))
        g.add_edge(START, "ontology")
        g.add_edge("ontology", "causal")
        g.add_edge("causal", "graph")
        g.add_edge("graph", "validate")
        g.add_edge("validate", END)
        app = g.compile()
        out = app.invoke({"dataset_code": dataset_code or "", "mode": mode, "trace": []})
        return out.get("result") or {"status": "failed", "trace": out.get("trace") or []}

    def run(self, session: Session, dataset_code: str | None = None,
            mode: str = "full", ontology_engine: str = "auto") -> dict:
        self._ontology_engine = ontology_engine
        engine = os.environ.get("THOTH_SEMANTIC_ENGINE", "langgraph").lower()
        if engine == "langgraph":
            try:
                return self._run_langgraph(session, dataset_code, mode)
            except Exception:
                pass  # fall back to the identical custom sequence
        return self._run_custom(session, dataset_code, mode)


def make_semantic_orchestrator(builder: OntologyBuilder | None = None) -> SemanticOrchestrator:
    return SemanticOrchestrator(builder=builder)
