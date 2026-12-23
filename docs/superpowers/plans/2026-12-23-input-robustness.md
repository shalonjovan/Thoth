# Broader Input Robustness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Make question understanding and answering robust to more natural, abbreviated, informal, and slightly misspelled input without weakening deterministic numeric validation.

**Architecture:** Add a shared text-normalization layer used by the deterministic parser and agent understanding validation; broaden deterministic synonym/analysis/period handling and relative periods resolved against loaded data; let the LLM understanding agent fill the full typed query (categories, geographies, analysis, parameters) under strict catalogue whitelists while the deterministic core remains the only numeric executor.

**Tech Stack:** Python 3.11+, Pydantic, SQLAlchemy, pytest; existing FastAPI/LangGraph stack unchanged.

**Spec:** User request to make the project more robust across a wider range of inputs; existing architecture invariants in `AGENTS.md` and prior feature plans.

## Global Constraints

- Every number in an answer must still come from the deterministic core; LLM output only selects typed query slots and rewrites/evaluates answers.
- Preserve existing API response fields/values, benchmark behavior, claim validation, history recording, and workflow contracts.
- Never inspect or log `.env`, API keys, or container environment.
- History persistence failures must remain side-channel only.
- Keep pre-existing untracked files untouched.

## Review Focus

- Misspelled or abbreviated months/geographies/categories should not silently default to a different month/slice.
- Ambiguous relative dates ("last 6 months", "last September") must anchor transparently to loaded data.
- Unsupported/out-of-scope phrasing must clarify or abstain instead of confidently answering an unrelated series.
- LLM-proposed categories/geographies/analyses must be whitelisted against the live catalogue and hierarchy.
- Existing deterministic-only and agent-enabled paths must stay compatible with existing clients/tests.

---

### Task 1: Shared text normalization and deterministic parser coverage

**Files:**
- Create: `src/thoth/layer3/query_normalize.py`
- Modify: `src/thoth/layer3/understanding.py`
- Test: `tests/test_input_robustness.py`

**Interfaces:**
- Produces: `normalize_question(text: str) -> str`
- Produces: `ParsedQuery.relative_period: str | None`
- Consumes: existing `parse_question` contract.

- [x] Write failing tests for abbreviated months, two-digit years, numeric dates, number words, ampersand phrases, paraphrased analyses, category synonyms, multi-entity abbreviations, and typo tolerance.
- [x] Implement normalization and expanded parser rules; run new tests and full suite.
- [x] Commit.

### Task 2: Relative period resolution and transparent defaults

**Files:**
- Modify: `src/thoth/layer3/answer.py`
- Modify: `src/thoth/layer3/understanding.py`
- Test: `tests/test_input_robustness.py`

**Interfaces:**
- Consumes: `ParsedQuery.relative_period` values `latest:N`, `month:M`, `months:A-B`, `quarter:N`, `quarter:A-B`, `ytd`, `prev-year`.
- Produces: resolved `period_start`/`period_end`/`period_code` on parsed query and plan before retrieval.

- [x] Write failing tests for "last 6 months", "last September", month ranges without year, quarter ranges without year, and range queries returning trend instead of a single month.
- [x] Implement resolution anchored to latest loaded period for the selected slice; run tests.
- [x] Commit.

### Task 3: Richer LLM understanding under strict validation

**Files:**
- Modify: `src/thoth/layer3/agent.py`
- Test: `tests/test_agent.py` (or new `tests/test_agent_understanding.py`)

**Interfaces:**
- Consumes: `category_hierarchy(session)`, catalogue geographies/indicators, normalized question.
- Produces: `UnderstandAgent.parse(...) -> (ParsedQuery, detail)` accepting validated analysis/category/geography lists/parameters/clarification from the LLM.

- [x] Write failing tests for LLM-supplied analysis, category codes/names, multi-geography lists, query parameters, clarification, invalid-value rejection, and preservation of deterministic-analysis ownership.
- [x] Implement prompt schema, whitelist validation, merge rules, and notes.
- [x] Run targeted and full suites.
- [x] Commit.

### Task 4: Final verification

**Files:**
- Test: all tests; existing benchmark/full suite.

- [x] Run `.venv/bin/pytest -q`.
- [x] Run live/offline benchmark checks and task-relevant local API smoke without printing secrets.
- [x] Rebuild/restart local deployment if appropriate and verify `/ready`, mangled asks, history replay, and workflow output.
- [x] Commit plan doc and report results.

## Verification Results (2026-12-23)

- Full suite: `.venv/bin/pytest -q` → **242 passed, 1 skipped** (2 existing FastAPI deprecation warnings).
- Benchmark slice: `.venv/bin/pytest tests/test_mospi_benchmark12.py -q` → **12 passed**.
- Golden evaluation runner: `.venv/bin/python -m thoth.evals.runner` → **32/32 = 100.0%** across all groups.
- Local Docker deployment rebuilt and restarted with existing named volumes preserved; `/ready` returned 200 with database + auto-ontology checks ok.
- Live `/ask` deterministic smoke passed for `Oct '26` (`7.29`), `eating out` (`9.36`, category `11`), and `last 6 months` (`2026-05..2026-10` trend `6.09`, `latest:6`), each with valid claim validation, `/questions/{id}` replay, and `/agent-workflow` output.
- Live agent-enabled `/ask` smoke passed: LLM understanding attempt to narrow `eating out` to `11.1.1` was rejected with note, category `11` retained, answer accepted through understand → tools → answer → validation → evaluate, claim validation valid, and workflow nodes present.
- Existing question history remained accessible (pre-rebuild records listed by `/questions`).
- No secrets or `.env` contents were printed/inspected; pre-existing untracked files were left unstaged.
- Remote AWS deployment was not updated (deployment key `/tmp/opencode/thoth-deploy-key.pem` was absent).
