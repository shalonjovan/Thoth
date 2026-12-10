# Production Hardening — Full Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans task-by-task. Checkbox steps.

**Goal:** Remove every demo shortcut / simplified-fake part identified in the 2026-12-11 audit and make the platform production-ready: packaged deployment, migrations, secured API, async jobs, real complementary datasets, complete causal methods, AO compilation triggering, structured UI assets, and CI-grade tests.

**Architecture:** Same 3 layers and agent orchestration; production concerns added around them (config, security middleware, job queue, migrations, real connectors). No demo/fixture data on any default path — fixtures only behind explicit test/demo flags, never presented as data.

**Tech Stack:** existing Python/FastAPI/SQLAlchemy + PostgreSQL target, Alembic migrations, Docker Compose deployment, in-DB job queue with worker thread, NWIC/IMD official rainfall connector, LangGraph PC orientation, DiD/IV estimators.

**Spec:** `AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md` + audit inventory (2026-12-11 conversation).

## Global Constraints

- No fabricated data: unverifiable external endpoints stay explicitly disabled (never guessed URLs presented as working).
- Official vs external separation preserved; external estimates capped credibility < official.
- Deterministic core stays authoritative for numbers; LLM agents only understand/rewrite/evaluate.
- Every phase: tests green (`PYTHONPATH=src pytest -q`) + commit. No key material in repo (grep-verified).
- Disk-constrained host (~860MB free): no large docker image builds; compose validated with `docker compose config`, migration tested on temp DBs.

## Review Focus

1. Auth token set but a write endpoint reachable without it → tests must hit every mutating route unauthenticated expecting 401.
2. SSRF via /acquire fetch of search-result URLs pointing at private IPs → resolver must block before connect.
3. Job worker double-execution after restart (stale 'running' jobs) → reclaim on startup.
4. Migration drift: create_all schema vs alembic autogenerate mismatch → migration test compares metadata.
5. IMD aggregation silently mixing Daily Actual with Monthly Actual columns → connector test on recorded sample asserts monthly values.

---

## Phase 0 — Plan (this file) — commit `docs: production hardening plan`

## Phase 1 — Packaging, config, logging, migrations, CI
**Files:** `src/thoth/config.py` (validated EnvConfig: database URL, agent engine, auth token, semantic auto, AO/Jev/OpenRouter settings, log level), `Dockerfile`, `docker-compose.yml` (thoth + postgres; AO stack external), `.dockerignore`, `.github/workflows/ci.yml` (pytest on push), `alembic.ini` + `migrations/` (env.py wired to canonical metadata, baseline migration), `src/thoth/logging_setup.py` (structured JSON logs), `/health/live` + `/ready` (DB + AO checks).
**Tests:** config validation rejects bad values; migration upgrade creates schema on temp DB equivalent to create_all; /ready reports DB ok.

## Phase 2 — Security: auth enforcement, SSRF guard, rate limiting
**Files:** `src/thoth/security.py` (token auth dependency replacing ad-hoc checks; SSRF-safe fetcher: scheme allowlist, DNS resolve + private-IP block, size/timeout caps; robots.txt respect for external fetch), rate-limit middleware (per-IP token bucket, config), security headers middleware. Wire into app + external fetcher (replace bare urllib opens in external.py with guarded fetcher).
**Tests:** 401 matrix on mutating endpoints when token configured; private-IP URL blocked in unit test (resolver injected); rate limiter trips after N req/min (configurable low in test).

## Phase 3 — Async job queue
**Files:** `Job` model (kind, params, status queued/running/done/failed, result JSON, timestamps, lease), `src/thoth/jobs.py` (enqueue + worker thread loop with stale-running reclaim), `POST /jobs`, `GET /jobs/{id}`, `GET /jobs` endpoints; ingest/semantic/acquire kinds dispatch to existing services. UI polls job status for long ops.
**Tests:** enqueue ingest job (fake connector path via fixture spec) → poll done; failed job records error; restart reclaim covered by unit test of reclaim function.

## Phase 4 — Real complementary datasets (replace rainfall fixture)
**Files:** `src/thoth/layer1/connectors/imd_rainfall.py` (NWIC CKAN-verified IMD district daily CSV → streaming monthly aggregation per state, `Monthly Acutual` column, quintal-style transforms recorded as Transformation), `configs/sources/imd_rainfall.yaml` (real endpoint, official=true), RBI DBIE + AGMARKNET probes (verified endpoint or explicitly disabled with reason), suitability.md updated. Remove demo_rainfall from default ingest path (explicit `--with-fixture` only, tests opt-in). Causal screening picks the real IMD series when present.
**Tests:** connector against recorded CSV sample (monthly aggregation correctness, quintal-free units mm); live smoke test gated by env (skips offline).

## Phase 5 — Causal completeness
**Files:** `stats.py`: PC orientation (v-structures + Meek rules → directed sensitive edges), DiD estimator, IV/2SLS estimator; `discovery.py`: PC directed sensitivity in diagnostics/evidence, effect estimation wired for `did`/`iv` identification strategies; multi-geography screening in orchestrator (AI + TN + MH runs persisted as separate causal runs, graph scopes labelled).
**Tests:** PC orientation on synthetic collider/chain; DiD recovers known effect; IV recovers known effect; discovery with did identification produces estimate with CI (still not CAUSES unless strong-id rules met).

## Phase 6 — Auto Ontology compilation triggering
**Files:** `auto_client.py`: `trigger_compilation()` POST /api/semantic-compilation/trigger + `wait_until_calculated(timeout)` polling status; builder `build_auto(..., compile_if_stale=True)` triggers+waits when AO reports not calculated/stale, then exports. API surfaces compile status in /ontology/build response.
**Tests:** fake client records trigger call before export when status.calculated=False; live-gated test.

## Phase 7 — UI production structure
**Files:** split `static/index.html` inline JS/CSS into `static/app.js` + `static/app.css` (served by FastAPI), job polling for long operations, error/loading states, accessibility labels, no inline handlers. Keep vanilla (no build step) but modular files with cache-busting query version.
**Tests:** UI served contains new asset links; API stays compat.

## Phase 8 — Remove remaining demo defaults
**Files:** MospiCpiConnector default mode live (fixture only via explicit fixture_path/cache_dir); cli `ingest-fixture` kept but clearly test-only; release-status: DB-derived only (remove constant fallback path used in prod calls — answer always passes session; offline helper raises); causal demo geography from screening meta (no ALL_INDIA literals in demo path); `build_demo_graph` → rename `build_graph` keeping alias; remove demo rainfall references from causal service comments/defaults.
**Tests:** full suite green; grep audit for demo/fixture defaults in prod paths reviewed in PR description.

## Phase 9 — Final verification
Full pytest, eval runner (32/32), docker compose config validation, live server via compose-or-direct launch exercising every endpoint group (ask/agent, semantic run via job, acquire, ontology build auto), screenshot ontology+ask UI. Commit per phase throughout.
