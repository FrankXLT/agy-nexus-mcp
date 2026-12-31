#!/usr/bin/env python3
"""agy_nexus.cloudflare_cidr_sync — Pinned Cloudflare Named IP List sync & verified CIDR exports."""
from __future__ import annotations

import functools
import http.client
import inspect
import ipaddress
import json
import os
import re
from typing import Any, Awaitable, Callable, Mapping
import urllib.error
import urllib.parse
import urllib.request

import anyio

from agy_nexus.cloud_http import _NoRedirectHandler, _make_pinned_https_handler, validate_public_dns_ips
import agy_nexus.doorway_cidr_ledger as doorway_cidr_ledger
import agy_nexus.recovery_auth as recovery_auth
import agy_nexus.web_auth_routes as web_auth_routes

CF_API_HOST = "api.cloudflare.com"
_CF_ID_RE = re.compile(r"^[a-fA-F0-9]{32}$")
_NXL_TOKEN_RE = re.compile(r"nxl_[A-Za-z0-9._-]*", re.IGNORECASE)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]")
_CF_CURSOR_RE = re.compile(r"^[A-Za-z0-9._~=-]{1,256}$")
_CF_MAX_PAGES = 20
_MAX_BODY_BYTES = 4096
_HTTP_TIMEOUT_S = 10
_BLOCK_PATH = "/web/api/security/cidr/block"
_EXPORT_PATH = "/web/api/security/cidr/export"


def get_cf_config() -> dict[str, Any]:
    """Load Cloudflare list sync settings from env without exposing values in responses."""
    token = (os.environ.get("CF_API_TOKEN") or "").strip()
    account_id = (os.environ.get("CF_ACCOUNT_ID") or "").strip()
    list_id = (os.environ.get("CF_BLOCK_LIST_ID") or "").strip()
    token_ok = bool(token) and not any(ch.isspace() for ch in token)
    configured = token_ok and bool(_CF_ID_RE.fullmatch(account_id)) and bool(_CF_ID_RE.fullmatch(list_id))
    return {"configured": configured, "token": token, "account_id": account_id, "list_id": list_id}


def _scrub_note(raw: Any) -> str:
    """Sanitize optional CIDR note to <=120 single-line chars with no control chars or nxl_ tokens."""
    if not isinstance(raw, str):
        return ""
    cleaned = _NXL_TOKEN_RE.sub("", raw)
    cleaned = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in cleaned)
    return " ".join(cleaned.split())[:120]


def _normalize_headers(headers: Any) -> dict[str, str]:
    """Normalize ASGI or mapping headers into a lowercase-keyed string dict."""
    out: dict[str, str] = {}
    items = headers.items() if isinstance(headers, Mapping) else (headers or ())
    for raw_k, raw_v in items:
        k = (raw_k.decode("latin-1", errors="ignore") if isinstance(raw_k, (bytes, bytearray)) else str(raw_k)).strip().lower()
        v = (raw_v.decode("latin-1", errors="ignore") if isinstance(raw_v, (bytes, bytearray)) else str(raw_v)).strip()
        if k and (k not in out or not out[k]):
            out[k] = v
    return out


def _build_pinned_url(account_id: str, list_id: str) -> str:
    """Construct the strictly pinned Cloudflare account list items URL."""
    if not (_CF_ID_RE.fullmatch(account_id) and _CF_ID_RE.fullmatch(list_id)):
        raise ValueError("CF_INVALID_CONFIG")
    return f"https://{CF_API_HOST}/client/v4/accounts/{account_id}/rules/lists/{list_id}/items"


def _build_opener(resolve_dns: Any, opener_factory: Any) -> Any:
    """Build a no-redirect, no-proxy, DNS-pinned HTTPS opener."""
    pinned_ips: list[str] = []
    if resolve_dns is not None or opener_factory is None or validate_public_dns_ips is not _CLOUD_VALIDATE_DNS:
        pinned_ips = validate_public_dns_ips(CF_API_HOST, 443, resolve_dns=resolve_dns)
    if opener_factory is not None:
        sig_params = inspect.signature(opener_factory).parameters
        if len(sig_params) == 0:
            return opener_factory()
        if len(sig_params) == 1:
            return opener_factory(pinned_ips)
        return opener_factory(CF_API_HOST, pinned_ips)
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
        _make_pinned_https_handler(CF_API_HOST, pinned_ips),
    )


_CLOUD_VALIDATE_DNS = validate_public_dns_ips


def _cf_request(
    opener: Any,
    url: str,
    token: str,
    method: str,
    payload: Any = None,
) -> tuple[bool, dict[str, Any], str]:
    """Execute one pinned Cloudflare JSON request and return (ok, data, safe_error_code)."""
    hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    body_b: bytes | None = None
    if payload is not None:
        hdrs["Content-Type"] = "application/json"
        body_b = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body_b, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=_HTTP_TIMEOUT_S) as resp:  # noqa: S310 (pinned https host + public DNS IPs)
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
    except urllib.error.HTTPError as exc:
        return False, {}, f"CF_HTTP_STATUS_{int(getattr(exc, 'code', 0) or 0)}"
    except (urllib.error.URLError, TimeoutError, http.client.HTTPException, OSError):
        return False, {}, "CF_NETWORK_ERROR"
    except (json.JSONDecodeError, ValueError):
        return False, {}, "CF_INVALID_RESPONSE"
    if not isinstance(data, dict):
        return False, {}, "CF_INVALID_RESPONSE"
    if data.get("success") is not True:
        errs = data.get("errors")
        code_suffix = ""
        if isinstance(errs, list) and errs and isinstance(errs[0], dict):
            raw_code = errs[0].get("code")
            if isinstance(raw_code, int):
                code_suffix = f"_{raw_code}"
        return False, data, f"CF_API_REJECTED{code_suffix}"
    return True, data, ""


def _extract_cf_item_id(data: Mapping[str, Any]) -> str:
    """Extract sanitized item ID from a Cloudflare list response (never operation_id)."""
    result = data.get("result")
    raw_id = ""
    if isinstance(result, dict):
        raw_id = str(result.get("id") or "").strip()
    elif isinstance(result, list) and result and isinstance(result[0], dict):
        raw_id = str(result[0].get("id") or "").strip()
    return _SAFE_ID_RE.sub("", raw_id)[:64]


def _extract_cf_operation_id(data: Mapping[str, Any]) -> str:
    """Extract sanitized async operation_id from a Cloudflare list mutation response."""
    result = data.get("result")
    raw_op = str(result.get("operation_id") or "").strip() if isinstance(result, dict) else ""
    return _SAFE_ID_RE.sub("", raw_op)[:64]


def _match_cf_item_id(data: Mapping[str, Any], norm_cidr: str) -> str:
    """Find matching item ID in a Cloudflare GET list items page."""
    result = data.get("result")
    if not isinstance(result, list):
        return ""
    alt_ip = norm_cidr[:-3] if norm_cidr.endswith("/32") else ""
    for item in result:
        if not isinstance(item, dict):
            continue
        item_ip = str(item.get("ip") or "").strip()
        if item_ip == norm_cidr or (alt_ip and item_ip == alt_ip):
            return _SAFE_ID_RE.sub("", str(item.get("id") or "").strip())[:64]
    return ""


def _lookup_cf_item_id(opener: Any, url: str, token: str, norm_cidr: str) -> tuple[bool, str, str]:
    """Paginate Cloudflare GET list items (<=20 pages) to locate norm_cidr's item ID."""
    cursor = ""
    seen: set[str] = set()
    for _ in range(_CF_MAX_PAGES):
        page_url = f"{url}?{urllib.parse.urlencode({'cursor': cursor})}" if cursor else url
        parsed = urllib.parse.urlsplit(page_url)
        if parsed.scheme != "https" or parsed.hostname != CF_API_HOST or parsed.port not in (None, 443):
            return False, "", "CF_INVALID_URL"
        ok, data, err = _cf_request(opener, page_url, token, "GET")
        if not ok:
            return False, "", err
        item_id = _match_cf_item_id(data, norm_cidr)
        if item_id:
            return True, item_id, ""
        info = data.get("result_info")
        cursors = info.get("cursors") if isinstance(info, Mapping) else None
        next_cursor = str(cursors.get("after") or "").strip() if isinstance(cursors, Mapping) else ""
        if not next_cursor:
            return True, "", ""
        if not _CF_CURSOR_RE.fullmatch(next_cursor):
            return False, "", "CF_INVALID_CURSOR"
        if next_cursor in seen:
            return True, "", ""
        seen.add(next_cursor)
        cursor = next_cursor
    return False, "", "CF_PAGINATION_LIMIT"


def sync_cidr_with_cloudflare(
    cidr: str,
    action: str,
    *,
    existing_item_id: str = "",
    note: str = "",
    resolve_dns: Any = None,
    opener_factory: Any = None,
) -> dict[str, Any]:
    """Sync a validated block/unblock CIDR mutation with Cloudflare Named IP Lists."""
    if action not in ("block", "unblock"):
        raise ValueError("INVALID_ACTION")
    norm_cidr = doorway_cidr_ledger.normalize_cidr_input(cidr, for_block=(action == "block"))
    cfg = get_cf_config()
    if not cfg["configured"]:
        return {"ok": True, "cf_configured": False, "mode": "local_flagged", "cf_item_id": ""}
    url = _build_pinned_url(cfg["account_id"], cfg["list_id"])
    try:
        opener = _build_opener(resolve_dns, opener_factory)
    except (ValueError, OSError):
        return {"ok": False, "cf_configured": True, "mode": "local_flagged", "cf_item_id": "", "error": "CF_DNS_VALIDATION_FAILED"}
    clean_note = _scrub_note(note)
    if action == "block":
        ok, data, err = _cf_request(opener, url, cfg["token"], "POST", [{"ip": norm_cidr, "comment": clean_note or "AGY Nexus blocked CIDR"}])
        if not ok:
            return {"ok": False, "cf_configured": True, "mode": "local_flagged", "cf_item_id": "", "error": err}
        res: dict[str, Any] = {"ok": True, "cf_configured": True, "mode": "cloudflare_synced", "cf_item_id": _extract_cf_item_id(data), "action": "block", "cidr": norm_cidr}
        if op_id := _extract_cf_operation_id(data):
            res["cf_operation_id"] = op_id
        return res
    item_id = _SAFE_ID_RE.sub("", str(existing_item_id or "").strip())[:64]
    used_existing = bool(item_id)
    if not item_id:
        ok, item_id, err = _lookup_cf_item_id(opener, url, cfg["token"], norm_cidr)
        if not ok:
            return {"ok": False, "cf_configured": True, "mode": "local_flagged", "cf_item_id": "", "error": err}
    if not item_id:
        return {"ok": True, "cf_configured": True, "mode": "cloudflare_synced", "cf_item_id": "", "action": "unblock", "cidr": norm_cidr}
    ok, _, err = _cf_request(opener, url, cfg["token"], "DELETE", {"items": [{"id": item_id}]})
    if not ok and used_existing:
        ok_lookup, fresh_id, lookup_err = _lookup_cf_item_id(opener, url, cfg["token"], norm_cidr)
        if not ok_lookup:
            return {"ok": False, "cf_configured": True, "mode": "local_flagged", "cf_item_id": item_id, "error": lookup_err}
        if not fresh_id:
            return {"ok": True, "cf_configured": True, "mode": "cloudflare_synced", "cf_item_id": "", "action": "unblock", "cidr": norm_cidr}
        item_id = fresh_id
        ok, _, err = _cf_request(opener, url, cfg["token"], "DELETE", {"items": [{"id": item_id}]})
    if not ok:
        return {"ok": False, "cf_configured": True, "mode": "local_flagged", "cf_item_id": item_id, "error": err}
    return {"ok": True, "cf_configured": True, "mode": "cloudflare_synced", "cf_item_id": "", "action": "unblock", "cidr": norm_cidr}


def _normalize_cidr_list(cidr_or_list: str | list[str]) -> list[str]:
    """Validate and deduplicate one or more CIDRs into canonical strings."""
    raw_items = [cidr_or_list] if isinstance(cidr_or_list, str) else list(cidr_or_list)
    out: list[str] = []
    for item in raw_items:
        norm = doorway_cidr_ledger.normalize_cidr_input(str(item), for_block=False)
        if norm not in out:
            out.append(norm)
    return out


def _format_cf_snippets(cidrs: list[str], *, list_var: str = "$CF_BLOCK_LIST_ID", comment: str = "AGY Nexus blocked CIDR") -> dict[str, str]:
    """Format WAF expression and single-quote-safe curl command using env placeholders only."""
    if not cidrs:
        return {"waf_expression": "", "curl_command": ""}
    waf = f"(ip.src in {{{' '.join(cidrs)}}})"
    items_json = json.dumps([{"ip": c, "comment": comment} for c in cidrs], separators=(",", ":"))
    curl_cmd = (
        'curl -fsS -X POST '
        f'"https://{CF_API_HOST}/client/v4/accounts/$CF_ACCOUNT_ID/rules/lists/{list_var}/items" '
        '-H "Authorization: Bearer $CF_API_TOKEN" '
        '-H "Content-Type: application/json" '
        f"--data '{items_json}'"
    )
    return {"waf_expression": waf, "curl_command": curl_cmd}


def build_cf_block_snippets(cidr_or_list: str | list[str]) -> dict[str, str]:
    """Build copy-ready Cloudflare WAF expression and curl snippet with zero real secrets."""
    return _format_cf_snippets(_normalize_cidr_list(cidr_or_list))


def _mask_cidr_display(cidr_str: str) -> str:
    """Mask host/middle segments of a canonical CIDR for safe display previews."""
    net = ipaddress.ip_network(cidr_str, strict=False)
    if net.version == 4:
        octets = str(net.network_address).split(".")
        return f"{octets[0]}.{octets[1]}.x.x/{net.prefixlen}"
    hextets = net.network_address.exploded.split(":")
    return f"{hextets[0]}:{hextets[1]}:x::/{net.prefixlen}"


def _extract_radar_rows(radar: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Extract CIDR entry dicts from radar payload across supported list keys."""
    for key in ("cidrs", "entries", "items", "rows"):
        val = radar.get(key)
        if isinstance(val, list):
            return [row for row in val if isinstance(row, Mapping)]
    return []


def build_verified_cidr_export(radar: dict[str, Any] | None = None, *, mask: bool = False) -> dict[str, Any]:
    """Build verified-clean (>=90%, non-suspect, unblocked) and blocked CIDR copyable config tabs."""
    eff_radar = radar if isinstance(radar, dict) else doorway_cidr_ledger.build_cidr_radar_payload(cf_configured=get_cf_config()["configured"])
    lan_cidrs: list[str] = []
    ext_cidrs: list[str] = []
    blocked_cidrs: list[str] = []
    for extra_blocked in (eff_radar.get("blocked_cidrs") or ()):
        raw_b = extra_blocked.get("cidr") if isinstance(extra_blocked, Mapping) else extra_blocked
        if isinstance(raw_b, str) and raw_b.strip():
            try:
                norm_b = str(ipaddress.ip_network(raw_b.strip(), strict=False))
                if norm_b not in blocked_cidrs:
                    blocked_cidrs.append(norm_b)
            except ValueError:
                continue
    for row in _extract_radar_rows(eff_radar):
        raw_cidr = str(row.get("cidr") or row.get("network") or row.get("ip") or "").strip()
        if not raw_cidr:
            continue
        try:
            net = ipaddress.ip_network(raw_cidr, strict=False)
        except ValueError:
            continue
        norm = str(net)
        if bool(row.get("cf_blocked")) or norm in blocked_cidrs:
            if norm not in blocked_cidrs:
                blocked_cidrs.append(norm)
            continue
        try:
            ratio = float(row.get("approval_ratio_pct") or 0.0)
        except (TypeError, ValueError):
            ratio = 0.0
        if ratio < 90.0 or bool(row.get("is_suspect")):
            continue
        bucket = lan_cidrs if (net.is_private or net.is_loopback or net.is_link_local) else ext_cidrs
        if norm not in bucket:
            bucket.append(norm)
    raw_proxies = [str(net) for net in recovery_auth.parse_trusted_proxies()]
    fmt = _mask_cidr_display if mask else (lambda x: x)
    disp_lan = [fmt(c) for c in lan_cidrs]
    disp_ext = [fmt(c) for c in ext_cidrs]
    disp_clean = disp_lan + [c for c in disp_ext if c not in disp_lan]
    disp_blocked = [fmt(c) for c in blocked_cidrs]
    disp_proxies = [fmt(p) for p in raw_proxies]
    proxies_csv = ",".join(disp_proxies)
    env_prefix = ""
    if not proxies_csv:
        hints = eff_radar.get("proxy_setup_hints")
        first = hints[0] if isinstance(hints, (list, tuple)) and hints else None
        raw_hint = first.get("cidr") or first.get("peer_cidr") or first.get("ip") if isinstance(first, Mapping) else first
        try:
            hint_cidr = fmt(str(ipaddress.ip_network(raw_hint.strip(), strict=False))) if isinstance(raw_hint, str) and raw_hint.strip() else "<proxy_ip>/32"
        except ValueError:
            hint_cidr = "<proxy_ip>/32"
        env_prefix = f"# Set AGY_TRUSTED_PROXIES={hint_cidr}\n"
    nexus_router = {
        "env": f"{env_prefix}TRUSTED_PROXIES={proxies_csv}\nTRUSTED_CALLER_CIDRS={','.join(disp_clean)}",
        "json": json.dumps({"trusted_proxies": disp_proxies, "trusted_caller_cidrs": disp_clean, "lan_cidrs": disp_lan, "external_cidrs": disp_ext}, indent=2),
    }
    cf_block = _format_cf_snippets(disp_blocked, list_var="$CF_BLOCK_LIST_ID", comment="AGY Nexus blocked CIDR") if mask else build_cf_block_snippets(blocked_cidrs)
    cf_allow = _format_cf_snippets(disp_ext, list_var="$CF_ALLOW_LIST_ID", comment="AGY Nexus verified clean CIDR")
    nginx_lines = ["# verified clean", *[f"allow {c};" for c in disp_clean], "# blocked", *[f"deny {c};" for c in disp_blocked]]
    npm_nginx = {"allow_deny": "\n".join(nginx_lines) + "\n"}
    tabs = {"nexus_router": nexus_router, "cloudflare_block": cf_block, "cloudflare_allow": cf_allow, "npm_nginx": npm_nginx}
    return {
        "ok": True, "masked": bool(mask),
        "lan_cidrs": disp_lan, "external_cidrs": disp_ext, "verified_clean_cidrs": disp_clean,
        "blocked_cidrs": disp_blocked, "trusted_proxies_csv": proxies_csv,
        "tabs": tabs, **tabs,
    }


async def _send_json(
    send: Any, status: int, payload: dict[str, Any], *, extra_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET",
) -> None:
    """Send a JSON ASGI response with strict no-store and nosniff headers."""
    body_b = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    hdrs: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body_b)).encode("ascii")),
        (b"cache-control", b"no-store"),
        (b"x-content-type-options", b"nosniff"),
        *(extra_headers or ()),
    ]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})


async def _handle_cidr_block_post(
    scope: dict[str, Any],
    receive: Any,
    send: Any,
    headers: list[tuple[bytes, bytes]],
    csrf_fn: Callable[..., Awaitable[bool]],
    read_body_fn: Callable[..., Awaitable[tuple[bytes, bool]]],
) -> bool:
    """Handle authenticated POST /web/api/security/cidr/block mutations."""
    if await csrf_fn(send, headers, "POST", scope):
        return True
    status_fn = getattr(web_auth_routes, "get_web_auth_status", None)
    auth = status_fn(headers, scope=scope) if callable(status_fn) else web_auth_routes.authorize_web_request(headers, check_passphrase_fn=recovery_auth.verify_recovery_password, scope=scope)
    if isinstance(auth, Mapping) and auth.get("method") == "passkey_session":
        hdrs = _normalize_headers(headers)
        if not hdrs.get("origin") and hdrs.get("sec-fetch-site", "").strip().lower() != "same-origin":
            await _send_json(send, 403, {"ok": False, "error": "CSRF_ORIGIN_REQUIRED"}, method="POST")
            return True
    raw_body, too_large = await read_body_fn(receive, _MAX_BODY_BYTES)
    if too_large:
        await _send_json(send, 413, {"ok": False, "error": "BODY_TOO_LARGE"}, method="POST")
        return True
    try:
        body = json.loads(raw_body.decode("utf-8")) if raw_body.strip() else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = None
    if not isinstance(body, dict):
        await _send_json(send, 400, {"ok": False, "error": "INVALID_JSON"}, method="POST")
        return True
    raw_cidr, action = body.get("cidr"), body.get("action")
    if not isinstance(raw_cidr, str) or not raw_cidr.strip():
        await _send_json(send, 400, {"ok": False, "error": "INVALID_CIDR"}, method="POST")
        return True
    if not isinstance(action, str) or action not in ("block", "unblock"):
        await _send_json(send, 400, {"ok": False, "error": "INVALID_ACTION"}, method="POST")
        return True
    try:
        norm_cidr = doorway_cidr_ledger.normalize_cidr_input(raw_cidr, for_block=(action == "block"))
    except ValueError as exc:
        await _send_json(send, 400, {"ok": False, "error": str(exc) or "INVALID_CIDR"}, method="POST")
        return True
    clean_note = _scrub_note(body.get("note"))
    cf_configured = bool(get_cf_config()["configured"])
    snippets = build_cf_block_snippets(norm_cidr)
    mode, cf_item_id, cf_operation_id = "local_flagged", "", ""
    if cf_configured:
        existing = await anyio.to_thread.run_sync(doorway_cidr_ledger.get_blocked_cidr_entry, norm_cidr)
        existing_id = str((existing or {}).get("cf_item_id") or "")
        cf_res = await anyio.to_thread.run_sync(
            functools.partial(sync_cidr_with_cloudflare, norm_cidr, action, existing_item_id=existing_id, note=clean_note),
        )
        if not cf_res.get("ok"):
            await _send_json(
                send, 502,
                {"ok": False, "error": str(cf_res.get("error") or "CF_SYNC_FAILED"), "cidr": norm_cidr, "action": action, "cf_configured": True, **snippets},
                method="POST",
            )
            return True
        mode = str(cf_res.get("mode") or "cloudflare_synced")
        cf_item_id = str(cf_res.get("cf_item_id") or "")
        cf_operation_id = str(cf_res.get("cf_operation_id") or "")
    ledger_res = await anyio.to_thread.run_sync(
        functools.partial(doorway_cidr_ledger.set_cidr_block_state, norm_cidr, action, mode=mode, cf_item_id=cf_item_id, note=clean_note),
    )
    if not isinstance(ledger_res, dict) or not ledger_res.get("ok"):
        err_body = {"ok": False, "error": "LEDGER_IO_ERROR", "cidr": norm_cidr, "action": action, "cf_configured": cf_configured, "cf_synced": bool(cf_configured and mode == "cloudflare_synced")}
        await _send_json(send, 500, err_body, method="POST")
        return True
    radar = await anyio.to_thread.run_sync(functools.partial(doorway_cidr_ledger.build_cidr_radar_payload, cf_configured=cf_configured))
    ok_body: dict[str, Any] = {"ok": True, "cidr": norm_cidr, "action": action, "cf_configured": cf_configured, "mode": mode, "cf_item_id": cf_item_id, **snippets, "radar": radar}
    if cf_operation_id:
        ok_body["cf_operation_id"] = cf_operation_id
    await _send_json(send, 200, ok_body, method="POST")
    return True


async def handle_cidr_security_request(
    scope: dict[str, Any],
    receive: Any,
    send: Any,
    clean_path: str,
    method: str,
    headers: list[tuple[bytes, bytes]],
    authorized_fn: Callable[..., bool],
    csrf_fn: Callable[..., Awaitable[bool]],
    read_body_fn: Callable[..., Awaitable[tuple[bytes, bool]]],
) -> bool:
    """Dispatch auth/CSRF-gated /web/api/security/cidr/{block,export} ASGI routes."""
    norm_path = (clean_path or "").rstrip("/")
    is_block = norm_path.endswith(_BLOCK_PATH)
    is_export = norm_path.endswith(_EXPORT_PATH)
    if not (is_block or is_export):
        return False
    meth = (method or "GET").strip().upper()
    if not authorized_fn(headers, scope=scope):
        await _send_json(send, 401, {"ok": False, "error": "UNAUTHORIZED"}, method=meth)
        return True
    if is_block:
        if meth != "POST":
            await _send_json(send, 405, {"ok": False, "error": "METHOD_NOT_ALLOWED"}, extra_headers=[(b"allow", b"POST")], method=meth)
            return True
        return await _handle_cidr_block_post(scope, receive, send, headers, csrf_fn, read_body_fn)
    if meth != "GET":
        await _send_json(send, 405, {"ok": False, "error": "METHOD_NOT_ALLOWED"}, extra_headers=[(b"allow", b"GET")], method=meth)
        return True
    raw_qs_val = scope.get("query_string", b"") if isinstance(scope, Mapping) else b""
    raw_qs = raw_qs_val.decode("latin-1", errors="ignore") if isinstance(raw_qs_val, (bytes, bytearray)) else str(raw_qs_val or "")
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    mask = (qs_map.get("mask", ["0"])[0] or "0").strip().lower() in ("1", "true", "yes")
    export_payload = await anyio.to_thread.run_sync(functools.partial(build_verified_cidr_export, mask=mask))
    await _send_json(send, 200, export_payload, method=meth)
    return True
