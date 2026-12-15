# Thoth — AI-First Statistical Intelligence Platform: short report

*Submission for the SSN/New Ventures internship assignment (14 Dec 2026).
AI coding assistants were used throughout the build under human direction
(architecture decisions, data-source probing, and verification were driven
and checked by the author); every number below was reproduced by running
the system, not copied from a specification.*

## 1. What was built

A working slice of all three layers of the proposed platform, anchored on
MoSPI CPI (base 2024 = 100) from eSankhyiki, plus RBI and IMD datasets as
complementary evidence. The defining design rule: **deterministic code owns
every number** (retrieval, statistics, graph constraints, validation);
LLM agents only understand questions, phrase validated answers, and
evaluate them. Where evidence ends, the system abstains or clarifies
instead of guessing.

- **Layer A — Data Foundation.** Spec-driven federated connectors (MoSPI
  CPI API, RBI DBIE API, IMD rainfall via NWIC/state packages and IMD Pune
  tables, manual CSV, web acquisition) publish into one canonical model:
  sources, datasets, releases (vintages preserved: provisional ≠ final ≠
  absent), indicators, geographies, periods, units, observations, runs,
  immutable raw snapshots. Loads are idempotent (payload-hash dedup),
  validated (bad loads quarantine instead of publishing), and partial
  loads publish only the slices that succeeded — the catalogue dedups
  per logical key across releases, so an absent slice stays absent and
  the IR layer abstains on it rather than interpolating.
- **Layer B — Semantic.** (A) Ontology: NVIDIA Auto Ontology's compiled
  semantic layer exported live from the author's AO stack (11 terms /
  122 attributes) plus deterministic canonical concepts. (B) Causal
  evidence: correlation with BH-FDR, Granger tests, PC-stable skeleton +
  orientation, GES BIC search, ADF/KPSS stationarity, split-half
  robustness — every edge carries relation type, evidence status, lag,
  scope, and sign as *separate* fields. Nothing is labelled `CAUSES`
  without a recorded identification strategy (DiD and IV/2SLS estimators
  are implemented for that purpose); on the data loaded today the honest
  result is supported associations plus predictive edges, and zero causal
  claims. (C) A unified knowledge graph merging ontology + causal
  evidence by canonical IDs, versioned, updated incrementally by a
  Semantic Orchestrator agent. Live graph (main deployment): ~2,200 nodes.
- **Layer C — Information Retrieval.** A LangGraph agent workflow
  (Understand → deterministic plan/retrieve/calculate/validate → Answer →
  Evaluator, with failure falling back to the validated deterministic
  draft). Every answer carries an evidence bundle: observation IDs,
  units, release status, the exact query, calculations, graph evidence,
  and validation results. External web data (e.g. actual ₹ prices, which
  CPI does not publish) is stored separately from official data and cited
  only as a corroborated estimate when ≥3 independent domains agree.

## 2. Must-pass gates (PDF §4) — verified 16 Dec 2026

| Gate | Result | Evidence |
|---|---|---|
| Runs from README < 15 min | **Pass — 230 s** | Fresh `git clone` → cold `docker compose build --no-cache` (83 s) → `up` → `/ready` 200 at t=230 s including first-start golden-fixture load, live anchor ingest and graph build. |
| Four check values reproduced | **Pass — 4/4** | All India Oct-2026 110.05/6.09 % (provisional); Sep-2026 109.49/5.54 % (final); Food & beverages Oct-2026 112.78/8.51 %; Tamil Nadu Oct-2026 111.01/7.29 %. Verified live on a fresh clone and on the main deployment. The assignment fixture is pinned as a `golden:` release (as on 3 Dec 2026); when the live API later revised the Oct-2026 index to 110.06 (16 Dec 2026), both versions were preserved and the answer showed the fixture value with an explicit source-revision note. |
| No secrets committed | **Pass** | Tracked-file scan: no key patterns, no `.env`/DB/key files. `.gitignore` covers secrets, local DBs, raw data. All credentials are env/.env-only and hot-swappable. |

One-command setup (README): `THOTH_POSTGRES_PASSWORD=<local-dev> docker compose up --build -d`
then `curl localhost:8000/ready`. A pip/uvicorn path and full-backfill
commands (`ingest-live --broad` = all 37 CPI geographies) are documented
in the README; the bootstrap loads the anchor slice set (All India +
Tamil Nadu × Combined) so startup stays bounded.

## 3. Evaluation results

- **Unit/integration suite:** 154 passed, 1 skipped (`PYTHONPATH=src pytest -q`).
- **Golden set** (`evals/golden_questions.json`, 32 questions incl. the
  four assignment benchmarks): **32/32 deterministic** — must-pass 4/4,
  factual 4/4, trend 4/4, hierarchy 4/4, quality 2/2, refusal 3/3,
  ambiguity 2/2, causal 7/7, complementary 2/2 (`evals/latest_results.json`).
- **Guardrails demonstrated:** refuses CPI for unloaded geography/months
  instead of inventing values; reports today's CPI index as an index
  (not a ₹ price) when asked for prices; never lets a causal hypothesis
  edge license "due to" wording (validator blocks it); unit-correct
  phrasing (index points vs percentage points vs mm).

## 4. Source quirks found (and handled)

- MoSPI's API is flaky under burst load (intermittent connection resets,
  verified by probing). The connector therefore retries per page with
  bounded backoff, retries failed slices sequentially, and publishes
  partial loads per-slice (see §1) instead of failing whole loads.
- Live CPI geography coverage is a slice parameter (`state_code`):
  All-India-only fetching silently misses state check values (this bug
  was found by the fresh-clone gate and fixed — Tamil Nadu is
  `state_code=31`).
- Oct-2026 is provisional until the 14 Dec 2026 release; the catalogue
  derives provisional periods from release vintages, not a hard-coded
  calendar, and answers say so.
- The live MoSPI API revised the Oct-2026 All India Combined index from
  110.05 to 110.06 between 9 and 16 Dec 2026 (inflation unchanged at
  6.09 %). Per the brief, the 3-Dec-2026 values are pinned as the golden
  fixture release and the live source version is stored as a linked
  revision (`revision_of`); answers reproduce 110.05 and explicitly cite
  the 110.06 live revision instead of silently swapping the value.
- IMD coverage is uneven by source: NWIC packages cover most states;
  Lakshadweep/J&K use official IMD Pune subdivision series; Andaman's
  historical series exists only as a labelled gridded areal estimate
  (exhaustive probing documented in `configs/datasets/suitability.md`);
  no public Ladakh UT-level historical series was found anywhere.

## 5. Known limits (honest)

- Jev (TypeSafe) extraction is billing-blocked (HTTP 402, workspace
  balance empty); a deterministic regex extractor is active meanwhile.
  Activation is a balance top-up — zero code change (keys reload from
  env/.env per request).
- LangSmith tracing is wired but inactive (no API key available).
  Mandi prices are live via the data.gov.in Agmarknet resource API
  (registered key; Dec-2026 snapshot ingested as mean modal ₹/kg by
  state — the resource is a rolling current-day snapshot, so history
  accumulates only from daily ingests going forward). The Agmarknet 2.0
  portal API remains captcha-gated upstream
  (`TOKEN_OR_CAPTCHA_REQUIRED`, probed live) — its connector is built
  and unit-tested for when a captcha token is available.
- The 3-minute demo video is recorded by the author from `docs/DEMO.md`
  (runbook + two demo questions, incl. one handled failure).

## 6. Road to totality

Complete Layer A: scheduled refreshes per dataset, approval workflow for
new specs. Layer B: add WPI-fuel/crude datasets so the crude→fuel→
transport→inflation traversal has data (today's edges are CPI-internal
associations; causal claims await identification, e.g. DiD around a
fuel-price shock). Layer C: promote the external-estimate loop to
AGMARKNET once keyed, broaden golden evals per added dataset, and move
rate-limiting to the gateway for multi-worker serving. The architecture
(agents + typed deterministic tools + evidence bundles) is unchanged by
any of these steps.
