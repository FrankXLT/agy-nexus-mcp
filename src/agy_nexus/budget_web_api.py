#!/usr/bin/env python3
"""agy_nexus.budget_web_api — Gemini API Budget JSON API (GET/POST /web/api/budget).

GET returns the three-window Gemini API Budget snapshot; POST updates the 5h/7d/28d dollar limits
(`{"limits_usd": {"5h": 5, "7d": 20, "28d": 70}}`). Both require the Deadbolt passphrase header; locked
callers get only `ok` + `locked`. Pass B settings controls consume this contract.
"""
from __future__ import annotations

import json
from typing import Any

import anyio

from agy_nexus import gemini_budget as gb
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.web_auth_routes import (
    authorize_web_request,
    reject_if_cookie_csrf,
    reject_unapproved_password_header,
)

_MAX_BODY = 4096
_HEADERS = [
    (b"content-type", b"application/json"),
    (b"cache-control", b"no-store, no-cache, private"),
    (b"x-content-type-options", b"nosniff"),
]


async def _respond(send: Any, status: int, payload: dict[str, Any], method: str) -> None:
    body = json.dumps(payload).encode("utf-8")
    hdrs = [*_HEADERS, (b"content-length", str(len(body)).encode("ascii"))]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body})


async def _read_body(receive: Any) -> tuple[bytes, bool]:
    buf, more = b"", True
    while more:
        msg = await receive()
        if msg.get("type") != "http.request":
            break
        buf += msg.get("body", b"") or b""
        if len(buf) > _MAX_BODY:
            return b"", True
        more = bool(msg.get("more_body"))
    return buf, False


async def handle_budget_api_request(
    headers: list[tuple[bytes, bytes]],
    method: str,
    receive: Any,
    send: Any,
    scope: dict[str, Any] | None = None,
) -> bool:
    """Serve GET/HEAD/POST /web/api/budget with web session, Bearer, or passphrase verification."""
    if await reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)
    if auth is None:
        await _respond(send, 200 if method != "POST" else 401, {"ok": method != "POST", "locked": True}, method)
        return True
    if method == "POST":
        if await reject_if_cookie_csrf(send, auth, method, headers, scope):
            return True
        raw, too_big = await _read_body(receive)
        try:
            if too_big:
                raise ValueError("Request body too large.")
            data = json.loads(raw.decode("utf-8") or "{}")
            limits = data.get("limits_usd") if isinstance(data, dict) else None
            if not isinstance(limits, dict):
                raise ValueError("Expected {\"limits_usd\": {\"5h\": n, \"7d\": n, \"28d\": n}}.")
            status = await anyio.to_thread.run_sync(gb.set_limits, limits)
        except (ValueError, OSError) as exc:
            await _respond(send, 400, {"ok": False, "status": "BAD_REQUEST", "error": str(exc)[:200]}, method)
            return True
        await _respond(send, 200, {"ok": True, "locked": False, **status}, method)
        return True
    status = await anyio.to_thread.run_sync(gb.get_budget_status)
    await _respond(send, 200, {"locked": False, **status}, method)
    return True
