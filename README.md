# Thoth — AI-First Statistical Intelligence Platform

Working slice of the 3-layer platform specified in
`AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md`:
Layer 1 Data Foundation (generic canonical model, MoSPI CPI anchor) →
Layer 2 Semantic Intelligence (ontology A, causal evidence B, unified KG C) →
Layer 3 IR (typed planning, deterministic statistics, claim validation).

Plan: `docs/superpowers/plans/2026-12-09-thoth-platform.md`
Demo: `docs/DEMO.md` · Evals: `evals/golden_questions.json`

## One-command setup (Docker, recommended)

```bash
THOTH_POSTGRES_PASSWORD=thoth-local-dev docker compose up --build -d
curl http://127.0.0.1:8000/ready
```

That's it — no key required for the core paths or the check values below
(optional keys: `cp .env.example .env`, see below). On first start the API
bootstraps an empty database by live-ingesting the MoSPI CPI anchor from
eSankhyiki (All India + Tamil Nadu, Combined sector, Jan 2025–Oct 2026) and
building the knowledge graph; allow a few minutes, then `/ready` returns 200.
Use a different `THOTH_POSTGRES_PASSWORD` anywhere except local dev.
Stop with `docker compose down` (add `down -v` to wipe local data).

Verify the assignment check values (values as on 3 Dec 2026):

```bash
curl -s -X POST http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"question":"What was the CPI index and inflation for All India, Combined sector, in October 2026?","context":{"agent":false}}'
# -> index 110.05, inflation 6.09%, provisional
```

| Geography · Category | Month | Index | Inflation |
|---|---|---|---|
| All India · Combined CPI (General) | Oct 2026 (provisional) | 110.05 | 6.09% |
| All India · Combined CPI (General) | Sep 2026 (final) | 109.49 | 5.54% |
| All India · Combined Food and beverages | Oct 2026 | 112.78 | 8.51% |
| Tamil Nadu · Combined CPI (General) | Oct 2026 | 111.01 | 7.29% |

These four values are pinned as the assignment golden fixture (recorded
live snapshot, values as on 3 Dec 2026). MoSPI's API is live and may later
revise a value: the platform preserves both vintages — the pinned fixture
stays the canonical check value, and any differing live fetch is stored as
a linked revision surfaced in the answer and evidence ledger (never a
silent replacement).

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

## Full backfill (operator, not needed for the check values)

```bash
python -m thoth.layer1.cli ingest-live --broad   # CPI: all 37 geographies × Combined + All India Rural/Urban
python -m thoth.evals.runner                     # golden-set evaluation
```

Optional credentials (LLM agent phrasing, Jev extraction, AGMARKNET) are read
from the environment or a gitignored `.env` — see `.env.example`. Core MoSPI
CPI paths work without any key.
