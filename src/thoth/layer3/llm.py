"""Optional LLM phrasing adapter (§29 model boundary).

OFF by default. When THOTH_LLM_API_KEY + THOTH_LLM_MODEL are set, the LLM may
rephrase the *validated* evidence bundle into prose; it never sees raw tables
and its output is re-checked by the claim validator. Any failure falls back
to the deterministic template. Core paths never require a key or network."""
from __future__ import annotations

import os


def phraser():
    key = os.environ.get("THOTH_LLM_API_KEY")
    model = os.environ.get("THOTH_LLM_MODEL")
    if not key or not model:
        return None
    try:
        import httpx  # noqa: F401
    except Exception:
        return None
    base = os.environ.get("THOTH_LLM_BASE_URL", "https://api.openai.com/v1")

    def _phrase(system: str, user: str) -> str | None:
        try:
            import httpx
            r = httpx.post(f"{base}/chat/completions", timeout=30, json={
                "model": model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
            }, headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception:
            return None

    return _phrase
