# Data-Derived CPI System Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove pinned benchmark answers and make all 12 CPI benchmark questions resolve through Thoth's general production data path.

**Architecture:** Generalize release selection and freshness first, then represent analytical requests as data-independent operations over catalogue-backed slices. Migrate evaluation to resolve expectations from loaded observations and validate evidence, and finally remove stale snapshot copy and assertions.

**Tech Stack:** Python 3.11+, SQLAlchemy, Pydantic, pytest, FastAPI, recorded MoSPI connector data.

**Spec:** `docs/superpowers/specs/2026-12-23-data-derived-cpi-system.md`

## Global Constraints

- Do not modify or discard existing uncommitted weighted-statistics work.
- Do not add expected benchmark values, benchmark-crafted rows, pinned-answer text, or fixed benchmark date ranges.
- Audit all runtime, tests, evaluations, validation, UI, and current-facing docs for benchmark-specific hardcoding—not only the values already identified. Record any retained literal as allowed source/configuration data or remove it.
- Keep official Annexure 5.3a weights as validated reference configuration; do not infer missing weights.
- Keep the normal connector → ingestion → `ask()` path as the benchmark execution path.
- Never read, log, or expose `.env`, provider keys, or API-token files.
- Do not commit or copy large ignored databases/caches into tracked fixtures.
- Use `.venv/bin/pytest` and `.venv/bin/python` for verification.

## Review Focus

- **Partial coverage or a missing period:** must not be interpolated or silently substituted. Pin in the coverage-aware query tests.
- **Equal publication dates or revised source values:** current-view selection must remain deterministic and preserve both releases. Pin in release-version tests.
- **No source release calendar:** answer must say schedule metadata is unavailable, not produce a stale date. Pin in release-quality tests.
- **Categories and dimensions absent from a slice:** general operations must either use loaded values or abstain, not fill with defaults. Pin in generic-operation tests.
- **Broad benchmark data absent from a checkout:** benchmark tests must not fall back to a handmade tiny dataset. Pin in the benchmark harness setup test.

---

### Task 1: Replace pinned release behavior with generic revision semantics

**Files:**
- Delete: `src/thoth/layer1/golden.py`
- Modify: `src/thoth/layer1/ingestion.py`, `src/thoth/layer1/catalogue.py`, `src/thoth/canonical/store.py`, `src/thoth/layer1/cli.py`, `src/thoth/layer3/answer.py`
- Delete: `configs/fixtures/mospi_cpi_assignment_2026-12-03.json`
- Replace: `tests/test_golden_fixture.py` with generic release tests

**Interfaces:**
- Ingestion remains `IngestionService.run(spec, connector, params=None, operator="system", publish=True)`.
- Current-view readers continue using `find_observation()` and `latest_observations()`.
- A changed overlapping release links `DatasetRelease.revision_of` to the newest prior published release whose logical observation keys changed; an additive release is not labeled a revision. An explicit revision descendant supersedes its ancestor; unrelated same-day ties use ingestion-run time and a stable release identifier.
- Answer evidence may note a revision only when the selected release has a generic `revision_of` relationship; historical versions remain stored and queryable.

- [ ] **Step 1: Write failing tests** `test_current_view_prefers_revision_descendant_over_ancestor`, `test_current_view_breaks_unrelated_same_day_ties_by_ingestion_time`, `test_answer_evidence_reports_generic_revision_relationship`, and `test_ingestion_links_only_changed_overlapping_release_as_revision`. Assert an explicit revision descendant wins over its ancestor, unrelated releases use publication date then ingestion-run time then stable release ID, prior observations remain queryable, changed overlapping keys link to the newest prior release, answer evidence reports both source release IDs and values, and a release containing only new keys has no `revision_of`.
- [ ] **Step 2: Run those tests** with `.venv/bin/pytest tests/test_release_revisions.py tests/test_canonical_store.py tests/test_layer1_ingestion.py -q`; confirm current-view ordering or revision-link assertions fail.
- [ ] **Step 3: Implement generic release ranking and revision detection** in `store.py`/`ingestion.py`; remove golden auto-seeding, command, labels, constants, and fixture lookup.
- [ ] **Step 4: Re-run the focused tests** and then `.venv/bin/pytest tests/test_release_revisions.py tests/test_canonical_store.py tests/test_layer1_ingestion.py -q`; confirm both current and historical views are data-derived.

### Task 2: Derive refresh slices and release metadata

**Files:**
- Modify: `src/thoth/layer1/connectors/mospi_cpi.py`, `src/thoth/layer1/refresh.py`, `src/thoth/layer1/cli.py`, `src/thoth/canonical/constants.py`, `src/thoth/layer1/ingestion.py`
- Modify: `src/thoth/api/app.py`, `src/thoth/jobs.py`, `src/thoth/layer3/answer.py`, `src/thoth/api/static/app.js`
- Modify: `scripts/fetch_mospi_broad.py`, `scripts/ingest_broad.py`
- Test: `tests/test_layer1_ingestion.py`, `tests/test_ir.py`, `tests/test_api.py`

**Interfaces:**
- Caller-supplied `slices` remains a sequence of `(state_code, sector_code, year, month)` tuples.
- Connector defaults derive geographic/sector codes from canonical/source metadata and period bounds from explicit parameters, loaded coverage, or the last completed period.
- Release-due answers use loaded release metadata; absent schedule metadata is represented as unavailable.

- [ ] **Step 1: Write failing tests** `test_live_slices_follow_explicit_period_and_source_dimension_metadata`, `test_live_slices_can_continue_from_loaded_coverage_to_last_completed_period`, `test_live_slices_without_loaded_coverage_default_to_latest_completed_period`, and `test_quality_answer_does_not_invent_a_release_date`. Use non-benchmark dates and assert generated periods follow the requested/loaded range, all configured codes are represented, and missing schedule metadata produces an unavailable note.
- [ ] **Step 2: Run those tests** with `.venv/bin/pytest tests/test_refresh_data_derived.py -q`; confirm fixed date/status behavior is exposed.
- [ ] **Step 3: Replace fixed calendars and due-date constants** with parameter-, coverage-, source-, or current-date-derived logic; remove snapshot-specific UI copy.
- [ ] **Step 4: Re-run those tests** and `.venv/bin/pytest tests/test_layer1_ingestion.py tests/test_ir.py tests/test_api.py tests/test_hardening.py -q`; verify no fixed historical window or release due date is used for a default refresh/answer.

### Task 3: Execute general data-backed analytical operations

**Files:**
- Create: `src/thoth/layer3/operations.py`
- Modify: `src/thoth/layer3/understanding.py`, `src/thoth/layer3/answer.py`, `src/thoth/layer3/agent.py`
- Test: `tests/test_operations.py`, `tests/test_input_robustness.py`, `tests/test_weighted_statistics.py`

**Interfaces:**
- Add `StatisticalRequest` to `understanding.py` with `operation`, `dimensions`, `filters`, `group_by`, `aggregation`, `comparator`, `threshold`, and `excluded_codes` fields. Supported operations are `lookup`, `series`, `rank`, `compare`, `threshold`, `group_count`, `period_aggregate`, and `weighted`.
- Add `execute_statistical_request(session: Session, dataset_code: str, indicator_code: str, parsed: ParsedQuery) -> dict` to `operations.py`; return a JSON-safe result with `answer`, `computed_numbers`, `observations`, `calculations`, and any operation-specific evidence.
- Resolve names and hierarchy descendants from the loaded classification catalogue; do not use benchmark-specific category aliases or category-code defaults.
- Execute reusable operations for lookup, series/listing, ranking, comparison, threshold filtering, grouped counts, period aggregation, and validated weighted calculations.
- All output values and observation evidence come from catalogue/store results; templates format computed results and metadata.

- [ ] **Step 1: Write failing tests** `test_rank_operation_uses_loaded_geographies`, `test_group_count_uses_loaded_hierarchy`, `test_period_aggregate_uses_only_loaded_months`, and `test_missing_operation_inputs_abstain`. Seed test records via the normal ingestion interface using values unrelated to CPI benchmark values; derive expected results from those ingested records.
- [ ] **Step 2: Run `.venv/bin/pytest tests/test_operations.py tests/test_input_robustness.py -q`** and confirm the typed request and reusable executor are absent.
- [ ] **Step 3: Implement the typed request and executor**; replace fixed colloquial category mappings/default category codes and benchmark-specific handler branches while preserving generic weighted-statistics semantics and evidence shape.
- [ ] **Step 4: Re-run operation/parser tests and `.venv/bin/pytest tests/test_weighted_statistics.py -q`**; require reconciliation and claim-validation evidence wherever a weighted result is computed.

### Task 4: Make benchmark and evaluation expectations data-derived

**Files:**
- Replace: `evals/golden_questions.json` with `evals/questions.json`
- Modify: `src/thoth/evals/runner.py`
- Replace: `tests/test_mospi_benchmark12.py`
- Create: `tests/test_eval_runner.py`
- Modify: `tests/conftest.py` only if needed to keep API smoke data separate from benchmark acceptance data

**Interfaces:**
- The 12 benchmark question strings remain the input set; `expected_values` and pinned expected answer text are removed.
- Benchmark execution uses `ask(session, question, {"agent": False})` on a broad loaded MoSPI database located by an explicit test setting or the existing local store.
- Resolve expected source observations and derived operation results from the same current-view database using independent checks; verify status, provenance/evidence, calculations, and claim validation.
- The runner accepts `--questions <path>` and defaults to `evals/questions.json`.
- Use `THOTH_BENCHMARK_DATABASE_URL` or the existing local `thoth.db` for broad offline data. If neither is available, the dedicated broad-data integration test reports a clear skip and a directly requested evaluation exits with a clear error; neither path creates a small handcrafted benchmark substitute.

- [ ] **Step 1: Write failing tests** `test_benchmark_expectations_are_resolved_from_store`, `test_eval_schema_rejects_pinned_expected_values`, and `test_benchmark_runner_never_seeds_handcrafted_cpi_rows`. Assert evaluator expectations come from DB queries, static expected numeric/text answer fields are rejected, and absent broad data causes a skip instead of a handcrafted substitute.
- [ ] **Step 2: Run `.venv/bin/pytest tests/test_mospi_benchmark12.py tests/test_eval_runner.py -q`** and confirm the static scorer/fixture seeding fail these assertions.
- [ ] **Step 3: Remove pinned expected values and fixture-specific evaluation setup**; implement source/evidence agreement and independent derived-result checks, and rename the runner option to `--questions`.
- [ ] **Step 4: Run the 12-question path on available broad recorded data** and `.venv/bin/python -m thoth.evals.runner --questions evals/questions.json --out /tmp/opencode/thoth-eval-results.json` without external network/model calls.

### Task 5: Remove stale snapshot assertions and documentation

**Files:**
- Audit and modify as needed: all `tests/**/*.py`, including `tests/test_layer1_ingestion.py`, `tests/test_layer1_failures.py`, `tests/test_ir.py`, `tests/test_agent_understanding.py`, `tests/test_external.py`, `tests/test_broad_ingest.py`, `tests/test_canonical_store.py`, `tests/test_hardening.py`, and `tests/test_weighted_statistics.py`
- Modify: `README.md`, `docs/REPORT.md`, `docs/DEMO.md`, `docs/pitch-deck.md`, `docs/superpowers/plans/2026-12-09-thoth-platform.md`

- [ ] **Step 1: Write or adapt regression tests** so source snapshot values are read from recorded source data and generic arithmetic tests use arbitrary inputs; remove every assertion of a pinned CPI answer from all test modules.
- [ ] **Step 2: Run the full test suite** with `.venv/bin/pytest -q`; identify any remaining pinned answer/date/calendar dependency, including in less obvious test modules.
- [ ] **Step 3: Update current-facing docs** to describe data-derived expectations and current-view release semantics; clearly mark historical plan content as superseded where rewriting would falsify history.
- [ ] **Step 4: Run the full test suite and deterministic evaluation**, then audit all runtime/tests/evals/validation/UI/current docs for benchmark values, dates, expected text, special-case routes, and fixture seeds. Document intentionally retained official source/configuration facts and confirm none are used as answer expectations.

### Task 6: Final verification

**Files:** No intended code changes; only fix issues revealed by verification in their owning task.

- [ ] Run `.venv/bin/pytest -q`.
- [ ] Run `.venv/bin/python -m thoth.evals.runner --questions evals/questions.json --out /tmp/opencode/thoth-eval-results.json`.
- [ ] Run the 12-question production-path check against the broad recorded store without printing secrets.
- [ ] Confirm the weighted-statistics suite still validates official source provenance, non-official labeling, and rounding-tolerance reconciliation.
- [ ] Re-run the repository-wide hardcoding audit and report retained official source/configuration data separately from runtime/test answer expectations.
