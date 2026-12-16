#!/usr/bin/env python3
"""agy_nexus.web_boot — Fast Boot Summary (<8 KB / <250 ms), Gzip Compression, Static ETags & Pacer/Release APIs."""
from __future__ import annotations

from datetime import datetime
import asyncio, gzip, hashlib, json, math, os, re, threading, time, urllib.parse, weakref
from pathlib import Path
from typing import Any

import anyio

from agy_nexus import __version__, code_health, ls_quota_probe, release_poller
from agy_nexus.error_telemetry import CACHE_VERSION as ERROR_CACHE_VERSION, CANCELED_CATEGORY, CATEGORY_KEYS, build_error_summary
from agy_nexus.hygiene import resolve_source_repo_root
from agy_nexus.ls_quota_probe import probe_or_read_quota_snapshot, read_quota_snapshot
from agy_nexus.model_pricing import get_model_specs_map
from .pulse_sync import read_pulse_web_summary
from agy_nexus.quota_history import build_pacer_response, build_quota_bins_response
from agy_nexus.stats_aggregator import load_db_conversations
from agy_nexus.stream_drops import empty_stream_drops_summary
from agy_nexus.telemetry_scanner import DISPLAY_TZ, get_active_mainchat_model, normalize_workspace_name
from agy_nexus.usage_calibrator import MODEL_SUNSET_SCHEDULE

_MAX_BOOT_JSON_BYTES = 8192
_MAX_CACHE_READ_BYTES = 16 * 1024 * 1024
_BOOT_MICRO_CACHE_TTL = 2.0
_NO_STORE_CC = b"no-store, no-cache, must-revalidate"
_JSON_PRIVATE_CC = b"no-store, no-cache, private"
_IMMUTABLE_DIST_RE = re.compile(r"^(?:web/)?v9/dist/.+\.[0-9a-f]{8}\.min\.(?:js|css)$")
_COMPRESSIBLE_EXACT = frozenset({"application/json", "application/javascript", "application/manifest+json", "image/svg+xml"})
_TIER_RANKS: dict[str, str] = {"neon": "Flagship", "carbon": "Flagship", "claude_opus_5_5": "Flagship", "hydrogen": "Everyday", "claude_sonnet_5_5": "Everyday", "argon": "Legacy", "flash_3_8": "Legacy", "gpt_oss_120b": "Legacy"}
_BOOT_CACHE_LOCK = threading.Lock()
_BOOT_MICRO_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_BOOT_LOOP_FUTURES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[tuple[str, str], asyncio.Future[dict[str, Any]]]] = weakref.WeakKeyDictionary()
_QUOTA_PROBE_LOCK = threading.Lock()
_QUOTA_PROBE_IN_FLIGHT: set[str] = set()
_ORIG_PROBE_LOCAL_LS = ls_quota_probe.probe_local_language_server


def _is_compressible_type(content_type: bytes | str) -> bool:
    ct_raw = content_type.decode("latin-1", errors="ignore") if isinstance(content_type, bytes) else str(content_type or "")
    return ct_raw.split(";", 1)[0].strip().lower().startswith("text/") or ct_raw.split(";", 1)[0].strip().lower() in _COMPRESSIBLE_EXACT


def _client_accepts_gzip(req_headers: list[tuple[bytes, bytes]]) -> bool:
    ae_parts = [hv.decode("latin-1", errors="ignore") for hk, hv in req_headers if hk.lower() == b"accept-encoding"]
    for item in ",".join(ae_parts).split(","):
        toks = [p.strip().lower() for p in item.split(";") if p.strip()]
        if not toks or toks[0] != "gzip": continue
        q_val = next((_safe_float(p[2:].strip(), 0.0) for p in toks[1:] if p.startswith("q=")), 1.0)
        return q_val > 0.0
    return False


def maybe_compress_body(body_b: bytes, content_type: bytes | str, req_headers: list[tuple[bytes, bytes]]) -> tuple[bytes, list[tuple[bytes, bytes]]]:
    """Gzip-compress compressible responses >512B when accepted and smaller; always add Vary for compressible types."""
    if not _is_compressible_type(content_type): return body_b, []
    extra: list[tuple[bytes, bytes]] = [(b"vary", b"Accept-Encoding")]
    if len(body_b) > 512 and _client_accepts_gzip(req_headers):
        gz = gzip.compress(body_b, compresslevel=5)
        if len(gz) < len(body_b): return gz, [*extra, (b"content-encoding", b"gzip")]
    return body_b, extra


def _if_none_match_matches(req_headers: list[tuple[bytes, bytes]], etag: str) -> bool:
    vals = (c.strip() for hk, hv in req_headers if hk.lower() == b"if-none-match" for c in hv.decode("latin-1", errors="ignore").split(","))
    return any(t in ("*", etag) or t.removeprefix("W/").strip() == etag for t in vals)


def build_static_asset_response(asset_name: str, asset_bytes: bytes, raw_qs: bytes | str, req_headers: list[tuple[bytes, bytes]], asset_tag: str, ctype: bytes) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    """Build static PWA response with no-store for sw.js/HTML, immutable for hashed dist bundles, and ETag/304."""
    rel_path = asset_name.lstrip("/")
    is_sw = rel_path == "sw.js"
    if is_sw or rel_path.endswith(".html") or ctype.lower().startswith(b"text/html"):
        body_out, comp_hdrs = maybe_compress_body(asset_bytes, ctype, req_headers)
        hdrs = [(b"content-type", ctype), (b"content-length", str(len(body_out)).encode("ascii")), (b"cache-control", _NO_STORE_CC), (b"x-content-type-options", b"nosniff"), *comp_hdrs]
        if is_sw: hdrs.append((b"service-worker-allowed", b"/"))
        return 200, hdrs, body_out
    etag_b = (etag := f'"{hashlib.sha256(asset_tag.encode("utf-8") + b":" + asset_bytes).hexdigest()[:16]}"').encode("ascii")
    qs_str = raw_qs.decode("latin-1", errors="ignore") if isinstance(raw_qs, bytes) else str(raw_qs or "")
    cc_val = b"public, max-age=31536000, immutable" if _IMMUTABLE_DIST_RE.match(rel_path) else (b"public, max-age=86400, stale-while-revalidate=604800" if "v" in urllib.parse.parse_qs(qs_str, keep_blank_values=False) else b"public, max-age=300, must-revalidate")
    if _if_none_match_matches(req_headers, etag):
        return 304, [(b"etag", etag_b), (b"cache-control", cc_val), (b"vary", b"Accept-Encoding"), (b"x-content-type-options", b"nosniff")], b""
    body_out, comp_hdrs = maybe_compress_body(asset_bytes, ctype, req_headers)
    return 200, [(b"content-type", ctype), (b"content-length", str(len(body_out)).encode("ascii")), (b"cache-control", cc_val), (b"etag", etag_b), (b"x-content-type-options", b"nosniff"), *comp_hdrs], body_out


def _read_bounded_json(path: Path | None) -> Any:
    try:
        if path and path.is_file() and not path.is_symlink() and path.stat().st_size <= _MAX_CACHE_READ_BYTES: return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception: pass
    return None


def _resolve_opt_out_flag(bg_dir: Path | None, cached: dict[str, Any] | None = None) -> bool:
    """Read github_release_cache.json first; honor explicit boolean opt_out toggle over static settings.json."""
    eff_bg = Path(bg_dir).expanduser() if bg_dir else None
    if cached is None and eff_bg: cached = release_poller._read_json_dict(eff_bg / release_poller._CACHE_FILENAME)
    env_keys = tuple(dict.fromkeys((*getattr(release_poller, "_OPT_OUT_ENV_VARS", ()), "AGY_DISABLE_GITHUB_RELEASE_CHECK")))
    env_opt = any(os.getenv(k, "").strip().lower() in release_poller._TRUTHY for k in env_keys)
    if isinstance(cached, dict) and isinstance(cached.get("opt_out"), bool): return bool(cached["opt_out"] or env_opt)
    settings_opt = any(release_poller._read_json_dict(eff_bg / n).get("opt_out") is True for n in ("settings.json", "release_settings.json")) if eff_bg else False
    return bool(settings_opt or env_opt)
_is_release_opted_out = _resolve_opt_out_flag


def _trim_markdown_lines(raw_text: str, max_chars: int) -> tuple[str, bool]:
    """Trim markdown on full line boundaries without leaving unclosed fences or inline tokens."""
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if max_chars <= 0: return "", bool(text)
    if len(text) <= max_chars: return text, False
    kept, total = [], 0
    for ln in text.splitlines():
        if total + (add_len := len(ln) + (1 if kept else 0)) > max_chars: break
        kept.append(ln); total += add_len
    while kept:
        in_f, prose_lns = False, []
        for ln in kept:
            s = ln.lstrip()
            if s.startswith("```") and not (len(s.rstrip()) > 3 and s.rstrip().endswith("```")): in_f = not in_f
            elif not in_f: prose_lns.append(ln)
        prose = "\n".join(prose_lns)
        if not in_f and prose.count("`") % 2 == 0 and prose.count("**") % 2 == 0 and prose.count("[") <= prose.count("]") and not re.search(r"\[[^\]]*\]\([^)]*$", prose): break
        kept.pop()
    return "\n".join(kept).strip(), True


def _read_local_release_info(bg_dir: Path | None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return compact release info strictly from local cache/CHANGELOG without blocking outbound HTTP."""
    eff_opt_out = _resolve_opt_out_flag(bg_dir)
    ch = warm_bundle.get("code_health") if isinstance(warm_bundle, dict) else None
    gv = (ch.get("version") or ch.get("github_version")) if isinstance(ch, dict) else None
    if isinstance(gv, dict) and gv and bool(gv.get("opt_out", False)) != eff_opt_out: gv = None
    if not isinstance(gv, dict) or not gv:
        cached = release_poller._read_json_dict((Path(bg_dir).expanduser() / release_poller._CACHE_FILENAME) if bg_dir else None)
        checked_at = cached.get("checked_at")
        if (isinstance(checked_at, (int, float)) and 0 <= (time.time() - float(checked_at)) < release_poller.RELEASE_POLL_INTERVAL_SECONDS) or _resolve_opt_out_flag(bg_dir, cached):
            gv = code_health.get_github_version_info(force_refresh=False, bg_dir=bg_dir)
        else:
            polled = release_poller._build_from_cached(cached, resolve_source_repo_root(__file__))
            rv = polled.get("remote_version") or polled.get("latest_tag")
            upd, behind = code_health._compute_behind_by(__version__, rv)
            gv = {"installed_version": __version__, "latest_version": str(rv).strip().lstrip("vV") if rv else None, "behind_by": behind, "update_available": upd, "opt_out": bool(polled.get("opt_out", False)), "notes_source": polled.get("notes_source", "changelog_fallback"), "release_notes": polled.get("release_notes", ""), "contributors": polled.get("contributors") or []}
    return {"installed_version": str(gv.get("installed_version") or __version__), "latest_version": gv.get("latest_version"), "behind_by": int(gv.get("behind_by") or 0), "update_available": bool(gv.get("update_available", False)), "opt_out": bool(gv.get("opt_out", False)), "notes_source": str(gv.get("notes_source") or "changelog_fallback"), "release_notes": str(gv.get("release_notes") or "").strip(), "notes_truncated": False, "contributors": [c for c in (gv.get("contributors") or []) if isinstance(c, dict)][:3]}


def _build_active_model_meta(data_dir: Path | None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    warm_am = ((warm_bundle or {}).get("quota_and_pools") or {}).get("active_mainchat_model") if isinstance(warm_bundle, dict) else None
    info = dict(warm_am) if isinstance(warm_am, dict) and warm_am else get_active_mainchat_model(data_dir)
    mk, specs = str(info.get("model_key") or "hydrogen"), get_model_specs_map()
    spec, ph_id = specs.get(mk) or {}, str(info.get("id") or "")
    vendor = "Anthropic" if (mk.startswith("claude_") or "claude" in mk) else ("OpenAI" if (mk.startswith("gpt_") or "gpt" in mk or "openai" in ph_id.lower()) else "Google")
    effort = next((t for t, ph in (spec.get("tier_placeholders") or {}).items() if str(ph) == ph_id), "")
    if not effort:
        tl = str(info.get("tier_label") or ""); effort = tl.rsplit("(", 1)[-1].rstrip(")").strip() if "(" in tl and tl.endswith(")") else "Medium"
    reps = ((sunset_spec := MODEL_SUNSET_SCHEDULE.get(mk)) or {}).get("replacements") or []
    return {"model_key": mk, "label": str(info.get("label") or spec.get("label") or mk), "vendor_family": vendor, "tier_rank": _TIER_RANKS.get(mk, "Everyday"), "effort": effort, "sunset": sunset_spec is not None, "sunset_on": sunset_spec.get("sunset_date") if sunset_spec else None, "recommended_replacement": ", ".join(str((specs.get(r) or {}).get("label") or r) for r in reps) if reps else None}


def _ts_epoch(val: Any) -> float:
    if not val or isinstance(val, bool): return -1.0
    if math.isfinite(ep := _safe_float(val, math.nan)) and ep >= 0.0: return ep
    try: dt = datetime.fromisoformat(str(val).strip().replace("Z", "+00:00")); return (dt if dt.tzinfo else dt.replace(tzinfo=DISPLAY_TZ)).timestamp()
    except ValueError: return -1.0

def _err_429_ts(err_obj: Any) -> Any:
    if not isinstance(err_obj, dict): return None
    bc = err_obj.get("by_category"); items = bc if isinstance(bc, list) else ([{"key": k, **(v if isinstance(v, dict) else {})} for k, v in bc.items()] if isinstance(bc, dict) else ())
    cands = [err_obj.get("last_429_ts"), *(c.get("last_seen_ts") for c in items if isinstance(c, dict) and ("429" in (ck := str(c.get("key") or "").lower()) or "rate_limit" in ck))]
    return max((v for v in cands if v and _ts_epoch(v) >= 0.0), key=_ts_epoch, default=None)

def _extract_quota_summary(quota_src: dict[str, Any], *, api_budget: dict[str, Any] | None = None, bg_dir: Path | None = None, error_summary: dict[str, Any] | None = None) -> dict[str, Any]:
    pools, bd_series = (quota_src.get("pools") if isinstance(quota_src.get("pools"), dict) else {}), ((quota_src.get("burndown") or {}).get("series") or {}) if isinstance(quota_src.get("burndown"), dict) else {}
    _bkt = lambda pk, bk: b if isinstance(p := pools.get(pk), dict) and isinstance(b := p.get(bk), dict) else {}
    _rem = lambda pk, bk: round(v, 1) if (raw := _bkt(pk, bk).get("remaining_pct")) is not None and math.isfinite(v := _safe_float(raw, math.nan)) else None
    _pool_int = lambda pk, k: max(0, int(v)) if isinstance(p := pools.get(pk), dict) and math.isfinite(v := _safe_float(p.get(k), math.nan)) else 0
    def _standby(pool_k: str) -> bool:
        if isinstance(s_ent := bd_series.get(f"{pool_k}_5h"), dict) and isinstance(s_ent.get("standby"), bool): return bool(s_ent["standby"])
        if (raw := (b5 := _bkt(pool_k, "bucket_5h")).get("remaining_pct")) is None: return False
        return math.isfinite(v := _safe_float(raw, math.nan)) and v >= 99.9 and not (b5["has_active_reset"] if isinstance(b5.get("has_active_reset"), bool) else bool(b5.get("reset_time")))
    def _api_rem(w: Any) -> float | None:
        if not isinstance(w, dict): return None
        for k, used in (("headroom_pct", False), ("remaining_pct", False), ("pct_used", True), ("used_pct", True)):
            if math.isfinite(val := _safe_float(w.get(k), math.nan)): return round(max(0.0, min(100.0, 100.0 - val if used else val)), 1)
        if (lim := _safe_float(w.get("limit_usd"), 0.0)) <= 0.0: return None
        rem_u = next((v for k in ("headroom_usd", "remaining_usd") if math.isfinite(v := _safe_float(w.get(k), math.nan))), math.nan)
        if math.isfinite(rem_u): return round(max(0.0, min(100.0, (max(0.0, rem_u) / lim) * 100.0)), 1)
        return round(max(0.0, min(100.0, (max(0.0, lim - max(0.0, sp)) / lim) * 100.0)), 1) if math.isfinite(sp := _safe_float(w.get("spent_usd"), math.nan)) else None
    eff_b = api_budget if isinstance(api_budget, dict) else (quota_src.get("gemini_api_budget") if isinstance(quota_src.get("gemini_api_budget"), dict) else None)
    if eff_b is None: from agy_nexus.stats_budget_views import safe_gemini_api_budget; eff_b = safe_gemini_api_budget(quota_info=quota_src, bg_dir=bg_dir)
    st_u = str(eff_b.get("state") or "").strip().upper() if isinstance(eff_b, dict) else ""
    is_cfg = isinstance(eff_b, dict) and bool(eff_b.get("configured")) and st_u not in ("NOT CONFIGURED", "UNCONFIGURED")
    is_capped = is_cfg and (bool(eff_b.get("spend_cap_reached")) or st_u in ("CAP REACHED", "CAP_REACHED", "SPEND_CAP_REACHED"))
    b_wins = (eff_b.get("windows") if isinstance(eff_b.get("windows"), dict) else {}) if is_cfg else {}; api_5h, api_7d = (0.0, 0.0) if is_capped else (_api_rem(b_wins.get("5h")), _api_rem(b_wins.get("7d")))
    api_rem_pct = 0.0 if is_capped else (round(min(api_vals), 1) if (api_vals := [v for v in (api_5h, api_7d) if v is not None]) else None); cap_fields = {"api_cap_reached": True, "api_cap_reset_time": str((eff_b.get("spend_cap_latch") or {}).get("reset_time") or "")} if is_capped else {"api_cap_reached": False}
    err_429 = _err_429_ts(error_summary) if error_summary is not None else (_read_disk_error_counts(bg_dir, "0000-01-01", "9999-12-31").get("last_429_ts") if bg_dir else None)
    last_429 = max((v for v in (*(pools.get(k, {}).get("last_429_ts") if isinstance(pools.get(k), dict) else None for k in ("google", "claude")), err_429) if v and _ts_epoch(v) >= 0.0), key=_ts_epoch, default=None)
    return {"google_5h_rem": _rem("google", "bucket_5h"), "google_7d_rem": _rem("google", "bucket_weekly"), "partner_5h_rem": _rem("claude", "bucket_5h"), "partner_7d_rem": _rem("claude", "bucket_weekly"), "google_5h_reset_time": str(_bkt("google", "bucket_5h").get("reset_time") or ""), "partner_5h_reset_time": str(_bkt("claude", "bucket_5h").get("reset_time") or ""), "google_7d_reset_time": str(_bkt("google", "bucket_weekly").get("reset_time") or ""), "partner_7d_reset_time": str(_bkt("claude", "bucket_weekly").get("reset_time") or ""), "api_configured": bool(is_cfg), "api_5h_rem": api_5h, "api_7d_rem": api_7d, "api_rem_pct": api_rem_pct, **cap_fields, "standby_google": _standby("google"), "standby_claude": _standby("claude"), "active_tier_profile": str(quota_src.get("active_tier_profile") or quota_src.get("profile") or quota_src.get("active_profile") or "ultra-20x"), "total_429_count": sum(_pool_int(k, "total_429_count") for k in ("google", "claude")), "cooldown_remaining_seconds": max(_pool_int("google", "cooldown_remaining_seconds"), _pool_int("claude", "cooldown_remaining_seconds")), "last_429_ts": last_429}


def _find_stats_cache_bundle(bg_dir: Path | None) -> dict[str, Any] | None:
    try:
        cands = sorted(bg_dir.glob("stats_cache_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:3] if bg_dir and bg_dir.is_dir() else ()
        return next((obj for c in cands if isinstance(obj := _read_bounded_json(c), dict) and any(k in obj for k in ("kpis", "summary", "pool_split_recent"))), None)
    except OSError: return None


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool): return default
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError, OverflowError): return default


def _extract_pool_split(bundle_src: dict[str, Any] | None, quota_src: dict[str, Any], target_g: float, target_p: float, disk_pool_steps: tuple[int, int] = (0, 0)) -> dict[str, float]:
    """Derive rounded pool_split floats from pool_split_recent, disk model counts, or quota_and_pools."""
    g_pct = p_pct = a_pct = 0.0
    psr = bundle_src.get("pool_split_recent") if isinstance(bundle_src, dict) else None
    for wk in ("5h", "7d") if isinstance(psr, dict) else ():
        if isinstance(ent := psr.get(wk), dict):
            for sub in (ent, *(ent[m] for m in ("steps", "tokens", "cost") if isinstance(ent.get(m), dict))):
                gv, pv, av = _safe_float(sub.get("google_pct")), _safe_float(sub.get("partner_pct")), _safe_float(sub.get("api_pct"))
                if ("google_pct" in sub or "partner_pct" in sub) and (gv + pv + av) > 0.0:
                    return {"google_pct": round(gv, 1), "partner_pct": round(pv, 1), "api_pct": round(av, 1), "target_google_pct": round(target_g, 1), "target_partner_pct": round(target_p, 1)}
    if (tot := disk_pool_steps[0] + disk_pool_steps[1]) > 0:
        g_pct = round((disk_pool_steps[0] / float(tot)) * 100.0, 1); p_pct = round(max(0.0, 100.0 - g_pct), 1)
    elif isinstance(q_ps := (quota_src.get("pool_split") if isinstance(quota_src, dict) else None), dict) and (_safe_float(q_ps.get("google_pct")) + _safe_float(q_ps.get("partner_pct"))) > 0.0:
        g_pct, p_pct, a_pct = _safe_float(q_ps.get("google_pct")), _safe_float(q_ps.get("partner_pct")), _safe_float(q_ps.get("api_pct"))
    elif isinstance(pools := (quota_src.get("pools") if isinstance(quota_src, dict) else None), dict):
        used = {pk: next((_safe_float(b["used_pct"]) if b.get("used_pct") is not None else max(0.0, 100.0 - _safe_float(b["remaining_pct"], 100.0)) for bk in ("bucket_5h", "bucket_weekly") if isinstance(b := (pools.get(pk) or {}).get(bk), dict) and (b.get("used_pct") is not None or b.get("remaining_pct") is not None)), 0.0) for pk in ("google", "claude")}
        if (tot_u := used["google"] + used["claude"]) > 0.0: g_pct = round((used["google"] / tot_u) * 100.0, 1); p_pct = max(0.0, 100.0 - g_pct)
    return {"google_pct": round(g_pct, 1), "partner_pct": round(p_pct, 1), "api_pct": round(a_pct, 1), "target_google_pct": round(target_g, 1), "target_partner_pct": round(target_p, 1)}


def _build_kpis_extras(win_tools: int, cached_tok: int, uncached_tok: int, win_cost_usd: float, bundle_src: dict[str, Any] | None, quota_src: dict[str, Any], ledger: dict[str, Any] | None = None, disk_pool_steps: tuple[int, int] = (0, 0)) -> dict[str, Any]:
    bc = bundle_src.get("billing_comparison") if isinstance(bundle_src, dict) and isinstance(bundle_src.get("billing_comparison"), dict) else {}
    prof_l = str(quota_src.get("active_tier_profile") or quota_src.get("profile") or quota_src.get("active_profile") or bc.get("active_profile") or "ultra-20x").strip().lower()
    is_5x, is_pro = "5x" in prof_l, ("5x" not in prof_l) and ("20x" not in prof_l) and ("pro" in prof_l)
    target_g, target_p = (75.0, 25.0) if (is_5x or is_pro) else (90.0, 10.0)
    plan_label, base_usd = ("Ultra 5x", 99.99) if is_5x else (("Pro", 19.99) if is_pro else ("Ultra 20x", 199.99))
    plan_usd = next((round(c, 2) for s in (ledger, bc) if isinstance(s, dict) and (c := _safe_float(s.get("plan_monthly_usd"))) > 0), base_usd)
    denom, eq_usd = cached_tok + uncached_tok, round(_safe_float(win_cost_usd), 2)
    return {"window_tools": int(win_tools), "cached_tokens": int(cached_tok), "uncached_tokens": int(uncached_tok), "cache_hit_pct": round((cached_tok / max(1, denom)) * 100.0, 1) if denom > 0 else 0.0, "pool_split": _extract_pool_split(bundle_src, quota_src, target_g, target_p, disk_pool_steps), "subscription_multiplier": {"plan_label": plan_label, "plan_monthly_usd": plan_usd, "equivalent_usd": eq_usd, "multiplier_x": round(eq_usd / plan_usd, 2) if plan_usd > 0 else 0.0}}


def _read_disk_error_counts(bg_dir: Path | None, s_iso: str, e_iso: str, ram_errs: dict[str, Any] | None = None) -> dict[str, Any]:
    tot_err = drops = canc = 0; last_429: float | None = None
    err_cache = None if ram_errs is not None else (_read_bounded_json(Path(bg_dir) / "error_scan_cache.json") if bg_dir else None)
    err_convs = ram_errs if ram_errs is not None else (err_cache.get("conversations") if isinstance(err_cache, dict) and err_cache.get("cache_version") == ERROR_CACHE_VERSION and isinstance(err_cache.get("conversations"), dict) else {})
    for rec in err_convs.values():
        for ev in (rec.get("events") or []) if isinstance(rec, dict) else ():
            if not isinstance(ev, dict) or (ts := _safe_float(ev.get("ts"), -1.0)) < 0.0: continue
            cat = str(ev.get("category") or "")
            if "429" in (cat_l := cat.lower()) or "rate_limit" in cat_l: last_429 = ts if last_429 is None or ts > last_429 else last_429
            try: ev_day = datetime.fromtimestamp(ts, tz=DISPLAY_TZ).strftime("%Y-%m-%d")
            except (ValueError, OverflowError, OSError): continue
            if s_iso <= ev_day <= e_iso: tot_err += int(cat in CATEGORY_KEYS); drops += int(cat == "timeout_stream_drop"); canc += int(cat == CANCELED_CATEGORY)
    return {"total_errors": tot_err, "timeout_stream_drop": drops, "canceled_interrupted_total": canc, "last_429_ts": round(last_429, 1) if last_429 is not None else None}


def _read_ram_ledger_caches(bg_dir: Path | None, data_dir: Path | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """Return (conv_cache, cost_ledger_convs, error_convs) from a seeded RAM FleetLedger without disk reads."""
    if not bg_dir: return None, None, None
    try:
        from agy_nexus import fleet_index
        bg_res, data_res = str(Path(bg_dir).expanduser().resolve()), (str(Path(data_dir).expanduser().resolve()) if data_dir is not None else None)
        with fleet_index._FLEET_LOCK: ledgers = list(fleet_index._FLEET_LEDGERS.items())
        cand = next((ldg for k, ldg in ledgers if k[4] == bg_res and (data_res is None or k[0] == data_res) and (ldg.conv_cache_seeded or ldg.ledger_seeded)), None) or next((ldg for k, ldg in ledgers if k[4] == bg_res and (ldg.conv_cache_seeded or ldg.ledger_seeded)), None)
        if cand is None: return None, None, None
        with cand.lock: return (dict(cand.conv_cache) if cand.conv_cache_seeded else None, dict(cand.cost_ledger.get("conversations") or {}) if cand.ledger_seeded else None, dict(cand.error_events_cache.get("conversations") or {}) if cand.error_seeded else None)
    except Exception: return None, None, None


def _schedule_bg_quota_probe(bg_dir: Path) -> None:
    try: bg_key = str(bg_dir.expanduser().resolve())
    except OSError: bg_key = str(bg_dir)
    with _QUOTA_PROBE_LOCK:
        if bg_key in _QUOTA_PROBE_IN_FLIGHT: return
        _QUOTA_PROBE_IN_FLIGHT.add(bg_key)
    def _run() -> None:
        try: probe_or_read_quota_snapshot(bg_dir, write_if_live=True)
        except Exception: pass
        finally:
            with _QUOTA_PROBE_LOCK: _QUOTA_PROBE_IN_FLIGHT.discard(bg_key)
    threading.Thread(target=_run, name="agy-boot-quota-probe", daemon=True).start()


def _read_nonblocking_quota_snapshot(bg_dir: Path | None) -> dict[str, Any]:
    if not bg_dir: return {}
    eff_bg, snap = Path(bg_dir), None
    if ls_quota_probe.probe_local_language_server is not _ORIG_PROBE_LOCAL_LS: return probe_or_read_quota_snapshot(eff_bg)
    try:
        from agy_nexus import stats_swr
        if callable(fn := getattr(stats_swr, "read_quota_snapshot_cached", None)): snap = fn(eff_bg)
    except Exception: snap = None
    if not isinstance(snap, dict): snap = read_quota_snapshot(eff_bg)
    if not snap.get("is_fresh") and eff_bg.is_dir(): _schedule_bg_quota_probe(eff_bg)
    return snap if isinstance(snap, dict) else {}


def _read_fast_kpis_and_errors(bg_dir: Path | None, warm_bundle: dict[str, Any] | None, quota_src: dict[str, Any] | None = None, data_dir: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    q_dict = q_eff if isinstance(q_eff := (quota_src if isinstance(quota_src, dict) else ((warm_bundle.get("quota_and_pools") or {}) if isinstance(warm_bundle, dict) else _read_nonblocking_quota_snapshot(bg_dir))), dict) else {}
    if isinstance(warm_bundle, dict):
        k, es = warm_bundle.get("kpis") or warm_bundle.get("summary") or {}, warm_bundle.get("error_summary") or {}
        drop_cnt = next((int(c.get("count") or 0) for c in (es.get("by_category") or []) if isinstance(c, dict) and c.get("key") == "timeout_stream_drop"), 0)
        win_cost_usd = round(_safe_float(k.get("window_cost_usd")), 2)
        extras = _build_kpis_extras(int(k.get("window_tool_calls") or k.get("period_tool_calls") or k.get("window_tools") or 0), int(k.get("cached_input_tokens") or k.get("cached_tokens") or 0), int(k.get("uncached_input_tokens") or k.get("uncached_tokens") or 0), win_cost_usd, warm_bundle, q_dict)
        return ({"window_steps": int(k.get("window_steps") or 0), "window_tokens": int(k.get("window_tokens") or 0), "window_cost_usd": win_cost_usd, "total_conversations": int(k.get("total_conversations") or 0), "active_days": int(k.get("active_days") or 0), **extras}, {"total_errors": int(es.get("total_errors") or 0), "timeout_stream_drop": drop_cnt, "canceled_interrupted_total": int((es.get("canceled_interrupted") or {}).get("total") or 0), "last_429_ts": _err_429_ts(es)})
    now_loc = datetime.now(DISPLAY_TZ)
    s_iso, e_iso = now_loc.date().replace(day=1).strftime("%Y-%m-%d"), now_loc.date().strftime("%Y-%m-%d")
    steps = tokens = cost_micros = tools = cached_tok = uncached_tok = g_steps = p_steps = 0
    active_days_set, conv_ids, specs = set(), set(), get_model_specs_map()
    is_g = lambda mk: str((specs.get(str(mk)) or {}).get("pool_key") or "google").lower() == "google"
    ram_convs, ram_ledger, ram_errs = _read_ram_ledger_caches(bg_dir, data_dir=data_dir)
    live_convs = ram_convs if ram_convs is not None else (sc.get("conversations") if isinstance(sc := (_read_bounded_json(Path(bg_dir) / "nexus_stats_cache.json") if bg_dir else None), dict) and isinstance(sc.get("conversations"), dict) else {})
    for cid, cd in live_convs.items():
        if not isinstance(cd, dict): continue
        conv_ids.add(str(cid))
        for ds, v in (cd.get("day_steps") or {}).items():
            if s_iso <= str(ds) <= e_iso and int(v or 0) > 0: steps += int(v); active_days_set.add(str(ds))
        tools += sum(int(v or 0) for ds, v in (cd.get("day_tools") or {}).items() if s_iso <= str(ds) <= e_iso)
        tokens += sum(int(v or 0) for ds, v in (cd.get("day_tokens") or {}).items() if s_iso <= str(ds) <= e_iso)
        cost_micros += sum(int(v or 0) for ds, v in (cd.get("day_cost_micros") or {}).items() if s_iso <= str(ds) <= e_iso)
        for ds, dm_sp in (cd.get("day_model_token_splits") or {}).items():
            for sp in (dm_sp.values() if s_iso <= str(ds) <= e_iso and isinstance(dm_sp, dict) else ()):
                if isinstance(sp, (list, tuple)) and len(sp) >= 2: uncached_tok += int(sp[0] or 0); cached_tok += int(sp[1] or 0)
        for ds, dm_cnt in (cd.get("day_models") or {}).items():
            for mk_r, mv in (dm_cnt.items() if s_iso <= str(ds) <= e_iso and isinstance(dm_cnt, dict) else ()):
                g_steps += int(mv or 0) if is_g(mk_r) else 0; p_steps += 0 if is_g(mk_r) else int(mv or 0)
    ledger = {"conversations": ram_ledger} if ram_ledger is not None else (_read_bounded_json(Path(bg_dir) / "cost_ledger.json") if bg_dir else None)
    for cid, ent in (ledger.get("conversations") or {}).items() if isinstance(ledger, dict) else ():
        if cid in live_convs or not isinstance(ent, dict): continue
        conv_ids.add(str(cid))
        for ds, dm in (ent.get("by_date_model") or {}).items():
            for mk_r, mv in (dm.items() if s_iso <= str(ds) <= e_iso and isinstance(dm, dict) else ()):
                if not isinstance(mv, dict): continue
                if (st_v := int(mv.get("steps") or 0)) > 0:
                    steps += st_v; active_days_set.add(str(ds)); g_steps += st_v if is_g(mk_r) else 0; p_steps += 0 if is_g(mk_r) else st_v
                tokens += int(mv.get("tokens") or 0); cost_micros += int(mv.get("cost_micros") or mv.get("cost_usd_micros") or 0)
                uncached_tok += int(mv.get("uncached_input_tokens") or 0); cached_tok += int(mv.get("cached_input_tokens") or 0)
    disk_bundle = _find_stats_cache_bundle(Path(bg_dir) if bg_dir else None)
    db_k = (disk_bundle.get("kpis") or disk_bundle.get("summary") or {}) if isinstance(disk_bundle, dict) else {}
    if not conv_ids and db_k:
        steps, tokens, win_cost_usd, tot_convs, act_days = int(db_k.get("window_steps") or 0), int(db_k.get("window_tokens") or 0), round(_safe_float(db_k.get("window_cost_usd")), 2), int(db_k.get("total_conversations") or 0), int(db_k.get("active_days") or 0)
    else:
        win_cost_usd, tot_convs, act_days = round(cost_micros / 1_000_000.0, 2), len(conv_ids), len(active_days_set)
    tools, cached_tok, uncached_tok = tools or int(db_k.get("window_tool_calls") or db_k.get("period_tool_calls") or db_k.get("window_tools") or 0), cached_tok or int(db_k.get("cached_input_tokens") or db_k.get("cached_tokens") or 0), uncached_tok or int(db_k.get("uncached_input_tokens") or db_k.get("uncached_tokens") or 0)
    q_dict = disk_bundle["quota_and_pools"] if (not q_dict and isinstance(disk_bundle, dict) and isinstance(disk_bundle.get("quota_and_pools"), dict)) else q_dict
    extras = _build_kpis_extras(tools, cached_tok, uncached_tok, win_cost_usd, disk_bundle, q_dict, ledger if isinstance(ledger, dict) else None, (g_steps, p_steps))
    return ({"window_steps": steps, "window_tokens": tokens, "window_cost_usd": win_cost_usd, "total_conversations": tot_convs, "active_days": act_days, **extras}, _read_disk_error_counts(bg_dir, s_iso, e_iso, ram_errs=ram_errs))


def _fmt_tok(n: int) -> str:
    return next((f"{n / d:.1f}{s}" for d, s in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")) if n >= d), str(n))


def _build_slim_git_rollup(warm_bundle: dict[str, Any] | None, eff_bg: Path) -> dict[str, Any] | None:
    """Extract slim (~150B) git_rollup from warm_bundle or non-blocking disk cache."""
    rollup = warm_bundle.get("project_hierarchy", {}).get("git_rollup") if isinstance(warm_bundle, dict) and isinstance(warm_bundle.get("project_hierarchy"), dict) else None
    if not isinstance(rollup, dict) or not rollup.get("available"):
        try: from agy_nexus.git_topology import read_cached_registered_git_rollup; rollup = read_cached_registered_git_rollup(eff_bg)
        except Exception: rollup = None
    if not isinstance(rollup, dict) or not rollup.get("available"): return None
    return {k: (bool(rollup.get(k)) if k == "available" else int(rollup.get(k) or 0)) for k in ("available", "repo_count", "registered_repo_count", "dirty_repo_count", "active_repo_count", "dirty_count", "active_sessions_count")}


def build_boot_summary_payload(data_dir: Path | None = None, bg_dir: Path | None = None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble fast (<8 KB / <10 ms, 100% non-blocking) Boot Summary payload for /web/api/boot and /web/api/stats/summary."""
    from agy_nexus.config import AGY_BG_DIR, AGY_DATA_DIR
    eff_data, eff_bg = (Path(data_dir) if data_dir is not None else AGY_DATA_DIR), (Path(bg_dir) if bg_dir is not None else AGY_BG_DIR)
    if warm_bundle is None:
        try: from agy_nexus import stats_swr; warm_bundle = stats_swr.get_cached_default_bundle(data_dir=eff_data, bg_dir=eff_bg)
        except Exception: warm_bundle = None
    quota_src = (warm_bundle.get("quota_and_pools") or {}) if isinstance(warm_bundle, dict) else _read_nonblocking_quota_snapshot(eff_bg)
    kpis_summary, err_summary = _read_fast_kpis_and_errors(eff_bg, warm_bundle, quota_src=quota_src if isinstance(quota_src, dict) else {}, data_dir=eff_data)
    warm_budget = warm_bundle.get("gemini_api_budget") if isinstance(warm_bundle, dict) and isinstance(warm_bundle.get("gemini_api_budget"), dict) else None
    quota_summary = _extract_quota_summary(quota_src if isinstance(quota_src, dict) else {}, api_budget=warm_budget, bg_dir=eff_bg, error_summary=err_summary)
    active_model, version_info = _build_active_model_meta(eff_data, warm_bundle), _read_local_release_info(eff_bg, warm_bundle)
    g5, p5, g7, p7 = quota_summary["google_5h_rem"], quota_summary["partner_5h_rem"], quota_summary["google_7d_rem"], quota_summary["partner_7d_rem"]
    rems = [v for v in (g5, p5, g7, p7) if v is not None]
    q_val = "Standby" if (quota_summary["standby_google"] and quota_summary["standby_claude"]) else (f"G {g5:.0f}% · P {p5:.0f}%" if (g5 is not None and p5 is not None) else "Offline")
    q_sub = f"7d G {g7:.0f}% · P {p7:.0f}%" if (g7 is not None and p7 is not None) else "Snapshot unavailable"
    top_tiles = [
        {"id": "workload", "label": "Workload", "value": f"{kpis_summary['window_steps']:,} steps", "sublabel": f"${kpis_summary['window_cost_usd']:.2f} · {kpis_summary['active_days']}d active", "status": "ok" if kpis_summary["window_steps"] > 0 else "idle"}, {"id": "tokens", "label": "Token Volume", "value": _fmt_tok(kpis_summary["window_tokens"]), "sublabel": f"{kpis_summary['total_conversations']} sessions", "status": "ok" if kpis_summary["window_tokens"] > 0 else "idle"},
        {"id": "quota", "label": "Quota Health", "value": q_val, "sublabel": q_sub, "status": "offline" if not rems else ("warn" if min(rems) <= 25.0 else "ok")}, {"id": "errors", "label": "Stream & Errors", "value": f"{err_summary['total_errors']} err", "sublabel": f"{err_summary['timeout_stream_drop']} drops · {err_summary['canceled_interrupted_total']} canceled", "status": "warn" if (err_summary["timeout_stream_drop"] > 0 or err_summary["total_errors"] > 5) else "ok"},
    ]
    payload: dict[str, Any] = {"ok": True, "payload_version": 1, "generated_at": datetime.now(DISPLAY_TZ).isoformat(), "top_tiles": top_tiles, "kpis_summary": kpis_summary, "active_model": active_model, "update_available": bool(version_info["update_available"]), "version_info": version_info, "quota_summary": quota_summary, "error_summary": err_summary, "pulse_pricing": read_pulse_web_summary(eff_bg)}
    if (slim_rollup := _build_slim_git_rollup(warm_bundle, eff_bg)) is not None: payload["git_rollup"] = slim_rollup
    if len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) >= _MAX_BOOT_JSON_BYTES:
        version_info["release_notes"], version_info["notes_truncated"] = _trim_markdown_lines(str(version_info.get("release_notes") or ""), 480); version_info["contributors"] = (version_info.get("contributors") or [])[:1]
    if len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) >= _MAX_BOOT_JSON_BYTES:
        version_info["notes_truncated"] = bool(version_info.get("release_notes")) or bool(version_info.get("notes_truncated")); version_info["release_notes"], version_info["contributors"] = "", []
    if isinstance(payload.get("pulse_pricing"), dict) and len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) >= _MAX_BOOT_JSON_BYTES: payload["pulse_pricing"]["drifted_models"] = []
    return payload


async def get_coalesced_boot_summary(data_dir: Path | None = None, bg_dir: Path | None = None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Coalesce concurrent /web/api/boot and /web/api/stats/summary calls with a 2.0s micro-TTL cache."""
    from agy_nexus.config import AGY_BG_DIR, AGY_DATA_DIR
    eff_data, eff_bg = (Path(data_dir) if data_dir is not None else AGY_DATA_DIR), (Path(bg_dir) if bg_dir is not None else AGY_BG_DIR)
    if warm_bundle is not None: return await anyio.to_thread.run_sync(build_boot_summary_payload, eff_data, eff_bg, warm_bundle)
    try: key = (str(eff_data.expanduser().resolve()), str(eff_bg.expanduser().resolve()))
    except OSError: key = (str(eff_data), str(eff_bg))
    loop = asyncio.get_running_loop()
    with _BOOT_CACHE_LOCK:
        if (entry := _BOOT_MICRO_CACHE.get(key)) is not None and (time.monotonic() - entry[0]) < _BOOT_MICRO_CACHE_TTL: return entry[1]
        loop_map = _BOOT_LOOP_FUTURES.setdefault(loop, {})
        is_owner = (fut := loop_map.get(key)) is None or fut.done()
        if is_owner: fut = loop.create_future(); loop_map[key] = fut
    if not is_owner: return await asyncio.shield(fut)
    try:
        res = await anyio.to_thread.run_sync(build_boot_summary_payload, eff_data, eff_bg, None)
        with _BOOT_CACHE_LOCK: _BOOT_MICRO_CACHE[key] = (time.monotonic(), res)
        if not fut.done(): fut.set_result(res)
        return res
    except BaseException as exc:
        if not fut.done(): fut.cancel() if isinstance(exc, asyncio.CancelledError) else (fut.set_exception(exc), fut.exception())
        raise
    finally:
        with _BOOT_CACHE_LOCK:
            if (cur_map := _BOOT_LOOP_FUTURES.get(loop)) is not None and cur_map.get(key) is fut: cur_map.pop(key, None)


async def _send_boot_json(send: Any, req_headers: list[tuple[bytes, bytes]], status: int, payload: dict[str, Any], method: str = "GET") -> None:
    body_out, comp_hdrs = maybe_compress_body(json.dumps(payload).encode("utf-8"), b"application/json", req_headers)
    hdrs = [(b"content-type", b"application/json"), (b"content-length", str(len(body_out)).encode("ascii")), (b"cache-control", _JSON_PRIVATE_CC), (b"x-content-type-options", b"nosniff"), *comp_hdrs]
    await send({"type": "http.response.start", "status": status, "headers": hdrs})
    await send({"type": "http.response.body", "body": b"" if method == "HEAD" else body_out})


async def handle_quota_pacer_request(req_headers: list[tuple[bytes, bytes]], bg_dir: Path, send: Any, method: str = "GET", raw_qs: str = "") -> bool:
    """Handle /web/api/quota/pacer returning active pace curves, ideal curve, and closed cycles."""
    qs = {k: v[0].strip() for k, v in urllib.parse.parse_qs(raw_qs, keep_blank_values=True).items() if v} if raw_qs else {}
    period, timeframe, mode, anchor_date = qs.get("period") or "current_month", qs.get("timeframe") or "", qs.get("horizon_mode") or qs.get("mode") or "", qs.get("anchor_date") or ""
    offset = max(-120, min(120, int(m.group(0)))) if (m := re.fullmatch(r"[+-]?[0-9]+", qs.get("offset") or "")) else 0
    payload = await anyio.to_thread.run_sync(lambda: {"ok": True, **build_pacer_response(bg_dir, snapshot=probe_or_read_quota_snapshot(bg_dir, write_if_live=True), period=period, timeframe=timeframe, horizon_mode=mode, offset=offset, anchor_date=anchor_date)})
    await _send_boot_json(send, req_headers, 200, payload, method=method)
    return True


async def handle_quota_bins_request(req_headers: list[tuple[bytes, bytes]], bg_dir: Path, send: Any, method: str = "GET") -> bool:
    """Handle /web/api/quota/bins returning 10%-bucketed and time-bucketed min/avg/max remaining curves."""
    payload = await anyio.to_thread.run_sync(lambda: {"ok": True, **build_quota_bins_response(bg_dir, snapshot=probe_or_read_quota_snapshot(bg_dir, write_if_live=True))})
    await _send_boot_json(send, req_headers, 200, payload, method=method)
    return True


async def handle_release_metadata_request(req_headers: list[tuple[bytes, bytes]], raw_qs: str, bg_dir: Path, send: Any, method: str = "GET", body: bytes = b"") -> bool:
    """Handle /web/api/release/metadata delegating to 6h conditional ETag GitHub poller."""
    qs_map = urllib.parse.parse_qs(raw_qs, keep_blank_values=True) if raw_qs else {}
    truthy, falsy = ("1", "true", "yes"), ("0", "false", "no")
    force_refresh = (qs_map.get("force_refresh") or qs_map.get("refresh") or ["0"])[0].strip().lower() in truthy
    ov_raw = (qs_map.get("opt_out") or [""])[0].strip().lower()
    opt_out: bool | None = True if ov_raw in truthy else (False if ov_raw in falsy else None)
    if body and body.strip():
        try: doc = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            await _send_boot_json(send, req_headers, 400, {"ok": False, "error": "Invalid JSON body."}, method=method); return True
        if isinstance(doc, dict):
            if "force_refresh" in doc or "refresh" in doc: force_refresh = bool(doc.get("force_refresh", doc.get("refresh", force_refresh)))
            if isinstance(doc.get("opt_out"), bool): opt_out = doc["opt_out"]
    info = await anyio.to_thread.run_sync(lambda: code_health.get_github_version_info(force_refresh=force_refresh, bg_dir=bg_dir, opt_out=opt_out))
    if opt_out is not None:
        from agy_nexus.web_routes import clear_web_stats_cache; clear_web_stats_cache()
    await _send_boot_json(send, req_headers, 200, info, method=method)
    return True


def build_error_drops_payload(query_params: dict[str, str] | None = None, *, bg_dir: Path | None = None, brain_dir: Path | None = None, db_file: Path | None = None, warm_bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble four-hop stream_drops forensics and canceled_interrupted payload for /web/api/errors/drops."""
    from agy_nexus.config import AGY_BG_DIR, AGY_BRAIN_DIR, AGY_DB_FILE
    from agy_nexus.stats import _resolve_window_bounds
    qp = query_params or {}
    req_pid, period, timeframe = str(qp.get("project_id") or "").strip(), str(qp.get("period") or "current_month").strip() or "current_month", str(qp.get("timeframe") or "").strip()
    mode, anchor_date = str(qp.get("horizon_mode") or qp.get("mode") or "").strip(), str(qp.get("anchor_date") or "").strip()
    try: offset = int(qp.get("offset") or 0)
    except (TypeError, ValueError): offset = 0
    now_loc = datetime.now(DISPLAY_TZ)
    start_d, end_d, p_label, pk, tf, hm, _, eff_offset = _resolve_window_bounds(period, timeframe, mode, offset, anchor_date, now_loc.date())
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    wb_es, wb_p = (warm_bundle.get("error_summary"), warm_bundle.get("period")) if isinstance(warm_bundle, dict) else (None, None)
    is_def = pk == "current_month" and eff_offset == 0 and not anchor_date and tf == "month" and hm == "to_date"
    win_ok = (wb_p.get("start_date") == s_iso and wb_p.get("end_date") == e_iso) if (isinstance(wb_p, dict) and wb_p.get("start_date") and wb_p.get("end_date")) else ((wb_p.get("key") == pk) if isinstance(wb_p, dict) and wb_p.get("key") else is_def)
    matched_cids: set[str] | None = None
    if (not req_pid) and isinstance(wb_es, dict) and win_ok: err_sum = wb_es
    else:
        eff_bg, eff_brain, eff_db = (Path(bg_dir) if bg_dir is not None else AGY_BG_DIR), (Path(brain_dir) if brain_dir is not None else AGY_BRAIN_DIR), (Path(db_file) if db_file is not None else AGY_DB_FILE)
        db_convs, tot_calls = load_db_conversations(eff_db), 0
        if req_pid:
            req_ws = req_pid[3:] if req_pid.startswith("ws:") else normalize_workspace_name(req_pid)
            db_convs = {c: m for c, m in db_convs.items() if str(m.get("project_id") or "") == req_pid or (req_ws and normalize_workspace_name(str(m.get("workspace") or "")) == req_ws)}
            matched_cids, tot_calls = set(db_convs), sum(max(0, int(m.get("step_count") or 0)) for m in db_convs.values())
        err_sum = build_error_summary(brain_dir=eff_brain, db_convs=db_convs, quota_info=None, bg_dir=eff_bg, start_d=start_d, end_d=end_d, now_loc=now_loc, total_calls=tot_calls)
    raw_sd, sd_base = err_sum.get("stream_drops"), empty_stream_drops_summary()
    sd = {"total": int(raw_sd.get("total") or 0), "by_hop": raw_sd.get("by_hop") if isinstance(raw_sd.get("by_hop"), dict) else sd_base["by_hop"], "waste_breakdown": raw_sd.get("waste_breakdown") if isinstance(raw_sd.get("waste_breakdown"), dict) else sd_base["waste_breakdown"], "recent_drops": [r for r in (raw_sd.get("recent_drops") or []) if isinstance(r, dict) and (matched_cids is None or str(r.get("conv_id") or "") in matched_cids)][:25]} if isinstance(raw_sd, dict) else sd_base
    raw_tot, calls = err_sum.get("total_genuine_errors"), max(0, int(err_sum.get("total_calls") or 0))
    tot_err = int(raw_tot if raw_tot is not None else (err_sum.get("total_errors") or 0))
    err_rate = round(_safe_float(err_sum["error_rate_pct"]), 2) if err_sum.get("error_rate_pct") is not None else (round(max(0.0, 100.0 - _safe_float(err_sum.get("success_rate_pct"), 100.0)), 2) if calls > 0 else (0.0 if tot_err == 0 else None))
    return {"ok": True, "stream_drops": sd, "timeframe": {"key": pk, "label": p_label, "start_date": s_iso, "end_date": e_iso, "timeframe": tf, "horizon_mode": hm, "offset": eff_offset}, "canceled_interrupted": err_sum.get("canceled_interrupted") or {"total": 0, "rates": {}}, "by_category": err_sum.get("by_category") or {}, "total_genuine_errors": tot_err, "error_rate_pct": err_rate}
