"""Sandbase OpenAI-compatible client for the agent layer (DeepSeek V4.1 Flash).

Access pattern (verified against the Sandbase chat-completions API):
  POST https://api.sandbase.ai/v1/chat/completions
  Authorization: Bearer <SANDBASE_API_KEY>
  {model: "deepseek/deepseek-v4.1-flash-1214:free", messages, max_tokens,
   reasoning: {enabled: true}}
Reasoning models may return reasoning_details which MUST be preserved
verbatim when continuing the conversation — the evaluator follow-up turn
does exactly that.

Key resolution (never logged, never committed):
  1. explicit api_keys / api_key argument
  2. SANDBASE_API_KEYS env (comma-separated, ordered)
  3. SANDBASE_API_KEY env (single or comma-separated)
  4. gitignored .env (same variables)
Keys are tried in order; if one fails, the next key is used.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable

DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash-1214:free"
DEFAULT_ENDPOINT = "https://api.sandbase.ai/v1/chat/completions"


class AgentUnavailable(RuntimeError):
    pass


def _normalize_keys(value) -> list[str]:
    if not value:
        return []
    items = [value] if isinstance(value, str) else list(value)
    keys: list[str] = []
    for item in items:
        for part in str(item).replace("\r", ",").replace("\n", ",").split(","):
            key = part.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


def load_agent_keys(explicit=None) -> list[str]:
    keys = _normalize_keys(explicit)
    if keys:
        return keys
    for env_name in ("SANDBASE_API_KEYS", "SANDBASE_API_KEY"):
        keys = _normalize_keys(os.environ.get(env_name, ""))
        if keys:
            return keys
    try:
        from thoth.layer1.envfile import load_env_file
        env_file = load_env_file()
        for env_name in ("SANDBASE_API_KEYS", "SANDBASE_API_KEY"):
            keys = _normalize_keys(env_file.get(env_name, ""))
            if keys:
                return keys
    except Exception:
        pass
    return []


def load_agent_key(explicit=None) -> str:
    keys = load_agent_keys(explicit)
    return keys[0] if keys else ""


# Backwards-compatible aliases for the previous provider-specific helper names.
load_sandbase_key = load_agent_key
load_sandbase_keys = load_agent_keys
load_openrouter_key = load_agent_key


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
            raise AgentUnavailable(f"Sandbase HTTP {e.code}: "
                                   f"{e.read().decode('utf-8', 'replace')[:300]}") from e
        except Exception as e:
            raise AgentUnavailable(f"Sandbase call failed: {e}") from e
    return _call


class SandbaseClient:
    """Thin typed client. `transport(payload)->dict` injectable for tests;
    default transport performs the real HTTPS call."""

    name = "sandbase"

    def __init__(self, api_key: str | None = None, model: str | None = None,
                 endpoint: str | None = None, transport: Callable | None = None,
                 api_keys: list[str] | str | None = None):
        if api_keys is not None:
            self.api_keys = _normalize_keys(api_keys)
        else:
            self.api_keys = load_agent_keys(api_key)
        self.api_key = self.api_keys[0] if self.api_keys else ""
        self.model = model or os.environ.get("THOTH_AGENT_MODEL", DEFAULT_MODEL)
        self.endpoint = (endpoint
                         or os.environ.get("THOTH_AGENT_URL")
                         or os.environ.get("THOTH_SANDBASE_URL")
                         or DEFAULT_ENDPOINT)
        self._is_default_transport = transport is None
        self._transport = transport

    def available(self) -> bool:
        return bool(self.api_keys)

    def chat(self, messages: list[dict], *, max_tokens: int = 2000,
             reasoning_enabled: bool = True) -> dict:
        """Returns the assistant message dict {content, reasoning_details}."""
        if not self.api_keys and self._is_default_transport:
            raise AgentUnavailable("no Sandbase API key configured")
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": max_tokens, "reasoning": {"enabled": reasoning_enabled}}
        keys = self.api_keys or [None]
        last_error: Exception | None = None
        for idx, key in enumerate(keys):
            transport = self._transport or _urllib_transport(self.endpoint, key or "")
            try:
                resp = transport(payload)
            except AgentUnavailable as e:
                last_error = e
                if idx < len(keys) - 1:
                    continue
                raise
            except Exception as e:
                last_error = AgentUnavailable(f"transport failed: {e}")
                if idx < len(keys) - 1:
                    continue
                raise last_error from e
            try:
                return resp["choices"][0]["message"]
            except Exception as e:
                last_error = AgentUnavailable(f"malformed Sandbase response: {str(resp)[:300]}")
                if idx < len(keys) - 1:
                    continue
                raise last_error from e
        raise last_error or AgentUnavailable("no Sandbase API key configured")


# Backwards-compatible alias for callers importing the old class name.
OpenRouterClient = SandbaseClient
