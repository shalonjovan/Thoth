"""Central validated configuration (env-driven, no scattered os.environ).

Secrets are held here only in memory for the process; reprs are masked.
Validation fails fast at startup on invalid values instead of mid-request.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./thoth.db"
    log_level: str = "INFO"
    auth_token: str = field(default="", repr=False)
    rate_limit_per_minute: int = 120
    agent_engine: str = "langgraph"
    agent_enabled: bool = False
    semantic_auto: bool = False
    auto_ontology_url: str = "http://localhost:3000"
    host: str = "127.0.0.1"
    port: int = 8000

    def __post_init__(self):
        problems = []
        if self.agent_engine not in ("langgraph", "custom"):
            problems.append(f"THOTH_AGENT_ENGINE must be langgraph|custom (got {self.agent_engine!r})")
        if self.rate_limit_per_minute <= 0:
            problems.append("THOTH_RATE_LIMIT_PER_MINUTE must be > 0")
        if not (1 <= self.port <= 65535):
            problems.append(f"THOTH_PORT out of range: {self.port}")
        if self.log_level.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            problems.append(f"THOTH_LOG_LEVEL invalid: {self.log_level!r}")
        if problems:
            raise ValueError("invalid configuration: " + "; ".join(problems))


def _bool_env(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("THOTH_DATABASE_URL", "sqlite:///./thoth.db"),
        log_level=os.environ.get("THOTH_LOG_LEVEL", "INFO"),
        auth_token=os.environ.get("THOTH_API_TOKEN", ""),
        rate_limit_per_minute=int(os.environ.get("THOTH_RATE_LIMIT_PER_MINUTE", "120") or 120),
        agent_engine=os.environ.get("THOTH_AGENT_ENGINE", "langgraph").lower(),
        agent_enabled=_bool_env("THOTH_AGENT_ENABLED", False),
        semantic_auto=_bool_env("THOTH_SEMANTIC_AUTO", False),
        auto_ontology_url=os.environ.get("THOTH_AUTO_ONTOLOGY_URL", "http://localhost:3000"),
        host=os.environ.get("THOTH_HOST", "127.0.0.1"),
        port=int(os.environ.get("THOTH_PORT", "8000") or 8000),
    )


_cached: Settings | None = None


def get_settings() -> Settings:
    global _cached
    if _cached is None:
        _cached = load_settings()
    return _cached
