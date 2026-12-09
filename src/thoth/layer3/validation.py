"""IR Component 5 validators (§19.5): data / statistical / claim.

Claim validator is deterministic: causal language ('caused by', 'led to the
rise', 'due to X') requires a CAUSES edge with causal_claim_allowed=true in
the evidence; a CAUSAL_HYPOTHESIS edge can never license such wording (§5)."""
from __future__ import annotations

import re

CAUSAL_PHRASES = [
    r"\bcaused by\b", r"\bcause of\b", r"\bled to\b.*\b(rise|increase|fall|decline)\b",
    r"\bdue to\b", r"\bwas driven by\b", r"\bdriven by\b", r"\bresulted from\b",
]
NUMBER_RE = re.compile(r"-?\d+\.\d{2}")


def validate_claims(answer_text: str, graph_evidence: list[dict],
                    computed_values: list[float]) -> dict:
    issues = []
    has_allowed_cause = any(
        e.get("relation_type") == "CAUSES" and e.get("causal_claim_allowed")
        for e in graph_evidence)
    low = answer_text.lower()
    for pat in CAUSAL_PHRASES:
        if re.search(pat, low) and not has_allowed_cause:
            issues.append(f"causal language matches '{pat}' but no CAUSES edge with "
                          "causal_claim_allowed=true is in evidence")
            break
    # every 2dp number in the answer must match a computed value (tol 0.011
    # covers rounding of pp differences derived from 2dp inputs)
    stated = [float(x) for x in NUMBER_RE.findall(answer_text)]
    for v in stated:
        if computed_values and not any(abs(v - c) <= 0.011 for c in computed_values):
            issues.append(f"stated number {v} does not match any computed value in evidence")
            break
    return {"valid": not issues, "issues": issues, "has_allowed_cause": has_allowed_cause}
