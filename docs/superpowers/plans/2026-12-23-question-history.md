# Question History & Replay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record every question asked of Thoth with its full answer, result status, layer traversal, evidence bundle and agent trace, and expose a separate history view that can reopen any recorded question exactly as it was shown.

**Architecture:** Add a portable `QuestionRun` SQLAlchemy row (SQLite/PostgreSQL) owned by a new `thoth.layer3.history` module. `answer.ask()` records every completed answer defensively without changing answer values or control flow; FastAPI exposes `GET /questions`, `GET /questions/{run_id}` and a `/history` page entry point. A new SPA history tab lists saved questions and replays answer, trace and evidence ledger through shared rendering helpers.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, vanilla JavaScript/CSS.

**Spec:** User request (2026-12-23): every single question asked must be recorded and viewable again along with the traversal it took and the evidence/work shown in each layer.

## Global Constraints

- Recording is a side channel: failure to persist must never fail or alter an `/ask` response.
- Persist `ANSWERED`, `ANSWERED_EXTERNAL`, `ABSTAIN`, `CLARIFY` and error records; never silently skip a question.
- Do not persist API clients, callables, auth headers, tokens, passwords or other secret-like context keys.
- The saved record must contain the exact answer, `parsed_query`, `plan`, `evidence_bundle` and `layer_trace` returned at ask time.
- Keep all existing response fields and values unchanged; only add `question_id` to `/ask` responses.
- Stay compatible with both SQLite tests and PostgreSQL deployments; protect new JSON endpoints with the existing token middleware.
- Follow the existing editorial UI style and native accessible controls (`<button>`, `<details>`, status text not colour only).
- Keep changes on branch `feat/agent-workflow-and-history`.

## Review Focus

- A session/commit failure during history save must leave the answer response intact and should not leave the caller session poisoned.
- Context with `_agent_client`, functions, non-JSON objects, or token/password/secret keys must never be written to the database.
- History must include non-ANSWERED outcomes (`ABSTAIN`, `CLARIFY`) and retain the ordered `layer_trace`.
- List results must be lightweight and newest-first; detail must reconstruct the same evidence shown on the original answer.
- The history page must reuse the existing trace/evidence renderers so provenance, caveats and validation labels are not dropped on replay.

---

### Task 1: Persistable `QuestionRun` model and history module

**Files:**
- Modify: `src/thoth/canonical/models.py`
- Create: `src/thoth/layer3/history.py`
- Create: `migrations/versions/0002_question_run.py`
- Test: `tests/test_history.py`

**Interfaces:**
- Produces `QuestionRun` SQLAlchemy model (`question_run` table) with columns: `run_id` (PK, `q-...`), `created_at`, `question`, `status`, `answer`, `engine`, `duration_ms`, `context`, `parsed_query`, `plan`, `evidence_bundle`, `layer_trace`.
- Produces `record_question_run(session, question, context, result, duration_ms=0) -> str | None`.
- Produces `list_question_runs(session, limit=50, offset=0) -> list[dict]`.
- Produces `get_question_run(session, run_id) -> dict | None`.
- Consumes `thoth.canonical.models.Base` and `_id`.

- [ ] **Step 1: Write failing tests in `tests/test_history.py`**

```python
def test_record_question_run_saves_answer_and_evidence(session):
    from thoth.layer3.history import get_question_run, record_question_run
    from thoth.layer3.answer import ask

    result = ask(session, "What was the CPI inflation for All India, Combined sector, in October 2026?")
    run_id = result["question_id"]
    saved = get_question_run(session, run_id)
    assert saved["question"] == "What was the CPI inflation for All India, Combined sector, in October 2026?"
    assert saved["status"] == "ANSWERED"
    assert saved["answer"] == result["answer"]
    assert saved["parsed_query"] == result["parsed_query"]
    assert saved["plan"] == result["plan"]
    assert saved["evidence_bundle"] == result["evidence_bundle"]
    assert saved["layer_trace"] == result["layer_trace"]


def test_record_question_run_strips_internal_and_secret_context(session):
    from thoth.layer3.history import get_question_run, record_question_run

    class Client:
        pass

    rid = record_question_run(
        session, "q", {"agent": True, "_agent_client": Client(), "api_token": "x",
                       "password": "y", "safe": 1},
        {"status": "ABSTAIN", "answer": "no", "parsed_query": {}, "plan": {},
         "evidence_bundle": {}, "layer_trace": []},
    )
    saved = get_question_run(session, rid)
    assert saved["context"] == {"agent": True, "safe": 1}
    assert saved["layer_trace"] == []
```

Also add tests for newest-first listing, limit/offset, non-ANSWERED records, and unknown `run_id` returning `None`.

- [ ] **Step 2: Run `pytest tests/test_history.py -q`** — expected FAIL (missing `QuestionRun`/`history` module).

- [ ] **Step 3: Implement model and helpers**

Add `QuestionRun` to `src/thoth/canonical/models.py`:
- `run_id` default `"q-" + uuid4().hex[:16]`, `created_at` UTC default, `question: Text`, `status: String(32)` indexed, `answer: Text` default `""`, `engine: String(32)` default `"deterministic"`, `duration_ms: Integer` default `0`, `context/parsed_query/plan/evidence_bundle: JSON` default `dict`, `layer_trace: JSON` default `list`.

In `src/thoth/layer3/history.py`:
- `_safe_context(context)` drops keys starting `_` and keys whose lowercase name contains `token`, `secret`, `password`, `api_key`, `authorization`; recursively JSON-coerces primitives/lists/dicts and skips unserializable values.
- `_jsonable(value)` recursively converts values via `default=str`, preserving lists/dicts.
- `record_question_run` catches all database/serialisation exceptions, rolls back safely (`try: session.rollback()`), returns `None`; otherwise commits and returns `run_id`. Determine `engine = "agent" if evidence_bundle.get("agent_trace") else "deterministic"`.
- `_record_to_dict` returns flattened fields including ISO `created_at`, and `run_id`, `question_id` alias, `question`, `status`, `answer`, `engine`, `duration_ms`, `context`, `parsed_query`, `plan`, `evidence_bundle`, `layer_trace`.
- `list_question_runs` selects ordered `created_at desc`, applies limit/offset and returns lightweight dicts (`run_id`, `question`, `status`, `engine`, `duration_ms`, `created_at`, `layer_count`, `answer_preview`, `has_agent_trace`).
- `get_question_run` returns full dict or `None`.

Add `migrations/versions/0002_question_run.py` with revision `"0002"`, `down_revision = "0001"`, creating `QuestionRun.__table__` with `checkfirst=True` and dropping on downgrade.

- [ ] **Step 4: Run `pytest tests/test_history.py -q`** — expected PASS for storage/sanitisation tests (ask wiring tested next).

- [ ] **Step 5: Commit**

```bash
git add src/thoth/canonical/models.py src/thoth/layer3/history.py migrations/versions/0002_question_run.py tests/test_history.py
git commit -m "feat(history): store question runs and evidence snapshots"
```

---

### Task 2: Wire recording into `answer.ask()` defensively

**Files:**
- Modify: `src/thoth/layer3/answer.py`
- Modify: `tests/test_history.py`

**Interfaces:**
- Consumes `record_question_run` from Task 1.
- Produces `/ask` result key `question_id` (string) when recording succeeds; response fields otherwise unchanged.

- [ ] **Step 1: Add failing tests**

- Test `ask(session, question)` returns `question_id` starting `"q-"` and saved record matches.
- Test `ask` with agent fake path (`{"agent": True, "_agent_client": FakeClient(), "agent_engine": "custom"}`) saves `engine == "agent"` and persisted context excludes `_agent_client`.
- Test `ask` still returns the normal answer when `thoth.layer3.answer.record_question_run` is monkeypatched to raise `RuntimeError("disk full")`; `question_id` is simply absent.
- Test a `CLARIFY` or `ABSTAIN` question is stored with that status (e.g. `"Tell me about the economy"` or missing GDP).
- Test record failure due to a bad DB transaction does not break a subsequent ask (session still usable).

- [ ] **Step 2: Run tests** — expected FAIL (`question_id` missing / no call).

- [ ] **Step 3: Modify `src/thoth/layer3/answer.py`**

Refactor current `ask` body into `_ask_result(session, question, context)` preserving deterministic default, `THOTH_AGENT_ENABLED` opt-in, agent engine selection, merge trace behavior and fallback on agent exception. Then:

```python
def ask(session, question, context=None):
    import time as _time
    started = _time.perf_counter()
    try:
        result = _ask_result(session, question, context)
    except Exception:
        try:
            record_question_run(
                session, question, context,
                {"question": question, "status": "ERROR", "answer": "",
                 "parsed_query": {}, "plan": {}, "evidence_bundle": {},
                 "layer_trace": []},
                duration_ms=round((_time.perf_counter() - started) * 1000),
            )
        except Exception:
            pass
        raise
    try:
        run_id = record_question_run(
            session, question, context, result,
            duration_ms=round((_time.perf_counter() - started) * 1000),
        )
        if run_id:
            result = {**result, "question_id": run_id}
    except Exception:
        pass
    return result
```

Do not modify answer/evidence/trace values. Ensure recording happens once per `ask()` call.

- [ ] **Step 4: Run `pytest tests/test_history.py tests/test_agent.py tests/test_langgraph_agent.py tests/test_trace.py -q`** — expected PASS.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/layer3/answer.py tests/test_history.py
git commit -m "feat(history): record every ask with answer and trace"
```

---

### Task 3: History API and page routes

**Files:**
- Modify: `src/thoth/api/app.py`
- Modify: `tests/test_api.py` / `tests/test_history.py`

**Interfaces:**
- Produces `GET /questions?limit=50&offset=0` → `{"questions": [...]}`.
- Produces `GET /questions/{run_id}` → flattened saved question record or 404 JSON error.
- Produces `GET /history` → SPA index HTML (deep-links to history tab).
- Uses `bootstrap()` and `get_factory()` consistently with existing endpoints.

- [ ] **Step 1: Add failing API tests**

- POST `/ask` returns `question_id`; GET `/questions/{question_id}` returns same `answer`, `status`, `evidence_bundle`, `layer_trace`, and `question`.
- GET `/questions` returns newest-first list containing that `run_id`, with lightweight fields and no full `evidence_bundle` (or at least includes list keys).
- Unknown `GET /questions/nope` returns 404 with `{"error": ...}`.
- GET `/history` returns 200 HTML containing `/static/app.js`.
- With `THOTH_API_TOKEN` set, `GET /questions` returns 401 without token and 200 with `X-Thoth-Token` (existing middleware; add test in `test_api.py` or history test using client fixture).

- [ ] **Step 2: Run tests** — expected FAIL (404 routes).

- [ ] **Step 3: Implement endpoints**

In `src/thoth/api/app.py`:
- Add request limit clamp `min(max(limit, 1), 200)` and `offset=max(offset, 0)`.
- `GET /questions` calls `list_question_runs`, catches no exception? let 500 surface; return JSON list.
- `GET /questions/{run_id}` calls `get_question_run`, returns 404 `{"error": f"unknown question {run_id}"}` when missing.
- Add helper `_ui_html()` reused by `GET /`; add `GET /history` (and later `/agents` in workflow feature) returning index HTML. Add `/history` to `_PUBLIC_PATHS` alongside `/` (static asset public already). `/questions` remains protected by existing middleware.
- Ensure route order does not shadow other paths.

- [ ] **Step 4: Run `pytest tests/test_api.py tests/test_history.py -q`** — expected PASS.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/api/app.py tests/test_api.py tests/test_history.py
git commit -m "feat(history): expose question history API and page"
```

---

### Task 4: History page UI and shared replay rendering

**Files:**
- Modify: `src/thoth/api/static/index.html`
- Modify: `src/thoth/api/static/app.js`
- Modify: `src/thoth/api/static/app.css`

**Interfaces:**
- Consumes `GET /questions`, `GET /questions/{run_id}`.
- Produces sidebar nav `data-tab="history"` and section `#tab-history` with `#historyList`, `#historyDetail`.
- Produces JS functions `loadHistory()`, `openHistoryRun(runId)`, `renderHistoryDetail(record)`, and shared helpers `ledgerParts(record)`, `traceStepsHtml(trace)`, `renderTraceInto(trace, host)`.

- [ ] **Step 1: Add history view markup**

- Add nav button `data-tab="history"` labelled `Question history` with a clock/list SVG icon.
- Add `<section id="tab-history" class="hidden">` with page head, a refresh button, `.history-layout` containing list container (`role="list"`), detail container, and empty state.
- Add deep-link support for `#history` (and `/history` pathname opens history tab) in the bottom tab-deep-link code.
- Update `renderTrace` to also work inside history detail via `traceStepsHtml`/`renderTraceInto`; move ontology-node click handler to document-level delegation so replayed traces' “View ontology” buttons work.

- [ ] **Step 2: Implement history JS**

- On tab click, call `loadHistory()`.
- `loadHistory` fetches `/questions?limit=100`, renders newest-first buttons showing question, status badge, timestamp, engine, layer count, duration; selects first record (or keeps selection) and calls `openHistoryRun`.
- `openHistoryRun(runId)` fetches `/questions/{runId}`, renders:
  - question + metadata (status, run id, asked at, engine, duration);
  - answer card reusing `answerHtml`;
  - same trace card structure rendered via `renderTraceInto(record.layer_trace, ...)`;
  - evidence ledger cards 01–07 using lifted `ledgerParts(record)` helpers identical to Ask view (Query used/SQL, Plan, Evidence + source revisions, Calculations/sources, Validation, Graph evidence, External estimate when present).
- Factor `renderAnswer` to use `ledgerParts` so Ask and History cannot drift.
- On fetch error show inline error in detail/list, never throw uncaught.

- [ ] **Step 3: Add CSS**

- Extend `.trace-card`/`.trace-steps` rules to work with `.history-detail .trace-card`.
- Add `.history-layout` two-column grid (list 320px + detail flexible), `.history-list`, `.history-item` selected/hover/focus styles, `.history-meta`, status badges, responsive stacking under 1080px/720px.
- Reuse existing palette, borders, shadows; no external assets.

- [ ] **Step 4: Verify static assets**

Run: `node --check src/thoth/api/static/app.js` — expected exit 0.
Run: `pytest tests/test_api.py tests/test_history.py -q` — expected PASS.
Run browser smoke (Playwright/Chromium against local server): ask a question, open Question history, confirm record appears, click another/same record, confirm answer + 4 trace layers + evidence table + query SQL render, no console errors.

- [ ] **Step 5: Commit**

```bash
git add src/thoth/api/static/index.html src/thoth/api/static/app.js src/thoth/api/static/app.css
git commit -m "feat(ui): add replayable question history page"
```

---

### Final verification for Feature 1

- `pytest -q`
- `node --check src/thoth/api/static/app.js`
- `git diff --check`
- Local app rebuild/restart preserves existing volumes/database; ask a question and confirm `question_id`, `GET /questions`, `GET /questions/{id}`, history page replay, and SQLite `question_run` table creation on existing DB.
- Verify no `.env` or credential values are printed or committed.
