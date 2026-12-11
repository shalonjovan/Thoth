"""OpenRouter client for the agent layer (Muse Ember).

Access pattern (verified against the OpenRouter chat-completions API):
  POST https://openrouter.ai/api/v1/chat/completions
  Authorization: Bearer <OPENROUTER_API_KEY>
  {model: "meta/muse-ember-1.1:free", messages, max_tokens,
   reasoning: {effort: "medium"}}
Reasoning models return reasoning_details (encrypted) which MUST be
preserved verbatim when continuing the conversation — the evaluator
follow-up turn does exactly that.

Key resolution (never logged, never committed):
  1. explicit api_key argument / OPENROUTER_API_KEY env
  2. OpenCode auth file (~/.local/share/opencode/auth.json -> openrouter.key)
"""
from __future__ import annotations

import json
import os
import pathlib
import urllib.error
import urllib.request
from typing import Callable

DEFAULT_MODEL = "meta/muse-ember-1.1:free"
DEFAULT_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"


class AgentUnavailable(RuntimeError):
    pass


def load_openrouter_key(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    env_key = os.environ.get("OPENROUTER_API_KEY", "")
    if env_key:
        return env_key
    try:
        from thoth.layer1.envfile import load_env_file
        file_key = load_env_file().get("OPENROUTER_API_KEY", "")
        if file_key:
            return file_key
    except Exception:
        pass
    auth_path = pathlib.Path(os.environ.get(
        "THOTH_OPENROUTER_AUTH_FILE",
        str(pathlib.Path.home() / ".local/share/opencode/auth.json")))
    try:
        data = json.loads(auth_path.read_text())
        return (data.get("openrouter") or {}).get("key", "") or ""
    except Exception:
        return ""


def _urllib_transport(endpoint: str, api_key: str, timeout: float = 120.0):
    def _call(payload: dict) -> dict:
        req = urllib.request.Request(
            endpoint, data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {api_key}",
                     "Content-Type": "application/json",
                     "User-Agent": "thoth-agent/1.0"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise AgentUnavailable(f"OpenRouter HTTP {e.code}: "
                                   f"{e.read().decode('utf-8', 'replace')[:300]}") from e
        except Exception as e:
            raise AgentUnavailable(f"OpenRouter call failed: {e}") from e
    return _call


class OpenRouterClient:
    """Thin typed client. `transport(payload)->dict` injectable for tests;
    default transport performs the real HTTPS call."""

    name = "openrouter"

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 endpoint: str | None = None, transport: Callable | None = None):
        self.api_key = load_openrouter_key(api_key)
        self.model = model or os.environ.get("THOTH_AGENT_MODEL", DEFAULT_MODEL)
        self.endpoint = endpoint or os.environ.get("THOTH_OPENROUTER_URL", DEFAULT_ENDPOINT)
        self._is_default_transport = transport is None
        self._transport = transport or _urllib_transport(self.endpoint, self.api_key)

    def available(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages: list[dict], *, max_tokens: int = 2000,
             reasoning_effort: str = "medium") -> dict:
        """Returns the assistant message dict {content, reasoning_details}."""
        if not self.api_key and self._is_default_transport:
            raise AgentUnavailable("no OpenRouter API key configured")
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": max_tokens, "reasoning": {"effort": reasoning_effort}}
        try:
            resp = self._transport(payload)
        except AgentUnavailable:
            raise
        except Exception as e:
            raise AgentUnavailable(f"transport failed: {e}") from e
        try:
            return resp["choices"][0]["message"]
        except Exception as e:
            raise AgentUnavailable(f"malformed OpenRouter response: {str(resp)[:300]}") from e
