# Thoth — pitch deck (8 slides)

## Slide 1 — The problem
India's official statistics are trustworthy but hard to interrogate.
Today: PDFs and portals, numbers copied without provenance, and chatbots
that invent plausible figures. **Thoth answers statistical questions with
traceable numbers — or says it doesn't know.**

## Slide 2 — The platform: three layers, one rule
- **A Data** — spec-driven connectors → validated canonical store (vintages preserved)
- **B Semantic** — ontology + causal evidence → unified knowledge graph
- **C Retrieval** — agents turn plain English into grounded, cited answers
- **One rule:** deterministic code owns every number; LLMs only understand, phrase, and evaluate.

## Slide 3 — Layer A: data that stays current and correct
New datasets onboard from a spec, not code. Loads are idempotent
(payload-hash dedup), validated (bad loads quarantine), and partial loads
publish only succeeded slices — absent means absent, never interpolated.
Live today: MoSPI CPI (anchor + 37-geography backfill), RBI indicators,
IMD rainfall for 32 geographies.

## Slide 4 — Layer B: meaning with honest uncertainty
Ontology exported live from NVIDIA Auto Ontology + canonical concepts.
Causal layer separates *relation type* from *evidence status*: today —
supported associations and predictive edges, **zero `CAUSES` claims**
(causation needs identification: DiD/IV estimators are built in).
PC-stable + GES sensitivity, FDR control, split-half robustness on every edge.

## Slide 5 — Layer C: agents that check their own work
LangGraph workflow: Understand → typed plan → deterministic retrieval &
statistics → Answer → Evaluator (failure falls back to the validated
draft). Every answer ships its evidence bundle: observation IDs, units,
release status (Oct-2026 = *provisional*), query, calculations, graph
evidence. External ₹-price estimates cited only when ≥3 independent
sources corroborate, labelled "not official".

## Slide 6 — Proof
- **Fresh-clone gate:** `git clone` → one README command → ready + all
  four PDF check values in **233 seconds** (110.05/6.09 · 109.49/5.54 ·
  112.78/8.51 · TN 111.01/7.29)
- **Golden eval:** 32/32 questions (factual, trend, hierarchy, refusal,
  causal, ambiguity) · **Suite:** 154 tests pass
- No secrets in the repo (scanned; env-only credentials)

## Slide 7 — A failure, handled live
Ask: *"What was CPI for Karnataka / November 2026?"* → the system
**abstains**, records a Layer-1 acquisition request, and invents nothing.
Ask for onion *prices* → CPI index reported as an index (not ₹), plus a
corroborated external estimate, clearly labelled. Guardrails are features,
demonstrated not asserted.

## Slide 8 — Road to totality & the ask
Next: scheduled refresh + spec approvals (A); WPI-fuel/crude data so
crude→fuel→transport→inflation traversal is real, causal claims gated on
identification (B); keyed AGMARKNET ₹ prices and broader evals (C).
**Fund the full build: the slice works end-to-end today; totality is
more specs, more schedules, more identification — not a rewrite.**
