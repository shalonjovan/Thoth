"""Gitignored `.env` file loading for late-bound credentials.

Production entrypoints may provision keys via process env (preferred,
e.g. Docker) — this loader is the fallback for local deployments:
THOTH_ENV_FILE path, else repo-root `.env`. Values already in the
process env take precedence. The file is never committed (.gitignore).
"""
from __future__ import annotations

import os
import pathlib


def _parse_env_file(path: pathlib.Path) -> dict[str, str]:
    out = {}
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def load_env_file() -> dict[str, str]:
    candidates = []
    env_path = os.environ.get("THOTH_ENV_FILE")
    if env_path:
        candidates.append(pathlib.Path(env_path))
    candidates.append(pathlib.Path.cwd() / ".env")
    candidates.append(pathlib.Path(__file__).resolve().parents[2] / ".env")
    merged: dict[str, str] = {}
    for p in candidates:
        if p.exists():
            for k, v in _parse_env_file(p).items():
                merged.setdefault(k, v)
    return merged
