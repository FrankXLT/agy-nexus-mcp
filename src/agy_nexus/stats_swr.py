#!/usr/bin/env python3
"""agy_nexus.stats_swr — SWR Stats Cache, Live Quota Overlay, Coalescing & Background Warmers."""
from __future__ import annotations

import asyncio, copy, functools, json, math, os, stat, threading, time
from pathlib import Path
from typing import Any, Callable
from weakref import WeakKeyDictionary

import anyio

from agy_nexus import config as cfg, gemini_budget, ls_quota_probe, stats_slices, telemetry_scanner
from agy_nexus.execution_mode import resolve_next_5h_reset
from agy_nexus.quota_burndown import build_burndown_payload, merge_burndown_observations, propagate_previous_remaining_to_pools, update_snapshot_burndown
from agy_nexus.speed_helpers import normalize_scatter_res
from agy_nexus.stats_budget_views import record_and_attach_pacer_summary
from agy_nexus.usage_calibrator import load_calibrator_store

_SWR_CACHE_MAX_ENTRIES, _SWR_STALE_MAX_AGE_S, _SNAP_CACHE_MAX_ENTRIES = 16, 180.0, 64
_ORIG_READ_QUOTA_SNAPSHOT = ls_quota_probe.read_quota_snapshot
_SNAP_CACHE_LOCK, _SNAP_CACHE = threading.Lock(), {}
_SWR_LOCK, _SWR_CACHE, _SWR_CACHE_GEN = threading.Lock(), {}, 0
_BG_REFRESH_KEYS: set[tuple[Any, ...]] = set()
_BG_TASKS: set[asyncio.Task[Any]] = set()
_IN_FLIGHT_LOCK = threading.Lock()
_LOOP_IN_FLIGHT: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[tuple[Any, ...], asyncio.Future[bytes]]] = WeakKeyDictionary()
_BG_LOOP_LOCK, _BG_STOP_EVENT, _BG_THREAD = threading.Lock(), None, None


class _OwnerCancelledRetry(Exception):
    """Internal signal indicating an in-flight owner was cancelled and waiters should retry."""


def _resolve_path_str(path: Path | str) -> str:
    try: return str(Path(path).expanduser().resolve())
    except OSError: return str(path)


def _file_stat_sig(path: Path) -> tuple[int, int] | None:
    try: st = path.stat(); return (st.st_mtime_ns, st.st_size)
    except OSError: return None


def _empty_snapshot() -> dict[str, Any]:
    return {"state": "UNAVAILABLE", "ls_alive": False, "is_fresh": False, "source": "none", "snapshot_age_seconds": None, "pools": {}, "client_model_configs": []}


def build_stats_cache_key(
    period_val: str, timeframe_val: str, horizon_val: str, offset_val: int, anchor_val: str,
    project_id_val: str, include_ascii_val: bool, compact_sessions_val: bool, *,
    data_dir: Path, brain_dir: Path, db_file: Path, config_dir: Path, bg_dir: Path, resolution: str = "",
) -> tuple[Any, ...]:
    """Build deterministic stats cache key excluding live_quota_snapshot.json mtime."""
    snap_file, cal_file = Path(bg_dir) / ls_quota_probe.SNAPSHOT_FILENAME, Path(data_dir) / "quota_calibrator.json"
    return (period_val.lower(), timeframe_val.lower(), horizon_val.lower(), offset_val, anchor_val, project_id_val, include_ascii_val, compact_sessions_val, _resolve_path_str(data_dir), _resolve_path_str(brain_dir), _resolve_path_str(db_file), _resolve_path_str(config_dir), _resolve_path_str(bg_dir), _resolve_path_str(snap_file), _resolve_path_str(cal_file), normalize_scatter_res(resolution))


def get_quota_signature(bg_dir: Path | None, data_dir: Path | None = None) -> tuple[Any, ...]:
    """Return lightweight stat signature for live quota snapshot, calibrator, budget ledger, and 429 cooldown state."""
    if ls_quota_probe.read_quota_snapshot is not _ORIG_READ_QUOTA_SNAPSHOT:
        return ("patched", id(ls_quota_probe.read_quota_snapshot), time.monotonic())
    snap_sig = _file_stat_sig(Path(bg_dir) / ls_quota_probe.SNAPSHOT_FILENAME) if bg_dir else None
    cal_sig = _file_stat_sig(Path(data_dir) / "quota_calibrator.json") if data_dir else None
    bud_sig = _file_stat_sig(Path(bg_dir) / "gemini_api_budget.json") if bg_dir else None
    qstate_file = Path(os.getenv("QUOTA_STATE_FILE", str(Path.home() / ".cache/antigravity/quota_state.json"))).expanduser()
    return (snap_sig, cal_sig, _file_stat_sig(qstate_file), bud_sig)


def clear_swr_cache() -> None:
    """Clear SWR bundle cache, snapshot RAM cache, stage byte cache, and bump generation counter."""
    global _SWR_CACHE_GEN
    with _SWR_LOCK:
        _SWR_CACHE.clear(); _BG_REFRESH_KEYS.clear(); _SWR_CACHE_GEN += 1
    with _SNAP_CACHE_LOCK: _SNAP_CACHE.clear()
    stats_slices.clear_stage_bytes_cache()


def read_quota_snapshot_cached(bg_dir: Path | None, *, now_epoch: float | None = None) -> dict[str, Any]:
    """Read live_quota_snapshot.json from RAM cache when mtime_ns+size match, applying bucket rollover."""
    if ls_quota_probe.read_quota_snapshot is not _ORIG_READ_QUOTA_SNAPSHOT: return ls_quota_probe.read_quota_snapshot(bg_dir, now_epoch=now_epoch)
    if not bg_dir: return _empty_snapshot()
    bg_path, now_ep, fd = Path(bg_dir), float(now_epoch if now_epoch is not None else time.time()), None
    snap_path = bg_path / ls_quota_probe.SNAPSHOT_FILENAME
    try:
        fd = os.open(snap_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        st, max_bytes = os.fstat(fd), ls_quota_probe.MAX_SNAPSHOT_BYTES
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes: return _empty_snapshot()
        bg_key, sig = _resolve_path_str(bg_path), (st.st_mtime_ns, st.st_size)
        with _SNAP_CACHE_LOCK:
            cached = _SNAP_CACHE.get(bg_key)
            data = copy.deepcopy(cached[2]) if (cached is not None and cached[0] == sig[0] and cached[1] == sig[1]) else None
        if data is None:
            chunks, total = [], 0
            while total <= max_bytes and (chunk := os.read(fd, max_bytes + 1 - total)): chunks.append(chunk); total += len(chunk)
            if total > max_bytes: return _empty_snapshot()
            raw = json.loads(b"".join(chunks).decode("utf-8"), parse_constant=ls_quota_probe._reject_nonfinite)
            if not isinstance(raw, dict) or raw.get("schema_version") != 1: return _empty_snapshot()
            with _SNAP_CACHE_LOCK:
                if len(_SNAP_CACHE) >= _SNAP_CACHE_MAX_ENTRIES: _SNAP_CACHE.pop(next(iter(_SNAP_CACHE)))
                _SNAP_CACHE[bg_key] = (sig[0], sig[1], copy.deepcopy(raw))
            data = raw
    except (OSError, ValueError, UnicodeDecodeError): return _empty_snapshot()
    finally:
        if fd is not None:
            try: os.close(fd)
            except OSError: pass
    ref_ep = ls_quota_probe._safe_float(data.get("last_live_epoch") if data.get("last_live_epoch") is not None else data.get("captured_epoch"), float("nan"))
    age_sec = max(0, int(round(now_ep - ref_ep))) if math.isfinite(ref_ep) else None
    ls_alive = bool(data.get("ls_alive"))
    is_fresh = bool(ls_alive and age_sec is not None and age_sec <= ls_quota_probe.DEFAULT_MAX_STALE_SECONDS)
    out = ls_quota_probe._rollover_snapshot_buckets(data, now_ep)
    out.update({"state": "LIVE" if is_fresh else ("IDE_OFFLINE" if not ls_alive else "STALE"), "is_fresh": is_fresh, "source": "host_snapshot", "snapshot_age_seconds": age_sec})
    if isinstance(bd := data.get("burndown"), dict) and isinstance(bd.get("series"), dict):
        out["burndown"] = {**bd, "series": {
            sid: ({**ent, "reset_time": None, "elapsed_pct": 0.0, "remaining_pct": 100.0, "previous_remaining_pct": None, "early_refill": False, "standby": True, "cycle_state": "STANDBY", "sample_count": 0, "points": []}
                  if isinstance(ent, dict) and (rt := ls_quota_probe.parse_utc_epoch(ent.get("reset_time"))) is not None and rt <= (now_ep - 60.0) else ent)
            for sid, ent in bd["series"].items()
        }}
    return out


def _apply_snapshot_to_quota_info(qi: dict[str, Any], pools_copy: dict[str, Any], snap: dict[str, Any], *, data_dir: Path, bg_dir: Path, config_dir: Path | None) -> None:
    snap_fn = getattr(telemetry_scanner, "get_live_quota_from_snapshot", None)
    if callable(snap_fn):
        fresh = snap_fn(data_dir, config_dir, bg_dir=bg_dir) if config_dir is not None else snap_fn(data_dir, bg_dir=bg_dir)
        if isinstance(fresh, dict):
            for pk, fp in (fresh.get("pools") if isinstance(fresh.get("pools"), dict) else {}).items():
                if isinstance(fp, dict) and isinstance(dst := pools_copy.setdefault(pk, {}), dict): dst.update(fp)
            if isinstance(fresh.get("live_quota"), dict): qi["live_quota"] = dict(fresh["live_quota"])
            return
    if snap.get("state") == "UNAVAILABLE" and str((qi.get("live_quota") or {}).get("source") or "") not in ("", "host_snapshot", "none"): return
    s_pools = snap.get("pools") if isinstance(snap.get("pools"), dict) else {}
    for pk in ("google", "claude"):
        if isinstance(sp := s_pools.get(pk), dict):
            if isinstance(dst := pools_copy.setdefault(pk, {}), dict):
                for bk in ("bucket_5h", "bucket_weekly"):
                    if isinstance(sp.get(bk), dict): dst[bk] = dict(sp[bk])
                    else: dst.pop(bk, None)
        elif snap.get("state") == "UNAVAILABLE" and isinstance(dst := pools_copy.get(pk), dict):
            dst.pop("bucket_5h", None); dst.pop("bucket_weekly", None)
    ls_quota_probe._sync_pool_standby_flags(pools_copy)
    ut, ps = (snap.get("user_tier") if isinstance(snap.get("user_tier"), dict) else {}), (snap.get("plan_status") if isinstance(snap.get("plan_status"), dict) else {})
    qi["live_quota"] = {
        "state": str(snap.get("state") or "UNAVAILABLE"), "ls_alive": bool(snap.get("ls_alive")), "is_fresh": bool(snap.get("is_fresh")),
        "source": str(snap.get("source") or "none"), "captured_at": str(snap.get("last_live_at") or snap.get("captured_at") or ""),
        "snapshot_age_seconds": snap.get("snapshot_age_seconds"), "tier_id": str(ut.get("id") or ""), "tier_label": str(ut.get("description") or ""),
        "credits": {"ai_credits": ls_quota_probe._safe_int(ut.get("available_credits")), "prompt_credits": ls_quota_probe._safe_int(ps.get("available_prompt_credits")), "flow_credits": ls_quota_probe._safe_int(ps.get("available_flow_credits"))},
    }


def overlay_live_quota_on_bundle(bundle: dict[str, Any], *, bg_dir: Path, data_dir: Path, config_dir: Path | None = None) -> dict[str, Any]:
    """Overlay fresh snapshot pools, burndown, previous_remaining_pct, and pacer_summary without blocking."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("quota_and_pools"), dict): return bundle
    out, qi = dict(bundle), dict(bundle["quota_and_pools"])
    pools_copy: dict[str, Any] = copy.deepcopy(qi.get("pools") if isinstance(qi.get("pools"), dict) else {})
    qi["pools"] = pools_copy
    snap = read_quota_snapshot_cached(bg_dir)
    _apply_snapshot_to_quota_info(qi, pools_copy, snap, data_dir=data_dir, bg_dir=bg_dir, config_dir=config_dir)
    lq = qi.get("live_quota") if isinstance(qi.get("live_quota"), dict) else {}
    if isinstance(snap, dict) and snap.get("state") != "UNAVAILABLE":
        if lq.get("source") == "host_snapshot" or not pools_copy: base_snap = snap
        else:
            cand = {k: v for k, v in snap.items() if k not in ("last_live_epoch", "captured_epoch", "last_live_at", "checked_epoch", "checked_at", "burndown", "client_model_configs")}
            cand["pools"], cand["ls_alive"] = pools_copy, lq.get("ls_alive", snap.get("ls_alive", True))
            if lq.get("captured_at"): cand["captured_at"] = cand["last_live_at"] = lq["captured_at"]
            base_snap = update_snapshot_burndown(cand, snap)
    else: base_snap = {**qi, "ls_alive": lq.get("ls_alive", True)}
    if bg_dir and (Path(bg_dir) / "gemini_api_budget.json").is_file():
        ab_live = gemini_budget.get_budget_status(quota_info={"live_quota": lq, "pools": pools_copy}, bg_dir=bg_dir)
        if ab_live.get("configured") or ab_live.get("spend_cap_reached") or "gemini_api_budget" not in out: out["gemini_api_budget"] = ab_live
    if "pacer_summary" in qi:
        pm = out.get("period") if isinstance(out.get("period"), dict) else {}
        record_and_attach_pacer_summary(qi, base_snap, lq, bg_dir, period=str(pm.get("key") or "current_month"), timeframe=str(pm.get("timeframe") or ""), horizon_mode=str(pm.get("horizon_mode") or ""), offset=int(pm.get("offset") or 0), anchor_date=str(pm.get("anchor_date") or ""), persist_history=False)
        if isinstance(ps_api := (qi.get("pacer_summary") or {}).get("api"), dict) and isinstance(ab := out.get("gemini_api_budget"), dict) and isinstance(ab_wins := ab.get("windows"), dict):
            _skip = {"period_avg_pace_pct_per_day", "trailing_pace_pct_per_day", "trailing_window_hours", "active_windows_count"}
            merged_wins = {**ab_wins, **{wk: {**(ab_wins[wk] if isinstance(ab_wins.get(wk), dict) else {}), **{k: v for k, v in sw.items() if k not in _skip}} for wk in ("5h", "7d") if isinstance(sw := ps_api.get(wk), dict)}}
            is_capped = bool(ab.get("spend_cap_reached")) or str(ab.get("state") or "").strip().upper() in ("CAP REACHED", "CAP_REACHED", "SPEND_CAP_REACHED")
            if is_capped and ab.get("configured"):
                merged_wins = {**merged_wins, **{wk: {**w, "headroom_ok": False, "cap_reached": True, "headroom_pct": 0.0} for wk in ("5h", "7d") if isinstance(w := merged_wins.get(wk), dict)}}
            ab_state = "Not Configured" if not ab.get("configured") else ("Cap Reached" if is_capped else ("OK" if all(w.get("headroom_ok", True) for w in merged_wins.values() if isinstance(w, dict)) else "LOW HEADROOM"))
            out["gemini_api_budget"] = {**ab, "state": ab_state, "windows": merged_wins, **({"spend_cap_reached": True, "api_budget_ok": False} if is_capped and ab.get("configured") else {})}
    cal_doc = load_calibrator_store(data_dir)
    merged_snap = merge_burndown_observations(base_snap, cal_doc)
    qi["burndown"] = build_burndown_payload(merged_snap, cal_doc)
    propagate_previous_remaining_to_pools(pools_copy, merged_snap)
    out["quota_and_pools"] = qi
    if isinstance((hh := out.get("hourly_horizons")), dict) and hh.get("is_live"):
        try: nxt = resolve_next_5h_reset(qi, display_tz=telemetry_scanner.DISPLAY_TZ)
        except Exception: nxt = None
        dps = hh.get("dayparts")
        out["hourly_horizons"] = {**hh, "next_5h_reset": nxt, **({"dayparts": [{**dp, "is_reset": bool(nxt and dp.get("id") and dp.get("id") == nxt.get("daypart_id"))} if isinstance(dp, dict) else dp for dp in dps]} if isinstance(dps, list) else {})}
    return out


def _serialize_bundle(bundle: dict[str, Any]) -> bytes:
    return json.dumps({"ok": True, **bundle}).encode("utf-8")


def _swr_cache_put(cache_key: tuple[Any, ...], bundle: dict[str, Any], json_bytes: bytes, quota_sig: tuple[Any, ...], built_mono: float, expected_gen: int) -> None:
    with _SWR_LOCK:
        if _SWR_CACHE_GEN != expected_gen: return
        if (cur := _SWR_CACHE.get(cache_key)) is not None and float(cur["built_mono"]) > built_mono: return
        _SWR_CACHE.pop(cache_key, None)
        while len(_SWR_CACHE) >= _SWR_CACHE_MAX_ENTRIES: _SWR_CACHE.pop(next(iter(_SWR_CACHE)))
        _SWR_CACHE[cache_key] = {"built_mono": built_mono, "bundle": bundle, "json_bytes": json_bytes, "quota_sig": quota_sig, "stage_bytes": {}}


def _discard_bg_task(task: asyncio.Task[Any]) -> None:
    with _SWR_LOCK: _BG_TASKS.discard(task)


async def _run_bg_refresh(cache_key: tuple[Any, ...], build_fn: Callable[..., dict[str, Any]], build_kwargs: dict[str, Any], expected_gen: int) -> None:
    try:
        bundle = await anyio.to_thread.run_sync(functools.partial(build_fn, **build_kwargs))
        q_sig = get_quota_signature(Path(build_kwargs["bg_dir"]), Path(build_kwargs["data_dir"]))
        _swr_cache_put(cache_key, bundle, _serialize_bundle(bundle), q_sig, time.monotonic(), expected_gen)
    except Exception: pass
    finally:
        with _SWR_LOCK: _BG_REFRESH_KEYS.discard(cache_key)


def _schedule_bg_refresh(cache_key: tuple[Any, ...], build_fn: Callable[..., dict[str, Any]], build_kwargs: dict[str, Any], expected_gen: int) -> None:
    with _SWR_LOCK:
        if cache_key in _BG_REFRESH_KEYS or _SWR_CACHE_GEN != expected_gen: return
        _BG_REFRESH_KEYS.add(cache_key)
    try:
        task = asyncio.get_running_loop().create_task(_run_bg_refresh(cache_key, build_fn, build_kwargs, expected_gen))
        with _SWR_LOCK: _BG_TASKS.add(task)
        task.add_done_callback(_discard_bg_task)
    except Exception:
        with _SWR_LOCK: _BG_REFRESH_KEYS.discard(cache_key)


def _bkt_expired(bkt: Any, cutoff: float, *, skip_sb: bool = False) -> bool:
    if not isinstance(bkt, dict) or bkt.get("standby") or (skip_sb and bkt.get("cycle_state") == "STANDBY") or bkt.get("state") == "Idle":
        return False
    rt_raw = bkt.get("reset_epoch")
    rt = rt_raw if isinstance(rt_raw, (int, float)) and not isinstance(rt_raw, bool) and math.isfinite(float(rt_raw)) else ls_quota_probe.parse_utc_epoch(bkt.get("reset_time"))
    return rt is not None and float(rt) <= cutoff


def _bundle_has_expired_reset(bundle: dict[str, Any], now_ep: float) -> bool:
    cutoff = now_ep - 60.0
    qp = bundle.get("quota_and_pools") if isinstance(bundle, dict) else {}
    pools = qp.get("pools") if isinstance(qp, dict) and isinstance(qp.get("pools"), dict) else {}
    ps_bkts = (qp.get("pacer_summary") or {}).get("buckets") if isinstance(qp, dict) and isinstance(qp.get("pacer_summary"), dict) else {}
    ab = bundle.get("gemini_api_budget") if isinstance(bundle, dict) and isinstance(bundle.get("gemini_api_budget"), dict) else {}
    ab_wins, latch = ab.get("windows"), ab.get("spend_cap_latch")
    return (
        any(_bkt_expired((pools.get(pk) or {}).get(bk), cutoff) for pk in ("google", "claude") if isinstance(pools.get(pk), dict) for bk in ("bucket_5h", "bucket_weekly"))
        or (isinstance(ps_bkts, dict) and any(_bkt_expired(b, cutoff, skip_sb=True) for b in ps_bkts.values()))
        or (isinstance(ab_wins, dict) and any(_bkt_expired(w, cutoff) for w in ab_wins.values()))
        or (isinstance(latch, dict) and bool(latch.get("active")) and _bkt_expired(latch, now_ep))
    )

_WARM_BASE_TUPLES = (("current_month", "week", "rolling", 0), ("current_month", "month", "to_date", 0), ("current_month", "quarter", "to_date", 0), ("current_month", "quarter", "rolling", 0), ("current_month", "year", "to_date", 0))


def _refresh_entry_pair(cache_key: tuple[Any, ...], entry: dict[str, Any], *, bg_dir: Path, data_dir: Path, config_dir: Path | None, cur_quota_sig: tuple[Any, ...], expected_gen: int) -> tuple[dict[str, Any], bytes]:
    overlaid = overlay_live_quota_on_bundle(entry["bundle"], bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir)
    new_bytes = _serialize_bundle(overlaid)
    with _SWR_LOCK:
        if _SWR_CACHE_GEN == expected_gen and _SWR_CACHE.get(cache_key) is entry:
            entry.update({"bundle": overlaid, "json_bytes": new_bytes, "quota_sig": cur_quota_sig, "stage_bytes": {}})
    return overlaid, new_bytes


def _refresh_cached_entry_quota(cache_key: tuple[Any, ...], entry: dict[str, Any], *, bg_dir: Path, data_dir: Path, config_dir: Path | None, cur_quota_sig: tuple[Any, ...], expected_gen: int) -> bytes:
    return _refresh_entry_pair(cache_key, entry, bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir, cur_quota_sig=cur_quota_sig, expected_gen=expected_gen)[1]


def _lookup_swr_entry(
    cache_key: tuple[Any, ...], *, build_fn: Callable[..., dict[str, Any]], build_kwargs: dict[str, Any],
    stats_ttl: float, bypass_cache: bool, is_unpatched_build_fn: bool, bg_dir: Path, data_dir: Path, config_dir: Path | None,
    subkey: tuple[str, str, str, str] | None = None,
) -> tuple[dict[str, Any] | None, bytes | None, bool]:
    cur_quota_sig, hit_entry, is_fresh = get_quota_signature(bg_dir, data_dir), None, False
    with _SWR_LOCK:
        gen_before, has_warm = _SWR_CACHE_GEN, False
        if (entry := _SWR_CACHE.get(cache_key)) is not None:
            age = time.monotonic() - float(entry["built_mono"])
            is_fresh = age < stats_ttl
            if (has_warm := is_fresh or (stats_ttl > 0.0 and age < _SWR_STALE_MAX_AGE_S and is_unpatched_build_fn)) and not bypass_cache:
                _SWR_CACHE.pop(cache_key, None); _SWR_CACHE[cache_key] = entry; hit_entry = entry
    if hit_entry is None: return None, None, has_warm
    if cur_quota_sig == hit_entry["quota_sig"] and not _bundle_has_expired_reset(hit_entry["bundle"], time.time()):
        if subkey is not None:
            with _SWR_LOCK: hit_stage = hit_entry.setdefault("stage_bytes", {}).get(subkey) if hit_entry.get("quota_sig") == cur_quota_sig else None
            out_bundle, out_bytes = hit_entry["bundle"], hit_stage
        else: out_bundle, out_bytes = hit_entry["bundle"], hit_entry["json_bytes"]
    else:
        out_bundle, full_bytes = _refresh_entry_pair(cache_key, hit_entry, bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir, cur_quota_sig=cur_quota_sig, expected_gen=gen_before)
        out_bytes = None if subkey is not None else full_bytes
    if not is_fresh: _schedule_bg_refresh(cache_key, build_fn, build_kwargs, gen_before)
    return out_bundle, out_bytes, has_warm


async def get_or_serve_stats_bytes(
    cache_key: tuple[Any, ...], *, build_fn: Callable[..., dict[str, Any]], build_kwargs: dict[str, Any],
    stats_ttl: float = 20.0, bypass_cache: bool = False, is_unpatched_build_fn: bool = True,
) -> bytes:
    """Serve stats JSON bytes using fresh cache, <2ms live quota overlay, SWR background refresh, and single-flight coalescing."""
    bg_dir, data_dir = Path(build_kwargs["bg_dir"]), Path(build_kwargs["data_dir"])
    config_dir = Path(build_kwargs["config_dir"]) if build_kwargs.get("config_dir") is not None else None
    _, hit_bytes, has_warm = _lookup_swr_entry(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn, bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir)
    if hit_bytes is not None: return hit_bytes
    with _SWR_LOCK: gen_before = _SWR_CACHE_GEN
    loop, flight_key, is_owner = asyncio.get_running_loop(), (cache_key, bool(bypass_cache and has_warm)), False
    with _IN_FLIGHT_LOCK:
        loop_flights = _LOOP_IN_FLIGHT.setdefault(loop, {})
        if (fut := loop_flights.get(flight_key)) is None or fut.done():
            fut = loop.create_future(); loop_flights[flight_key] = fut; is_owner = True
    if not is_owner:
        try: return await asyncio.shield(fut)
        except _OwnerCancelledRetry: return await get_or_serve_stats_bytes(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn)
    try:
        bundle = await anyio.to_thread.run_sync(functools.partial(build_fn, **build_kwargs))
        json_b = _serialize_bundle(bundle)
        _swr_cache_put(cache_key, bundle, json_b, get_quota_signature(bg_dir, data_dir), time.monotonic(), gen_before)
        if not fut.done(): fut.set_result(json_b)
        return json_b
    except BaseException as exc:
        if not fut.done(): fut.set_exception(_OwnerCancelledRetry() if isinstance(exc, asyncio.CancelledError) else exc); fut.exception()
        raise
    finally:
        with _IN_FLIGHT_LOCK:
            if (cur_map := _LOOP_IN_FLIGHT.get(loop)) is not None and cur_map.get(flight_key) is fut: cur_map.pop(flight_key, None)


async def get_or_serve_stats_bundle(
    cache_key: tuple[Any, ...], *, build_fn: Any, build_kwargs: dict[str, Any],
    stats_ttl: float = 20.0, bypass_cache: bool = False, is_unpatched_build_fn: bool = True,
) -> dict[str, Any]:
    """Serve cached stats bundle dict (read-only unless copied) via SWR/single-flight without json.loads on RAM hits."""
    bg_dir, data_dir = Path(build_kwargs["bg_dir"]), Path(build_kwargs["data_dir"])
    config_dir = Path(build_kwargs["config_dir"]) if build_kwargs.get("config_dir") is not None else None
    hit_bundle, _, _ = _lookup_swr_entry(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn, bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir)
    if hit_bundle is not None: return hit_bundle
    raw_bytes = await get_or_serve_stats_bytes(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn)
    with _SWR_LOCK:
        if (entry := _SWR_CACHE.get(cache_key)) is not None: return entry["bundle"]
    return json.loads(raw_bytes.decode("utf-8"))


def _stage_subkey(stage: str, slice_name: str, cohort: str, requested_res: str) -> tuple[str, str, str, str]:
    stg, slc = str(stage or "").strip().lower(), str(slice_name or "").strip().lower()
    coh = str(cohort or "models").strip().lower() or "models"
    req_raw = str(requested_res or "").strip()
    req_res = normalize_scatter_res(req_raw) or req_raw
    if stg == "core": return ("core", "", "", req_res)
    if slc == "wire" or stg == "wire": return (stg, "wire", "", "")
    return (stg, slc, coh, req_res)


def _store_stage_bytes(cache_key: tuple[Any, ...], subkey: tuple[str, str, str, str], stage_b: bytes, built_mono: float, q_sig: tuple[Any, ...], expected_gen: int) -> None:
    with _SWR_LOCK:
        if _SWR_CACHE_GEN != expected_gen or (ent := _SWR_CACHE.get(cache_key)) is None: return
        if float(ent["built_mono"]) != built_mono or ent["quota_sig"] != q_sig: return
        sb = ent.setdefault("stage_bytes", {})
        if subkey not in sb and len(sb) >= 12: sb.pop(next(iter(sb)))
        sb[subkey] = stage_b


async def get_or_serve_stage_bytes(
    cache_key: tuple[Any, ...], *, build_fn: Callable[..., dict[str, Any]], build_kwargs: dict[str, Any],
    stage: str, slice_name: str = "", cohort: str = "models", requested_res: str = "",
    stats_ttl: float = 20.0, bypass_cache: bool = False, is_unpatched_build_fn: bool = True,
) -> bytes:
    """Serve pre-serialized core/slice JSON bytes from per-entry SWR cache or off-loop serialization."""
    bg_dir, data_dir = Path(build_kwargs["bg_dir"]), Path(build_kwargs["data_dir"])
    config_dir = Path(build_kwargs["config_dir"]) if build_kwargs.get("config_dir") is not None else None
    subkey = _stage_subkey(stage, slice_name, cohort, requested_res)
    hit_bundle, hit_stage, _ = _lookup_swr_entry(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn, bg_dir=bg_dir, data_dir=data_dir, config_dir=config_dir, subkey=subkey)
    if hit_stage is not None: return hit_stage
    if hit_bundle is None:
        hit_bundle = await get_or_serve_stats_bundle(cache_key, build_fn=build_fn, build_kwargs=build_kwargs, stats_ttl=stats_ttl, bypass_cache=bypass_cache, is_unpatched_build_fn=is_unpatched_build_fn)
    with _SWR_LOCK:
        gen_now, ent = _SWR_CACHE_GEN, _SWR_CACHE.get(cache_key)
        if ent is not None and not bypass_cache and (cached_b := ent.get("stage_bytes", {}).get(subkey)) is not None:
            if ent.get("quota_sig") == get_quota_signature(bg_dir, data_dir): return cached_b
        cache_tag = (cache_key, float(ent["built_mono"]), ent["quota_sig"]) if ent is not None else None
    stage_b = await anyio.to_thread.run_sync(functools.partial(stats_slices.serialize_stage_payload, hit_bundle, stage=stage, slice_name=slice_name, cohort=cohort, requested_res=requested_res, cache_tag=cache_tag))
    if cache_tag is not None and get_quota_signature(bg_dir, data_dir) == cache_tag[2]:
        _store_stage_bytes(cache_key, subkey, stage_b, cache_tag[1], cache_tag[2], gen_now)
    return stage_b


def get_cached_bundle_fast(
    cache_key: tuple[Any, ...], *, max_age_s: float = _SWR_STALE_MAX_AGE_S,
    bg_dir: Path | None = None, data_dir: Path | None = None, config_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Return read-only cached bundle for exact cache_key with live quota overlay if needed."""
    now_mono = time.monotonic()
    with _SWR_LOCK:
        gen_before = _SWR_CACHE_GEN
        if (entry := _SWR_CACHE.get(cache_key)) is None or (now_mono - float(entry["built_mono"])) >= max_age_s: return None
        _SWR_CACHE.pop(cache_key, None); _SWR_CACHE[cache_key] = entry; bundle, cached_sig = entry["bundle"], entry["quota_sig"]
    eff_data = Path(data_dir) if data_dir is not None else (Path(cache_key[8]) if len(cache_key) >= 13 else None)
    eff_bg = Path(bg_dir) if bg_dir is not None else (Path(cache_key[12]) if len(cache_key) >= 13 else None)
    eff_cfg = Path(config_dir) if config_dir is not None else (Path(cache_key[11]) if len(cache_key) >= 12 and cache_key[11] else None)
    if eff_bg is not None and eff_data is not None:
        cur_sig = get_quota_signature(eff_bg, eff_data)
        if cur_sig != cached_sig or _bundle_has_expired_reset(bundle, time.time()):
            bundle, _ = _refresh_entry_pair(cache_key, entry, bg_dir=eff_bg, data_dir=eff_data, config_dir=eff_cfg, cur_quota_sig=cur_sig, expected_gen=gen_before)
    return bundle


def get_cached_default_bundle(
    data_dir: Path, bg_dir: Path, *, max_age_s: float = _SWR_STALE_MAX_AGE_S,
    brain_dir: Path | None = None, db_file: Path | None = None, config_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Return freshest cached default (month, to_date, offset=0) bundle from SWR cache with live quota overlay if needed."""
    data_res, bg_res, now_mono = _resolve_path_str(data_dir), _resolve_path_str(bg_dir), time.monotonic()
    brain_res, db_res, cfg_res = (_resolve_path_str(brain_dir) if brain_dir is not None else None), (_resolve_path_str(db_file) if db_file is not None else None), (_resolve_path_str(config_dir) if config_dir is not None else None)
    best, best_mono = None, -1.0
    with _SWR_LOCK:
        for k, entry in _SWR_CACHE.items():
            if (len(k) >= 13 and k[8] == data_res and k[12] == bg_res and (brain_res is None or k[9] == brain_res) and (db_res is None or k[10] == db_res) and (cfg_res is None or k[11] == cfg_res) and k[0] in ("current_month", "month") and k[1] in ("", "month") and k[2] in ("", "to_date") and k[3] == 0 and k[4] == "" and k[5] == "" and (len(k) < 16 or k[15] == "") and (now_mono - float(entry["built_mono"])) < max_age_s and float(entry["built_mono"]) > best_mono):
                best, best_mono = entry, float(entry["built_mono"])
        if best is None: return None
        best_bundle, best_sig = best["bundle"], best["quota_sig"]
    cfg_path = Path(config_dir) if config_dir is not None else None
    out = best_bundle if (get_quota_signature(bg_dir, data_dir) == best_sig and not _bundle_has_expired_reset(best_bundle, time.time())) else overlay_live_quota_on_bundle(best_bundle, bg_dir=Path(bg_dir), data_dir=Path(data_dir), config_dir=cfg_path)
    return copy.deepcopy(out)


def _run_45s_warm_cycle(data_dir: Path, brain_dir: Path, db_file: Path, config_dir: Path, bg_dir: Path, stop_event: threading.Event) -> None:
    from agy_nexus import fleet_index
    for period_v, tf_v, hm_v, off_v in _WARM_BASE_TUPLES:
        if stop_event.is_set(): return
        try:
            with _SWR_LOCK: gen_before = _SWR_CACHE_GEN
            bundle = fleet_index.get_or_slice_stats_bundle(brain_dir=brain_dir, db_file=db_file, config_dir=config_dir, bg_dir=bg_dir, data_dir=data_dir, period=period_v, timeframe=tf_v, horizon_mode=hm_v, offset=off_v, include_ascii=False, compact_sessions=True, persist_async=True, allow_stale_sidecars=True, resolution="")
            ck = build_stats_cache_key(period_v, tf_v, hm_v, off_v, "", "", False, True, data_dir=data_dir, brain_dir=brain_dir, db_file=db_file, config_dir=config_dir, bg_dir=bg_dir, resolution="")
            q_sig, built_m = get_quota_signature(bg_dir, data_dir), time.monotonic()
            _swr_cache_put(ck, bundle, _serialize_bundle(bundle), q_sig, built_m, gen_before)
            if stop_event.is_set(): return
            core_b = stats_slices.serialize_stage_payload(bundle, stage="core", cache_tag=(ck, built_m, q_sig))
            _store_stage_bytes(ck, ("core", "", "", ""), core_b, built_m, q_sig, gen_before)
        except Exception: pass
    try: fleet_index.flush_pending_persists(bg_dir, timeout=5.0)
    except Exception: pass


def _run_300s_sidecar_cycle(data_dir: Path, bg_dir: Path, stop_event: threading.Event) -> None:
    from agy_nexus import catalog_sync, code_health, project_stats, pulse_sync, wire_schemas
    for fn in (lambda: code_health.get_code_health_summary_cached(force_refresh=True, bg_dir=bg_dir), lambda: wire_schemas.refresh_workspace_mcp_cache(data_dir=data_dir, bg_dir=bg_dir), lambda: catalog_sync.detect_local_catalog_edits()):
        if stop_event.is_set(): return
        try: fn()
        except Exception: pass
    if not stop_event.is_set() and not os.environ.get("PYTEST_CURRENT_TEST"):
        try: pulse_sync.run_pulse_sync_cycle(data_dir=data_dir, bg_dir=bg_dir)
        except Exception: pass
    if stop_event.is_set(): return
    try: warm_b = get_cached_default_bundle(data_dir, bg_dir)
    except Exception: warm_b = None
    if not isinstance(warm_b, dict): return
    seen_wps: set[str] = set()
    for proj in (warm_b.get("project_hierarchy") or {}).get("top_projects") or []:
        if stop_event.is_set(): return
        if not isinstance(proj, dict) or not (wp := str(proj.get("workspace_path") or "").strip()) or wp in seen_wps: continue
        seen_wps.add(wp)
        try: project_stats.scan_project_code_health(wp, force_refresh=True)
        except Exception: pass
        if len(seen_wps) >= 12: break


def _swr_bg_worker(stop_event: threading.Event, data_dir: Path | None, brain_dir: Path | None, db_file: Path | None, config_dir: Path | None, bg_dir: Path | None) -> None:
    if stop_event.wait(1.0): return
    next_45s, next_300s = 0.0, 0.0
    while not stop_event.is_set():
        now = time.monotonic()
        eff_data, eff_brain = (Path(data_dir) if data_dir is not None else Path(cfg.AGY_DATA_DIR)), (Path(brain_dir) if brain_dir is not None else Path(cfg.AGY_BRAIN_DIR))
        eff_db, eff_cfg, eff_bg = (Path(db_file) if db_file is not None else Path(cfg.AGY_DB_FILE)), (Path(config_dir) if config_dir is not None else Path(cfg.AGY_CONFIG_DIR)), (Path(bg_dir) if bg_dir is not None else Path(cfg.AGY_BG_DIR))
        if now >= next_45s: _run_45s_warm_cycle(eff_data, eff_brain, eff_db, eff_cfg, eff_bg, stop_event); next_45s = time.monotonic() + 45.0
        if now >= next_300s and not stop_event.is_set(): _run_300s_sidecar_cycle(eff_data, eff_bg, stop_event); next_300s = time.monotonic() + 300.0
        stop_event.wait(min(5.0, max(0.1, min(next_45s, next_300s) - time.monotonic())))


def start_swr_background_loops(*, data_dir: Path | None = None, brain_dir: Path | None = None, db_file: Path | None = None, config_dir: Path | None = None, bg_dir: Path | None = None) -> bool:
    """Start daemon SWR background refresher (1s startup delay, 45s ledger/bundle warm, 300s sidecar refresh)."""
    global _BG_STOP_EVENT, _BG_THREAD
    with _BG_LOOP_LOCK:
        if _BG_THREAD is not None and _BG_THREAD.is_alive(): return False
        stop_ev = threading.Event()
        worker = threading.Thread(target=_swr_bg_worker, args=(stop_ev, data_dir, brain_dir, db_file, config_dir, bg_dir), name="agy-stats-swr-bg", daemon=True)
        _BG_STOP_EVENT, _BG_THREAD = stop_ev, worker; worker.start(); return True


def stop_swr_background_loops(timeout: float = 1.0) -> None:
    """Signal SWR background worker to stop and wait up to 1.0s so lifespans never hang."""
    global _BG_STOP_EVENT, _BG_THREAD, _SWR_CACHE_GEN
    with _BG_LOOP_LOCK: stop_ev, worker = _BG_STOP_EVENT, _BG_THREAD; _BG_STOP_EVENT, _BG_THREAD = None, None
    if stop_ev is not None: stop_ev.set()
    with _SWR_LOCK: tasks = list(_BG_TASKS); _BG_REFRESH_KEYS.clear(); _SWR_CACHE_GEN += 1
    for task in tasks:
        if not task.done():
            try: task.get_loop().call_soon_threadsafe(task.cancel)
            except RuntimeError: pass
    if worker is not None and worker.is_alive(): worker.join(timeout=min(1.0, max(0.05, float(timeout))))
