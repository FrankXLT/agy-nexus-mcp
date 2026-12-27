#!/usr/bin/env python3
"""agy_nexus.notifications_web_api — Web Push, Notification Config, SSE & Lease Request HTTP Routes."""
from __future__ import annotations

import asyncio, functools, json, time, urllib.parse
from contextlib import suppress
from typing import Any, Callable, Mapping

import anyio

from agy_nexus import lease_requests, relay_bus, session_leases, web_push, webhook_notifier
from agy_nexus.lease_requests import LeaseStoreError
from agy_nexus.recovery_auth import verify_recovery_password
from agy_nexus.relay_bus import RelayBusError
from agy_nexus.web_auth_routes import (
    _normalize_headers, authorize_web_request, reject_if_cookie_csrf, reject_unapproved_password_header,
)
from agy_nexus.web_push import WebPushStoreError
from agy_nexus.webhook_notifier import WebhookStoreError

_MAX_JSON_BODY_BYTES = 65536
_SSE_HEARTBEAT_S = 15.0
_BASE_JSON_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-type", b"application/json"),
    (b"cache-control", b"no-store, no-cache, private"),
    (b"pragma", b"no-cache"),
    (b"x-content-type-options", b"nosniff"),
)
_SSE_HEADERS: list[tuple[bytes, bytes]] = [
    (b"content-type", b"text/event-stream; charset=utf-8"),
    (b"cache-control", b"no-cache, no-transform"),
    (b"x-accel-buffering", b"no"),
    (b"x-content-type-options", b"nosniff"),
]


async def _send_json(send: Any, status: int, payload: dict[str, Any], *, extra_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET") -> None:
    """Send a JSON ASGI response with strict no-store cache headers."""
    body_b = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs = [*_BASE_JSON_HEADERS, (b"content-length", str(len(body_b)).encode("ascii")), *(extra_headers or ())]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})


async def _reject_method(send: Any, allowed: tuple[str, ...], *, method: str = "GET") -> bool:
    """Send 405 Method Not Allowed with Allow header and return True."""
    await _send_json(send, 405, {"ok": False, "error": "Method not allowed."}, extra_headers=[(b"allow", ", ".join(allowed).encode("ascii"))], method=method)
    return True


async def _read_json_or_error(receive: Any, send: Any, method: str) -> dict[str, Any] | None:
    """Read bounded JSON object from ASGI receive, sending 400/413 on failure."""
    if receive is None:
        return {}
    chunks, total = [], 0
    while True:
        msg = await receive()
        if not isinstance(msg, dict) or msg.get("type") == "http.disconnect":
            break
        if msg.get("type") != "http.request":
            continue
        if chunk := (msg.get("body") or b""):
            total += len(chunk)
            if total > _MAX_JSON_BODY_BYTES:
                await _send_json(send, 413, {"ok": False, "error": f"Request body exceeds {_MAX_JSON_BODY_BYTES} byte limit."}, method=method)
                return None
            chunks.append(chunk)
        if not msg.get("more_body", False):
            break
    raw = b"".join(chunks)
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        await _send_json(send, 400, {"ok": False, "error": "Invalid JSON body."}, method=method)
        return None
    if not isinstance(parsed, dict):
        await _send_json(send, 400, {"ok": False, "error": "JSON body must be an object."}, method=method)
        return None
    return parsed


async def _read_post_json(receive: Any, send: Any, method: str) -> dict[str, Any] | None:
    """Enforce POST method and parse bounded JSON object, sending 405/400/413 on failure."""
    if method != "POST":
        await _reject_method(send, ("POST",), method=method)
        return None
    return await _read_json_or_error(receive, send, method)


def _active_notices_and_leases() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Sweep resolved lease notices against pending lease requests and return active notices and pending leases."""
    if hasattr(lease_requests, "list_pending_and_statuses"):
        pending, statuses = lease_requests.list_pending_and_statuses()
    else:
        pending = lease_requests.list_pending_lease_requests()
        statuses = lease_requests.get_request_statuses() if hasattr(lease_requests, "get_request_statuses") else None
    active_ids = {str(r.get("request_id") or "").strip() for r in pending if r.get("request_id")}
    if hasattr(relay_bus, "sweep_resolved_lease_notices"):
        relay_bus.sweep_resolved_lease_notices(active_ids, known_statuses=statuses)
    return relay_bus.list_notices(limit=40), pending


def _load_notifications_config() -> dict[str, Any]:
    """Assemble full notification preferences, push, webhook, notice, and lease-request state."""
    notices, pending = _active_notices_and_leases()
    return {
        "ok": True,
        "triggers": relay_bus.get_notification_prefs(),
        "push": {"public_key": web_push.get_vapid_public_key(), "subscriptions": web_push.list_subscriptions()},
        "webhook": webhook_notifier.get_webhook_config(),
        "notices": notices,
        "pending_lease_requests": pending,
    }


def _apply_notifications_config(body: dict[str, Any]) -> dict[str, Any]:
    """Validate and apply trigger and/or webhook configuration updates, returning full snapshot."""
    if "triggers" in body and body["triggers"] is not None:
        relay_bus.update_notification_prefs(body["triggers"])
    if "webhook" in body and body["webhook"] is not None:
        wh = body["webhook"]
        if not isinstance(wh, dict):
            raise ValueError("webhook must be a JSON object")
        cur = webhook_notifier.get_webhook_config()
        url = str(wh["url"]) if "url" in wh and wh["url"] is not None else str(cur.get("url") or "")
        raw_secret = wh.get("secret")
        secret = str(raw_secret) if ("secret" in wh and raw_secret not in (None, "")) else None
        allow_lan = bool(wh["allow_lan"]) if "allow_lan" in wh else bool(cur.get("allow_lan", False))
        enabled = bool(wh["enabled"]) if ("enabled" in wh and wh["enabled"] is not None) else None
        webhook_notifier.save_webhook_config(
            url, secret=secret, clear_secret=bool(wh.get("clear_secret", False)), allow_lan=allow_lan, enabled=enabled,
        )
    return _load_notifications_config()


def _subscribe_sync(sub: Any, user_agent: str, label: str) -> dict[str, Any]:
    """Persist a Web Push subscription and return saved metadata plus total count."""
    saved = web_push.upsert_subscription(sub, user_agent=user_agent, label=label)
    return {"ok": True, "subscription": saved, "count": len(web_push.list_subscriptions())}


def _load_sse_snapshot() -> dict[str, Any]:
    """Load initial SSE snapshot frame payload."""
    server_ts = time.time()
    notices, pending = _active_notices_and_leases()
    return {
        "frame_v": 1,
        "server_ts": server_ts,
        "notices": notices,
        "pending_lease_requests": pending,
        "lease_defaults": session_leases.get_lease_defaults(),
    }


def _extract_raw_qs(scope: Mapping[str, Any] | None, raw_qs: str) -> str:
    """Resolve query string from explicit `raw_qs` or ASGI `scope['query_string']`."""
    if raw_qs or not scope:
        return raw_qs
    qs_val = scope.get("query_string")
    return qs_val.decode("latin-1", errors="ignore") if isinstance(qs_val, (bytes, bytearray)) else str(qs_val or "")


async def _watch_disconnect(receive: Any) -> None:
    """Wait until ASGI `receive` yields `http.disconnect` or stream end."""
    while True:
        msg = await receive()
        if not isinstance(msg, dict) or msg.get("type") == "http.disconnect":
            return


async def _cancel_task(task: asyncio.Task[Any] | None) -> None:
    """Cancel an asyncio task and suppress cancellation or stream errors."""
    if task is not None and not task.done():
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task


async def _handle_sse_events(scope: Mapping[str, Any] | None, method: str, receive: Any, send: Any, raw_qs: str) -> bool:
    """Serve `GET /web/api/notifications/events` SSE stream with `once=1` snapshot support."""
    if method not in ("GET", "HEAD"):
        return await _reject_method(send, ("GET", "HEAD"), method=method)
    qs_map = urllib.parse.parse_qs(_extract_raw_qs(scope, raw_qs), keep_blank_values=True)
    once_mode = "1" in qs_map.get("once", [])
    snapshot = await anyio.to_thread.run_sync(_load_sse_snapshot)
    await send({"type": "http.response.start", "status": 200, "headers": _SSE_HEADERS})
    if method == "HEAD":
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return True
    snap_bytes = f"event: snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n".encode("utf-8")
    await send({"type": "http.response.body", "body": snap_bytes, "more_body": not once_mode})
    if once_mode:
        return True

    queue, unsubscribe = relay_bus.subscribe_sse()
    disc_task = asyncio.create_task(_watch_disconnect(receive)) if receive is not None else None
    get_task: asyncio.Task[Any] | None = None
    stream_broken = False
    try:
        while not (disc_task is not None and disc_task.done()):
            get_task = asyncio.create_task(queue.get())
            wait_set = {get_task, disc_task} if disc_task is not None else {get_task}
            done, _ = await asyncio.wait(wait_set, timeout=_SSE_HEARTBEAT_S, return_when=asyncio.FIRST_COMPLETED)
            if disc_task is not None and disc_task in done:
                await _cancel_task(get_task)
                get_task = None
                break
            if get_task in done:
                frame = get_task.result()
                get_task = None
                ev_name = str(frame.get("event") or "message").replace("\r", "").replace("\n", "")
                chunk = f"event: {ev_name}\ndata: {json.dumps(frame, ensure_ascii=False)}\n\n".encode("utf-8")
            else:
                await _cancel_task(get_task)
                get_task = None
                chunk = b": ping\n\n"
            try:
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            except Exception:
                stream_broken = True
                break
    finally:
        unsubscribe()
        await _cancel_task(get_task)
        await _cancel_task(disc_task)
        if not stream_broken:
            with suppress(Exception):
                await send({"type": "http.response.body", "body": b"", "more_body": False})
    return True


async def _handle_push_routes(api_path: str, headers: list[tuple[bytes, bytes]], method: str, receive: Any, send: Any) -> bool:
    """Dispatch authenticated `/web/api/push/{subscribe,unsubscribe,test}` routes."""
    if api_path == "/web/api/push/subscribe":
        if (body := await _read_post_json(receive, send, method)) is None:
            return True
        ua = _normalize_headers(headers).get("user-agent", "")
        try:
            res = await anyio.to_thread.run_sync(_subscribe_sync, body.get("subscription"), ua, str(body.get("label") or ""))
        except ValueError as exc:
            await _send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
            return True
        await _send_json(send, 200, res, method=method)
        return True
    if api_path == "/web/api/push/unsubscribe":
        if (body := await _read_post_json(receive, send, method)) is None:
            return True
        target = str(body.get("endpoint") or body.get("id") or "").strip()
        await _send_json(send, 200, await anyio.to_thread.run_sync(web_push.remove_subscription, target), method=method)
        return True
    if api_path == "/web/api/push/test":
        if await _read_post_json(receive, send, method) is None:
            return True
        payload = {"title": "AGY-Nexus Test Push", "body": "Web Push delivery verified.", "event": "test", "severity": "info", "url": "/web#analytics"}
        await _send_json(send, 200, await anyio.to_thread.run_sync(web_push.send_push_notification, payload), method=method)
        return True
    return False


async def _handle_notifications_routes(api_path: str, scope: Mapping[str, Any] | None, method: str, receive: Any, send: Any, raw_qs: str) -> bool:
    """Dispatch authenticated `/web/api/notifications/*` routes."""
    if api_path == "/web/api/notifications/events":
        return await _handle_sse_events(scope, method, receive, send, raw_qs)
    if api_path == "/web/api/notifications/config":
        if method in ("GET", "HEAD"):
            await _send_json(send, 200, await anyio.to_thread.run_sync(_load_notifications_config), method=method)
            return True
        if method != "POST":
            return await _reject_method(send, ("GET", "HEAD", "POST"), method=method)
        if (body := await _read_json_or_error(receive, send, method)) is None:
            return True
        try:
            res = await anyio.to_thread.run_sync(_apply_notifications_config, body)
        except ValueError as exc:
            await _send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
            return True
        await _send_json(send, 200, res, method=method)
        return True
    if api_path == "/web/api/notifications/dismiss":
        if (body := await _read_post_json(receive, send, method)) is None:
            return True
        if body.get("all") is True:
            await _send_json(send, 200, await anyio.to_thread.run_sync(relay_bus.dismiss_all_notices), method=method)
            return True
        for field in ("notice_id", "dedupe_key", "request_id"):
            val = body.get(field)
            if val is not None and (not isinstance(val, str) or len(val) > 120):
                await _send_json(send, 400, {"ok": False, "code": "INVALID_DISMISS_PARAM", "error": f"{field} must be a string <= 120 characters."}, method=method)
                return True
        if nid := (body.get("notice_id") or "").strip():
            res = await anyio.to_thread.run_sync(relay_bus.dismiss_notice, nid)
            await _send_json(send, 200 if res.get("ok") else 404, res, method=method)
            return True
        if (dkey := (body.get("dedupe_key") or "").strip()) and hasattr(relay_bus, "dismiss_notice_by_dedupe_key"):
            res = await anyio.to_thread.run_sync(relay_bus.dismiss_notice_by_dedupe_key, dkey)
            await _send_json(send, 200, res, method=method)
            return True
        if (rid := (body.get("request_id") or "").strip()) and hasattr(relay_bus, "dismiss_notice_by_dedupe_key"):
            res = await anyio.to_thread.run_sync(functools.partial(relay_bus.dismiss_notice_by_dedupe_key, rid, lease_only=True))
            await _send_json(send, 200, res, method=method)
            return True
        await _send_json(send, 400, {"ok": False, "code": "NOTICE_ID_REQUIRED", "error": "notice_id, dedupe_key, request_id, or all=true is required."}, method=method)
        return True
    if api_path == "/web/api/notifications/webhook/test":
        if await _read_post_json(receive, send, method) is None:
            return True
        ev_payload = {"frame_v": 1, "event": "webhook_test", "title": "AGY-Nexus Webhook Test", "body": "Signed webhook verification.", "ts": time.time()}
        res = await anyio.to_thread.run_sync(functools.partial(webhook_notifier.send_webhook_event, ev_payload, force=True))
        await _send_json(send, 200, res, method=method)
        return True
    return False


async def _handle_lease_requests_routes(api_path: str, method: str, receive: Any, send: Any) -> bool:
    """Dispatch authenticated `/web/api/leases/requests` and `/{request_id}/respond` routes."""
    if api_path == "/web/api/leases/requests":
        if method not in ("GET", "HEAD"):
            return await _reject_method(send, ("GET", "HEAD"), method=method)
        summary = await anyio.to_thread.run_sync(lease_requests.list_lease_request_status_summary)
        defs = await anyio.to_thread.run_sync(session_leases.get_lease_defaults)
        payload = {
            "ok": True,
            "requests": summary["pending"],
            "lease_defaults": defs,
            "approval_window_seconds": summary["approval_window_seconds"],
            "allowed_approval_window_seconds": list(session_leases.ALLOWED_APPROVAL_WINDOW_SECONDS),
            "request_summary": summary,
        }
        await _send_json(send, 200, payload, method=method)
        return True
    prefix, suffix = "/web/api/leases/requests/", "/respond"
    if api_path.startswith(prefix) and api_path.endswith(suffix):
        raw_req_id = api_path[len(prefix):-len(suffix)]
        if not raw_req_id or "/" in raw_req_id:
            return False
        if (body := await _read_post_json(receive, send, method)) is None:
            return True
        req_id, action, dur = urllib.parse.unquote(raw_req_id), str(body.get("action") or ""), body.get("duration_hours")
        req_scope, revisit_s = body.get("scope"), body.get("revisit_seconds")
        raw_standing, raw_also_ro = body.get("standing"), body.get("also_standing_read_only", False)
        try:
            if (raw_standing is not None and not isinstance(raw_standing, bool)) or not isinstance(raw_also_ro, bool):
                raise ValueError("standing and also_standing_read_only must be booleans.")
            res = await anyio.to_thread.run_sync(
                functools.partial(
                    lease_requests.respond_lease_request, req_id, action,
                    duration_hours=dur, scope=req_scope, revisit_seconds=revisit_s,
                    standing=raw_standing, also_standing_read_only=raw_also_ro,
                )
            )
        except ValueError as exc:
            await _send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
            return True
        status = 200 if res.get("ok") else {
            "REQUEST_NOT_FOUND": 404, "REQUEST_ALREADY_RESOLVED": 409, "REQUEST_EXPIRED": 409,
            "LEASE_INVALID_PROJECT_SLUG": 400, "PROJECT_BOOTSTRAP_FAILED": 502,
        }.get(str(res.get("code") or ""), 400)
        await _send_json(send, status, res, method=method)
        return True
    return False


def _matches_owned_prefix(api_path: str) -> bool:
    """Return True if `api_path` belongs to push, notifications, or lease-requests endpoints."""
    if api_path.startswith(("/web/api/push/", "/web/api/notifications/")):
        return True
    return api_path == "/web/api/leases/requests" or api_path.startswith("/web/api/leases/requests/")


async def handle_notifications_or_push_request(
    clean_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]], method: str,
    receive: Any, send: Any, *, raw_qs: str = "", check_passphrase_fn: Callable[[str], bool] | None = None,
) -> bool:
    """Handle `/web/api/push/*`, `/web/api/notifications/*`, and `/web/api/leases/requests*` routes."""
    norm_path = (clean_path or "").rstrip("/")
    idx = norm_path.find("/web/api/")
    if idx < 0:
        return False
    api_path, meth = norm_path[idx:], (method or "GET").strip().upper()
    if not _matches_owned_prefix(api_path):
        return False
    try:
        if api_path == "/web/api/push/vapid-key":
            if meth not in ("GET", "HEAD"):
                return await _reject_method(send, ("GET", "HEAD"), method=meth)
            await _send_json(send, 200, {"ok": True, "public_key": await anyio.to_thread.run_sync(web_push.get_vapid_public_key)}, method=meth)
            return True
        if await reject_unapproved_password_header(send, headers, scope, method=meth):
            return True
        if not (auth := authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn or verify_recovery_password, scope=scope)):
            await _send_json(send, 401, {"ok": False, "error": "Unauthorized"}, method=meth)
            return True
        if await reject_if_cookie_csrf(send, auth, meth, headers, scope):
            return True
        if await _handle_push_routes(api_path, headers, meth, receive, send):
            return True
        if await _handle_notifications_routes(api_path, scope, meth, receive, send, raw_qs):
            return True
        return await _handle_lease_requests_routes(api_path, meth, receive, send)
    except (RelayBusError, WebPushStoreError, WebhookStoreError, LeaseStoreError) as exc:
        code = str(getattr(exc, "code", "STORE_ERROR") or "STORE_ERROR")
        await _send_json(send, int(getattr(exc, "status", 500) or 500), {"ok": False, "code": code, "error": str(exc)}, method=meth)
        return True
