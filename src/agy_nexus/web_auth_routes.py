#!/usr/bin/env python3
"""agy_nexus.web_auth_routes — Web Passkey Authentication, Sessions & Lease Admin HTTP Routes."""
from __future__ import annotations

import hmac
import json
from pathlib import Path
import time
from typing import Any, Callable, Mapping
import urllib.parse

import agy_nexus.config as cfg
import agy_nexus.passkey_auth as passkey_auth
import agy_nexus.recovery_auth as recovery_auth
import agy_nexus.session_leases as session_leases
from agy_nexus.session_leases import LeaseStoreError

_MAX_JSON_BODY_BYTES = 65536
_AUTH_VERIFY_MAX_BYTES = 4096
_PASSPHRASE_HEADERS: tuple[str, ...] = ("x-nexus-passphrase", "x-bridge-passphrase", "x-session-passphrase", "x-passphrase")
_MUTATING_METHODS: frozenset[str] = frozenset({"POST", "DELETE", "PUT", "PATCH"})


def _normalize_headers(headers: Any) -> dict[str, str]:
    """Normalize ASGI/Mapping HTTP headers into lowercase-keyed string dict."""
    out: dict[str, str] = {}
    items = headers.items() if isinstance(headers, Mapping) else (headers or ())
    for raw_k, raw_v in items:
        k = (raw_k.decode("latin-1", errors="ignore") if isinstance(raw_k, (bytes, bytearray)) else str(raw_k)).strip().lower()
        v = (raw_v.decode("latin-1", errors="ignore") if isinstance(raw_v, (bytes, bytearray)) else str(raw_v)).strip()
        if k and (k not in out or not out[k]):
            out[k] = v
    return out


def _extract_auth_candidates(headers: Any, extra_passphrase: str = "") -> list[tuple[str, bool]]:
    """Extract non-empty `(token, is_bearer)` candidates from request headers and extra_passphrase."""
    hdrs = _normalize_headers(headers)
    candidates: list[tuple[str, bool]] = [(val, False) for key in _PASSPHRASE_HEADERS if (val := hdrs.get(key, "").strip())]
    if auth_hdr := hdrs.get("authorization", ""):
        parts = auth_hdr.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and (tok := parts[1].strip()):
            candidates.append((tok, True))
    if extra := (extra_passphrase.strip() if isinstance(extra_passphrase, str) else str(extra_passphrase or "").strip()):
        candidates.append((extra, False))
    return candidates


def has_password_header_attempt(headers: Any, extra_passphrase: str = "") -> bool:
    """Return True if any passphrase header or non-empty extra_passphrase is present."""
    hdrs = _normalize_headers(headers)
    if any(hdrs.get(key, "").strip() for key in _PASSPHRASE_HEADERS):
        return True
    extra = extra_passphrase.strip() if isinstance(extra_passphrase, str) else str(extra_passphrase or "").strip()
    return bool(extra)


def authorize_web_request(
    headers: Any, *, check_passphrase_fn: Callable[[str], bool] | None = None,
    bg_dir: Path | str | None = None, extra_passphrase: str = "", scope: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Authorize full dashboard web requests via Bearer PATH_SECRET, approved-IP recovery password, or passkey session cookie."""
    candidates = _extract_auth_candidates(headers, extra_passphrase=extra_passphrase)
    if candidates:
        for tok, _ in candidates:
            if session_leases.is_lease_token(tok):
                return None
        path_secret = (cfg.PATH_SECRET or "").strip()
        for tok, is_bearer in candidates:
            if is_bearer and path_secret and hmac.compare_digest(tok, path_secret):
                return {"method": "bearer", "token_kind": "path_secret"}
        pw_candidates = [tok for tok, is_bearer in candidates if not is_bearer]
        if pw_candidates and recovery_auth.is_password_login_allowed(headers, scope=scope):
            check_fn = check_passphrase_fn or recovery_auth.verify_recovery_password
            for tok in pw_candidates:
                if check_fn(tok):
                    return {"method": "recovery_password"}
        return None
    if sess := passkey_auth.verify_web_session_cookie(bg_dir=bg_dir, headers=headers):
        return {
            "method": "passkey_session",
            "auth_method": str(sess.get("auth_method") or "passkey"),
            "session": sess,
        }
    return None


async def _send_json(
    send: Any, status: int, payload: dict[str, Any], *, extra_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET",
) -> None:
    """Send a JSON ASGI response with strict no-store caching headers."""
    body_b = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"), (b"content-length", str(len(body_b)).encode("ascii")),
        (b"cache-control", b"no-store"), (b"pragma", b"no-cache"), (b"x-content-type-options", b"nosniff"), *(extra_headers or ()),
    ]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})


async def reject_unapproved_password_header(
    send: Any, headers: Any, scope: Mapping[str, Any] | None, *, extra_passphrase: str = "", method: str = "GET",
) -> bool:
    """Reject password header or query attempts from unapproved client IPs with 403."""
    if has_password_header_attempt(headers, extra_passphrase=extra_passphrase) and not recovery_auth.is_password_login_allowed(headers, scope=scope):
        await _send_json(send, 403, {"ok": False, "unlocked": False, "code": "RECOVERY_IP_NOT_ALLOWED", "error": "Recovery password login is disabled for this client IP."}, method=method)
        return True
    return False


async def _read_json_or_error(receive: Any, send: Any, method: str, *, max_bytes: int = _MAX_JSON_BODY_BYTES) -> dict[str, Any] | None:
    """Read bounded JSON object from ASGI receive, sending a 400/413 JSON error and returning None on failure."""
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
            if total > max_bytes:
                await _send_json(send, 413, {"ok": False, "error": f"Request body exceeds {max_bytes} byte limit."}, method=method)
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


async def _send_json_err(send: Any, status: int, code: str, message: str, *, method: str = "GET") -> bool:
    """Send structured JSON error response with status, code, and message, returning True."""
    await _send_json(send, status, {"ok": False, "error": message, "code": code}, method=method)
    return True


async def _send_passkey_error(send: Any, err: passkey_auth.PasskeyAuthError, *, method: str = "GET") -> bool:
    """Send structured PasskeyAuthError JSON response and return True."""
    return await _send_json_err(send, err.status, err.code, err.message, method=method)


async def _reject_method(send: Any, allowed: tuple[str, ...], *, method: str = "GET") -> bool:
    """Send 405 Method Not Allowed with Allow header and return True."""
    allow_b = ", ".join(allowed).encode("ascii")
    await _send_json(send, 405, {"ok": False, "error": "Method not allowed."}, extra_headers=[(b"allow", allow_b)], method=method)
    return True


def _validate_recovery_origin_and_https(headers: Any, scope: Mapping[str, Any] | None) -> bool:
    """Validate recovery Origin header (if present) and return recovery HTTPS flag or raise PasskeyAuthError."""
    ok, st, code, err_msg = recovery_auth.validate_recovery_origin_header(headers, scope=scope)
    if not ok: raise passkey_auth.PasskeyAuthError(err_msg, status=st, code=code)
    rec = recovery_auth.resolve_recovery_origin_and_https(headers, scope=scope)
    if not rec.get("ok"): raise passkey_auth.PasskeyAuthError(str(rec.get("error") or "Invalid Host header."), status=int(rec.get("status") or 400), code=str(rec.get("code") or "INVALID_HOST"))
    return bool(rec["is_https"])


async def _reject_if_cookie_csrf(send: Any, auth: Mapping[str, Any] | None, method: str, headers: Any, scope: Mapping[str, Any] | None) -> bool:
    """Enforce Sec-Fetch-Site and Origin defense-in-depth on cookie-authenticated mutations."""
    if not auth or auth.get("method") != "passkey_session" or method not in _MUTATING_METHODS: return False
    hdrs = _normalize_headers(headers)
    sfs = hdrs.get("sec-fetch-site", "").strip().lower()
    if sfs and sfs not in ("same-origin", "none"):
        return await _send_passkey_error(send, passkey_auth.PasskeyAuthError("Cross-site cookie mutation rejected.", status=403, code="ORIGIN_MISMATCH"), method=method)
    if hdrs.get("origin", "").strip():
        try:
            _validate_recovery_origin_and_https(headers, scope) if auth.get("auth_method") == "recovery_password" else passkey_auth.resolve_rp_and_origins(headers, scope=scope)
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
    return False


reject_if_cookie_csrf = _reject_if_cookie_csrf


def _get_passkey_summary_with_user_id() -> dict[str, Any]:
    """Return passkey summary ensuring `user_id` is included for authenticated management callers."""
    return dict(passkey_auth.get_passkey_summary(include_user_id=True))


def _passkey_state_tail(headers: Any, scope: Mapping[str, Any] | None) -> dict[str, Any]:
    """Build updated passkeys/user_id/rp_id fields returned after registration or revocation."""
    summary = _get_passkey_summary_with_user_id()
    try: rp_id = str(passkey_auth.resolve_rp_and_origins(headers, scope=scope).get("rp_id") or "")
    except passkey_auth.PasskeyAuthError: rp_id = ""
    return {"passkeys": summary.get("passkeys", []), "user_id": summary.get("user_id", ""), "rp_id": rp_id}


def _execute_lock_all() -> dict[str, int]:
    """Revoke all scoped leases, invalidate all web sessions, and lock the server deadbolt."""
    lease_res, sess_res = session_leases.lock_all_leases(), passkey_auth.revoke_all_web_sessions()
    with cfg._STATE_LOCK:
        cfg.SESSION_STATE["unlocked_at"] = 0.0
        cfg._save_session_state()
    return {"revoked_leases": int(lease_res.get("revoked_count") or 0), "revoked_sessions": int(sess_res.get("revoked_count") or 0)}


def _revoke_cookie_safe(headers: Any, scope: Mapping[str, Any] | None) -> dict[str, Any]:
    """Call revoke_web_session_from_headers while tolerating invalid Host/Origin headers."""
    try: return passkey_auth.revoke_web_session_from_headers(None, headers, scope=scope)
    except passkey_auth.PasskeyAuthError: return passkey_auth.revoke_web_session_from_headers(None, headers, is_https=False)


async def handle_recovery_auth_verify(headers: Any, method: str, receive: Any, t0: float, send: Any, *, scope: Mapping[str, Any] | None = None) -> bool:
    """Handle POST /web/api/auth/verify and /web/api/unlock via Approved-IP-Only recovery password."""
    meth = (method or "GET").strip().upper()
    if meth != "POST":
        await _send_json(send, 405, {"ok": False, "unlocked": False, "error": "Method not allowed."}, extra_headers=[(b"allow", b"POST")], method=meth)
        return True
    if not recovery_auth.is_password_login_allowed(headers, scope=scope):
        await _send_json(send, 403, {"ok": False, "unlocked": False, "code": "RECOVERY_IP_NOT_ALLOWED", "error": "Recovery password login is disabled for this client IP."}, method=meth)
        return True
    hdrs = _normalize_headers(headers)
    supplied_pass = next((v for k in _PASSPHRASE_HEADERS if (v := hdrs.get(k, "").strip())), "")
    if not supplied_pass:
        if (body := await _read_json_or_error(receive, send, meth, max_bytes=_AUTH_VERIFY_MAX_BYTES)) is None: return True
        supplied_pass = next((val for k in ("password", "passphrase") if isinstance(body.get(k), str) and (val := body[k].strip())), "")
    if not supplied_pass or session_leases.is_lease_token(supplied_pass) or not recovery_auth.verify_recovery_password(supplied_pass):
        await _send_json(send, 401, {"ok": False, "unlocked": False, "error": "Invalid recovery password."}, method=meth)
        print(f"[agy-nexus] http=POST rpc=web_auth_verify tool=- status=401 ms={int((time.time() - t0) * 1000)}", flush=True)
        return True
    try:
        rec_https = _validate_recovery_origin_and_https(headers, scope)
        sess = passkey_auth.issue_web_session(None, headers=headers, scope=scope, is_https=rec_https, credential_id="recovery_password")
    except passkey_auth.PasskeyAuthError as err:
        return await _send_passkey_error(send, err, method=meth)
    cookie_hdrs = [(b"set-cookie", str(sess["set_cookie"]).encode("utf-8"))]
    await _send_json(send, 200, {
        "ok": True, "unlocked": True, "authenticated": True,
        "auth_method": "recovery_password", "session_expires_at": sess["expires_at"],
    }, extra_headers=cookie_hdrs, method=meth)
    print(f"[agy-nexus] http=POST rpc=web_auth_verify tool=- status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
    return True


async def _handle_public_auth_route(
    api_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]],
    method: str, receive: Any, t0: float, send: Any, check_passphrase_fn: Callable[[str], bool] | None,
) -> bool:
    """Dispatch public auth status, recovery password verify, passkey login, and idempotent logout routes."""
    if api_path == "/web/api/auth/status":
        if method not in ("GET", "HEAD"):
            return await _reject_method(send, ("GET", "HEAD"), method=method)
        auth = authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn, scope=scope)
        summary = passkey_auth.get_passkey_summary()
        await _send_json(send, 200, {
            "ok": True, "authenticated": bool(auth), "auth_method": (auth or {}).get("method", ""),
            "passkeys_registered": bool(summary.get("has_passkeys")),
            "registered_count": int(summary.get("registered_count") or 0),
            "password_allowed": recovery_auth.is_password_login_allowed(headers, scope=scope),
            "session_expires_at": ((auth or {}).get("session") or {}).get("expires_at"),
        }, method=method)
        return True
    if api_path in ("/web/api/auth/verify", "/web/api/unlock"):
        return await handle_recovery_auth_verify(headers, method, receive, t0, send, scope=scope)
    if api_path == "/web/api/auth/passkey/login/options":
        if method != "POST":
            return await _reject_method(send, ("POST",), method=method)
        try:
            await _send_json(send, 200, passkey_auth.begin_authentication(None, headers, scope=scope), method=method)
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
        return True
    if api_path == "/web/api/auth/passkey/login/verify":
        if method != "POST":
            return await _reject_method(send, ("POST",), method=method)
        if (body := await _read_json_or_error(receive, send, method)) is None:
            return True
        try:
            res = passkey_auth.complete_authentication(None, challenge_id=str(body.get("challenge_id") or ""), credential=body.get("credential"))
            sess = passkey_auth.issue_web_session(None, headers=headers, scope=scope, is_https=res["is_https"], credential_id=res["credential_id"])
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
        cookie_hdrs = [(b"set-cookie", str(sess["set_cookie"]).encode("utf-8"))]
        await _send_json(send, 200, {
            "ok": True, "authenticated": True, "auth_method": "passkey_session",
            "credential": res["credential"], "session_expires_at": sess["expires_at"],
        }, extra_headers=cookie_hdrs, method=method)
        print(f"[agy-nexus] http=POST rpc=passkey_login_verify status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
        return True
    if api_path == "/web/api/auth/logout":
        if method != "POST":
            return await _reject_method(send, ("POST",), method=method)
        if await reject_unapproved_password_header(send, headers, scope, method=method):
            return True
        if (body := await _read_json_or_error(receive, send, method)) is None:
            return True
        auth = authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn, scope=scope)
        if await _reject_if_cookie_csrf(send, auth, method, headers, scope):
            return True
        want_lock = body.get("lock_leases") is True
        rev_res = _revoke_cookie_safe(headers, scope)
        locked_all = None
        if want_lock and auth:
            try:
                locked_all = _execute_lock_all()
            except LeaseStoreError as err:
                return await _send_json_err(send, err.status, err.code, str(err), method=method)
        cookie_hdrs = [(b"set-cookie", str(rev_res["set_cookie"]).encode("utf-8"))]
        await _send_json(send, 200, {"ok": True, "revoked": bool(rev_res.get("revoked")), "locked": bool(locked_all)}, extra_headers=cookie_hdrs, method=method)
        print(f"[agy-nexus] http=POST rpc=web_logout locked={bool(locked_all)} status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
        return True
    return False


def _match_subresource_route(api_path: str, prefix: str, exact_routes: tuple[str, ...]) -> tuple[str, str] | None:
    """Match exact paths or `/{id}` (`DELETE`) / `/{id}/revoke` (`POST`) subresource routes."""
    if api_path in exact_routes:
        return api_path, ""
    if api_path.startswith(prefix):
        sub = api_path[len(prefix):]
        if sub.endswith("/revoke"):
            item_id = sub[:-len("/revoke")]
            if item_id and "/" not in item_id:
                return "revoke_post", item_id
        elif sub and "/" not in sub:
            return "revoke_delete", sub
    return None


async def _handle_passkey_admin_route(
    api_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]],
    method: str, receive: Any, send: Any, check_passphrase_fn: Callable[[str], bool] | None,
) -> bool:
    """Dispatch authenticated passkey listing, registration, and revocation routes."""
    matched = _match_subresource_route(
        api_path, "/web/api/auth/passkeys/",
        ("/web/api/auth/passkeys", "/web/api/auth/passkey/register/options", "/web/api/auth/passkey/register/verify"),
    )
    if matched is None:
        return False
    if await reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    if not (auth := authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn, scope=scope)):
        await _send_json(send, 401, {"ok": False, "error": "Unauthorized"}, method=method)
        return True
    if await _reject_if_cookie_csrf(send, auth, method, headers, scope):
        return True
    kind, raw_cred_id = matched
    if kind == "/web/api/auth/passkeys":
        if method not in ("GET", "HEAD"):
            return await _reject_method(send, ("GET", "HEAD"), method=method)
        try:
            rp_id = str(passkey_auth.resolve_rp_and_origins(headers, scope=scope).get("rp_id") or "")
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
        await _send_json(send, 200, {"ok": True, **_get_passkey_summary_with_user_id(), "rp_id": rp_id}, method=method)
        return True
    if kind == "/web/api/auth/passkey/register/options":
        if method != "POST":
            return await _reject_method(send, ("POST",), method=method)
        if (body := await _read_json_or_error(receive, send, method)) is None:
            return True
        try:
            opts = passkey_auth.begin_registration(None, headers, label=str(body.get("label") or ""), scope=scope)
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
        await _send_json(send, 200, opts, method=method)
        return True
    if kind == "/web/api/auth/passkey/register/verify":
        if method != "POST":
            return await _reject_method(send, ("POST",), method=method)
        if (body := await _read_json_or_error(receive, send, method)) is None:
            return True
        try:
            res = passkey_auth.complete_registration(None, challenge_id=str(body.get("challenge_id") or ""), credential=body.get("credential"), label=str(body.get("label") or ""))
        except passkey_auth.PasskeyAuthError as err:
            return await _send_passkey_error(send, err, method=method)
        await _send_json(send, 200, {"ok": True, "credential": res["credential"], "registered_count": res["registered_count"], **_passkey_state_tail(headers, scope)}, method=method)
        return True
    expected_method = "POST" if kind == "revoke_post" else "DELETE"
    if method != expected_method:
        return await _reject_method(send, (expected_method,), method=method)
    try:
        res = passkey_auth.revoke_passkey(None, urllib.parse.unquote(raw_cred_id))
    except passkey_auth.PasskeyAuthError as err:
        return await _send_passkey_error(send, err, method=method)
    await _send_json(send, 200, {"ok": True, "revoked_id": res["revoked_id"], "remaining_count": res["remaining_count"], **_passkey_state_tail(headers, scope)}, method=method)
    return True


async def _handle_lease_admin_route(
    api_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]],
    method: str, receive: Any, t0: float, send: Any, check_passphrase_fn: Callable[[str], bool] | None,
) -> bool:
    """Dispatch authenticated lease listing, defaults, issuance, revocation, and lock-all routes."""
    matched = _match_subresource_route(
        api_path, "/web/api/leases/",
        ("/web/api/leases", "/web/api/leases/defaults", "/web/api/leases/lock-all"),
    )
    if matched is None:
        return False
    if await reject_unapproved_password_header(send, headers, scope, method=method):
        return True
    if not (auth := authorize_web_request(headers, check_passphrase_fn=check_passphrase_fn, scope=scope)):
        await _send_json(send, 401, {"ok": False, "error": "Unauthorized"}, method=method)
        return True
    if await _reject_if_cookie_csrf(send, auth, method, headers, scope):
        return True
    kind, raw_lease_id = matched
    try:
        if kind == "/web/api/leases":
            if method in ("GET", "HEAD"):
                defaults = session_leases.get_lease_defaults()
                await _send_json(send, 200, {
                    "ok": True, "leases": session_leases.list_active_leases(),
                    "allowed_hours": list(session_leases.ALLOWED_LEASE_HOURS),
                    "allowed_revisit_seconds": list(session_leases.ALLOWED_REVISIT_SECONDS),
                    "default_max_hours": defaults["max_duration_hours"],
                    "default_revisit_seconds": defaults["revisit_seconds"],
                }, method=method)
                return True
            if method != "POST":
                return await _reject_method(send, ("GET", "HEAD", "POST"), method=method)
            if (body := await _read_json_or_error(receive, send, method)) is None:
                return True
            try:
                lease_scope = body.get("scope") if body.get("scope") is not None else "read_only"
                issued = session_leases.issue_session_lease(
                    None, project_id=str(body.get("project_id") or ""), session_id=str(body.get("session_id") or ""),
                    project_name=str(body.get("project_name") or ""), duration_hours=body.get("duration_hours"),
                    revisit_seconds=body.get("revisit_seconds"), handoff_id=str(body.get("handoff_id") or ""),
                    scope=lease_scope, chat_label=str(body.get("chat_label") or ""),
                )
            except (ValueError, TypeError, OverflowError) as exc:
                await _send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
                return True
            await _send_json(send, 200, issued, method=method)
            return True
        if kind == "/web/api/leases/defaults":
            choices = {"allowed_hours": list(session_leases.ALLOWED_LEASE_HOURS), "allowed_revisit_seconds": list(session_leases.ALLOWED_REVISIT_SECONDS)}
            if method in ("GET", "HEAD"):
                await _send_json(send, 200, {"ok": True, **session_leases.get_lease_defaults(), **choices}, method=method)
                return True
            if method != "POST":
                return await _reject_method(send, ("GET", "HEAD", "POST"), method=method)
            if (body := await _read_json_or_error(receive, send, method)) is None:
                return True
            try:
                updated = session_leases.set_lease_defaults(None, max_duration_hours=body.get("max_duration_hours"), revisit_seconds=body.get("revisit_seconds"))
            except (ValueError, TypeError, OverflowError) as exc:
                await _send_json(send, 400, {"ok": False, "error": str(exc)}, method=method)
                return True
            await _send_json(send, 200, {"ok": True, **updated, **choices}, method=method)
            return True
        if kind == "/web/api/leases/lock-all":
            if method != "POST":
                return await _reject_method(send, ("POST",), method=method)
            lock_res = _execute_lock_all()
            set_cookie = str(_revoke_cookie_safe(headers, scope).get("set_cookie") or "")
            cookie_hdrs = [(b"set-cookie", set_cookie.encode("utf-8"))] if set_cookie else []
            await _send_json(send, 200, {"ok": True, "locked": True, **lock_res}, extra_headers=cookie_hdrs, method=method)
            print(f"[agy-nexus] http=POST rpc=leases_lock_all status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
            return True
        expected_method = "POST" if kind == "revoke_post" else "DELETE"
        if method != expected_method:
            return await _reject_method(send, (expected_method,), method=method)
        res = session_leases.revoke_lease(None, urllib.parse.unquote(raw_lease_id))
        await _send_json(send, 200 if res.get("ok") else 404, res, method=method)
        return True
    except LeaseStoreError as err:
        return await _send_json_err(send, err.status, err.code, str(err), method=method)


async def handle_web_auth_or_lease_request(
    clean_path: str, scope: Mapping[str, Any] | None, headers: list[tuple[bytes, bytes]],
    method: str, receive: Any, t0: float, send: Any, *, check_passphrase_fn: Callable[[str], bool] | None = None,
) -> bool:
    """Handle `/web/api/auth/*` and `/web/api/leases/*` HTTP endpoints."""
    norm_path = (clean_path or "").rstrip("/")
    idx = norm_path.find("/web/api/")
    if idx < 0:
        return False
    api_path, meth = norm_path[idx:], (method or "GET").strip().upper()
    if await _handle_public_auth_route(api_path, scope, headers, meth, receive, t0, send, check_passphrase_fn):
        return True
    if await _handle_passkey_admin_route(api_path, scope, headers, meth, receive, send, check_passphrase_fn):
        return True
    return await _handle_lease_admin_route(api_path, scope, headers, meth, receive, t0, send, check_passphrase_fn)
