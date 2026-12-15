# Demo — Thoth end-to-end (handbook §40 first milestone)

## Run it

Docker (one command, bootstraps the CPI anchor live on first start):

```bash
THOTH_POSTGRES_PASSWORD=thoth-local-dev docker compose up --build -d
curl http://127.0.0.1:8000/ready
```

Local pip alternative:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
python -m thoth.layer1.cli ingest-live --dataset mospi_cpi   # live CPI anchor (AI + TN, Combined)
python -m thoth.evals.runner --compare                       # golden eval (treatment vs baseline)
uvicorn thoth.api.app:app --port 8000                        # http://127.0.0.1:8000 (UI + /ask)
```

Production bootstrap (`THOTH_BOOTSTRAP_MODE=live`, the Docker default) loads
the pinned assignment golden fixture (recorded live snapshot, values as on
3 Dec 2026) AND immediately live-ingests the current CPI anchor from
eSankhyiki (All India + Tamil Nadu × Combined). If eSankhyiki has since
revised a value, both vintages are kept: the pinned fixture remains the
check value and the live source version is stored as a linked revision and
cited in the answer. The live anchor is never replaced by fixture data —
tests/evals use `live=False` explicitly. Full backfills
(37-geography CPI via `--broad`, IMD, RBI) are operator-initiated.
Default store: SQLite `thoth.db` locally, PostgreSQL under Docker; set
`THOTH_DATABASE_URL` to switch. No LLM key is needed for any core path —
set `THOTH_LLM_API_KEY` + `THOTH_LLM_MODEL` (+ optional `THOTH_LLM_BASE_URL`)
to enable optional phrasing of validated answers only.

## The two demo questions

1. **Factual** — "What was the CPI index and inflation for All India,
   Combined sector, in October 2026?" → index 110.05, inflation 6.09%,
   release status **provisional**, with observation IDs in the evidence
   bundle. (Assignment benchmarks verified live against eSankhyiki.)
2. **Explanation** — "Why did food inflation increase between January 2026
   and June 2026, and which factors contributed?" (answer with
   `context={"measurement": "YOY_INFLATION"}` to resolve the YoY/MoM
   ambiguity explicitly) → observed movement first, then graph evidence
   with relation type + evidence status + lag + scope per edge, then the
   caveat: CPI alone cannot establish why; a hypothesis edge is not an
   established cause; movement size is not causal contribution.

## What the causal layer actually found (honest result)

On the broad 22-month CPI data, the demo causal run screens GEN + all
12 divisions (CPI index log-changes, All India) plus one mechanism-based
test (rainfall fixture -> food index): 182 ordered Granger pairs and 91
contemporaneous correlations under BH-FDR (q<0.10) produced 25 supported
edges — 24 `CORRELATED_WITH / ASSOCIATION_SUPPORTED` and 1 `PREDICTS`
(Restaurants -> Transport, Granger q=0.068) — with 134 pairs rejected.
No edge reaches `INFLUENCES` (robustness/expert bar) or `CAUSES`
(identification bar), consistent with the handbook's A/B lessons (weak
stationarity evidence, unstable predictive edges). The system therefore
has nothing causal to claim, and says so. That refusal-to-overclaim is
the point of the exercise.

## Evaluation

- Golden set: `evals/golden_questions.json` (32 cases: must-pass benchmarks,
  factual, trend, hierarchy, quality, refusal, ambiguity, causal, complementary) —
  adapted from `ontology/ingest/evaluate_sample_questions.py` + the causal
  A/B set. Results: `evals/latest_results.json`.
- Latest run: treatment (with graph) 32/32, baseline (no graph) 30/32;
  paired exact McNemar p=0.5000 on 2 discordant pairs — **not**
  statistically significant, exactly the interpretation discipline the
  handbook demands (§35.2). This measures this slice, not the full
  three-layer architecture.

## Failure behaviour (tested, §34)

429/timeout → retry then `RETRYABLE_FAILURE`; partial pagination →
`PARTIAL_LOAD` (never published silently); schema drift →
`SCHEMA_CHANGE`; bad values → quarantined (`QUALITY_FAILURE`); 403 →
`ACCESS_DENIED`; duplicate payload → `NO_NEW_RELEASE` (idempotent);
missing geography/month → `ABSTAIN`; ambiguous measure → `CLARIFY`;
unsupported causal wording or invented numbers → claim validator flags.

## Known limits

- The broad local DB covers all 37 geographies at full item hierarchy
  (Combined) plus All-India Rural/Urban via `scripts/fetch_mospi_broad.py`
  + `scripts/ingest_broad.py`; the committed test fixture is the smaller
  All-India divisions subset.
- IR dataset/indicator resolution is catalogue-driven (any loaded dataset
  is queryable by name), but CPI-specific semantics (YoY/MoM dual-measure,
  sector comparison, release calendar) apply only when the resolved
  dataset actually carries those indicators/dimensions.
- Rainfall is a labelled synthetic fixture, never official data.
- Component A uses NVIDIA Auto Ontology when its stack is reachable
  (export of the compiled `mospi_ab` semantic layer via
  `layer2/ontology/auto_client.py` → `convert.py`; live-verified:
  11 terms / 122 attributes). The deterministic rules builder remains
  the fallback and supplies canonical variable concepts. Build/rebuild
  via `POST /ontology/build`.
- `CAUSES` requires a recorded strong identification strategy — none is
  claimed anywhere in this slice.
