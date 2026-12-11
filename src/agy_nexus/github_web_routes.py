#!/usr/bin/env python3
"""agy_nexus.github_web_routes — Authenticated GitHub OAuth, Device Flow, PAT, Issues & Attachment HTTP Routes."""
from __future__ import annotations

import functools, json, os, urllib.parse
from typing import Any

import anyio

from agy_nexus.github_auth import (
    build_oauth_authorize_url, connect_with_pat, disconnect_github, exchange_oauth_code_and_save,
    get_github_auth_status, get_github_config, get_stored_access_token, poll_device_flow,
    render_oauth_callback_html, start_device_flow, verify_and_consume_oauth_state,
)
from agy_nexus.github_issues import fetch_community_pulse, fetch_known_issues, fetch_my_issues, read_attachment_png, submit_github_issue
from agy_nexus.passkey_store import merge_vary_headers
from agy_nexus.recovery_auth import resolve_recovery_origin_and_https, verify_recovery_password
from agy_nexus.release_poller import sanitize_release_text
from agy_nexus.web_auth_routes import authorize_web_request, reject_if_cookie_csrf
from agy_nexus.web_boot import maybe_compress_body

_GITHUB_API_PREFIX = "/web/api/github/"
_AUTH_REQUIRED_MSG = "Authentication required. Sign in with Passkey or approved-IP recovery password."
_DEFAULT_BODY_MAX_BYTES = 4096
_SUBMIT_BODY_MAX_BYTES = 6 * 1024 * 1024
_TRUTHY = frozenset({"1", "true", "yes"})


def _header_val(headers: list[tuple[bytes, bytes]] | None, name: bytes) -> str:
    target = name.lower()
    for k, v in (headers or ()):
        if k.lower() == target:
            return v.decode("latin-1", errors="replace").strip()
    return ""


def _qs_val(qs_map: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs_map.get(key, [default])[0] or default).strip()


def _authorized_web_request(headers: list[tuple[bytes, bytes]], scope: dict[str, Any] | None = None) -> bool:
    """Verify Bearer PATH_SECRET, approved-IP recovery password, or passkey session cookie."""
    return authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope) is not None


async def _reject_mutating_cookie_csrf(send: Any, headers: list[tuple[bytes, bytes]], method: str, scope: dict[str, Any] | None) -> bool:
    """Reject cross-site cookie-authenticated mutations."""
    if method in ("POST", "PUT", "PATCH", "DELETE") and (auth := authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)):
        return await reject_if_cookie_csrf(send, auth, method, headers, scope)
    return False


async def _send_raw(send: Any, status: int, headers: list[tuple[bytes, bytes]], body_b: bytes = b"", method: str = "GET") -> None:
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})


async def _send_typed_bytes(
    send: Any, status: int, ctype: bytes, body_b: bytes, cache_control: bytes,
    extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET",
) -> None:
    body_out, comp_hdrs = maybe_compress_body(body_b, ctype, req_headers or [])
    hdrs = merge_vary_headers([
        (b"content-type", ctype), (b"content-length", str(len(body_out)).encode("ascii")),
        (b"cache-control", cache_control), (b"x-content-type-options", b"nosniff"), *comp_hdrs, *(extra_headers or ()),
    ])
    await _send_raw(send, status, hdrs, body_out, method)


async def _send_json_resp(
    send: Any, status: int, payload: dict[str, Any],
    extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET",
) -> None:
    await _send_typed_bytes(send, status, b"application/json", json.dumps(payload).encode("utf-8"), b"no-store, no-cache, private", extra_headers=extra_headers, req_headers=req_headers, method=method)


async def _read_bounded_body(receive: Any, max_bytes: int = _DEFAULT_BODY_MAX_BYTES) -> tuple[bytes, bool]:
    """Read up to max_bytes from ASGI receive; return (body_bytes, exceeded)."""
    if receive is None:
        return b"", False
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
                return b"", True
            chunks.append(chunk)
        if not msg.get("more_body", False):
            break
    return b"".join(chunks), False


async def _read_json_dict(receive: Any, send: Any, headers: list[tuple[bytes, bytes]], method: str, max_bytes: int = _DEFAULT_BODY_MAX_BYTES) -> dict[str, Any] | None:
    raw_body, too_large = await _read_bounded_body(receive, max_bytes=max_bytes)
    if too_large:
        await _send_json_resp(send, 413, {"ok": False, "error": f"Request body exceeds {max_bytes} byte limit."}, req_headers=headers, method=method)
        return None
    if not raw_body:
        return {}
    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        await _send_json_resp(send, 400, {"ok": False, "error": "Invalid JSON body."}, req_headers=headers, method=method)
        return None
    if not isinstance(parsed, dict):
        await _send_json_resp(send, 400, {"ok": False, "error": "Expected JSON object body."}, req_headers=headers, method=method)
        return None
    return parsed


def _derive_request_origin(headers: list[tuple[bytes, bytes]], scope: dict[str, Any] | None = None, *, prefer_redirect_cfg: bool = True) -> str:
    if prefer_redirect_cfg and (cfg_redirect := get_github_config().get("redirect_url", "")):
        p = urllib.parse.urlsplit(cfg_redirect)
        if p.scheme.lower() in ("http", "https") and p.netloc and "@" not in p.netloc:
            return f"{p.scheme.lower()}://{p.netloc}"
    rec = resolve_recovery_origin_and_https(headers, scope=scope)
    return str(rec.get("expected_origin") or "") if rec.get("ok") else ""


async def _handle_oauth_callback(headers: list[tuple[bytes, bytes]], method: str, raw_qs: str, send: Any, scope: dict[str, Any] | None) -> bool:
    if method not in ("GET", "HEAD"):
        await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, HEAD")], req_headers=headers, method=method)
        return True
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    code, state, err = _qs_val(qs_map, "code"), _qs_val(qs_map, "state"), _qs_val(qs_map, "error")
    origin = _derive_request_origin(headers, scope=scope, prefer_redirect_cfg=False)
    if err:
        if state:
            if st_meta := await anyio.to_thread.run_sync(verify_and_consume_oauth_state, state):
                origin = str(st_meta.get("origin") or origin)
        err_msg = sanitize_release_text(_qs_val(qs_map, "error_description") or err, max_len=160) or "GitHub authorization cancelled."
        html_b = render_oauth_callback_html(False, {"error": err_msg}, origin=origin).encode("utf-8")
        await _send_typed_bytes(send, 400, b"text/html; charset=utf-8", html_b, b"no-store", req_headers=headers, method=method)
        return True
    if not code or not state:
        # Allow Studio session check only for diagnostics context; state-bound OAuth callback still requires code + state.
        _ = _authorized_web_request(headers, scope=scope)
        html_b = render_oauth_callback_html(False, {"error": "Missing OAuth code or state parameter."}, origin=origin).encode("utf-8")
        await _send_typed_bytes(send, 400, b"text/html; charset=utf-8", html_b, b"no-store", req_headers=headers, method=method)
        return True
    st_meta: dict[str, Any] = {}
    try:
        status_payload = await anyio.to_thread.run_sync(functools.partial(exchange_oauth_code_and_save, code, state, state_meta_out=st_meta))
        origin = str(st_meta.get("origin") or origin)
        html_b = render_oauth_callback_html(True, status_payload, origin=origin).encode("utf-8")
        await _send_typed_bytes(send, 200, b"text/html; charset=utf-8", html_b, b"no-store", req_headers=headers, method=method)
    except ValueError as exc:
        origin = str(st_meta.get("origin") or origin)
        html_b = render_oauth_callback_html(False, {"error": sanitize_release_text(str(exc), max_len=160) or "OAuth exchange failed."}, origin=origin).encode("utf-8")
        await _send_typed_bytes(send, 400, b"text/html; charset=utf-8", html_b, b"no-store", req_headers=headers, method=method)
    except Exception:
        origin = str(st_meta.get("origin") or origin)
        html_b = render_oauth_callback_html(False, {"error": "OAuth callback failed."}, origin=origin).encode("utf-8")
        await _send_typed_bytes(send, 500, b"text/html; charset=utf-8", html_b, b"no-store", req_headers=headers, method=method)
    return True


async def _handle_auth_routes(subpath: str, headers: list[tuple[bytes, bytes]], method: str, raw_qs: str, receive: Any, send: Any, scope: dict[str, Any] | None) -> bool | None:
    if subpath == "status":
        if method not in ("GET", "HEAD"):
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, HEAD")], req_headers=headers, method=method)
            return True
        st = await anyio.to_thread.run_sync(get_github_auth_status)
        st.pop("access_token", None)
        await _send_json_resp(send, 200, {"ok": True, **st}, req_headers=headers, method=method)
        return True
    if subpath == "login":
        if method not in ("GET", "HEAD"):
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, HEAD")], req_headers=headers, method=method)
            return True
        try:
            url = await anyio.to_thread.run_sync(build_oauth_authorize_url, _derive_request_origin(headers, scope=scope))
        except ValueError as exc:
            await _send_json_resp(send, 400, {"ok": False, "error": str(exc)}, req_headers=headers, method=method)
            return True
        qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
        if _qs_val(qs_map, "format").lower() == "json":
            state_val = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("state", [""])[0]
            await _send_json_resp(send, 200, {"ok": True, "url": url, "state": state_val}, req_headers=headers, method=method)
            return True
        await _send_raw(send, 302, [(b"location", url.encode("ascii")), (b"content-length", b"0"), (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff")], method=method)
        return True
    if subpath in ("device/start", "device/poll", "disconnect", "connect"):
        if method != "POST":
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed. Use POST."}, [(b"allow", b"POST")], req_headers=headers, method=method)
            return True
        if subpath == "connect":
            if (payload := await _read_json_dict(receive, send, headers, method)) is None:
                return True
            token = payload.get("token")
            if not isinstance(token, str) or not token.strip():
                await _send_json_resp(send, 400, {"ok": False, "error": "A non-empty GitHub personal access token is required."}, req_headers=headers, method=method)
                return True
            try:
                res = await anyio.to_thread.run_sync(connect_with_pat, token.strip())
                res.pop("access_token", None)
                await _send_json_resp(send, 200, {"ok": True, **res}, req_headers=headers, method=method)
            except ValueError as exc:
                await _send_json_resp(send, 400, {"ok": False, "error": str(exc)}, req_headers=headers, method=method)
            except Exception:
                await _send_json_resp(send, 400, {"ok": False, "error": "GitHub token validation failed."}, req_headers=headers, method=method)
            return True
        _, too_large = await _read_bounded_body(receive, max_bytes=_DEFAULT_BODY_MAX_BYTES)
        if too_large:
            await _send_json_resp(send, 413, {"ok": False, "error": f"Request body exceeds {_DEFAULT_BODY_MAX_BYTES} byte limit."}, req_headers=headers, method=method)
            return True
        fn = {"device/start": start_device_flow, "device/poll": poll_device_flow, "disconnect": disconnect_github}[subpath]
        try:
            res = await anyio.to_thread.run_sync(fn)
            res.pop("access_token", None)
            await _send_json_resp(send, 200, {"ok": True, **res}, req_headers=headers, method=method)
        except ValueError as exc:
            await _send_json_resp(send, 400, {"ok": False, "error": str(exc)}, req_headers=headers, method=method)
        return True
    return None


async def _handle_issues_and_media_routes(subpath: str, headers: list[tuple[bytes, bytes]], method: str, raw_qs: str, receive: Any, send: Any) -> bool:
    if subpath in ("issues", "pulse"):
        if method not in ("GET", "HEAD"):
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, HEAD")], req_headers=headers, method=method)
            return True
        qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
        version, refresh = _qs_val(qs_map, "version"), _qs_val(qs_map, "refresh", "0").lower() in _TRUTHY
        pat = await anyio.to_thread.run_sync(get_stored_access_token)
        try:
            if subpath == "pulse":
                res = await anyio.to_thread.run_sync(functools.partial(fetch_community_pulse, current_version=version, pat_token=pat, force=refresh))
                await _send_json_resp(send, 200, {"ok": True, **res}, req_headers=headers, method=method)
                return True
            scope_param = _qs_val(qs_map, "scope", "known").lower()
            if scope_param not in ("known", "mine"):
                await _send_json_resp(send, 400, {"ok": False, "error": "Invalid scope; expected 'known' or 'mine'."}, req_headers=headers, method=method)
                return True
            if scope_param == "mine":
                user = (await anyio.to_thread.run_sync(get_github_auth_status)).get("user")
                login = str(user.get("login") or "").strip() if isinstance(user, dict) else ""
                res = await anyio.to_thread.run_sync(functools.partial(fetch_my_issues, login, pat_token=pat, force=refresh))
            else:
                res = await anyio.to_thread.run_sync(functools.partial(fetch_known_issues, version=version, pat_token=pat, force=refresh))
            await _send_json_resp(send, 200, {"ok": True, "scope": scope_param, **res}, req_headers=headers, method=method)
        except ValueError as exc:
            await _send_json_resp(send, 400, {"ok": False, "error": str(exc)}, req_headers=headers, method=method)
        return True
    if subpath == "issues/submit":
        if method != "POST":
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed. Use POST."}, [(b"allow", b"POST")], req_headers=headers, method=method)
            return True
        if (payload := await _read_json_dict(receive, send, headers, method, max_bytes=_SUBMIT_BODY_MAX_BYTES)) is None:
            return True
        title, body, labels, image_b64 = payload.get("title"), payload.get("body", ""), payload.get("labels"), payload.get("image_base64")
        if not isinstance(title, str) or not title.strip():
            await _send_json_resp(send, 400, {"ok": False, "error": "Issue title is required."}, req_headers=headers, method=method)
            return True
        if body is None:
            body = ""
        if not isinstance(body, str):
            await _send_json_resp(send, 400, {"ok": False, "error": "Issue body must be a string."}, req_headers=headers, method=method)
            return True
        if labels is not None and (not isinstance(labels, list) or any(not isinstance(x, str) for x in labels)):
            await _send_json_resp(send, 400, {"ok": False, "error": "Issue labels must be a list of strings."}, req_headers=headers, method=method)
            return True
        if image_b64 is not None and not isinstance(image_b64, str):
            await _send_json_resp(send, 400, {"ok": False, "error": "image_base64 must be a string."}, req_headers=headers, method=method)
            return True
        try:
            pat = await anyio.to_thread.run_sync(get_stored_access_token)
            res = await anyio.to_thread.run_sync(functools.partial(submit_github_issue, title, body, labels, image_base64=image_b64, pat_token=pat, overwatch_url=os.environ.get("AG_BRIDGE_OVERWATCH_URL", "")))
            await _send_json_resp(send, 200, {"ok": True, **res}, req_headers=headers, method=method)
        except ValueError as exc:
            await _send_json_resp(send, 400, {"ok": False, "error": str(exc)}, req_headers=headers, method=method)
        return True
    if subpath.startswith("attachments/"):
        if method not in ("GET", "HEAD"):
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, HEAD")], req_headers=headers, method=method)
            return True
        filename = subpath[len("attachments/"):]
        png_bytes = await anyio.to_thread.run_sync(read_attachment_png, filename) if (filename and "/" not in filename) else None
        if png_bytes is None:
            await _send_json_resp(send, 404, {"ok": False, "error": "Attachment not found."}, req_headers=headers, method=method)
            return True
        hdrs = [(b"content-type", b"image/png"), (b"content-length", str(len(png_bytes)).encode("ascii")), (b"cache-control", b"private, max-age=3600"), (b"x-content-type-options", b"nosniff")]
        await _send_raw(send, 200, hdrs, png_bytes, method=method)
        return True
    return False


async def handle_github_web_request(
    path: str,
    scope: dict[str, Any] | None,
    headers: list[tuple[bytes, bytes]],
    method: str,
    receive: Any,
    send: Any,
    raw_qs: str = "",
) -> bool:
    """Dispatch /web/api/github/* OAuth, Device Flow, PAT, Issues, Pulse & Attachment endpoints."""
    if not path.startswith(_GITHUB_API_PREFIX):
        return False
    subpath = path[len(_GITHUB_API_PREFIX):].rstrip("/")
    if subpath == "callback":
        return await _handle_oauth_callback(headers, method, raw_qs, send, scope)
    if not _authorized_web_request(headers, scope=scope):
        await _send_json_resp(send, 401, {"ok": False, "error": _AUTH_REQUIRED_MSG}, req_headers=headers, method=method)
        return True
    if await _reject_mutating_cookie_csrf(send, headers, method, scope):
        return True
    if (handled := await _handle_auth_routes(subpath, headers, method, raw_qs, receive, send, scope)) is not None:
        return handled
    if await _handle_issues_and_media_routes(subpath, headers, method, raw_qs, receive, send):
        return True
    await _send_json_resp(send, 404, {"ok": False, "error": "Unknown GitHub API endpoint."}, req_headers=headers, method=method)
    return True
