# Plan: per-question layer trace visualisation

## Goal

After an answer, show how the question travelled through Thoth's three layers:

1. **Layer 3** — understanding and plan construction.
2. **Layer 2** — semantic/ontology nodes and graph evidence accessed.
3. **Layer 1** — datasets, filters, and observations retrieved.
4. **Validation and answer** — the result returned to the user.

The trace is a compact, collapsible stepper beneath the answer. Expanding a step shows its details. Layer 2 entries can open the ontology graph and focus the relevant node. Layer 1 entries show the dataset, filters, and observation counts.

## Constraints

- Do not change deterministic answer values, planning decisions, or validation outcomes.
- Trace collection must be side-channel only: attach data, never alter control flow.
- Do not expose credentials, raw SQL internals, or unrelated context.
- Keep the existing editorial style, hooks, and accessibility patterns.
- Trace must work with both the deterministic path and agent-orchestrated path.
- Existing tests and evals must keep passing.

## Backend

### New module: `src/thoth/layer3/trace.py`

- `TraceRecorder` collects ordered events for one question.
- Event shape:
  - `layer`: `"layer3" | "layer2" | "layer1" | "validation"`
  - `step`: stable identifier
  - `title`: short human label
  - `status`: `"ok" | "warn" | "error" | "info"`
  - `detail`: small JSON-safe dict
  - `refs`: cross-layer references (node ids, dataset codes, observation ids)
- `attach(result, trace)` writes `result["layer_trace"]`.
- Defensive serialisation: truncate long strings and lists, never fail answer generation.

### Instrument `src/thoth/layer3/answer.py`

In `_deterministic_core`:

- Start a recorder.
- Layer 3:
  - question received
  - parsed intent/measure/geography/period/category/sector
  - plan built: intent, primary dataset, operations, missing datasets, clarification
- Layer 2:
  - semantic variables/indicator nodes touched
  - graph evidence edges retrieved (source, target, relation, status)
  - category hierarchy nodes used
- Layer 1:
  - dataset selection
  - retrieval filters
  - observation count and returned periods
  - calculations
- Validation:
  - claim validation outcome
- Answer status.
- Attach the trace to every return path, including abstain and clarify.

Where the function returns early, use a small helper that records the terminal state and attaches the trace before returning.

### Agent path

`CustomAgentOrchestrator` and `LangGraphAgentOrchestrator` already record `agent_trace`. Merge that into `layer_trace` as Layer 3 events without duplicating existing step data.

### API

No new endpoint is required: `/ask` returns `layer_trace` alongside `evidence_bundle`. This keeps the trace tied to the exact answer and avoids a second round trip.

## Frontend

### Markup (`index.html`)

Add a trace section between the answer card and the evidence ledger:

```html
<section id="traceCard" class="trace-card hidden" aria-labelledby="traceTitle">
  <div class="trace-head">…</div>
  <ol id="traceSteps" class="trace-steps"></ol>
</section>
```

### Rendering (`app.js`)

- `renderTrace(trace)`:
  - Groups events by layer.
  - Renders a horizontal stepper on wide screens, vertical on narrow screens.
  - Each step is a `<details>` element so it works without JavaScript-only interactions.
  - Shows counts, status dots, and a one-line summary.
  - Layer 2 entries include a “View in ontology” button when a node ref exists.
  - Layer 1 entries list dataset, filters, observation count, and periods.
- `showTraceEmpty()` for missing trace data.
- `focusOntologyNode(nodeId)`:
  - Switches to the ontology tab.
  - Loads the ontology graph if needed.
  - Uses the existing graph search/focus mechanism to spotlight the node.
- Keyboard and screen-reader support:
  - Native `<details>/<summary>`.
  - Status text, not colour alone.
  - Visible focus styles.

### Styling (`app.css`)

- Trace card in the existing paper/ink palette.
- A connector line between layer steps.
- Layer badges using existing green/amber tones.
- Responsive: vertical timeline under ~720px.
- Avoid fixed heights that would hide content; let the page scroll.

## Tests

### Backend

New `tests/test_trace.py`:

- A normal answer includes `layer_trace`.
- Trace has Layer 3, Layer 2, Layer 1, and validation events in order.
- Layer 1 refs include the dataset and observation count.
- Layer 2 refs include the variable/category node when applicable.
- Abstain and clarify answers also include a trace.
- Trace serialisation never raises on unusual values.
- Agent path merges `agent_trace` without duplicating deterministic events.

### API

Extend `tests/test_api.py`:

- `/ask` response contains `layer_trace`.
- No secret-looking keys (`token`, `password`, `api_key`) appear anywhere in the trace.

### Browser regression

A headless Chromium script will:

- Ask a CPI question.
- Assert the trace card is visible with four layer steps.
- Expand Layer 1 and assert dataset/filter/observation details appear.
- Click a Layer 2 ontology link and assert the ontology tab opens with the node focused.
- Repeat at 390px width and assert the trace stacks without horizontal overflow.
- Assert no JavaScript exceptions.

## Verification

- `pytest -q`
- `python -m thoth.evals.runner`
- `node --check src/thoth/api/static/app.js`
- `git diff --check`
- Browser regression against the local rebuilt app.

## Out of scope

- Persisting traces in the database.
- Replaying old traces.
- Real-time streaming of trace events while the answer is computing.
- Changing graph layout or answer content.
