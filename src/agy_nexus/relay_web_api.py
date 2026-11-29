#!/usr/bin/env python3
"""agy_nexus.relay_web_api — Overwatch Relay Room Web JSON API (/web/api/relay)."""
from __future__ import annotations

import functools
import json
import re
import time
from typing import Any
import urllib.parse

import anyio

from agy_nexus.config import verify_passphrase
from agy_nexus.relay_store import get_relay_web_bundle


def _extract_any_passphrase(headers: list[tuple[bytes, bytes]]) -> str:
    """Extract passphrase from X-Nexus-Passphrase or X-Passphrase HTTP headers."""
    fallback = ""
    for hk, hv in headers:
        low = hk.lower()
        if low == b"x-nexus-passphrase":
            val = hv.decode("utf-8", errors="ignore").strip()
            if val:
                return val
        elif low == b"x-passphrase" and not fallback:
            fallback = hv.decode("utf-8", errors="ignore").strip()
    return fallback


def _parse_bool_flag(qs_map: dict[str, list[str]], key: str) -> bool:
    """Parse boolean query parameter matching '1', 'true', or 'yes'."""
    raw = (qs_map.get(key, ["0"])[0] or "0").strip().lower()
    return raw in ("1", "true", "yes")


def _parse_relay_query(raw_qs: str) -> dict[str, Any]:
    """Parse and clamp /web/api/relay query parameters."""
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    scope = (qs_map.get("scope", ["all"])[0] or "all").strip().lower() or "all"
    try:
        days = int((qs_map.get("days", ["30"])[0] or "30").strip())
    except ValueError:
        days = 30
    days = max(1, min(30, days))
    caller_project = (
        (qs_map.get("caller_project", [""])[0] or "").strip()
        or (qs_map.get("project", [""])[0] or "").strip()
    )
    return {
        "scope": scope,
        "unread_only": _parse_bool_flag(qs_map, "unread_only"),
        "days": days,
        "include_superseded": _parse_bool_flag(qs_map, "include_superseded"),
        "caller_project": caller_project,
    }


def _sanitize_relay_payload(bundle: Any, unlocked: bool) -> dict[str, Any]:
    """Ensure locked responses contain ONLY ok, locked, and aggregate counts."""
    if not unlocked:
        raw_counts = bundle.get("counts") if isinstance(bundle, dict) else {}
        return {
            "ok": True,
            "locked": True,
            "counts": dict(raw_counts) if isinstance(raw_counts, dict) else {},
        }
    payload = dict(bundle) if isinstance(bundle, dict) else {"ok": True, "locked": False}
    payload.setdefault("ok", True)
    payload["locked"] = False
    return payload


async def handle_relay_api_request(
    headers: list[tuple[bytes, bytes]],
    raw_qs: str,
    t0: float,
    send: Any,
    method: str = "GET",
) -> bool:
    """Serve GET/HEAD /web/api/relay with strict header passphrase verification."""
    params = _parse_relay_query(raw_qs)
    supplied_pass = _extract_any_passphrase(headers)
    unlocked = bool(supplied_pass) and verify_passphrase(supplied_pass)

    try:
        bundle = await anyio.to_thread.run_sync(
            functools.partial(
                get_relay_web_bundle,
                unlocked=unlocked,
                scope=params["scope"],
                unread_only=params["unread_only"],
                days=params["days"],
                include_superseded=params["include_superseded"],
                caller_project=params["caller_project"] if unlocked else "",
            )
        )
    except (OSError, ValueError, RuntimeError):
        err_b = json.dumps({"ok": False, "status": "RELAY_STORE_ERROR", "error": "Relay storage temporarily unavailable."}).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": 500,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(err_b)).encode("ascii")),
                (b"cache-control", b"no-store, no-cache, private"),
                (b"x-content-type-options", b"nosniff"),
            ],
        })
        await send({"type": "http.response.body", "body": b"" if method == "HEAD" else err_b})
        return True
    payload = _sanitize_relay_payload(bundle, unlocked=unlocked)
    body_b = json.dumps(payload).encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": 200,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body_b)).encode("ascii")),
            (b"cache-control", b"no-store, no-cache, private"),
            (b"x-content-type-options", b"nosniff"),
        ],
    })
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})
    elapsed_ms = int((time.time() - t0) * 1000)
    safe_scope = re.sub(r"[^a-z0-9_-]", "", str(params["scope"]))[:16] or "all"
    lock_tag = "unlocked" if unlocked else "locked"
    print(
        f"[agy-nexus] http={method} rpc=web_relay tool={safe_scope}_{lock_tag} status=200 bytes={len(body_b)} ms={elapsed_ms}",
        flush=True,
    )
    return True
