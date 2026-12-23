# AI-First Statistical Intelligence Platform (Thoth) Implementation Plan

> Historical plan, superseded for current CPI behavior and evaluation by
> `2026-12-23-data-derived-cpi-system.md`. Its snapshot figures and fixture
> requirements describe past work, not current runtime requirements.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the complete 3-layer working slice in `AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md` in this repo (`thoth`): Layer 1 generic data foundation (MoSPI CPI anchor + 1 complementary dataset), Layer 2 semantic intelligence (ontology A + causal evidence B + unified KG C), Layer 3 IR (understand → plan → retrieve/calculate → graph-reason → validate/answer), FastAPI + minimal UI, golden evals, per-phase commits.

**Architecture:** Python package `thoth` (`src/thoth/`), SQLAlchemy canonical store (SQLite default for zero-infra dev/tests, PostgreSQL via `DATABASE_URL`), declarative YAML source specs, deterministic tools for all numbers/graph constraints, LLM only as an optional adapter behind an interface (default offline deterministic generation — no key required to run/test). NVIDIA Auto Ontology in `~/coding/projects/ontology/auto-ontology` is treated as an inspected reference/adapter boundary (its retrieval/SQL/causal-validation patterns are mirrored), NOT vendored/forked in this repo.

**Tech Stack:** Python ≥3.11, FastAPI, SQLAlchemy 2, Pydantic 2, pandas/numpy, PyYAML, pytest; statsmodels/scipy/pgmpy declared as optional causal extras with pure-numpy Granger/correlation fallbacks so the suite passes without them.

**Spec:** `AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md` (Parts I–XII; appendices preserved there). Reference code inspected: `~/coding/projects/ontology/ingest/{load_mospi_cpi,build_causal_graph,evaluate_sample_questions,evaluate_causal_ab,analyze_causal_ab}.py`, `auto-ontology/auto_ontology/retrieval/text_to_sql/react/`, `auto-ontology-causal-ab-final-report.md`.

## Global Constraints

- CPI base 2024=100 (MoSPI) is the factual anchor; benchmark values (3 Dec 2026): AllIndia·Combined Oct2026 idx 110.05 / infl 6.09% (provisional), Sep2026 109.49 / 5.54% (final), Food&beverages Oct2026 112.78 / 8.51%, TamilNadu·Combined Oct2026 111.01 / 7.29%.
- Relation type (`PART_OF|CORRELATED_WITH|PREDICTS|INFLUENCES|CAUSES`) is NEVER conflated with evidence status (`REJECTED|ASSOCIATION_SUPPORTED|CAUSAL_HYPOTHESIS|CAUSAL_EFFECT_SUPPORTED`). Granger ⇒ `PREDICTS` at most; only identifiable effect estimation ⇒ `CAUSES`/`CAUSAL_EFFECT_SUPPORTED`.
- Never silently aggregate/interpolate/overwrite: immutable raw snapshots (sha256), release vintage preserved (provisional ≠ final ≠ missing ≠ zero), every transform recorded.
- Compatible-series rule: no comparison across mismatched geography/period/frequency/unit/base/measurement — validator must reject, not guess.
- Every numerical claim traceable to observation IDs + reproducible calculation in an evidence bundle; insufficient evidence ⇒ clarify/abstain/qualify.
- Depth > breadth: 1 anchor (CPI) + 1 complementary dataset family done properly beats many adapters.

## Review Focus

1. Ambiguous "did inflation increase in June?" (YoY vs MoM unspecified) → must clarify, never silently assume.
2. Causal question over a `CAUSAL_HYPOTHESIS` edge → wording checker must block "caused by" phrasing.
3. Monthly CPI vs annual complementary series forced into a causal test → compatibility check must refuse the pairing.
4. Provisional Oct-2026 value presented as final (or a missing month presented as 0) → release-status validator must catch it.
5. Duplicate/repeated ingestion of the same release → idempotency key must make the second run a no-op (`NO_NEW_RELEASE`-style), not duplicates.

---

## Phase 0 — Plan & scaffold  (commit: `docs: phased implementation plan`)

**Files:** `docs/superpowers/plans/2026-12-09-thoth-platform.md` (this file), `README.md`, `pyproject.toml`, `.gitignore`, `src/thoth/__init__.py`
**Deliverable:** runnable empty package; `python -m pytest` collects (0 tests OK).

## Phase 1 — Canonical model, storage, source/dataset registry  (commit: `feat(layer1): canonical statistical model + registry`)

**Files:** `src/thoth/canonical/models.py` (SQLAlchemy: DataSource, Dataset, DatasetRelease, Indicator, Geography, TimePeriod, Unit, ClassificationNode, Observation, IngestionRun, RawSnapshot, Transformation, Approval, DatasetRelation/Crosswalk), `src/thoth/canonical/store.py` (engine/session, `init_db`, latest-approved + as-of views), `src/thoth/registry/{spec.py,loader.py,sources/*.yaml}` (versioned declarative source specs; secrets by env-ref only), `configs/sources/mospi_cpi.yaml`, `configs/sources/demo_rainfall.yaml`
**Tests:** `tests/test_canonical_store.py` — round-trip insert/query; release vintage supersede-not-erase; as-of view; spec schema validation rejects secret literals.

## Phase 2 — Layer 1 ingestion: connectors, validation, publication  (commit: `feat(layer1): connectors + ingestion pipeline (MoSPI CPI)`)

**Files:** `src/thoth/layer1/{connectors/base.py,connectors/mospi_cpi.py,connectors/manual_csv.py,ingestion.py,validation.py,catalogue.py,provenance.py}`, `scripts/ingest_cpi.py`, `tests/test_layer1_ingestion.py`, `tests/test_layer1_failures.py`
**Interfaces:** `Connector.fetch(spec, params) -> FetchResult(raw_bytes, records, status)` with statuses `SUCCESS|NO_NEW_RELEASE|RETRYABLE_FAILURE|SCHEMA_CHANGE|QUALITY_FAILURE|ACCESS_DENIED|PARTIAL_LOAD`; `IngestionService.run(dataset_id, params) -> IngestionRun` (snapshot→parse→normalise→validate→stage→publish/quarantine, idempotent by payload hash).
- MoSPI CPI connector mirrors `ontology/ingest/load_mospi_cpi.py` (`https://api.mospi.gov.in/api/cpi/getCPIData`, paged `limit=100`, state/sector/month slices) but writes the generic canonical model. Offline fixture path (recorded JSON under `tests/fixtures/`) so CI needs no network; live run is opt-in (`--live`) and must reproduce the 4 benchmark values.
- Complementary dataset: `manual_csv` connector + a clearly-labelled **fixture** monthly rainfall-shaped series (`configs/datasets/demo_rainfall_monthly.csv`, header-marked `UNOFFICIAL_FIXTURE`) used only to demonstrate compatibility checks + causal pipeline end-to-end. No synthetic data is ever presented as official.

## Phase 3 — Layer 2A ontology generation & management  (commit: `feat(layer2-a): ontology generation, mapping, validation`)

**Files:** `src/thoth/layer2/ontology/{models.py,generator.py,auto_ontology_adapter.py,validation.py}`, `tests/test_ontology.py`
**Interfaces:** `OntologyBuilder.build(dataset, existing=None) -> OntologyArtifact(version, concepts, mappings, relations, provenance)`; deterministic generator from canonical metadata (Auto-Ontology-style concepts/metrics/hierarchies from dataset+indicator+geography+time+classification metadata) with an `AutoOntologyAdapter` protocol documenting the inspected NVIDIA boundary (`auto_ontology/retrieval/...`, semantic compile) — adapter is an interface + import-guarded stub, never a hard dependency. Validation: missing concepts, broken mappings, duplicate canonical IDs → quarantine list, human-review flag.

## Phase 4 — Layer 2B causal discovery & evidence assessment  (commit: `feat(layer2-b): causal discovery + enhanced evidence assessment`)

**Files:** `src/thoth/layer2/causal/{models.py,prepare.py,discovery.py,evidence.py,classify.py}`, `tests/test_causal.py`
**Interfaces:** `discover(series_map, constraints) -> list[RelationshipArtifact]`; `assess_evidence(...)` implementing the 4 enhancements: (A) confounder candidates — common-neighbour flagged only when direction/time/domain check passes, mediator/collider explicitly excluded; (B) robustness — split-half + lag sensitivity, stability recorded; (C) effect estimation — attempted only with a recorded identification strategy, else `estimated=false, reason=...`; (D) temporal/lag-aware properties on every edge. Stats: Pearson/Spearman + BH-FDR ⇒ `CORRELATED_WITH/ASSOCIATION_SUPPORTED`; lagged Granger (statsmodels if present, else numpy OLS F-test) ⇒ `PREDICTS`; Granger+expert+robust+no-unresolved-confounder ⇒ `INFLUENCES/CAUSAL_HYPOTHESIS`; `CAUSES/CAUSAL_EFFECT_SUPPORTED` only from (C). Stationarity (ADF/KPSS when available) recorded, never hidden. Frequency/geography/unit compatibility pre-check refuses mismatched pairings.

## Phase 5 — Layer 2C unified knowledge graph + incremental updates  (commit: `feat(layer2-c): unified KG integration + versioning`)

**Files:** `src/thoth/layer2/graph/{models.py,integrate.py,traverse.py,incremental.py}`, `tests/test_graph.py`
**Interfaces:** `GraphIntegrator.publish(ontology_v, causal_v) -> GraphVersion` — canonical-ID node reuse, same-meaning edge merge preserving all provenance, different-meaning edges kept distinct (`PART_OF` ≠ `INFLUENCES`), conflicts preserved (never silently overwritten), unresolved-ref/duplicate validation. Independent versions for ontology / causal / unified graph with parent+dependency links. `incremental_update(new_dataset)` evaluates new–new + new–existing only, selectively reopens old–old edges with recorded reason. Traversal API: `neighbors(concept, relation_types, scope)`, `paths(a, b, max_depth)` returning edge evidence+status per hop.

## Phase 6 — Layer 3 IR: understand → plan → execute → reason → validate  (commit: `feat(layer3): IR planner, deterministic execution, claim validators`)

**Files:** `src/thoth/layer3/{understanding.py,planning.py,retrieval.py,statistics.py,reasoning.py,validation.py,answer.py,llm.py}`, `tests/test_ir.py`, `tests/test_ir_guardrails.py`
**Interfaces:** `QueryUnderstanding.parse(question, context=None) -> ParsedQuery(intent, measurement, geography, period, category, ambiguities)` (intents: LOOKUP/COMPARISON/TREND/EXPLANATION/CAUSAL_ANALYSIS/PREDICTION/METHODOLOGY/DATA_QUALITY/AVAILABILITY); `StatisticalPlanner.plan(parsed, catalogue, graph) -> TypedPlan` (typed, machine-checkable; `missing_datasets` routed to Layer 1 handoff record); deterministic `statistics.py` (YoY/MoM/change/contribution-share — LLM never invents numbers); graph reasoning checks scope/lag/status per edge; validators: data / statistical / claim (causal-language gate); `Answer` contract = direct answer + values/units + context + sources/release + method + graph evidence + caveats, or `CLARIFY`/`ABSTAIN` with reason. Optional LLM adapter (`THOTH_LLM_*` env) only phrases the validated evidence bundle.

## Phase 7 — API + UI  (commit: `feat(api): FastAPI service + minimal UI`)

**Files:** `src/thoth/api/app.py`, `src/thoth/api/static/index.html`, `scripts/run_api.py`, `tests/test_api.py`
**Endpoints:** `GET /health`, `GET /catalogue`, `GET /datasets/{id}`, `POST /ingest/{dataset_id}`, `GET /graph/{version}`, `POST /ask` (evidence-bundle JSON), `GET /evals/latest`. UI: single page — ask box, answer+evidence pane, catalogue/graph-version pane. No secrets in repo; auth = header-ready stub documented, not enforced locally.

## Phase 8 — Evaluation, failure injection, demo  (commit: `feat(eval): golden set, failure injection, demo docs`)

**Files:** `evals/golden_questions.json` (≥30: must-pass benchmarks, factual, trend, hierarchy, quality, ambiguity, refusal, causal-language cases — adapted from `ontology/ingest/evaluate_sample_questions.py` + causal set), `src/thoth/evals/runner.py` (deterministic scorer: numbers, entities, refusal language, causal-claim gate; paired McNemar/Wilson summary mirroring `analyze_causal_ab.py`), `tests/test_failure_injection.py` (timeout/429/partial-page/schema-drift/duplicate-release/missing-period/rejected-edge/model-unavailable → retry/quarantine/clarify/abstain), `docs/DEMO.md`, `README.md` final.
**Deliverable:** `python -m thoth.evals.runner` (or `thoth-eval` script) prints accuracy-by-group + failures; demo script answers 1 factual + 1 explanation question end-to-end.

## Verification (every phase)

`python -m pytest -q` green before commit; ingestion idempotency + 4 CPI benchmarks asserted in tests; no phase claims `CAUSES` without effect estimation.

## Out of scope (explicit)

Vendoring/forking NVIDIA Auto Ontology; Neo4j/vector DB infra; every MoSPI/external connector (framework + CPI + 1 manual-CSV family only); production auth/scheduling deployment; LLM-required paths (all core paths run offline).
