#!/usr/bin/env python3
"""agy_nexus.relay_web_api — Overwatch Workspace Notes Web JSON API (/web/api/workspace-notes, /web/api/relay)."""
from __future__ import annotations

import functools
import json
import re
import time
from typing import Any
import urllib.parse

import anyio

from agy_nexus.handoff_reader import get_handoff_detail
from agy_nexus.hygiene import scrub_nxl_tokens
import agy_nexus.lane_guard as lane_guard
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.relay_store import (
    get_relay_web_bundle,
    mark_relay_status,
    read_relay_messages,
)
from agy_nexus.web_auth_routes import (
    authorize_web_request,
    reject_if_cookie_csrf,
    reject_unapproved_password_header,
)

_MAX_ACTION_BODY_BYTES = 16384
_BASE_JSON_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-type", b"application/json"),
    (b"cache-control", b"no-store, no-cache, private"),
    (b"x-content-type-options", b"nosniff"),
)


def _parse_bool_flag(qs_map: dict[str, list[str]], key: str) -> bool:
    """Parse boolean query parameter matching '1', 'true', or 'yes'."""
    raw = (qs_map.get(key, ["0"])[0] or "0").strip().lower()
    return raw in ("1", "true", "yes")


def _parse_relay_query(raw_qs: str) -> dict[str, Any]:
    """Parse and clamp /web/api/workspace-notes and /web/api/relay query parameters."""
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


def _sanitize_error_message(message: str) -> str:
    """Replace internal Relay terminology in user-facing HTTP JSON error strings."""
    cleaned = re.sub(r"\brelay\b", "workspace note", str(message or "").strip(), flags=re.IGNORECASE)
    return cleaned or "Workspace note request failed."


async def _send_json_response(
    send: Any,
    status: int,
    payload: dict[str, Any],
    *,
    method: str = "GET",
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> int:
    """Serialize scrubbed JSON response with strict no-store and nosniff headers."""
    body_b = json.dumps(scrub_nxl_tokens(payload)).encode("utf-8")
    hdrs = [
        *_BASE_JSON_HEADERS,
        (b"content-length", str(len(body_b)).encode("ascii")),
        *(extra_headers or ()),
    ]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})
    return len(body_b)


async def _read_json_body(receive: Any) -> tuple[dict[str, Any] | None, tuple[int, str] | None]:
    """Read bounded JSON object from ASGI receive, returning (obj, None) or (None, (status, error))."""
    if receive is None:
        return {}, None
    chunks, total = [], 0
    while True:
        msg = await receive()
        if not isinstance(msg, dict) or msg.get("type") == "http.disconnect":
            break
        if msg.get("type") != "http.request":
            continue
        if chunk := (msg.get("body") or b""):
            total += len(chunk)
            if total > _MAX_ACTION_BODY_BYTES:
                return None, (413, "Request body exceeds size limit.")
            chunks.append(chunk)
        if not msg.get("more_body", False):
            break
    raw = b"".join(chunks)
    if not raw.strip():
        return {}, None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, (400, "Invalid JSON body.")
    if not isinstance(parsed, dict):
        return None, (400, "JSON body must be an object.")
    return parsed, None


def _resolve_post_caller_project(body: dict[str, Any], params: dict[str, Any]) -> str:
    """Resolve explicit caller_project or fall back to primary active Studio project."""
    explicit = str(body.get("caller_project") or body.get("project") or params["caller_project"] or "").strip()
    if explicit:
        return explicit
    primary = lane_guard.resolve_project_identity("agy-nexus-mcp", require_existing_dir=False)
    if primary and not primary.get("archived") and not primary.get("is_archived"):
        return "agy-nexus-mcp"
    active = lane_guard.list_active_projects(require_existing_dir=False)
    if active:
        return str(active[0].get("project_id") or active[0].get("slug") or "gemini")
    return "gemini"


def _extract_post_ids(body: dict[str, Any], qs_map: dict[str, list[str]]) -> list[str] | str:
    """Extract note IDs from JSON body (ids, note_id, id) or query parameters."""
    raw = body.get("ids")
    if raw in (None, "", []):
        raw = body.get("note_id") or body.get("id")
    if raw in (None, "", []):
        q_ids = qs_map.get("ids") or qs_map.get("note_id") or qs_map.get("id") or []
        raw = q_ids if len(q_ids) > 1 else (q_ids[0] if q_ids else "")
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if isinstance(x, str) and x.strip()]
    return str(raw or "").strip()


def _resolve_post_action(norm_path: str, qs_map: dict[str, list[str]], body: dict[str, Any]) -> str:
    """Determine POST action ('read' or 'mark-status') from sub-path, query, or payload."""
    if norm_path.endswith("/read"):
        return "read"
    if norm_path.endswith("/mark-status"):
        return "mark-status"
    raw_act = str(body.get("action") or qs_map.get("action", [""])[0] or "").strip().lower()
    if raw_act in ("read", "mark_read", "mark-read"):
        return "read"
    if raw_act in ("mark-status", "mark_status", "status"):
        return "mark-status"
    if raw_act:
        return ""
    if body.get("ids") or body.get("note_id") or body.get("id") or qs_map.get("ids") or qs_map.get("note_id") or qs_map.get("id"):
        st = str(body.get("status") or qs_map.get("status", [""])[0] or "").strip().lower()
        return "mark-status" if st and st != "read" else "read"
    return ""


async def _handle_post_action(
    headers: list[tuple[bytes, bytes]],
    raw_qs: str,
    params: dict[str, Any],
    norm_path: str,
    auth: dict[str, Any] | None,
    receive: Any,
    send: Any,
    t0: float,
    scope: dict[str, Any] | None,
) -> bool:
    """Handle authenticated POST /read and POST /mark-status workspace note mutations."""
    if auth is None:
        err_msg = (
            "Authentication required to update workspace notes."
            if norm_path.endswith("/mark-status")
            else "Authentication required to read workspace notes."
        )
        await _send_json_response(send, 401, {"ok": False, "locked": True, "error": err_msg}, method="POST")
        return True
    if await reject_if_cookie_csrf(send, auth, "POST", headers, scope):
        return True
    body, body_err = await _read_json_body(receive)
    if body_err is not None or body is None:
        st_code, msg = body_err or (400, "Invalid JSON body.")
        await _send_json_response(send, st_code, {"ok": False, "locked": False, "error": msg}, method="POST")
        return True

    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    action = _resolve_post_action(norm_path, qs_map, body)
    if not action:
        await _send_json_response(send, 400, {"ok": False, "locked": False, "error": "Unsupported workspace notes action."}, method="POST")
        return True
    ids = _extract_post_ids(body, qs_map)
    if not ids:
        await _send_json_response(send, 400, {"ok": False, "locked": False, "error": "At least one workspace note id is required."}, method="POST")
        return True

    req_status = str(body.get("status") or qs_map.get("status", [""])[0] or "").strip().lower()
    if action == "mark-status" and not req_status:
        await _send_json_response(send, 400, {"ok": False, "locked": False, "error": "Target workspace note status is required."}, method="POST")
        return True

    caller_proj = await anyio.to_thread.run_sync(_resolve_post_caller_project, body, params)
    linked_handoff = body.get("linked_handoff_id")
    linked_clean = str(linked_handoff).strip() if isinstance(linked_handoff, str) and linked_handoff.strip() else None

    try:
        if action == "read" and (not req_status or req_status == "read"):
            res = await anyio.to_thread.run_sync(functools.partial(read_relay_messages, caller_proj, ids))
        else:
            target_st = req_status or "read"
            res = await anyio.to_thread.run_sync(
                functools.partial(mark_relay_status, caller_proj, ids, target_st, linked_handoff_id=linked_clean)
            )
    except (OSError, ValueError, RuntimeError):
        await _send_json_response(
            send,
            500,
            {"ok": False, "locked": False, "status": "WORKSPACE_NOTES_STORE_ERROR", "error": "Workspace notes storage temporarily unavailable."},
            method="POST",
        )
        return True

    if not isinstance(res, dict) or not res.get("ok"):
        err_str = _sanitize_error_message(str((res or {}).get("error") or "Workspace note request failed."))
        await _send_json_response(
            send,
            400,
            {"ok": False, "locked": False, "status": str((res or {}).get("status") or "BAD_REQUEST"), "error": err_str},
            method="POST",
        )
        return True

    byte_len = await _send_json_response(send, 200, {"ok": True, "locked": False, **res}, method="POST")
    print(f"[agy-nexus] http=POST rpc=web_notes tool={action}_unlocked status=200 bytes={byte_len} ms={int((time.time() - t0) * 1000)}", flush=True)
    return True


async def handle_relay_api_request(
    headers: list[tuple[bytes, bytes]],
    raw_qs: str,
    t0: float,
    send: Any,
    method: str = "GET",
    scope: dict[str, Any] | None = None,
    receive: Any = None,
    path: str = "",
) -> bool:
    """Serve /web/api/workspace-notes (GET/HEAD, POST /read, POST /mark-status) and /web/api/relay."""
    if await reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    params = _parse_relay_query(raw_qs)
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)
    unlocked = auth is not None
    req_path = (path or (str(scope.get("path") or "") if isinstance(scope, dict) else "")).strip()
    norm_path = req_path.rstrip("/").lower()

    if method == "POST":
        return await _handle_post_action(headers, raw_qs, params, norm_path, auth, receive, send, t0, scope)
    if method not in ("GET", "HEAD"):
        await _send_json_response(
            send,
            405,
            {"ok": False, "locked": not unlocked, "error": "Method not allowed."},
            method=method,
            extra_headers=[(b"allow", b"GET, HEAD, POST")],
        )
        return True
    if norm_path.endswith(("/read", "/mark-status")):
        await _send_json_response(
            send,
            405,
            {"ok": False, "locked": not unlocked, "error": "Method not allowed. Use POST for workspace note actions."},
            method=method,
            extra_headers=[(b"allow", b"POST")],
        )
        return True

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
        await _send_json_response(
            send,
            500,
            {"ok": False, "locked": not unlocked, "status": "WORKSPACE_NOTES_STORE_ERROR", "error": "Workspace notes storage temporarily unavailable."},
            method=method,
        )
        return True

    payload = _sanitize_relay_payload(bundle, unlocked=unlocked)
    byte_len = await _send_json_response(send, 200, payload, method=method)
    elapsed_ms = int((time.time() - t0) * 1000)
    safe_scope = re.sub(r"[^a-z0-9_-]", "", str(params["scope"]))[:16] or "all"
    lock_tag = "unlocked" if unlocked else "locked"
    print(
        f"[agy-nexus] http={method} rpc=web_relay tool={safe_scope}_{lock_tag} status=200 bytes={byte_len} ms={elapsed_ms}",
        flush=True,
    )
    return True


async def handle_handoff_detail_request(
    headers: list[tuple[bytes, bytes]],
    raw_qs: str,
    t0: float,
    send: Any,
    method: str = "GET",
    scope: dict[str, Any] | None = None,
) -> bool:
    """Serve authenticated GET/HEAD /web/api/handoffs/detail?handoff_id=<id>."""
    if await reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)
    if auth is None:
        await _send_json_response(
            send,
            401,
            {"ok": False, "locked": True, "status": "LOCKED", "error": "Unlock Studio to inspect handoff details."},
            method=method,
        )
        return True
    if method not in ("GET", "HEAD"):
        await _send_json_response(
            send,
            405,
            {"ok": False, "locked": False, "error": "Method not allowed."},
            method=method,
            extra_headers=[(b"allow", b"GET, HEAD")],
        )
        return True

    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    raw_hid = (qs_map.get("handoff_id", [""])[0] or qs_map.get("id", [""])[0] or "").strip()
    try:
        status_code, payload = await anyio.to_thread.run_sync(get_handoff_detail, raw_hid)
    except (OSError, ValueError, RuntimeError):
        status_code, payload = (
            500,
            {"ok": False, "locked": False, "status": "HANDOFF_READ_ERROR", "error": "Handoff storage temporarily unavailable."},
        )
    byte_len = await _send_json_response(send, status_code, payload, method=method)
    elapsed_ms = int((time.time() - t0) * 1000)
    print(f"[agy-nexus] http={method} rpc=web_handoff_detail status={status_code} bytes={byte_len} ms={elapsed_ms}", flush=True)
    return True


handle_workspace_notes_api_request = handle_relay_api_request
