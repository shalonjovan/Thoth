# Data-Derived CPI System

## Intent

Make Thoth answer the 12 MoSPI CPI benchmark questions through the normal
ingestion, query-understanding, planning, retrieval, calculation, and validation
path. Answers must reflect the data currently loaded into the system, not a
benchmark answer embedded in code, test data, UI text, or evaluation metadata.

## Goals

- Remove pinned assignment releases, benchmark numeric constants, fixed
  benchmark calendars, and snapshot-specific answer/revision text.
- Keep query execution general: the same operations must work for arbitrary
  loaded periods, geographies, categories, sectors, and hierarchy levels.
- Use loaded observations and release metadata for expected values and
  coverage-sensitive behavior.
- Preserve data provenance, revision history, refusal behavior, claim
  validation, and the existing weighted CPI implementation.
- Keep official CPI division weights as validated reference configuration;
  never infer or approximate missing weights.
- Exercise the production connector/ingestion/ask path with broad recorded
  source data when available. The local ignored `thoth.db`/`data/cache` is the
  current broad offline source; allow `THOTH_BENCHMARK_DATABASE_URL` to name a
  CI-provided equivalent. Do not create a small hand-authored dataset to
  satisfy the 12 questions.

## Non-goals

- Changing the official MoSPI source data or claiming that its current values
  match a historical snapshot.
- Fabricating external context when no external observations were acquired.
- Removing generic arithmetic tests that use arbitrary values to verify a
  mathematical property.
- Committing large ignored databases or caches as test fixtures.

## Constraints and choices

- Preserve the current `feat/weighted-cpi-statistics` work and keep Annexure
  5.3a values solely in the validated weights configuration.
- Remove every benchmark-specific answer value, expected value, expected
  answer fragment, benchmark date/calendar, fixture seed, and question-shape
  branch from runtime code, tests, evals, validation, UI, and current-facing
  documentation. A repository-wide audit must find and classify all matches,
  not just the already-known literals.
- Legitimate source/configuration facts are not benchmark-answer hardcoding:
  retain official weights with provenance, schema/indicator definitions,
  source identifiers, and the benchmark question text itself. Keep real
  recorded source snapshots only as source data for connector smoke tests,
  never as expected answers. Generic tests may use arbitrary values to test
  arithmetic, but may not assert pinned CPI snapshot values.
- Resolve current observations from release publication/revision metadata, not
  labels reserved for a benchmark.
- An explicit `revision_of` descendant supersedes its ancestor for overlapping
  keys. Among unrelated eligible releases, order by publication date, then
  ingestion-run start time, then a stable release identifier.
- Derive refresh periods from loaded coverage, caller-supplied backfill ranges,
  source metadata, or the current date. If a release schedule is not loaded,
  report that it is unavailable rather than printing a fixed due date.
- Query operations may have generic natural-language templates, but no
  benchmark-specific expected values, wording, periods, or fixture rows.
- The 12 question texts remain available as a benchmark input. Their expected
  observations/calculations are resolved from the loaded source data at run
  time.
- The recorded connector sample may remain for connector/ingestion smoke tests,
  but it is not the source of benchmark acceptance expectations.

## Success criteria

1. All 12 benchmark questions run through production `ask()` on the broad
   recorded MoSPI data and are answered or abstained according to actual
   coverage; numeric claims are checked against the loaded observations and
   derived operations.
2. No runtime, test, evaluation, or UI code contains benchmark answer values,
  a benchmark-specific pinned release, fixed historical coverage calendars,
  snapshot-specific revision copy, or benchmark-shaped parser/answer branch.
   A final repository-wide audit distinguishes allowed source/configuration
   facts from forbidden answer-specific literals.
3. Query operations generalize to different data-derived periods and slices.
4. Weighted outputs retain official-weight provenance, non-official labeling
   where applicable, and reconciliation checks.
5. The full test suite and deterministic evaluation pass without requiring
   network access or a miniature benchmark-crafted dataset. The dedicated
   broad-data test may skip with a clear reason when no broad store is
   configured; a directly requested benchmark/evaluation run fails clearly
   rather than reporting success without its required data.
