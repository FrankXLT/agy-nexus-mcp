#!/usr/bin/env python3
"""agy_nexus.lease_web_routes — Authenticated Web Lease Admin & In-Place Edit HTTP Routes."""
from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Callable, Mapping
import urllib.parse

import agy_nexus.session_leases as session_leases
from agy_nexus.session_leases import LeaseStoreError

_ALLOWED_LEASE_SCOPES: tuple[str, ...] = ("read_only", "read_write", "read_handoff")
_LEASE_CONFLICT_CODES: frozenset[str] = frozenset({"LEASE_REVOKED", "LEASE_EXPIRED", "LEASE_REVISIT_EXPIRED"})
_APPROVE_BOOT_KEEP_FIELDS: frozenset[str] = frozenset({
    "request_id", "match_code", "status", "expires_at", "scope", "reason", "chat_label",
    "caller_project", "project_name", "session_title", "short_session_id", "request_kind",
    "remaining_s", "discovery", "standing", "requested_slug", "create_new_project",
    "last_origin", "requested_scope",
})


def _match_lease_route(api_path: str) -> tuple[str, str] | None:
    """Match `/web/api/leases*` routes excluding `/web/api/leases/requests*`."""
    exact = ("/web/api/leases", "/web/api/leases/defaults", "/web/api/leases/lock-all")
    if api_path in exact:
        return api_path, ""
    prefix = "/web/api/leases/"
    if not api_path.startswith(prefix):
        return None
    sub = api_path[len(prefix):]
    if not sub or sub == "requests" or sub.startswith("requests/"):
        return None
    for suffix, kind in (("/revoke", "revoke_post"), ("/update", "update_post")):
        if sub.endswith(suffix):
            item_id = sub[:-len(suffix)]
            return (kind, item_id) if (item_id and "/" not in item_id) else None
    return ("item", sub) if "/" not in sub else None


def _issue_lease_from_body(body: Mapping[str, Any]) -> dict[str, Any]:
    """Issue a standing or timed lease from POST /web/api/leases, optionally co-issuing a standing read_only tier."""
    pid, chat_label = str(body.get("project_id") or ""), str(body.get("chat_label") or "")
    base = {"project_id": pid, "session_id": str(body.get("session_id") or ""), "project_name": str(body.get("project_name") or ""), "chat_label": chat_label}
    raw_standing, raw_also_ro, raw_scope = body.get("standing", False), body.get("also_standing_read_only", False), body.get("scope")
    if not isinstance(raw_standing, bool) or not isinstance(raw_also_ro, bool):
        raise ValueError("standing and also_standing_read_only must be booleans.")
    lease_scope = str(raw_scope).strip() if raw_scope is not None else "read_only"
    if lease_scope not in _ALLOWED_LEASE_SCOPES:
        raise ValueError(f"scope must be one of {_ALLOWED_LEASE_SCOPES}, got {raw_scope!r}.")
    if raw_standing:
        if raw_scope is not None and lease_scope != "read_only":
            raise ValueError(f"standing leases only allow scope='read_only', got {raw_scope!r}.")
        return session_leases.issue_session_lease(None, **base, duration_hours=None, revisit_seconds=None, handoff_id=str(body.get("handoff_id") or ""), scope="read_only", standing=True)
    issued = session_leases.issue_session_lease(None, **base, duration_hours=body.get("duration_hours"), revisit_seconds=body.get("revisit_seconds"), handoff_id=str(body.get("handoff_id") or ""), scope=lease_scope, standing=False)
    if not (raw_also_ro and lease_scope in ("read_write", "read_handoff")):
        return issued
    norm_pid, norm_lbl = pid.strip(), " ".join(chat_label.split()).strip().lower()
    if any(
        str(it.get("project_id") or "").strip() == norm_pid and bool(it.get("standing")) and it.get("scope") == "read_only"
        and (not norm_lbl or not str(it.get("session_id") or "").strip() or not (lbl := " ".join(str(it.get("chat_label") or "").split()).strip().lower()) or lbl == norm_lbl)
        for it in session_leases.list_active_leases()
    ):
        return issued
    st = session_leases.issue_session_lease(None, **base, duration_hours=None, revisit_seconds=None, scope="read_only", standing=True)
    return {**issued, "standing_lease": st["lease"], "standing_token": st["token"]}


def _update_lease_from_body(lease_id: str, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    """Validate lease edit JSON and call `session_leases.update_session_lease`, mapping status codes."""
    if "standing" in body and not isinstance(body["standing"], bool):
        raise ValueError("standing must be a boolean.")
    raw_standing = body.get("standing")
    raw_scope = body.get("scope")
    eff_scope: str | None = None
    if raw_scope is not None:
        if not isinstance(raw_scope, str) or raw_scope.strip() not in _ALLOWED_LEASE_SCOPES:
            raise ValueError(f"scope must be one of {_ALLOWED_LEASE_SCOPES}, got {raw_scope!r}.")
        eff_scope = raw_scope.strip()
    res = session_leases.update_session_lease(
        None, lease_id,
        duration_hours=body.get("duration_hours"),
        revisit_seconds=body.get("revisit_seconds"),
        scope=eff_scope,
        standing=raw_standing,
    )
    if res.get("ok"):
        return 200, res
    code = str(res.get("code") or "")
    if code == "LEASE_NOT_FOUND":
        return 404, res
    if code in _LEASE_CONFLICT_CODES:
        return 409, res
    return 400, res


async def _handle_lease_collection_route(kind: str, headers: list[tuple[bytes, bytes]], scope: Mapping[str, Any] | None, method: str, receive: Any, t0: float, send: Any, web_auth: Any) -> bool:
    """Handle `/web/api/leases`, `/web/api/leases/defaults`, and `/web/api/leases/lock-all`."""
    if kind == "/web/api/leases":
        if method in ("GET", "HEAD"):
            defaults, leases = session_leases.get_lease_defaults(), session_leases.list_active_leases()
            standing_cnt = sum(1 for item in leases if bool(item.get("standing")))
            payload = {
                "ok": True, "leases": leases, "standing_count": standing_cnt, "timed_count": len(leases) - standing_cnt,
                "default_max_hours": defaults["max_duration_hours"], "default_revisit_seconds": defaults["revisit_seconds"],
                "approval_window_seconds": session_leases.get_approval_window_seconds(),
                "allowed_hours": list(session_leases.ALLOWED_LEASE_HOURS),
                "allowed_revisit_seconds": list(session_leases.ALLOWED_REVISIT_SECONDS),
                "allowed_approval_window_seconds": list(session_leases.ALLOWED_APPROVAL_WINDOW_SECONDS),
            }
            await web_auth._send_json(send, 200, payload, method=method)
            return True
        if method != "POST":
            return await web_auth._reject_method(send, ("GET", "HEAD", "POST"), method=method)
        if (body := await web_auth._read_json_or_error(receive, send, method)) is None:
            return True
        try:
            await web_auth._send_json(send, 200, web_auth._issue_lease_from_body(body), method=method)
        except (ValueError, TypeError, OverflowError) as exc:
            await web_auth._send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
        return True
    if kind == "/web/api/leases/defaults":
        choices = {
            "allowed_hours": list(session_leases.ALLOWED_LEASE_HOURS),
            "allowed_revisit_seconds": list(session_leases.ALLOWED_REVISIT_SECONDS),
            "allowed_approval_window_seconds": list(session_leases.ALLOWED_APPROVAL_WINDOW_SECONDS),
        }
        if method in ("GET", "HEAD"):
            aw = session_leases.get_approval_window_seconds()
            await web_auth._send_json(send, 200, {"ok": True, **session_leases.get_lease_defaults(), "approval_window_seconds": aw, **choices}, method=method)
            return True
        if method != "POST":
            return await web_auth._reject_method(send, ("GET", "HEAD", "POST"), method=method)
        if (body := await web_auth._read_json_or_error(receive, send, method)) is None:
            return True
        try:
            max_h, rev_s, aw_raw = body.get("max_duration_hours"), body.get("revisit_seconds"), body.get("approval_window_seconds")
            if max_h is not None:
                max_h = session_leases._parse_allowed_int(max_h, session_leases.ALLOWED_LEASE_HOURS, "max_duration_hours")
            if rev_s is not None:
                rev_s = session_leases._parse_allowed_int(rev_s, session_leases.ALLOWED_REVISIT_SECONDS, "revisit_seconds")
            if aw_raw is not None:
                aw_raw = session_leases._parse_allowed_int(aw_raw, session_leases.ALLOWED_APPROVAL_WINDOW_SECONDS, "approval_window_seconds")
            updated = (
                session_leases.set_lease_defaults(None, max_duration_hours=max_h, revisit_seconds=rev_s)
                if (max_h is not None or rev_s is not None)
                else session_leases.get_lease_defaults()
            )
            aw = (
                session_leases.set_approval_window_seconds(None, aw_raw)
                if aw_raw is not None
                else session_leases.get_approval_window_seconds()
            )
            await web_auth._send_json(send, 200, {"ok": True, **updated, "approval_window_seconds": aw, **choices}, method=method)
        except (ValueError, TypeError, OverflowError) as exc:
            await web_auth._send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
        except LeaseStoreError as err:
            await web_auth._send_json_err(send, err.status, err.code, str(err), method=method)
        return True
    if method != "POST":
        return await web_auth._reject_method(send, ("POST",), method=method)
    lock_res = web_auth._execute_lock_all()
    cookie_hdrs = [(b"set-cookie", sc.encode("utf-8"))] if (sc := str(web_auth._revoke_cookie_safe(headers, scope).get("set_cookie") or "")) else []
    await web_auth._send_json(send, 200, {"ok": True, "locked": True, **lock_res}, extra_headers=cookie_hdrs, method=method)
    print(f"[agy-nexus] http=POST rpc=leases_lock_all status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
    return True


async def _handle_lease_item_route(kind: str, raw_lease_id: str, method: str, receive: Any, send: Any, web_auth: Any) -> bool:
    """Handle `DELETE /leases/{id}`, `POST /leases/{id}/revoke`, `PATCH /leases/{id}`, and `POST /leases/{id}/update`."""
    allowed = ("POST",) if kind in ("revoke_post", "update_post") else ("DELETE", "PATCH")
    if method not in allowed:
        return await web_auth._reject_method(send, allowed, method=method)
    lease_id = urllib.parse.unquote(raw_lease_id)
    if kind == "revoke_post" or (kind == "item" and method == "DELETE"):
        res = session_leases.revoke_lease(None, lease_id)
        await web_auth._send_json(send, 200 if res.get("ok") else 404, res, method=method)
        return True
    if (body := await web_auth._read_json_or_error(receive, send, method)) is None:
        return True
    try:
        status, res = _update_lease_from_body(lease_id, body)
    except (ValueError, TypeError, OverflowError) as exc:
        await web_auth._send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
        return True
    await web_auth._send_json(send, status, res, method=method)
    return True


async def _handle_lease_admin_route(
    api_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]],
    method: str, receive: Any, t0: float, send: Any, check_passphrase_fn: Callable[[str], bool] | None,
) -> bool:
    """Dispatch authenticated lease listing, defaults, issuance, editing, revocation, and lock-all routes."""
    matched = _match_lease_route(api_path)
    if matched is None:
        return False
    import agy_nexus.web_auth_routes as web_auth_routes

    if await web_auth_routes.reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    if not (auth := web_auth_routes.authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn, scope=scope)):
        await web_auth_routes._send_json(send, 401, {"ok": False, "error": "Unauthorized"}, method=method)
        return True
    if await web_auth_routes._reject_if_cookie_csrf(send, auth, method, headers, scope):
        return True
    kind, raw_lease_id = matched
    try:
        if kind in ("/web/api/leases", "/web/api/leases/defaults", "/web/api/leases/lock-all"):
            return await _handle_lease_collection_route(kind, headers, scope, method, receive, t0, send, web_auth_routes)
        return await _handle_lease_item_route(kind, raw_lease_id, method, receive, send, web_auth_routes)
    except LeaseStoreError as err:
        return await web_auth_routes._send_json_err(send, err.status, err.code, str(err), method=method)


def render_approve_boot_html(
    target_html: Path,
    asset_tag: str,
    boot_auth: Mapping[str, Any] | None,
    raw_qs: str,
    render_fn: Callable[..., bytes],
    max_bytes: int = 15360,
) -> bytes:
    """Render approve.html and trim __AGY_BOOT_AUTH pending_lease_requests if output reaches max_bytes."""
    eff_boot: Mapping[str, Any] | None = boot_auth
    raw = render_fn(target_html, asset_tag, boot_auth=eff_boot)
    if len(raw) < max_bytes or not isinstance(eff_boot, Mapping) or "pending_lease_requests" not in eff_boot:
        return raw
    qs = urllib.parse.parse_qs(raw_qs or "", keep_blank_values=False)
    target_id = next((v.strip() for k in ("lease_request", "request_id") for v in qs.get(k, []) if v.strip()), "")
    reqs = [r for r in (eff_boot.get("pending_lease_requests") or []) if isinstance(r, Mapping)]
    if reqs:
        picked = [r for r in reqs if str(r.get("request_id") or "") == target_id][:1] if target_id else [
            max(enumerate(reqs), key=lambda iv: (float(iv[1].get("created_at") or 0.0), iv[0]))[1]
        ]
        if picked:
            compact = [
                {k: v for k, v in r.items() if k in _APPROVE_BOOT_KEEP_FIELDS and v is not None and v != "" and v is not False}
                for r in picked
            ]
            step_a = render_fn(target_html, asset_tag, boot_auth={**eff_boot, "pending_lease_requests": compact})
            if len(step_a) < max_bytes:
                return step_a
    trimmed_boot = dict(eff_boot)
    trimmed_boot.pop("pending_lease_requests", None)
    return render_fn(target_html, asset_tag, boot_auth=trimmed_boot)

