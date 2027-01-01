#!/usr/bin/env python3
"""agy_nexus.web_routes — Static PWA Assets, Ephemeral Media & Telemetry Web Endpoints."""
from __future__ import annotations

import functools, hashlib, inspect, json, re, threading, time, urllib.parse
from pathlib import Path
from typing import Any

import anyio

from agy_nexus import __version__, cloudflare_cidr_sync, doorway_cidr_ledger, fleet_index, lease_requests, lease_web_routes, passkey_auth, session_leases, stats_swr, web_boot
from agy_nexus.api_digest import handle_digest_api_request
from agy_nexus.bucket_api import handle_bucket_api_request
from agy_nexus.budget_web_api import handle_budget_api_request
from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE
from agy_nexus.git_web_routes import handle_git_web_request
from agy_nexus.github_web_routes import handle_github_web_request
from agy_nexus.hygiene import resolve_package_resource_dir
from agy_nexus.media import verify_and_resolve_media
from agy_nexus.notifications_web_api import handle_notifications_or_push_request
from agy_nexus.passkey_store import apply_html_boot_gate, merge_vary_headers, verify_web_session_cookie
from agy_nexus.recovery_auth import is_password_login_allowed, verify_recovery_password
from agy_nexus.relay_web_api import handle_handoff_detail_request, handle_relay_api_request
from agy_nexus.session_gallery import build_session_gallery_payload, render_gallery_error_html, render_session_gallery_html, verify_and_resolve_gallery
from agy_nexus.stats import build_nexus_stats_bundle; _ORIG_BUILD_STATS_BUNDLE = build_nexus_stats_bundle
try: from agy_nexus.speed_helpers import normalize_scatter_res
except ImportError:
    def normalize_scatter_res(raw: Any) -> str: return ""
from agy_nexus.uploads import handle_session_upload_request, handle_workspace_upload_request
from agy_nexus.web_auth_routes import authorize_web_request, handle_recovery_auth_verify, handle_web_auth_or_lease_request, reject_if_cookie_csrf, reject_unapproved_password_header
from agy_nexus.web_boot import build_boot_summary_payload, build_error_drops_payload, build_static_asset_response, handle_quota_bins_request, handle_quota_pacer_request, handle_release_metadata_request, maybe_compress_body

_JS, _CSS, _PNG, _JSON_UTF8 = b"application/javascript; charset=utf-8", b"text/css; charset=utf-8", b"image/png", b"application/json; charset=utf-8"
_DIST_ASSET_RE = re.compile(r"^v9/dist/(?:bundle_manifest\.json|[A-Za-z0-9_.-]+\.min\.(js|css))$")

PWA_ASSETS: dict[str, bytes] = {
    **{k: _CSS for k in (
        "gallery_page.css", "v9/v9_layers.css", "v9/v9_palettes.css", "v9/v9_shell.css", "v9/v9_cockpit.css", "v9/v9_profile_drawer.css", "v9/v9_profile_drawer_ext.css", "v9/v9_rail.css", "v9/v9_analytics.css", "v9/v9_wire_card.css", "v9/v9_workload_unified.css", "v9/v9_period_grid.css",
        "v9/v9_quota_cards.css", "v9/v9_billing_client.css", "v9/v9_billing_unified.css", "v9/v9_efficiency_card.css", "v9/v9_live_quota.css", "v9/v9_workspace.css", "v9/v9_tables_and_rail.css", "v9/v9_tables_singleline.css", "v9/v9_errors_drawer.css",
        "v9/v9_catalog_banner.css", "v9/v9_settings.css", "v9/v9_passkeys.css", "v9/v9_workspace_notes.css", "v9/v9_notifications.css", "v9/v9_overlay_shell.css", "v9/v9_git.css", "v9/v9_git_rail.css", "v9/v9_workbench_chrome.css", "v9/v9_corners.css", "v9/v9_speed_card.css", "v9/v9_speed_difficulty.css", "v9/v9_task_size.css", "v9/v9_billing_scatter.css", "v9/v9_plot_help.css", "v9/v9_bidirectional.css", "v9/v9_cadence_rhythm.css", "v9/v9_widescreen_plots.css", "v9/v9_cidr_radar.css", "v9/vendor/quiet-ui-tokens.css", "v9/vendor/quiet-evidence-bundle.css",
    )},
    **{k: _JS for k in (
        "demo_snapshot.js", "gallery_select.js", "gallery_page.js", "sheet_builder.js", "sw.js", "v9/v9_auth_boot.js", "v9/v9_ui_shared.js", "v9/v9_state.js", "v9/v9_table_sort.js", "v9/v9_spark_bars.js",
        "v9/v9_caliper_bars.js", "v9/v9_demo_docs.js", "v9/v9_demo_loader.js", "v9/v9_demo_git.js", "v9/v9_demo_quota.js", "v9/v9_demo_speed.js", "v9/v9_demo_recent.js", "v9/v9_demo_cadence.js", "v9/v9_demo_adapter.js", "v9/v9_catalog_banner.js", "v9/v9_billing_math.js",
        "v9/v9_bidirectional_plot.js", "v9/v9_opposing_caliper.js", "v9/v9_cadence_rhythm.js", "v9/v9_cadence_linear.js", "v9/v9_billing.js", "v9/v9_billing_pool_chart.js", "v9/v9_billing_project_chart.js", "v9/v9_billing_client.js", "v9/v9_billing_unified.js", "v9/v9_pacer_math.js", "v9/v9_burndown.js", "v9/v9_quota_caret.js", "v9/v9_wire_time.js", "v9/v9_wire_card.js", "v9/v9_charts.js", "v9/v9_heatmap.js", "v9/v9_cidr_radar.js",
        "v9/v9_quota_cards.js", "v9/v9_launch_modal.js", "v9/v9_budget_limits.js", "v9/v9_overlay_helpers.js", "v9/v9_profile_drawer.js", "v9/v9_settings.js", "v9/v9_lease_ui.js", "v9/v9_passkeys.js", "v9/v9_about_modal.js", "v9/v9_errors_drawer.js",
        "v9/v9_errors_card.js", "v9/v9_live_quota.js", "v9/v9_efficiency_card.js", "v9/v9_workload_tables.js", "v9/v9_analytics_state.js", "v9/v9_period_grid.js", "v9/v9_analytics.js", "v9/v9_workload_unified.js", "v9/v9_project_view.js", "v9/v9_hierarchy.js",
        "v9/v9_markdown.js", "v9/v9_workspaces_state.js", "v9/v9_projects_modal.js", "v9/v9_pool_popover.js", "v9/v9_cockpit_nav.js", "v9/v9_upload.js", "v9/v9_workspace.js", "v9/v9_gallery.js", "v9/v9_lightbox_pins.js", "v9/v9_lightbox.js", "v9/v9_handoff_drawer.js", "v9/v9_handoffs_view.js",
        "v9/v9_relay_drawer.js", "v9/v9_workspace_notes.js", "v9/v9_toast.js", "v9/v9_notifications.js", "v9/v9_issue_markup.js", "v9/v9_github_auth.js", "v9/v9_issue_tracker.js", "v9/v9_git_data.js", "v9/v9_git_graph.js", "v9/v9_git_inspector.js",
        "v9/v9_git_rail.js", "v9/v9_git_view.js", "v9/v9_subagent_shared.js", "v9/v9_speed_log.js", "v9/v9_speed_difficulty.js", "v9/v9_speed_trends.js", "v9/v9_speed_runs.js", "v9/v9_speed_plot.js", "v9/v9_speed_actions.js", "v9/v9_speed_card.js", "v9/v9_task_size_buckets.js", "v9/v9_task_size_data.js", "v9/v9_task_size_lanes.js", "v9/v9_task_size_zones.js", "v9/v9_task_size_typical.js", "v9/v9_task_size_table.js", "v9/v9_task_size_card.js", "v9/v9_billing_scatter_plot.js", "v9/v9_billing_scatter.js", "v9/v9_project_palette.js", "v9/v9_plot_trend_svgs.js", "v9/v9_plot_guide_data.js", "v9/v9_plot_guide_modal.js", "v9/v9_plot_help.js", "v9/v9_workload_diff.js", "v9/v9_bucket_rollup.js", "v9/v9_smart_loader.js", "v9/v9_app.js", "v9/vendor/echarts.min.js", "v9/vendor/quiet-evidence-bundle.js", "v9/vendor/echarts-layout-defaults.js", "v9/vendor/echarts-quiet-adapter.js",
    )},
    **{k: _PNG for k in ("icon-192.png", "icon-512.png", "demo_thumb_desktop.png", "demo_thumb_workspace.png", "demo_thumb_foldable.png", "demo_thumb_mobile.png", "demo_thumb_health.png")},
    "v9/index.html": b"text/html; charset=utf-8", "manifest.webmanifest": b"application/manifest+json; charset=utf-8", "icon.svg": b"image/svg+xml", "v9/vendor/THIRD_PARTY_LICENSES.txt": b"text/plain; charset=utf-8",
}

_ASSET_HASH_SUFFIXES: frozenset[str] = frozenset({".html", ".js", ".css", ".webmanifest"})
_AUTH_BODY_MAX_BYTES = 4096
_WEB_HTML_POST_SUFFIXES = ("/web", "/web/index.html", "/web/v9", "/web/v9/index.html", "/web/approve", "/web/approve.html")
_SAFE_WEB_POST_RE = re.compile(r"(?:/[A-Za-z0-9_-]{1,128})?/web(?:/v9(?:/index\.html)?|/index\.html|/approve(?:\.html)?)?")
_ASSET_TAG_LOCK = threading.Lock()
_rec_evt = lambda *a, **kw: anyio.to_thread.run_sync(functools.partial(doorway_cidr_ledger.record_http_event, *a, **kw))
_WEB_ASSET_TAG_CACHE: dict[str, str] = {}
_STATS_CACHE_TTL: float = 20.0
_STATS_CACHE_MAX_ENTRIES: int = 16
_STATS_CACHE_LOCK = threading.Lock()
_STATS_CACHE: dict[tuple[Any, ...], tuple[float, bytes]] = {}
_STATS_CACHE_GEN: int = 0

def _dist_asset_mime(rel_name: str) -> bytes | None:
    if not (m := _DIST_ASSET_RE.fullmatch(rel_name)):
        return None
    return _JSON_UTF8 if rel_name == "v9/dist/bundle_manifest.json" else (_JS if m.group(1) == "js" else _CSS)

def _discover_dist_assets(web_dir: Path) -> dict[str, bytes]:
    """Discover built v9/dist/*.min.(js|css) bundles and bundle_manifest.json under web_dir."""
    found: dict[str, bytes] = {}
    try:
        if (dist_dir := web_dir / "v9" / "dist").is_dir() and not dist_dir.is_symlink():
            for entry in sorted(dist_dir.iterdir(), key=lambda p: p.name):
                if entry.is_file() and not entry.is_symlink() and (mime := _dist_asset_mime(f"v9/dist/{entry.name}")):
                    found[f"v9/dist/{entry.name}"] = mime
    except OSError:
        pass
    return found

def _resolve_path_str(path: Path | str) -> str:
    try: return str(Path(path).expanduser().resolve())
    except OSError: return str(path)

def _compute_web_asset_tag(web_dir: Path) -> str:
    """Compute deterministic startup content hash `5.0.0-<sha256[:10]>` across web_dir assets."""
    digest = hashlib.sha256()
    try:
        if (root := web_dir.resolve()).is_dir():
            rel_files = sorted(((rel, p) for p in root.rglob("*") if p.is_file() and not p.is_symlink() and ((rel := p.relative_to(root).as_posix()) == "v9/dist/bundle_manifest.json" or p.suffix.lower() in _ASSET_HASH_SUFFIXES)), key=lambda x: x[0])
            for rel, path in rel_files:
                if rel != "sw.js":
                    try:
                        digest.update(rel.encode("utf-8") + b"\x00" + path.read_bytes() + b"\x00")
                    except OSError:
                        continue
    except OSError:
        pass
    return f"{__version__}-{digest.hexdigest()[:10]}"

_DEFAULT_WEB_DIR = resolve_package_resource_dir("web", __file__)
PWA_ASSETS.update(_discover_dist_assets(_DEFAULT_WEB_DIR))
_DEFAULT_WEB_KEY = _resolve_path_str(_DEFAULT_WEB_DIR)
_WEB_ASSET_TAG: str = _compute_web_asset_tag(_DEFAULT_WEB_DIR)
_WEB_ASSET_TAG_CACHE[_DEFAULT_WEB_KEY] = _WEB_ASSET_TAG

def _get_web_asset_tag(web_dir: Path) -> str:
    """Return cached deterministic asset tag for web_dir."""
    if (key := _resolve_path_str(web_dir)) == _DEFAULT_WEB_KEY:
        return _WEB_ASSET_TAG
    with _ASSET_TAG_LOCK:
        if (cached := _WEB_ASSET_TAG_CACHE.get(key)) is not None:
            return cached
    tag = _compute_web_asset_tag(web_dir)
    with _ASSET_TAG_LOCK:
        return _WEB_ASSET_TAG_CACHE.setdefault(key, tag)

def _rewrite_asset_versions(text: str, asset_tag: str) -> str:
    text = text.replace(f"?v={__version__}", f"?v={asset_tag}")
    return text.replace("?v=4.9.0", f"?v={asset_tag}") if __version__ != "4.9.0" else text

def _render_tagged_html(target_html: Path, asset_tag: str, *, boot_auth: dict[str, Any] | None = None) -> bytes:
    """Read HTML shell and inject startup asset tag and optional boot auth gate without modifying disk."""
    if not target_html.is_file():
        return b"<h1>Dashboard not found</h1>"
    html_text = _rewrite_asset_versions(target_html.read_text(encoding="utf-8"), asset_tag)
    return apply_html_boot_gate(html_text, asset_tag, boot_auth).encode("utf-8")

def _render_tagged_sw(asset_path: Path, asset_tag: str) -> bytes:
    """Read sw.js and rewrite cache name and ?v= query strings with asset_tag."""
    sw_text = _rewrite_asset_versions(asset_path.read_text(encoding="utf-8"), asset_tag).replace(f"agy-nexus-v{__version__}", f"agy-nexus-v{asset_tag}")
    return (sw_text.replace("agy-nexus-v4.9.0", f"agy-nexus-v{asset_tag}") if __version__ != "4.9.0" else sw_text).encode("utf-8")

def clear_web_stats_cache() -> None:
    """Clear the in-memory /web/api/stats and SWR response caches."""
    global _STATS_CACHE_GEN
    with _STATS_CACHE_LOCK:
        _STATS_CACHE.clear()
        _STATS_CACHE_GEN += 1
    stats_swr.clear_swr_cache()

def _build_stats_cache_key(period_val: str, timeframe_val: str, horizon_val: str, offset_val: int, anchor_val: str, project_id_val: str, include_ascii_val: bool, compact_sessions_val: bool, resolution: str = "") -> tuple[Any, ...]:
    res_n = normalize_scatter_res(resolution) if resolution else ""
    return stats_swr.build_stats_cache_key(period_val, timeframe_val, horizon_val, offset_val, anchor_val, project_id_val, include_ascii_val, compact_sessions_val, data_dir=Path(AGY_DATA_DIR), brain_dir=Path(AGY_BRAIN_DIR), db_file=Path(AGY_DB_FILE), config_dir=Path(AGY_CONFIG_DIR), bg_dir=Path(AGY_BG_DIR), resolution=res_n)

def _stats_cache_get(cache_key: tuple[Any, ...]) -> bytes | None:
    now_mono = time.monotonic()
    with _STATS_CACHE_LOCK:
        if (entry := _STATS_CACHE.get(cache_key)) is None: return None
        if (now_mono - entry[0]) >= _STATS_CACHE_TTL: _STATS_CACHE.pop(cache_key, None); return None
        _STATS_CACHE.pop(cache_key, None); _STATS_CACHE[cache_key] = entry; return entry[1]

def _stats_cache_put(cache_key: tuple[Any, ...], payload_b: bytes, expected_gen: int) -> None:
    now_mono = time.monotonic()
    with _STATS_CACHE_LOCK:
        if _STATS_CACHE_GEN != expected_gen: return
        for k in [k for k, (ts, _) in _STATS_CACHE.items() if (now_mono - ts) >= _STATS_CACHE_TTL]: _STATS_CACHE.pop(k, None)
        _STATS_CACHE.pop(cache_key, None)
        while len(_STATS_CACHE) >= _STATS_CACHE_MAX_ENTRIES: _STATS_CACHE.pop(next(iter(_STATS_CACHE)))
        _STATS_CACHE[cache_key] = (now_mono, payload_b)

_AUTH_REQUIRED_MSG = "Authentication required. Sign in with Passkey or approved-IP recovery password."

def _extract_query_pass(raw_qs: str) -> str:
    """Extract optional passphrase or password query parameter from raw query string."""
    if not raw_qs:
        return ""
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True)
    return next((val for k in ("passphrase", "password") if (vals := qs_map.get(k)) and (val := (vals[0] or "").strip())), "")

def _authorized_web_request(headers: list[tuple[bytes, bytes]], scope: dict[str, Any] | None = None) -> bool:
    """Verify Bearer PATH_SECRET, approved-IP recovery password, or passkey session cookie."""
    return authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope) is not None

def _resolve_html_boot_auth(headers: Any, bg_dir: Path | str | None = None, *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve fast first-frame boot auth state from cookie, Bearer/recovery password, and registered passkeys."""
    eff_bg = Path(bg_dir) if bg_dir is not None else Path(AGY_BG_DIR)
    try:
        auth = authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, bg_dir=eff_bg, scope=scope)
    except Exception:
        auth = None
    unlocked = auth is not None
    method = str(auth.get("method") or "") if isinstance(auth, dict) else ""
    try:
        cookie_valid = method == "passkey_session" or (unlocked and verify_web_session_cookie(bg_dir=eff_bg, headers=headers) is not None)
    except Exception:
        cookie_valid = False
    try:
        summary = passkey_auth.get_passkey_summary(eff_bg)
    except Exception:
        summary = {}
    has_pk = bool(summary.get("has_passkeys"))
    res: dict[str, Any] = {
        "unlocked": unlocked, "session_unlocked": unlocked, "has_passkeys": has_pk, "passkey_enabled": has_pk,
        "passkey_count": int(summary.get("registered_count") or 0),
        "password_allowed": is_password_login_allowed(headers, scope=scope), "cookie_valid": cookie_valid,
    }
    if unlocked:
        try:
            pending = lease_requests.list_pending_lease_requests(bg_dir=eff_bg)
            res["pending_lease_requests"] = pending if isinstance(pending, list) else []
        except Exception:
            res["pending_lease_requests"] = []
        try:
            defaults = session_leases.get_lease_defaults(bg_dir=eff_bg)
            res["lease_defaults"] = defaults if isinstance(defaults, dict) else {}
        except Exception:
            res["lease_defaults"] = {}
    return res


async def _reject_mutating_cookie_csrf(send: Any, headers: list[tuple[bytes, bytes]], method: str, scope: dict[str, Any] | None) -> bool:
    """Reject cross-site cookie-authenticated mutations while preserving _authorized_web_request monkeypatches."""
    if method in ("POST", "PUT", "PATCH", "DELETE") and (auth := authorize_web_request(headers, check_passphrase_fn=verify_recovery_password, scope=scope)):
        return await reject_if_cookie_csrf(send, auth, method, headers, scope)
    return False

async def _send_raw(send: Any, status: int, headers: list[tuple[bytes, bytes]], body_b: bytes = b"", method: str = "GET") -> None:
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_b})

async def _send_typed_bytes(send: Any, status: int, ctype: bytes, body_b: bytes, cache_control: bytes, extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET") -> None:
    body_out, comp_hdrs = maybe_compress_body(body_b, ctype, req_headers or [])
    hdrs = merge_vary_headers([(b"content-type", ctype), (b"content-length", str(len(body_out)).encode("ascii")), (b"cache-control", cache_control), (b"x-content-type-options", b"nosniff"), *comp_hdrs, *(extra_headers or ())])
    await _send_raw(send, status, hdrs, body_out, method)

async def _send_json_bytes(send: Any, status: int, body_b: bytes, extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET") -> None:
    await _send_typed_bytes(send, status, b"application/json", body_b, b"no-store, no-cache, private", extra_headers=extra_headers, req_headers=req_headers, method=method)

async def _send_json_resp(send: Any, status: int, payload: dict[str, Any], extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET") -> None:
    await _send_json_bytes(send, status, json.dumps(payload).encode("utf-8"), extra_headers=extra_headers, req_headers=req_headers, method=method)

async def _send_html_bytes(send: Any, status: int, body_b: bytes, extra_headers: list[tuple[bytes, bytes]] | None = None, req_headers: list[tuple[bytes, bytes]] | None = None, method: str = "GET", cache_control: bytes = b"no-store, no-cache, must-revalidate") -> None:
    await _send_typed_bytes(send, status, b"text/html; charset=utf-8", body_b, cache_control, extra_headers=extra_headers, req_headers=req_headers, method=method)


async def _read_bounded_body(receive: Any, max_bytes: int = _AUTH_BODY_MAX_BYTES) -> tuple[bytes, bool]:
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

async def _handle_auth_verify(headers: list[tuple[bytes, bytes]], method: str, receive: Any, t0: float, send: Any, scope: dict[str, Any] | None = None) -> bool:
    """Delegate POST /web/api/auth/verify (and /web/api/unlock) to shared recovery auth handler."""
    return await handle_recovery_auth_verify(headers, method, receive, t0, send, scope=scope)

async def _handle_catalog_api(headers: list[tuple[bytes, bytes]], req_path: str, method: str, raw_qs: str, send: Any, scope: dict[str, Any] | None = None) -> bool:
    """Authenticate and handle /web/api/catalog/{status,accept,reset} Price Book sync endpoints."""
    from agy_nexus.catalog_sync import accept_catalog_override, get_catalog_sync_status, reset_catalog_override
    from agy_nexus.model_pricing import clear_model_catalog_cache
    if not _authorized_web_request(headers, scope=scope):
        await _send_json_resp(send, 401, {"ok": False, "error": _AUTH_REQUIRED_MSG}, req_headers=headers, method=method)
        return True
    if await _reject_mutating_cookie_csrf(send, headers, method, scope): return True
    action = req_path.rsplit("/web/api/catalog/", 1)[-1].strip("/")
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    if action == "status" and method in ("GET", "POST"):
        refresh = (qs_map.get("refresh", ["0"])[0] or "0").strip().lower() in ("1", "true", "yes")
        st = await anyio.to_thread.run_sync(functools.partial(get_catalog_sync_status, data_dir=AGY_DATA_DIR, bg_dir=AGY_BG_DIR, allow_network=True, refresh=refresh))
        await _send_json_resp(send, 200, {"ok": True, "catalog_sync": st}, req_headers=headers, method=method)
        return True
    if action in ("accept", "reset") and method == "POST":
        res = (await anyio.to_thread.run_sync(functools.partial(accept_catalog_override, data_dir=AGY_DATA_DIR, bg_dir=AGY_BG_DIR, allow_fetch=True, on_change=clear_model_catalog_cache))) if action == "accept" else reset_catalog_override(data_dir=AGY_DATA_DIR, on_change=clear_model_catalog_cache)
        if not res.get("ok"):
            await _send_json_resp(send, 400, res, req_headers=headers, method=method)
            return True
        clear_web_stats_cache()
        st = await anyio.to_thread.run_sync(functools.partial(get_catalog_sync_status, data_dir=AGY_DATA_DIR, bg_dir=AGY_BG_DIR, allow_network=False))
        await _send_json_resp(send, 200, {**res, "catalog_sync": st}, req_headers=headers, method=method)
        return True
    await _send_json_resp(send, 405, {"ok": False, "error": "Unsupported catalog sync action or method."}, req_headers=headers, method=method)
    return True

async def _serve_static_or_media(web_dir: Path, req_path: str, method: str, send: Any, req_headers: list[tuple[bytes, bytes]] | None = None, raw_qs: str = "", headers: list[tuple[bytes, bytes]] | None = None, scope: dict[str, Any] | None = None) -> bool:
    """Serve signed /web/media/ files, ETag/gzip-aware PWA static assets, or JSON 404 for unknown non-API paths."""
    eff_headers = headers if headers is not None else req_headers
    if "/web/media/" in req_path:
        target_file, mime_bytes, status_code, msg_text = verify_and_resolve_media(req_path)
        if status_code == 200 and target_file is not None:
            if target_file.stat().st_size > 45 * 1024 * 1024:
                status_code, msg_text = 413, "Media file exceeds 45 MB limit."
            else:
                media_bytes = await anyio.to_thread.run_sync(target_file.read_bytes)
                hdrs = [(b"content-type", mime_bytes), (b"content-length", str(len(media_bytes)).encode("ascii")), (b"cache-control", b"private, max-age=604800"), (b"x-content-type-options", b"nosniff"), (b"content-security-policy", b"default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox")]
                await _send_raw(send, 200, hdrs, media_bytes, method)
                await _rec_evt(eff_headers, scope, doorway="media", verdict="approved", code="200_MEDIA")
                return True
        err_b = json.dumps({"ok": False, "error": msg_text}).encode("utf-8")
        await _send_raw(send, status_code, [(b"content-type", b"application/json"), (b"content-length", str(len(err_b)).encode("ascii"))], err_b, method)
        if status_code in (400, 403, 404):
            await _rec_evt(eff_headers, scope, doorway="media", verdict="denied", code=f"{status_code}_MEDIA")
        return True

    asset_name = req_path.rsplit("/web/", 1)[-1]
    asset_mime = PWA_ASSETS.get(asset_name) or _dist_asset_mime(asset_name)
    if asset_mime is not None and (asset_path := web_dir / asset_name).is_file():
        asset_tag = _get_web_asset_tag(web_dir)
        asset_bytes = _render_tagged_sw(asset_path, asset_tag) if asset_name == "sw.js" else asset_path.read_bytes()
        st_code, resp_hdrs, resp_body = build_static_asset_response(asset_name, asset_bytes, raw_qs.encode("latin-1", errors="ignore"), eff_headers or [], asset_tag, asset_mime)
        await _send_raw(send, st_code, resp_hdrs, resp_body, method)
        return True
    if "/api/" not in req_path:
        nf_b = b'{"ok":false,"error":"Asset not found"}'
        await _send_raw(send, 404, [(b"content-type", b"application/json"), (b"content-length", str(len(nf_b)).encode("ascii")), (b"x-content-type-options", b"nosniff")], nf_b, method)
        return True
    return False


def _qs_val(qs_map: dict[str, list[str]], key: str, default: str = "") -> str:
    return (qs_map.get(key, [default])[0] or default).strip()

def _get_warm_stats_bundle(resolution: str = "") -> dict[str, Any] | None:
    """Return warm stats bundle from stats_swr or _STATS_CACHE for current_month."""
    res_norm = normalize_scatter_res(resolution) if resolution else ""
    if (swr_bundle := stats_swr.get_cached_default_bundle(Path(AGY_DATA_DIR), Path(AGY_BG_DIR))) is not None:
        return swr_bundle
    keys = [_build_stats_cache_key("current_month", "", "", 0, "", "", ia, cs, resolution=res_norm) for ia, cs in ((False, True), (True, False))]
    cached_b = next((b for k in keys if (b := _stats_cache_get(k)) is not None), None)
    if cached_b is None:
        now_mono, base_k = time.monotonic(), keys[0]
        with _STATS_CACHE_LOCK:
            cached_b = next((pb for k, (ts, pb) in reversed(list(_STATS_CACHE.items())) if (now_mono - ts) < _STATS_CACHE_TTL and len(k) >= 13 and k[0] == "current_month" and k[1] in ("", "month") and k[3] == 0 and k[4] == "" and k[5] == "" and k[8] == base_k[8] and k[12] == base_k[12] and ((k[15] if len(k) >= 16 else "") == res_norm)), None)
    try:
        obj = json.loads(cached_b.decode("utf-8")) if cached_b is not None else None
        return obj if isinstance(obj, dict) else None
    except Exception: return None

async def _handle_web_stats(headers: list[tuple[bytes, bytes]], raw_qs: str, t0: float, send: Any, method: str = "GET", scope: dict[str, Any] | None = None) -> bool:
    """Authenticate and return /web/api/stats JSON bundle via SWR cache, live quota overlay & coalescing."""
    if not _authorized_web_request(headers, scope=scope):
        await _send_json_resp(send, 401, {"ok": False, "error": _AUTH_REQUIRED_MSG}, req_headers=headers, method=method)
        await _rec_evt(headers, scope, doorway="web", verdict="handshake", code="401_STATS")
        print("[agy-nexus] http=GET rpc=web_stats_unauthorized tool=- status=401 bytes=0 ms=1", flush=True)
        return True
    if await _reject_mutating_cookie_csrf(send, headers, method, scope): return True
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    period_val, timeframe_val, horizon_val = _qs_val(qs_map, "period", "current_month"), _qs_val(qs_map, "timeframe"), _qs_val(qs_map, "horizon_mode")
    try: offset_val = int(_qs_val(qs_map, "offset", "0"))
    except ValueError: offset_val = 0
    anchor_val, project_id_val = _qs_val(qs_map, "anchor_date"), _qs_val(qs_map, "project_id")
    res = normalize_scatter_res(_qs_val(qs_map, "res") or _qs_val(qs_map, "resolution") or _qs_val(qs_map, "slice_hours") or "")
    stage_val, slice_val, cohort_val = _qs_val(qs_map, "stage", "").lower(), _qs_val(qs_map, "slice", "").lower(), _qs_val(qs_map, "cohort", "models").lower()
    is_staged = stage_val in ("core", "slice")
    include_ascii_val = (_qs_val(qs_map, "include_ascii", "0").lower() in ("1", "true", "yes")) if is_staged else (_qs_val(qs_map, "include_ascii", "1").lower() not in ("0", "false", "no"))
    cmp_raw = _qs_val(qs_map, "compact_sessions", "")
    compact_sessions_val = (not bool(project_id_val) if cmp_raw == "" else cmp_raw.lower() in ("1", "true", "yes")) if is_staged else (cmp_raw.lower() in ("1", "true", "yes"))
    bypass_cache = _qs_val(qs_map, "refresh", "0").lower() in ("1", "true", "yes") or _qs_val(qs_map, "nocache", "0").lower() in ("1", "true", "yes")
    cur_build_fn, cache_res = build_nexus_stats_bundle, ("" if is_staged else res)
    is_unpatched = cur_build_fn is _ORIG_BUILD_STATS_BUNDLE
    eff_build_fn = fleet_index.get_or_slice_stats_bundle if (is_staged and is_unpatched) else cur_build_fn
    cache_key = _build_stats_cache_key(period_val, timeframe_val, horizon_val, offset_val, anchor_val, project_id_val, include_ascii_val, compact_sessions_val, resolution=cache_res)
    build_kw: dict[str, Any] = {
        "data_dir": AGY_DATA_DIR, "brain_dir": AGY_BRAIN_DIR, "db_file": AGY_DB_FILE, "config_dir": AGY_CONFIG_DIR, "bg_dir": AGY_BG_DIR,
        "period": period_val, "timeframe": timeframe_val, "horizon_mode": horizon_val, "offset": offset_val,
        "anchor_date": anchor_val, "project_id": project_id_val, "include_ascii": include_ascii_val, "compact_sessions": compact_sessions_val, "allow_stale_sidecars": not bypass_cache,
    }
    bp = inspect.signature(eff_build_fn).parameters
    if "resolution" in bp or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in bp.values()): build_kw["resolution"] = cache_res
    if is_staged:
        ok_b = await stats_swr.get_or_serve_stage_bytes(cache_key, build_fn=eff_build_fn, build_kwargs=build_kw, stage=stage_val, slice_name=slice_val, cohort=cohort_val, requested_res=res, stats_ttl=_STATS_CACHE_TTL, bypass_cache=bypass_cache, is_unpatched_build_fn=(cur_build_fn is _ORIG_BUILD_STATS_BUNDLE))
    else:
        ok_b = await stats_swr.get_or_serve_stats_bytes(cache_key, build_fn=eff_build_fn, build_kwargs=build_kw, stats_ttl=_STATS_CACHE_TTL, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched)
    ok_b = await anyio.to_thread.run_sync(functools.partial(doorway_cidr_ledger.overlay_cidr_radar_on_stats_bytes, ok_b, cf_configured=doorway_cidr_ledger.is_cf_sync_configured()))
    await _send_json_bytes(send, 200, ok_b, req_headers=headers, method=method)
    safe_period = re.sub(r"[^a-z0-9_-]", "", (timeframe_val or period_val).lower())[:24] or "current_month"
    print(f"[agy-nexus] http={method} rpc={'web_stats_' + stage_val if is_staged else 'web_stats'} tool={safe_period} status=200 bytes={len(ok_b)} ms={int((time.time() - t0) * 1000)}", flush=True)
    return True

async def _handle_boot_and_quota_apis(headers: list[tuple[bytes, bytes]], receive: Any, send: Any, clean_path: str, method: str, raw_qs: str, t0: float, scope: dict[str, Any] | None = None) -> bool:
    """Dispatch auth-gated /web/api/{boot,stats/summary,quota/pacer,quota/bins,errors/drops,release/metadata} routes."""
    if not clean_path.endswith(("/web/api/stats/summary", "/web/api/boot", "/web/api/quota/pacer", "/web/api/quota/bins", "/web/api/errors/drops", "/web/api/release/metadata")):
        return False
    if not _authorized_web_request(headers, scope=scope):
        await _send_json_resp(send, 401, {"ok": False, "locked": True, "error": _AUTH_REQUIRED_MSG}, req_headers=headers, method=method)
        return True
    if await _reject_mutating_cookie_csrf(send, headers, method, scope):
        return True
    if method not in ("GET", "POST", "HEAD"):
        await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed."}, [(b"allow", b"GET, POST, HEAD")], req_headers=headers, method=method)
        return True
    if clean_path.endswith(("/web/api/stats/summary", "/web/api/boot", "/web/api/errors/drops")):
        qs_map, is_drops = (urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}), clean_path.endswith("/web/api/errors/drops")
        warm = None if (not is_drops and any(_qs_val(qs_map, k, "0").lower() in ("1", "true", "yes") for k in ("refresh", "nocache"))) else _get_warm_stats_bundle()
        if is_drops:
            payload = await anyio.to_thread.run_sync(functools.partial(build_error_drops_payload, {k: v[0] for k, v in qs_map.items() if v}, bg_dir=AGY_BG_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, warm_bundle=warm))
        elif callable(coalesced_fn := getattr(web_boot, "get_coalesced_boot_summary", None)):
            params = inspect.signature(coalesced_fn).parameters
            payload = await (coalesced_fn(AGY_DATA_DIR, AGY_BG_DIR, warm_bundle=warm) if ("warm_bundle" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())) else coalesced_fn(AGY_DATA_DIR, AGY_BG_DIR))
        else:
            payload = await anyio.to_thread.run_sync(functools.partial(web_boot.build_boot_summary_payload, data_dir=AGY_DATA_DIR, bg_dir=AGY_BG_DIR, warm_bundle=warm))
        await _send_json_resp(send, 200, payload, req_headers=headers, method=method)
        if not is_drops:
            print(f"[agy-nexus] http={method} rpc=web_boot tool=- status=200 ms={int((time.time() - t0) * 1000)}", flush=True)
        return True
    if clean_path.endswith("/web/api/quota/pacer"):
        return await handle_quota_pacer_request(headers, AGY_BG_DIR, send, method=method, raw_qs=raw_qs)
    if clean_path.endswith("/web/api/quota/bins"):
        return await handle_quota_bins_request(headers, AGY_BG_DIR, send, method=method)
    raw_body = b""
    if method == "POST":
        raw_body, too_large = await _read_bounded_body(receive, max_bytes=_AUTH_BODY_MAX_BYTES)
        if too_large:
            await _send_json_resp(send, 413, {"ok": False, "error": "Request body exceeds 4096 byte limit."}, req_headers=headers, method=method)
            return True
    return await handle_release_metadata_request(headers, raw_qs, AGY_BG_DIR, send, method=method, body=raw_body)

async def _handle_gallery_request(req_path: str, method: str, send: Any, headers: list[tuple[bytes, bytes]] | None = None) -> bool:
    """Serve HMAC-signed SSR session gallery HTML without requiring recovery password unlock."""
    conv_id, status_code, msg_text = verify_and_resolve_gallery(req_path)
    body_b = (render_session_gallery_html(await anyio.to_thread.run_sync(build_session_gallery_payload, conv_id)) if status_code == 200 else render_gallery_error_html(status_code, msg_text)).encode("utf-8")
    extra = [(b"referrer-policy", b"no-referrer"), (b"content-security-policy", b"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'")]
    await _send_html_bytes(send, status_code, body_b, extra_headers=extra, req_headers=headers, method=method, cache_control=b"no-store, no-cache, private")
    return True

async def handle_web_request(scope: dict[str, Any], receive: Any, send: Any, web_dir: Path, req_path: str, method: str, headers: list[tuple[bytes, bytes]], raw_qs: str = "") -> bool:
    """Handle /web static assets, auth verify, media endpoints, and Overwatch JSON APIs."""
    t0, clean_path = time.time(), req_path.rstrip("/")
    if method in ("GET", "HEAD") and clean_path == "":
        await _send_raw(send, 302, [(b"location", b"/web"), (b"content-length", b"0")])
        return True
    if method == "POST" and clean_path.endswith(_WEB_HTML_POST_SUFFIXES):
        await _read_bounded_body(receive, max_bytes=_AUTH_BODY_MAX_BYTES)
        if not _SAFE_WEB_POST_RE.fullmatch(clean_path):
            await _send_json_resp(send, 400, {"ok": False, "error": "Invalid web redirect path."}, req_headers=headers)
            return True
        await _send_raw(send, 303, [(b"location", clean_path.encode("ascii")), (b"content-length", b"0"), (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff")])
        return True
    if method in ("GET", "HEAD"):
        target_html = next((web_dir / rel for sfxs, rel in ((("/web/v9", "/web/v9/index.html"), "v9/index.html"), (("/web/approve", "/web/approve.html"), "approve.html"), (("/web", "/web/index.html"), "index.html")) if clean_path.endswith(sfxs)), None)
        if target_html is not None:
            boot_auth, tag = _resolve_html_boot_auth(headers, Path(AGY_BG_DIR), scope=scope), _get_web_asset_tag(web_dir)
            html_bytes = lease_web_routes.render_approve_boot_html(target_html, tag, boot_auth, raw_qs, _render_tagged_html) if target_html.name == "approve.html" else _render_tagged_html(target_html, tag, boot_auth=boot_auth)
            await _send_html_bytes(send, 200, html_bytes, extra_headers=[(b"vary", b"Accept-Encoding, Cookie")], req_headers=headers, method=method, cache_control=b"no-store, no-cache, must-revalidate")
            print(f"[agy-nexus] http={method} rpc=web_ui tool=- status=200 bytes={len(html_bytes)} ms=1", flush=True)
            return True
    if ("/web/api/" in clean_path or "/api/" in clean_path) and not clean_path.endswith(("/web/api/auth/verify", "/web/api/unlock")):
        if await reject_unapproved_password_header(send, headers, scope, extra_passphrase=_extract_query_pass(raw_qs), method=method): return True
    if await handle_notifications_or_push_request(clean_path, scope, headers, method, receive, send, raw_qs=raw_qs, check_passphrase_fn=verify_recovery_password): return True
    if await handle_web_auth_or_lease_request(clean_path, scope, headers, method, receive, t0, send, check_passphrase_fn=verify_recovery_password): return True
    if clean_path.endswith(("/web/api/auth/verify", "/web/api/unlock")): return await _handle_auth_verify(headers, method, receive, t0, send, scope=scope)
    if "/web/api/catalog/" in clean_path: return await _handle_catalog_api(headers, clean_path, method, raw_qs, send, scope=scope)
    if "/web/api/security/cidr/" in clean_path and await cloudflare_cidr_sync.handle_cidr_security_request(scope, receive, send, clean_path, method, headers, _authorized_web_request, _reject_mutating_cookie_csrf, _read_bounded_body): return True
    if "/web/api/github/" in clean_path:
        if await handle_github_web_request("/web/api/github/" + clean_path.split("/web/api/github/", 1)[1], scope, headers, method, receive, send, raw_qs=raw_qs): return True
    if "/web/api/git/" in clean_path and await handle_git_web_request("/web/api/git/" + clean_path.split("/web/api/git/", 1)[1], scope, headers, method, receive, send, raw_qs=raw_qs): return True
    if method in ("GET", "HEAD") and ("/web/gallery/" in clean_path or clean_path.endswith("/web/gallery")): return await _handle_gallery_request(req_path, method, send, headers=headers)
    if method in ("GET", "HEAD", "POST") and clean_path.endswith("/web/api/budget"): return await handle_budget_api_request(headers, method, receive, send, scope=scope)
    if method in ("GET", "HEAD", "POST") and clean_path.endswith("/web/api/digest"): return await handle_digest_api_request(headers, method, receive, send, scope=scope)
    if clean_path.endswith("/web/api/handoffs/detail"): return await handle_handoff_detail_request(headers, raw_qs, t0, send, method=method, scope=scope)
    if clean_path.endswith(("/web/api/workspace-notes", "/web/api/workspace-notes/read", "/web/api/workspace-notes/mark-status", "/web/api/relay", "/web/api/relay/read", "/web/api/relay/mark-status")):
        return await handle_relay_api_request(headers, raw_qs, t0, send, method=method, scope=scope, receive=receive, path=clean_path)
    if await _handle_boot_and_quota_apis(headers, receive, send, clean_path, method, raw_qs, t0, scope=scope): return True
    if method in ("GET", "POST", "HEAD") and clean_path.endswith("/web/api/stats"): return await _handle_web_stats(headers, raw_qs, t0, send, method=method, scope=scope)
    if method in ("GET", "HEAD") and "/web/" in req_path and "/web/api/" not in clean_path:
        if await _serve_static_or_media(web_dir, req_path, method, send, req_headers=headers, raw_qs=raw_qs, headers=headers, scope=scope): return True
    if ("/api/workspace/" in req_path or "/api/sessions/" in req_path) and not clean_path.endswith("/upload"):
        await handle_bucket_api_request(scope, receive, send, req_path, method, headers, raw_qs=raw_qs)
        return True
    m_sess_up = re.search(r"/api/sessions/([^/]+)/upload$", clean_path)
    if clean_path.endswith("/api/workspaces/upload") or m_sess_up:
        if method != "POST":
            await _send_json_resp(send, 405, {"ok": False, "error": "Method not allowed. Use POST."}, [(b"allow", b"POST")], req_headers=headers, method=method)
            return True
        if m_sess_up:
            conv_id_req = m_sess_up.group(1).strip()
            await handle_session_upload_request(scope, receive, send, conv_id_req, headers)
            safe_conv = re.sub(r"[^A-Za-z0-9_-]", "", conv_id_req)[:48] or "invalid"
            print(f"[agy-nexus] http=POST rpc=session_upload conv={safe_conv} ms={int((time.time() - t0) * 1000)}", flush=True)
        else:
            await handle_workspace_upload_request(scope, receive, send, headers)
        return True
    return False
