"""Boundary to NVIDIA Auto Ontology (§18, §20) — inspected, NOT vendored.

UPDATE: a real HTTP client now lives in auto_client.py
(AutoOntologyClient: sign-in -> catalog databases -> model export ->
convert.export_to_artifact). OntologyBuilder(engine="auto") uses it
live (verified against the running stack); this module keeps the
protocol + inspected-paths record.

Inspected in ~/coding/projects/ontology/auto-ontology (commit 00d9e2d):
- retrieval/text_to_sql/react/{run_sql.py,prompts.py,agent.py,loop.py,...}
  (ontology retrieve -> run_sql validation -> submit; answerability checks)
- causal A/B worktree additions: retrieval/text_to_sql/react/causal_validation.py
  (deterministic guard: supported-edge SQL must exclude REJECTED), shared
  prompt guidance distinguishing relation_type from evidence status.

Policy here (§20): custom orchestration wraps Auto Ontology; we do NOT fork
its ReAct engine. When the package is importable, `AutoOntologyAdapter`
documents the integration point; the deterministic builder in generator.py
remains the default so Thoth runs offline without GPU/model services.
"""
from __future__ import annotations

from typing import Protocol


class AutoOntologyAdapter(Protocol):
    """Structural interface a real Auto Ontology integration must satisfy.
    Implementations must return artifacts that pass
    generator.validate_ontology() before publication (§13 step 6)."""

    def generate(self, dataset_code: str, schema_summary: dict) -> dict:
        """Return artifact-shaped dict {concepts, mappings, relations}."""
        ...

    def retrieve(self, question: str, dataset_code: str) -> dict:
        """Ontology-aware retrieval result (concepts + candidate SQL plan)."""
        ...


def auto_ontology_available() -> bool:
    try:
        import auto_ontology  # noqa: F401
        return True
    except Exception:
        return False


INSPECTED_PATHS = [
    "auto_ontology/retrieval/text_to_sql/react/run_sql.py",
    "auto_ontology/retrieval/text_to_sql/react/prompts.py",
    "auto_ontology/retrieval/text_to_sql/react/agent.py",
    "auto_ontology/retrieval/text_to_sql/react/causal_validation.py (A/B worktree)",
    "auto_ontology/catalog/, auto_ontology/semantic/ (ontology generation)",
]
