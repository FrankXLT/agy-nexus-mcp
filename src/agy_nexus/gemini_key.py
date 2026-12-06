#!/usr/bin/env python3
"""agy_nexus.gemini_key — Unified in-memory GEMINI_API_KEY loader and env context helper."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import threading
from typing import Iterator

_ENV_LOCK = threading.Lock()
_DEFAULT_USER_SECRETS = ".config/ag-bridge-mcp/secrets.env"
_DOCKER_SECRETS = Path("/config/secrets.env")


def _candidate_env_files(*, env_override: str | None = None) -> list[Path]:
    """Return ordered candidate secrets.env paths, honoring AG_BRIDGE_ENV_FILE isolation."""
    override = (env_override or os.getenv("AG_BRIDGE_ENV_FILE", "")).strip()
    user_secrets = Path.home() / _DEFAULT_USER_SECRETS
    if override:
        return [Path(override).expanduser(), user_secrets]
    return [_DOCKER_SECRETS, user_secrets]


def _extract_gemini_key(path: Path) -> str:
    """Parse GEMINI_API_KEY from a regular non-symlink env file."""
    try:
        if path.is_symlink() or not path.is_file():
            return ""
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key_part, val_part = line.split("=", 1)
            key_name = key_part.strip()
            if key_name.startswith("export "):
                key_name = key_name[7:].strip()
            if key_name != "GEMINI_API_KEY":
                continue
            val = val_part.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1].strip()
            if val:
                return val
    except OSError:
        return ""
    return ""


def read_key_from_env_files(*, env_override: str | None = None) -> str:
    """Scan candidate secrets.env files for GEMINI_API_KEY without mutating os.environ."""
    for candidate in _candidate_env_files(env_override=env_override):
        if val := _extract_gemini_key(candidate):
            return val
    return ""


def resolve_gemini_api_key(*, env_override: str | None = None) -> tuple[str, bool]:
    """Return (api_key, from_env) in memory only; never logs or persists the key."""
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key, True
    return read_key_from_env_files(env_override=env_override), False


def read_gemini_api_key() -> str:
    """Return the resolved GEMINI_API_KEY from env or secrets.env, or '' if unconfigured."""
    return resolve_gemini_api_key()[0]

def is_gemini_key_configured() -> bool:
    """True when GEMINI_API_KEY is available from env or secrets.env."""
    return bool(read_gemini_api_key())


@contextlib.contextmanager
def in_memory_gemini_env(api_key: str, from_env: bool) -> Iterator[None]:
    """Temporarily expose GEMINI_API_KEY in-process for helpers if loaded from secrets.env."""
    if from_env:
        yield
        return
    with _ENV_LOCK:
        prev = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = api_key
        try:
            yield
        finally:
            if prev is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = prev
