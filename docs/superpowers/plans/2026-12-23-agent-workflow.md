# Agent Workflow Visibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a separate Agent workflow page that shows every specialized agent/deterministic node, how they connect, which path a recorded question actually took, and the concrete output produced by each node.

**Architecture:** Enrich both Layer-3 orchestrators with explicit `tools` and `accept` trace steps plus rewrite/validation outputs. A new `thoth.layer3.workflow` module owns static Layer-3/Layer-2 topology and normalizes stored `QuestionRun` records into per-node outputs/path/edges-taken; it also derives latest Layer-2 semantic pipeline outputs from stored graph/causal/ontology rows. FastAPI exposes `GET /agent-workflow?run_id=...` and `/agents`; an SPA page renders an SVG-connected node diagram, run selector and output inspector.

**Tech Stack:** Python/FastAPI, SQLAlchemy, LangGraph/custom orchestrators, vanilla JavaScript/CSS/SVG.

**Spec:** User request (2026-12-23): “make it so that we can see the output of each agent (have this as a separate page that shows the outputs of the agents and how they connect)”. Depends on the Question History plan’s `QuestionRun` records.

## Global Constraints

- Preserve existing answer values, statuses and fallback decisions; trace enrichment is observational only.
- Every LLM agent output shown must be the actual recorded output (parsed query, rewrite text, evaluator verdict); no fabricated/simulated output.
- Deterministic nodes must be labelled as deterministic tools/gates, not LLM agents.
- Both LangGraph and custom Layer-3 engines must produce compatible trace fields.
- Missing records, deterministic-only questions, agent failures and missing semantic graph states must render clear empty/skipped/error states, never crash.
- `/agent-workflow` and `/questions` remain behind existing token middleware; page routes follow root UI auth behavior.
- Keep the existing visual language and accessible keyboard-focusable controls; diagram connections must have text labels or status text not relying on colour alone.
- Keep changes on branch `feat/agent-workflow-and-history`, committed separately from history work.

## Review Focus

- A deterministic-only question (no `agent_trace`) must show `tools`/deterministic path, mark LLM nodes skipped, and still show deterministic validation/answer.
- Every failure branch (understand failure, answer-agent failure, claim validation rejection, evaluator rejection, non-ANSWERED status) must highlight the correct edge into `fallback` and show the reason/output.
- Older saved records without new trace fields must still build a workflow from available result/evidence fields.
- The Layer-2 semantic section must clearly show latest stored pipeline outputs without claiming they ran for the selected question.
- Inspector output must not expose internal clients/secrets (records already sanitized; workflow extractor only selects safe output fields).

---

### Task 1: Enrich Layer-3 orchestrator traces with output-bearing steps

**Files:**
- Modify: `src/thoth/layer3/agent.py`
- Modify: `src/thoth/layer3/graph_agent.py`
- Modify: `tests/test_agent.py`, `tests/test_langgraph_agent.py`

**Interfaces:**
- Agent trace steps gain/settle on: `understand` (existing detail `{source, notes}`), `tools` (`detail: {status, primary_dataset, observations, calculations, draft_answer}`), `answer` (`detail: {text, chars}`), `answer_validation` (`detail: {valid, issues}`), `evaluate` (`detail: verdict`), `accept` (`ok: true`, `detail: {mode: "rewrite"}`) or existing `evaluate_fallback`/error path.
- `evidence_bundle.agent_trace` keeps step records JSON-safe and ordered; `merge_agent_trace` behavior unchanged apart from new step names.

- [ ] **Step 1: Add failing tests**

In `tests/test_agent.py` / `tests/test_langgraph_agent.py`:
- Accepted agent run has steps containing `understand`, `tools`, `answer`, `answer_validation`, `evaluate`, `accept`; `answer` step detail text equals rewritten answer; `tools` detail includes draft answer/observation count; `answer_validation` detail includes `valid is True`; `evaluate` detail contains verdict.
- Evaluator rejection run has no `accept` step and retains `evaluate_fallback`; `answer` step still captures attempted rewrite text.
- Non-ANSWERED deterministic result through agent path (e.g. abstain) has no `answer`/`accept` steps and records `fallback` reason or equivalent derivable trace (`tools` detail status ABSTAIN).
- Existing tests remain valid (update only if old expectations conflict with richer detail fields).

- [ ] **Step 2: Run targeted tests** — expected FAIL (missing `tools`/`accept`/details).

- [ ] **Step 3: Implement in `src/thoth/layer3/agent.py`**

In `CustomAgentOrchestrator.ask`:
- Time deterministic `_deterministic_ask` call; append `{"step": "tools", "ok": status != "ERROR", "ms": ..., "detail": {"status": ..., "primary_dataset": ..., "observations": len(...), "calculations": [...], "draft_answer": result.get("answer", "")}}`.
- If non-answer status, return result with trace (extractor derives fallback).
- After AnswerAgent success set `trace[-1]["detail"] = {"text": text, "chars": len(text)}` (keep error path untouched).
- Set validation trace detail to `{"valid": bool(...), "issues": issues}`.
- On evaluator acceptance append `{"step": "accept", "ok": True, "detail": {"mode": "rewrite"}}` before returning rewritten result.

In `src/thoth/layer3/graph_agent.py`:
- `_n_tools` times `_deterministic_ask`, appends `tools` step with same detail shape, returns updated trace.
- `_n_answer` success appends `detail: {"text": text, "chars": len(text)}`.
- `_n_validate` appends `detail: {"valid": ..., "issues": ...}`.
- `_n_accept` appends `accept` step `{mode: "rewrite"}` and includes updated trace in bundle.
- Keep `_n_fallback` `evaluate_fallback` detail string and all existing routing/values unchanged.

- [ ] **Step 4: Run `pytest tests/test_agent.py tests/test_langgraph_agent.py tests/test_trace.py -q`** — expected PASS.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/layer3/agent.py src/thoth/layer3/graph_agent.py tests/test_agent.py tests/test_langgraph_agent.py
git commit -m "feat(agent): record per-node outputs in orchestrator traces"
```

---

### Task 2: Workflow topology and normalization module

**Files:**
- Create: `src/thoth/layer3/workflow.py`
- Test: `tests/test_workflow.py`

**Interfaces:**
- Produces `topology() -> dict` with `{"layer3": {"nodes": [...], "edges": [...]}, "layer2": {"nodes": [...], "edges": [...]}}`. Node shape: `{id, label, kind, layer, role, llm}`. Edge shape: `{source, target, label}`.
- Layer-3 node ids: `understand`, `tools`, `answer`, `validate`, `evaluate`, `accept`, `fallback`.
- Layer-3 edges: understand→tools; tools→answer (“answerable draft”), tools→fallback (“not answerable / no rewrite”); answer→validate, answer→fallback (“agent unavailable”); validate→evaluate (“claims valid”), validate→fallback (“claim mismatch”); evaluate→accept (“accepted”), evaluate→fallback (“rejected”). (Fallback node label: `Deterministic draft`).
- Layer-2 node ids: `ontology`, `causal`, `graph`, `semantic_validate`; edges ontology→causal→graph→semantic_validate.
- Produces `build_question_workflow(record: dict) -> dict`:
  - returns `{run_id, question, status, engine, created_at, duration_ms, path, edges_taken, nodes, answer}`;
  - each `nodes[id]` = `{id, status: "ok"|"warn"|"error"|"skipped", ran: bool, duration_ms: int|null, summary: str, output: dict}`;
  - `path` ordered active node ids; `edges_taken` consecutive `[from, to]` pairs.
- Produces `build_semantic_workflow(session) -> dict` with `{status, path, edges_taken, nodes}` where nodes have same shape and outputs derive from latest `KgVersion`, `CausalAnalysisRow`, `OntologyArtifactRow`.

- [ ] **Step 1: Write failing tests**

Unit tests construct minimal record dicts (and/or use real `ask` + history record) and assert:
- Topology contains all expected node ids/edges and `layer2` chain.
- Accepted agent run: path `["understand","tools","answer","validate","evaluate","accept"]`; edges_taken consecutive; understand output includes parsed query; tools output includes status/obs/calculations/draft answer; answer output includes rewrite text; validate output valid True; evaluate output verdict; accept output final answer; fallback `ran` False.
- Evaluator rejection run: path ends `evaluate→fallback`; fallback output reason mentions evaluator; accept skipped.
- Validation rejection run: path ends `validate→fallback`; evaluate skipped.
- Agent failure / non-answer run: path includes `understand` if attempted, `tools`, `fallback`; error/failure details preserved.
- Deterministic-only record (no `agent_trace`): path `["tools","fallback"]`; understand/answer/evaluate/accept skipped with explanatory summary; tools output includes deterministic claim validation and answer; fallback ran True with reason.
- `build_semantic_workflow` works with seeded graph and returns version/counts/gates; degrades to skipped nodes when no graph.

- [ ] **Step 2: Run `pytest tests/test_workflow.py -q`** — expected FAIL (module missing).

- [ ] **Step 3: Implement `src/thoth/layer3/workflow.py`**

- Define `TOPOLOGY` constant and `topology()` deep copy.
- `_step_map(record)` maps `evidence_bundle.agent_trace` steps by name; `_layer3_outputs` reads these plus `parsed_query`, `plan`, `evidence_bundle.claim_validation`, `answer`, `status`.
- Determine active path from trace:
  - start with `understand` if understand step exists;
  - always include `tools` (deterministic tool node);
  - include `answer` if answer step exists (even if failed);
  - include `validate` only if `answer_validation` step exists;
  - include `evaluate` only if `evaluate` step exists;
  - end with `accept` if accept step exists, else `fallback`.
  For deterministic record no agent steps → `["tools", "fallback"]`.
- Match edges_taken from consecutive path pairs; choose fallback reason in priority order: explicit fallback step detail / `evaluate_fallback` detail / validation issues / evaluator verdict rejection / answer error / non-answered status / deterministic path message.
- Extract output dicts exactly as in task tests; mark skipped nodes with helpful summaries and `output: {}` (or deterministic parsed query for skipped understand? Put deterministic parsed query in tools output; skipped understand output can include `{"parsed_query": ...}` under note? Keep `{}` to be clear).
- `build_semantic_workflow`: query latest `KgVersion`, `CausalAnalysisRow` order created_at desc, latest ontology artifacts (limit recent) with defensive guards; output node data and gates `{graph_valid, ontology_valid, causal_compatible, status}`; path all four if `kv` exists else `[]` with skipped outputs.

- [ ] **Step 4: Run `pytest tests/test_workflow.py -q`** — expected PASS.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/layer3/workflow.py tests/test_workflow.py
git commit -m "feat(agent): normalize workflow topology and node outputs"
```

---

### Task 3: Agent workflow API and page route

**Files:**
- Modify: `src/thoth/api/app.py`
- Modify: `tests/test_api.py` / `tests/test_workflow.py`

**Interfaces:**
- Produces `GET /agent-workflow?run_id=<optional>` → `{topology, run, semantic}` where `run` is `build_question_workflow(record)` for selected or latest record (`None` if no records), `semantic` is `build_semantic_workflow(session)`.
- Selected `run_id` unknown → 404 JSON error.
- Produces `GET /agents` → SPA index HTML (deep-links to Agent workflow tab), included in public UI paths like `/`.

- [ ] **Step 1: Add failing API tests**

- `GET /agent-workflow` returns 200 with topology containing `layer3`/`layer2`, selected latest run matching last asked question, and semantic section with `nodes`.
- After two asks, `GET /agent-workflow?run_id=<first_id>` returns the first question’s outputs; unknown id returns 404.
- Agent-enabled ask (using fake client via direct test or API with monkeypatch? Use seeded record via `record_question_run` with trace or API `/ask` context not carrying FakeClient; simpler create a saved record with fake client through `ask` then GET API) shows accepted path and rewrite output.
- `GET /agents` returns 200 HTML containing app.js script.
- Existing `/api` token guard protects `/agent-workflow` (401 without token when configured).

- [ ] **Step 2: Run tests** — expected FAIL.

- [ ] **Step 3: Implement endpoint and route**

- In `app.py`, add `GET /agents` returning `_ui_html()` and add `/agents` to `_PUBLIC_PATHS`.
- Add `GET /agent-workflow`:
  - `bootstrap()`, open session; if `run_id`: fetch `get_question_run` and 404 if missing; else fetch latest via `list_question_runs(limit=1)` then `get_question_run`.
  - call `build_question_workflow(record)` if record else `None`.
  - call `build_semantic_workflow(s)`; return `{"topology": topology(), "run": run, "semantic": semantic}`.
- Keep response JSON-safe and close session in `finally`.

- [ ] **Step 4: Run `pytest tests/test_api.py tests/test_workflow.py tests/test_history.py -q`** — expected PASS.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/api/app.py tests/test_api.py tests/test_workflow.py
git commit -m "feat(agent): expose agent workflow topology and outputs API"
```

---

### Task 4: Separate Agent workflow page UI

**Files:**
- Modify: `src/thoth/api/static/index.html`
- Modify: `src/thoth/api/static/app.js`
- Modify: `src/thoth/api/static/app.css`

**Interfaces:**
- Consumes `GET /agent-workflow` and `GET /questions?limit=20`.
- Produces sidebar nav `data-tab="agents"` (label `Agent workflow`) and `<section id="tab-agents" class="hidden">`.
- Produces JS functions `loadAgentWorkflow(runId)`, `renderWorkflowDiagram(kind, topology, workflow)`, `selectWorkflowNode(kind, nodeId)`, `openWorkflowRun(runId)`.

- [ ] **Step 1: Add markup and nav**

- Add sidebar nav button `data-tab="agents"` with a flow/network SVG icon.
- Add section with page head (“Orchestration · visible work”, h1 “Agent workflow”, lede), toolbar with `#workflowRunSelect` (recent recorded questions) + refresh button + run meta (`#workflowMeta`), Layer-3 diagram card `#agentDiagramCard` containing `#agentDiagram` (relative wrapper with SVG edge layer + node buttons layer), Layer-2 diagram card `#semanticDiagramCard` containing `#semanticDiagram`, and inspector card `#workflowInspector`.
- Update tab switching and deep-link logic to include `agents`; pathname `/agents` opens it.
- Add optional small link in Ask answer meta and History detail: “View agent workflow” opening agents tab for that `question_id` (nice-to-have, use existing `question_id` / `run_id`).

- [ ] **Step 2: Implement diagram + inspector JS**

- `loadAgentWorkflow(runId)` fetches `/questions?limit=20` (once/populate selector) and `/agent-workflow` (append `?run_id=...` if provided), stores response in `workflowState`, renders both diagrams and selects default active node (prefer accept/fallback or last path node).
- `renderWorkflowDiagram(kind, topology, workflow)`:
  - Clear host; create node buttons with `data-node-id`, accessible `aria-pressed`, status text, label, summary from `workflow.nodes[id]`, duration if present; mark skipped vs ran vs active path.
  - Position nodes with a deterministic layout: Layer-3 grid columns for understand/tools/answer/validate/evaluate and final column stacked accept above fallback; Layer-2 single row ontology→causal→graph→semantic_validate. Use CSS classes + inline grid placement so DOM is responsive.
  - Draw SVG paths/lines behind nodes after layout and on `ResizeObserver`/resize; highlight edges in `workflow.edges_taken`, show labels/titles; add arrow markers. For vertical/mobile layout, recompute edge paths from actual node rectangles (curved paths) so connections remain visible.
- Node click -> `selectWorkflowNode(kind, nodeId)` sets selected highlight and updates inspector with label, kind/llm badge, status, duration, summary, JSON-formatted `output` in `<pre>` and readable answer fields when present (all escaped).
- `#workflowRunSelect` change calls `loadAgentWorkflow(value)`; default empty option means latest. Handle no-run state by showing message in diagram and still rendering semantic pipeline.
- Refresh button reloads.

- [ ] **Step 3: Add CSS**

- `.workflow-card`, `.workflow-canvas` (relative, min-height, responsive), `.wf-node` buttons (paper cards with border/status dot, selected ring, skipped dashed/muted, active path accent), `.wf-node[data-llm="true"]` badge, `.wf-edges` SVG overlay (`pointer-events:none`), active edge styling.
- Inspector styling with mono output, status pills, metadata grid.
- Responsive: under 900px switch Layer-3/2 canvases to stacked/column layout or allow horizontal scroll while edges redraw; no overflow at 390px.
- Ensure reduced-motion-friendly, focus-visible ring.

- [ ] **Step 4: Verify**

- `node --check src/thoth/api/static/app.js`
- `pytest -q`
- Browser smoke with Chromium/Playwright: open `/agents`, confirm nodes for both layers render with visible SVG connectors, latest run shown, clicking node updates inspector with actual output JSON/text, selecting earlier run updates diagram/path, deterministic run shows skipped LLM agents and fallback, no console errors, layout usable at 390px.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/api/static/index.html src/thoth/api/static/app.js src/thoth/api/static/app.css
git commit -m "feat(ui): add dedicated agent workflow visibility page"
```

---

### Final verification for Feature 2

- `pytest -q`
- `node --check src/thoth/api/static/app.js`
- `git diff --check`
- Local rebuild/restart with existing volume; verify `/agents`, `/agent-workflow` with agent-enabled question and deterministic question, history replay still works, no secrets or `.env` touched.
