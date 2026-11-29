#!/usr/bin/env python3
"""agy_nexus.launcher_capability — Agy Launcher (agy-host-bridge) capability probe for Background API Run.

`Start Background API Run` is only offered once the Agy Launcher advertises `background_api_run` in its
unauthenticated `GET /health` payload (`{"capabilities": ["background_api_run"]}`). Any failure, timeout, or
missing field is reported as not capable, so the chip stays hidden until Antigravity Config ships support.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

import agy_nexus.config as cfg

CAPABILITY_NAME = "background_api_run"
_TTL_S = 30.0
_TIMEOUT_S = 1.5
_cache: tuple[float, bool] | None = None


def _health_url() -> str:
    parsed = urllib.parse.urlparse(cfg.AGY_HOST_BRIDGE_URL)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}/health"


def clear_launcher_capability_cache() -> None:
    global _cache
    _cache = None


def launcher_api_capable() -> bool:
    """True only when the Agy Launcher health endpoint lists `background_api_run` (cached 30s)."""
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < _TTL_S:
        return _cache[1]
    capable = False
    url = _health_url()
    if url:
        try:
            with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as resp:  # noqa: S310 (configured local bridge)
                data = json.loads(resp.read(65536).decode("utf-8", errors="replace"))
            caps = data.get("capabilities") if isinstance(data, dict) else None
            capable = isinstance(caps, list) and CAPABILITY_NAME in caps
        except (OSError, ValueError):
            capable = False
    _cache = (now, capable)
    return capable
