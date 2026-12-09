# Thoth — AI-First Statistical Intelligence Platform

Working slice of the 3-layer platform specified in
`AI_First_Statistical_Intelligence_Platform_COMPLETE_CONTEXT.md`:
Layer 1 Data Foundation (generic canonical model, MoSPI CPI anchor) →
Layer 2 Semantic Intelligence (ontology A, causal evidence B, unified KG C) →
Layer 3 IR (typed planning, deterministic statistics, claim validation).

Plan: `docs/superpowers/plans/2026-12-09-thoth-platform.md`
Demo: `docs/DEMO.md` · Evals: `evals/golden_questions.json`

Quickstart:
```bash
pip install -e ".[dev]"
python -m pytest -q
python -m thoth.layer1.cli ingest-fixture   # load offline CPI fixture (+ complementary fixture)
python -m thoth.evals.runner                 # golden-set evaluation
uvicorn thoth.api.app:app --reload           # API + UI (needs PYTHONPATH=src or pip install -e .)
```
Default store is SQLite (`THOTH_DATABASE_URL` env var switches to PostgreSQL).
