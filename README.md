# Thoth — AI-First Statistical Intelligence Platform

Working slice of the 3-layer platform specified in
`AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md`:
Layer 1 Data Foundation (generic canonical model, MoSPI CPI anchor) →
Layer 2 Semantic Intelligence (ontology A, causal evidence B, unified KG C) →
Layer 3 IR (typed planning, deterministic statistics, claim validation).

Plan: `docs/superpowers/plans/2026-12-23-data-derived-cpi-system.md`
Demo: `docs/DEMO.md` · Questions: `evals/questions.json`

## One-command setup (Docker, recommended)

```bash
THOTH_POSTGRES_PASSWORD=thoth-local-dev docker compose up --build -d
curl http://127.0.0.1:8000/ready
```

That's it — no key required for the core paths
(optional keys: `cp .env.example .env`, see below). On first start the API
bootstraps an empty database by live-ingesting the configured MoSPI CPI slices from
eSankhyiki and
building the knowledge graph; allow a few minutes, then `/ready` returns 200.
Use a different `THOTH_POSTGRES_PASSWORD` anywhere except local dev.
Stop with `docker compose down` (add `down -v` to wipe local data).

Ask a question against the currently loaded data:

```bash
curl -s -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"What was the CPI index and inflation for All India, Combined sector, in October 2026?","context":{"agent":false}}'
```

Answers reflect the current published observation for each logical slice.
Explicit revision descendants supersede their ancestors; unrelated releases
are ordered by publication date, ingestion time, and release ID. Historical
vintages remain available. Missing observations are not filled in.

Open http://127.0.0.1:8000 for the UI. NVIDIA Auto Ontology is an optional
separate stack: `/ready` reports whether it is reachable, but readiness only
gates on the database.

## Local pip setup (alternative)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
python -m thoth.layer1.cli ingest-live --dataset mospi_cpi  # live CPI anchor from eSankhyiki
uvicorn thoth.api.app:app --port 8000
```

The editable install puts `thoth` on the path (no `PYTHONPATH` needed).
Default store is SQLite (`thoth.db`); set `THOTH_DATABASE_URL` for PostgreSQL.

## Broad ingest and offline evaluation

```bash
python -m thoth.layer1.cli ingest-live --broad
python -m thoth.evals.runner --questions evals/questions.json
```

Evaluation uses the existing local `thoth.db`, or a broad store supplied with
`THOTH_BENCHMARK_DATABASE_URL`. It does not create a benchmark fixture and
exits with an error if a sufficiently broad store is unavailable.

Optional credentials (LLM agent phrasing, Jev extraction, AGMARKNET) are read
from the environment or a gitignored `.env` — see `.env.example`. Core MoSPI
CPI paths work without any key.
