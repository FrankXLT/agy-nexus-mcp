#!/usr/bin/env python3
"""agy_nexus.quota_burndown — Bounded Live Quota Burndown History Rings & Dual-Caret Tracking."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import math
import re
import time
from typing import Any

from agy_nexus.model_pricing import classify_model_key, get_model_specs_map

MAX_HISTORY_POINTS = 72
WINDOW_SECONDS: dict[str, int] = {"5h": 18000, "7d": 604800}
PALETTE_CONTRACT: dict[str, list[str]] = {"google": ["cobalt", "amethyst", "cerulean", "viridian"], "claude": ["vermilion", "gold", "crimson"]}
_POOL_CAPS: dict[str, int] = {"google": 4, "claude": 3}
_POOL_LABELS: dict[tuple[str, str], str] = {("google", "5h"): "Gemini 5h", ("google", "7d"): "Gemini 7d", ("claude", "5h"): "Partner 5h", ("claude", "7d"): "Partner 7d"}


def _sf(val: Any, default: float | None = None) -> float | None:
    if isinstance(val, bool) or val is None:
        return default
    try:
        return num if math.isfinite(num := float(val)) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _clamp_pct(val: float) -> float: return round(max(0.0, min(100.0, val)), 2)


def _parse_utc_epoch(raw: Any) -> float | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw) if math.isfinite(float(raw)) else None
    if not (text := str(raw or "").strip()):
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
    except Exception:
        return None


def _iso_utc(epoch: float) -> str: return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _slugify(raw: str) -> str: return re.sub(r"[^a-z0-9_+.-]+", "_", raw.strip().lower()).strip("_") or "group"


def _norm_window(raw: Any) -> str: return "7d" if any(t in str(raw or "5h").strip().lower() for t in ("week", "7d", "wk")) else "5h"


def _classify_cfg_window(cfg: dict[str, Any], rt_ep: float | None, obs_ep: float) -> str:
    if rt_ep is not None and (rt_ep - obs_ep) > 21600.0:
        return "7d"
    raw = str(cfg.get("window") or cfg.get("bucket_window") or "").strip().lower()
    if any(t in raw for t in ("week", "7d", "wk")) or (_sf(cfg.get("window_seconds"), 0.0) or 0.0) > 21600.0:
        return "7d"
    return "5h"


def _matches_parent_pool(rem: float, rt_ep: float | None, pool_obs: dict[str, Any] | None) -> bool:
    if pool_obs is None or abs(rem - pool_obs["remaining_pct"]) > 0.6:
        return False
    p_rt = pool_obs.get("reset_epoch")
    return (rt_ep is None and p_rt is None) or (rt_ep is not None and p_rt is not None and abs(rt_ep - p_rt) <= 180.0)


def _norm_pool(raw_pool: Any, label: str = "", model_key: str = "") -> str:
    low = str(raw_pool or "").strip().lower()
    if low in ("google", "gemini"): return "google"
    if low in ("claude", "partner", "anthropic", "gpt_oss", "openai"): return "claude"
    hint = f"{model_key} {label}".lower()
    if any(t in hint for t in ("claude", "sonnet", "opus", "gpt", "partner", "3p")): return "claude"
    if any(t in hint for t in ("gemini", "carbon", "neon", "argon", "hydrogen", "flash")): return "google"
    if model_key or label:
        mk = classify_model_key(model_key or label, label)
        return "google" if str((get_model_specs_map().get(mk) or {}).get("pool_key") or "google").lower() == "google" else "claude"
    return "google"


def _extract_rem_pct(obj: dict[str, Any]) -> float | None:
    if (rem := _sf(obj.get("remaining_pct"))) is not None: return _clamp_pct(rem)
    if (used := _sf(obj.get("used_pct"))) is not None: return _clamp_pct(100.0 - used)
    qi = obj.get("quotaInfo") if isinstance(obj.get("quotaInfo"), dict) else {}
    for src in (obj.get("remaining_fraction"), obj.get("remainingFraction"), qi.get("remainingFraction")):
        if (rf := _sf(src)) is not None: return _clamp_pct(rf * 100.0)
    return None


def _extract_reset(obj: dict[str, Any]) -> tuple[str | None, float | None]:
    if obj.get("has_active_reset") is False: return None, None
    qi = obj.get("quotaInfo") if isinstance(obj.get("quotaInfo"), dict) else {}
    rt_raw = str(obj.get("reset_time") or obj.get("resetTime") or qi.get("resetTime") or "").strip() or None
    rt_ep = _parse_utc_epoch(rt_raw) if rt_raw else _sf(obj.get("reset_epoch"))
    if rt_raw and rt_ep is None: return None, None
    return (_iso_utc(rt_ep) if (not rt_raw and rt_ep is not None) else rt_raw), rt_ep


def _compute_elapsed_pct(window: str, reset_ep: float | None, obs_ep: float, fallback: Any = 0.0) -> float:
    win_sec = float(WINDOW_SECONDS.get(window, 18000))
    return _clamp_pct((1.0 - max(0.0, min(win_sec, reset_ep - obs_ep)) / win_sec) * 100.0) if reset_ep is not None else _clamp_pct(_sf(fallback, 0.0) or 0.0)


def _resolve_obs_epoch(snapshot: dict[str, Any]) -> float:
    lq = snapshot.get("live_quota") if isinstance(snapshot.get("live_quota"), dict) else {}
    vals = [snapshot.get("last_live_epoch"), snapshot.get("captured_epoch"), lq.get("captured_at"), snapshot.get("last_live_at"), snapshot.get("captured_at"), snapshot.get("checked_epoch"), snapshot.get("checked_at")]
    return next((ep for v in vals if (ep := _parse_utc_epoch(v)) is not None), time.time())


def _sig_for(rem_pct: float, reset_ep: float | None) -> tuple[float, int | str]:
    return (round(rem_pct, 2), int(round(reset_ep / 60.0)) if reset_ep is not None else "")


def _clean_points(raw_pts: Any) -> list[dict[str, Any]]:
    return [
        {"ts": _iso_utc(ep), "elapsed_pct": _clamp_pct(el), "remaining_pct": _clamp_pct(rem)}
        for pt in (raw_pts if isinstance(raw_pts, list) else [])
        if isinstance(pt, dict) and None not in (ep := _parse_utc_epoch(pt.get("ts")), rem := _sf(pt.get("remaining_pct")), el := _sf(pt.get("elapsed_pct")))
    ][-MAX_HISTORY_POINTS:]


def _resolve_pool_container(snapshot: dict[str, Any], pool: str) -> dict[str, Any]:
    pools = snapshot.get("pools") if isinstance(snapshot.get("pools"), dict) else {}
    p_obj = pools.get(pool) or (pools.get("partner") if pool == "claude" else None) or snapshot.get(pool)
    return p_obj if isinstance(p_obj, dict) else {}


def _extract_config_items(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    items = [x for k in ("client_model_configs", "configs", "models") if isinstance(snapshot.get(k), list) for x in snapshot[k] if isinstance(x, dict)]
    for pool in ("google", "claude"):
        p_obj = _resolve_pool_container(snapshot, pool)
        for key in ("models", "configs"):
            if isinstance(p_obj.get(key), list):
                items.extend({**x, "pool_key": x.get("pool_key") or pool} for x in p_obj[key] if isinstance(x, dict))
    return items


def _extract_snapshot_observations(snapshot: dict[str, Any], obs_ep: float) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    obs: dict[str, dict[str, Any]] = {}
    prior_buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for pool in ("google", "claude"):
        p_obj = _resolve_pool_container(snapshot, pool)
        for win, b_keys in (("5h", ("bucket_5h",)), ("7d", ("bucket_weekly", "bucket_7d"))):
            bk = next((p_obj[k] for k in b_keys if isinstance(p_obj.get(k), dict)), None)
            if bk is None: continue
            prior_buckets[(pool, win)] = bk
            if (rem := _extract_rem_pct(bk)) is None: continue
            rt_raw, rt_ep = _extract_reset(bk)
            has_act = bool(bk.get("has_active_reset")) if isinstance(bk.get("has_active_reset"), bool) else (rt_ep is not None)
            sid, sig = f"{pool}_{win}", _sig_for(rem, rt_ep)
            obs[sid] = {
                "id": sid, "label": _POOL_LABELS[(pool, win)], "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win],
                "reset_time": rt_raw, "reset_epoch": rt_ep, "has_active_reset": has_act, "elapsed_pct": _compute_elapsed_pct(win, rt_ep, obs_ep, bk.get("elapsed_pct")),
                "remaining_pct": rem, "signature": sig, "is_pool": True, "matches_pool": False,
            }

    grouped: dict[tuple[str, str, tuple[float, int | str]], list[tuple[str, str, float, str | None, float | None, bool, float]]] = {}
    for cfg in _extract_config_items(snapshot):
        if (rem := _extract_rem_pct(cfg)) is None: continue
        moa = cfg.get("modelOrAlias") if isinstance(cfg.get("modelOrAlias"), dict) else {}
        lbl = str(cfg.get("label") or cfg.get("short_label") or cfg.get("model_key") or moa.get("model") or "").strip()[:64]
        raw_mk = str(cfg.get("model_key") or cfg.get("key") or cfg.get("bucket_id") or cfg.get("id") or lbl or moa.get("model") or "").strip()
        if not raw_mk: continue
        pool, (rt_raw, rt_ep) = _norm_pool(cfg.get("pool_key") or cfg.get("pool"), lbl, raw_mk), _extract_reset(cfg)
        has_act = bool(cfg.get("has_active_reset")) if isinstance(cfg.get("has_active_reset"), bool) else (rt_ep is not None)
        win, sig = _classify_cfg_window(cfg, rt_ep, obs_ep), _sig_for(rem, rt_ep)
        grouped.setdefault((pool, win, sig), []).append((_slugify(raw_mk), lbl or raw_mk, rem, rt_raw, rt_ep, has_act, _compute_elapsed_pct(win, rt_ep, obs_ep, cfg.get("elapsed_pct"))))

    for (pool, win, sig), members in grouped.items():
        uniq = {slug: lbl for slug, lbl, *_ in sorted(members, key=lambda m: m[0])}
        slugs = list(uniq.keys())
        sid = f"{pool}_{win}_{'+'.join(slugs[:2])}{f'+{len(slugs) - 2}' if len(slugs) > 2 else ''}"
        _, _, rem, rt_raw, rt_ep, has_act, el = members[0]
        obs[sid] = {
            "id": sid, "label": uniq[slugs[0]] if len(slugs) == 1 else f"{uniq[slugs[0]]} (+{len(slugs) - 1})",
            "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win], "reset_time": rt_raw, "reset_epoch": rt_ep,
            "has_active_reset": has_act, "elapsed_pct": el, "remaining_pct": rem, "signature": sig,
            "is_pool": False, "matches_pool": _matches_parent_pool(rem, rt_ep, obs.get(f"{pool}_{win}")),
        }
    return obs, prior_buckets


def _update_series_ring(
    prior_entry: dict[str, Any] | None, obs: dict[str, Any], obs_ep: float, obs_iso: str, prior_bucket: dict[str, Any] | None,
) -> dict[str, Any]:
    pe = prior_entry if isinstance(prior_entry, dict) else {}
    pb = prior_bucket if isinstance(prior_bucket, dict) else {}
    points = _clean_points(pe.get("points"))

    prior_latest = _sf(pe.get("remaining_pct"))
    if prior_latest is None:
        prior_latest = points[-1]["remaining_pct"] if points else _extract_rem_pct(pb)
    prior_anchor = _sf(pe.get("_anchor_rem")) if _sf(pe.get("_anchor_rem")) is not None else prior_latest
    prior_last_ts_ep = _parse_utc_epoch(points[-1].get("ts")) if points else None
    prior_anchor_ep = r_ep if (r_ep := _sf(pe.get("_anchor_ep"))) is not None else (prior_last_ts_ep if prior_last_ts_ep is not None else obs_ep)
    prior_prev = _sf(pe.get("previous_remaining_pct")) if _sf(pe.get("previous_remaining_pct")) is not None else _sf(pb.get("previous_remaining_pct"))
    prior_rt_ep = _parse_utc_epoch(pe.get("reset_time")) if pe else (_extract_reset(pb)[1] if pb else None)

    curr_rem, curr_el, curr_rt_ep = obs["remaining_pct"], obs["elapsed_pct"], obs["reset_epoch"]
    has_act = bool(obs.get("has_active_reset")) if isinstance(obs.get("has_active_reset"), bool) else (curr_rt_ep is not None)
    standby = bool(curr_rem >= 99.9 and not has_act)
    rt_shifted = prior_rt_ep is not None and curr_rt_ep is not None and abs(curr_rt_ep - prior_rt_ep) > 900.0
    rem_jumped = prior_latest is not None and (curr_rem - prior_latest) > 2.0
    back_standby = prior_rt_ep is not None and curr_rt_ep is None and prior_latest is not None and prior_latest < 99.5 and curr_rem >= 99.9
    new_pt = {"ts": obs_iso, "elapsed_pct": curr_el, "remaining_pct": curr_rem}

    if rt_shifted or rem_jumped or back_standby:
        points, prev_rem, anchor_rem, anchor_ep = [new_pt], None, curr_rem, obs_ep
    else:
        delta_rem = abs(curr_rem - prior_anchor) if prior_anchor is not None else 0.0
        anchor_age = (obs_ep - prior_anchor_ep) if prior_anchor_ep is not None else 0.0
        if prior_anchor is not None and (delta_rem >= 1.0 or (prior_anchor_ep is not None and anchor_age >= 3600.0 and delta_rem >= 0.1)):
            prev_rem, anchor_rem, anchor_ep = round(prior_anchor, 2), curr_rem, obs_ep
        else:
            prev_rem = round(prior_prev, 2) if prior_prev is not None else None
            anchor_rem, anchor_ep = (prior_anchor if prior_anchor is not None else curr_rem), prior_anchor_ep
        if not points:
            points = [new_pt]
        else:
            last, last_ep = points[-1], _parse_utc_epoch(points[-1].get("ts"))
            age_sec = (obs_ep - last_ep) if last_ep is not None else 999999.0
            if abs(curr_rem - last["remaining_pct"]) >= 0.25 or abs(curr_el - last["elapsed_pct"]) >= 1.0 or age_sec >= (300.0 if obs["window"] == "5h" else 600.0):
                points = (points + [new_pt])[-MAX_HISTORY_POINTS:]

    return {
        "id": obs["id"], "label": obs["label"], "pool": obs["pool"], "window": obs["window"],
        "window_seconds": WINDOW_SECONDS.get(obs["window"], 18000), "hue_key": str(pe.get("hue_key") or ""),
        "reset_time": obs["reset_time"], "elapsed_pct": curr_el, "remaining_pct": curr_rem,
        "previous_remaining_pct": prev_rem, "_anchor_rem": anchor_rem, "_anchor_ep": round(anchor_ep, 3),
        "early_refill": bool(rem_jumped and not back_standby), "standby": standby,
        "cycle_state": "STANDBY" if standby else ("COLD_START" if len(points) < 2 else "ACTIVE"),
        "sample_count": len(points), "points": points,
    }


def _assign_window_hues(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_pw: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in entries:
        by_pw.setdefault((item["pool"], item["window"]), []).append(item)
    selected: list[dict[str, Any]] = []
    for (pool, win), items in by_pw.items():
        palette, pool_id = PALETTE_CONTRACT.get(pool, PALETTE_CONTRACT["google"]), f"{pool}_{win}"
        pool_items = [x for x in items if x["id"] == pool_id]
        extra_items = sorted([x for x in items if x["id"] != pool_id], key=lambda x: (-len(x.get("points") or []), x["id"]))
        ordered = (pool_items + extra_items)[: _POOL_CAPS.get(pool, len(palette))]
        used = {palette[0]} if pool_items else set()
        for item in ordered:
            if item["id"] == pool_id:
                item["hue_key"] = palette[0]
            else:
                cand = str(item.get("hue_key") or "")
                item["hue_key"] = cand if (cand in palette and cand not in used) else next((h for h in palette if h not in used), palette[-1])
                used.add(item["hue_key"])
        selected.extend(ordered)
    return selected


def _propagate_snapshot_previous_remaining(snap: dict[str, Any], series_map: dict[str, dict[str, Any]]) -> None:
    for container in (snap.get("pools"), snap):
        if not isinstance(container, dict): continue
        for pool in ("google", "claude"):
            if isinstance(p_obj := container.get(pool), dict):
                for win, bk_key in (("5h", "bucket_5h"), ("7d", "bucket_weekly")):
                    if isinstance(bk := p_obj.get(bk_key), dict) and (s_ent := series_map.get(f"{pool}_{win}")) is not None:
                        bk["previous_remaining_pct"] = s_ent.get("previous_remaining_pct")


def _purge_stale_series(series_map: dict[str, dict[str, Any]], snap: dict[str, Any]) -> None:
    obs_ep = _resolve_obs_epoch(snap)
    obs_map, _ = _extract_snapshot_observations(snap, obs_ep)
    suppressed = [o for o in obs_map.values() if not o["is_pool"] and o["matches_pool"]]
    suppressed_ids = {o["id"] for o in suppressed}
    for sid in list(series_map.keys()):
        if sid in ("google_5h", "google_7d", "claude_5h", "claude_7d"): continue
        if not isinstance(ent := series_map.get(sid), dict):
            del series_map[sid]; continue
        pool, win = str(ent.get("pool") or ""), _norm_window(ent.get("window") or "5h")
        rem, rt_ep, pts = _sf(ent.get("remaining_pct")), _parse_utc_epoch(ent.get("reset_time")), _clean_points(ent.get("points"))
        ref_ep = (_parse_utc_epoch(pts[-1].get("ts")) if pts else None) or obs_ep
        misclassified_7d = win == "5h" and rt_ep is not None and ((rt_ep - obs_ep) > 21600.0 or (rt_ep - ref_ep) > 21600.0)
        eff_win = "7d" if (rt_ep is not None and (rt_ep - ref_ep) > 21600.0) else win
        pool_ref = obs_map.get(f"{pool}_{eff_win}") or obs_map.get(f"{pool}_{win}")
        if pool_ref is None and isinstance(pe := series_map.get(f"{pool}_{eff_win}"), dict) and (pr := _sf(pe.get("remaining_pct"))) is not None:
            pool_ref = {"remaining_pct": pr, "reset_epoch": _parse_utc_epoch(pe.get("reset_time"))}
        if misclassified_7d or (rem is not None and _matches_parent_pool(rem, rt_ep, pool_ref)) or sid in suppressed_ids or (rem is not None and any(o["pool"] == pool and _matches_parent_pool(rem, rt_ep, o) for o in suppressed)):
            del series_map[sid]


def update_snapshot_burndown(new_snapshot: dict[str, Any] | None, prior_snapshot: dict[str, Any] | None = None) -> dict[str, Any]:
    """Update bounded burndown history rings and previous_remaining_pct on a live quota snapshot."""
    snap = copy.deepcopy(new_snapshot) if isinstance(new_snapshot, dict) else {}
    prior = prior_snapshot if isinstance(prior_snapshot, dict) else {}
    prior_bd = prior.get("burndown") if isinstance(prior.get("burndown"), dict) else {}
    prior_series = prior_bd.get("series") if isinstance(prior_bd.get("series"), dict) else {}

    if snap.get("ls_alive") is False:
        if prior_bd and "burndown" not in snap:
            snap["burndown"] = copy.deepcopy(prior_bd)
        if isinstance(bd_s := (snap.get("burndown") or {}).get("series"), dict):
            _purge_stale_series(bd_s, snap)
            _propagate_snapshot_previous_remaining(snap, bd_s)
        return snap

    obs_ep = _resolve_obs_epoch(snap)
    obs_iso = _iso_utc(obs_ep)
    obs_map, snap_buckets = _extract_snapshot_observations(snap, obs_ep)
    prior_pools = prior.get("pools") if isinstance(prior.get("pools"), dict) else {}

    updated_list: list[dict[str, Any]] = []
    for sid, obs in obs_map.items():
        if not obs["is_pool"] and obs["matches_pool"]:
            continue
        pe = prior_series.get(sid) if isinstance(prior_series.get(sid), dict) else None
        p_pool = prior_pools.get(obs["pool"]) if isinstance(prior_pools.get(obs["pool"]), dict) else {}
        bk_key = "bucket_5h" if obs["window"] == "5h" else "bucket_weekly"
        pb = p_pool.get(bk_key) if isinstance(p_pool.get(bk_key), dict) else snap_buckets.get((obs["pool"], obs["window"]))
        updated_list.append(_update_series_ring(pe, obs, obs_ep, obs_iso, pb))

    series_map = {item["id"]: item for item in _assign_window_hues(updated_list)}
    snap["burndown"] = {"schema_version": 1, "updated_at": obs_iso, "updated_epoch": round(obs_ep, 3), "series": series_map}
    _propagate_snapshot_previous_remaining(snap, series_map)
    return snap


def _map_calibrator_key(raw_k: str) -> tuple[str, str, str] | None:
    low = str(raw_k or "").strip().lower().replace("-", "_")
    pool = "google" if low.startswith("google") else ("claude" if low.startswith(("partner", "claude")) else "")
    win = "7d" if ("week" in low or "7d" in low) else ("5h" if "5h" in low else "")
    return (f"{pool}_{win}", pool, win) if (pool and win) else None


def _extract_calibrator_window_points(w_doc: dict[str, Any], win: str, target_rt: float | None) -> tuple[list[dict[str, Any]], str | None]:
    win_sec = float(WINDOW_SECONDS[win])
    pts: list[dict[str, Any]] = []
    inferred_rt: str | None = None
    base = w_doc.get("baseline") if isinstance(w_doc.get("baseline"), dict) else None
    if target_rt is None and base:
        target_rt = _extract_reset(base)[1]
    if target_rt is None:
        for list_key in ("observations", "points", "history"):
            seq = w_doc.get(list_key)
            if isinstance(seq, list) and seq and isinstance(seq[-1], dict):
                target_rt = _extract_reset(seq[-1])[1]
                if target_rt is not None:
                    break

    def _same_cycle(rt_ep: float | None, ts_ep: float) -> bool:
        if target_rt is not None and rt_ep is not None:
            return abs(rt_ep - target_rt) <= 120.0
        return (target_rt - win_sec - 120.0) <= ts_ep <= (target_rt + 60.0) if target_rt is not None else True

    def _collect(item: dict[str, Any]) -> bool:
        nonlocal inferred_rt
        ep = _parse_utc_epoch(item.get("ts") or item.get("recorded_epoch"))
        rem = _extract_rem_pct(item)
        rt_raw, rt_ep = _extract_reset(item)
        if ep is None or rem is None or not _same_cycle(rt_ep, ep):
            return False
        inferred_rt = inferred_rt or rt_raw
        el = _sf(item.get("elapsed_pct"))
        pts.append({"ts": _iso_utc(ep), "elapsed_pct": _clamp_pct(el) if el is not None else _compute_elapsed_pct(win, target_rt or rt_ep, ep), "remaining_pct": rem})
        return True

    if base:
        _collect(base)
    has_obs_list = False
    for list_key in ("points", "observations", "history"):
        seq = w_doc.get(list_key)
        if isinstance(seq, list) and seq:
            has_obs_list = True
            for item in seq:
                if isinstance(item, dict):
                    _collect(item)

    samples = [s for s in (w_doc.get("samples") or []) if isinstance(s, dict)]
    sample_collected = any([_collect(s) for s in samples]) if samples else False
    if not sample_collected and not has_obs_list and base and samples and (b_rem := _extract_rem_pct(base)) is not None:
        b_rt = _extract_reset(base)[1]
        if target_rt is None or b_rt is None or abs(b_rt - target_rt) <= 120.0:
            cur_rem = b_rem
            for idx in range(len(samples) - 1, -1, -1):
                s_ep, burn = _parse_utc_epoch(samples[idx].get("ts")), _sf(samples[idx].get("burn_pct"))
                if s_ep is None or burn is None or burn <= 0 or not _same_cycle(None, s_ep):
                    break
                if idx < len(samples) - 1:
                    nxt = _sf(samples[idx + 1].get("burn_pct"))
                    if nxt is None or cur_rem + nxt > 100.05:
                        break
                    cur_rem = _clamp_pct(cur_rem + nxt)
                pts.append({"ts": _iso_utc(s_ep), "elapsed_pct": _compute_elapsed_pct(win, target_rt or b_rt, s_ep), "remaining_pct": cur_rem})
    return pts, inferred_rt


def _merge_sorted_points(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tagged = [(ep, 0, pt) for pt in incoming if (ep := _parse_utc_epoch(pt.get("ts"))) is not None]
    tagged.extend((ep, 1, pt) for pt in existing if (ep := _parse_utc_epoch(pt.get("ts"))) is not None)
    tagged.sort(key=lambda x: (x[0], x[1]))
    deduped: list[tuple[float, dict[str, Any]]] = []
    for ep, src_rank, pt in tagged:
        if deduped and abs(ep - deduped[-1][0]) < 5.0 and abs(pt["remaining_pct"] - deduped[-1][1]["remaining_pct"]) < 0.1:
            if src_rank >= 1:
                deduped[-1] = (ep, pt)
            continue
        deduped.append((ep, pt))
    return [pt for _, pt in deduped[-MAX_HISTORY_POINTS:]]


def merge_burndown_observations(snapshot: dict[str, Any] | None, calibrator_data: dict[str, Any] | None) -> dict[str, Any]:
    """Merge snapshot burndown history rings with same-cycle real observations from calibrator_data."""
    snap = copy.deepcopy(snapshot) if isinstance(snapshot, dict) else {}
    if not isinstance(snap.get("burndown"), dict) or not isinstance((snap.get("burndown") or {}).get("series"), dict):
        snap = update_snapshot_burndown(snap, None)
    bd = snap.setdefault("burndown", {"schema_version": 1, "series": {}})
    series_map = bd["series"] if isinstance(bd.get("series"), dict) else bd.setdefault("series", {})
    _purge_stale_series(series_map, snap)

    if isinstance(calibrator_data, dict):
        qp = calibrator_data.get("quota_projection") if isinstance(calibrator_data.get("quota_projection"), dict) else {}
        windows = calibrator_data.get("windows") if isinstance(calibrator_data.get("windows"), dict) else qp.get("windows")
        for raw_k, w_doc in (windows.items() if isinstance(windows, dict) else ()):
            if not isinstance(w_doc, dict) or not (mapped := _map_calibrator_key(raw_k)):
                continue
            sid, pool, win = mapped
            ent = series_map.get(sid) if isinstance(series_map.get(sid), dict) else None
            if ent is not None and ent.get("reset_time") is None and (_sf(ent.get("remaining_pct"), 100.0) or 0.0) >= 99.9:
                continue
            cal_pts, inferred_rt = _extract_calibrator_window_points(w_doc, win, _parse_utc_epoch(ent.get("reset_time")) if ent else None)
            if not (clean_cal := _clean_points(cal_pts)):
                continue
            if ent is None:
                last_p = clean_cal[-1]
                ent = series_map[sid] = {
                    "id": sid, "label": _POOL_LABELS[(pool, win)], "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win],
                    "hue_key": PALETTE_CONTRACT[pool][0], "reset_time": inferred_rt, "elapsed_pct": last_p["elapsed_pct"],
                    "remaining_pct": last_p["remaining_pct"], "previous_remaining_pct": None, "early_refill": False, "sample_count": 0, "points": [],
                }
            merged = _merge_sorted_points(_clean_points(ent.get("points")), clean_cal)
            ent["points"], ent["sample_count"] = merged, len(merged)
            ent["standby"] = bool((_sf(ent.get("remaining_pct"), 100.0) or 0.0) >= 99.9 and not ent.get("reset_time")) if "standby" not in ent else bool(ent["standby"])
            ent["cycle_state"] = "STANDBY" if ent["standby"] else ("COLD_START" if len(merged) < 2 else "ACTIVE")
            if ent.get("previous_remaining_pct") is None and (curr_rem := _sf(ent.get("remaining_pct"))) is not None and len(merged) >= 2:
                for pt in reversed(merged[:-1]):
                    if abs(curr_rem - pt["remaining_pct"]) >= 0.1:
                        ent["previous_remaining_pct"] = round(pt["remaining_pct"], 2)
                        break

    _propagate_snapshot_previous_remaining(snap, series_map)
    return snap


def build_burndown_payload(snapshot: dict[str, Any] | None, calibrator_data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build window-grouped burndown chart payload with Gemini Cool (<=4) and Partner Warm (<=3) palettes."""
    merged = merge_burndown_observations(snapshot, calibrator_data)
    raw_series = (merged.get("burndown") or {}).get("series") or {}
    entries = [copy.deepcopy(v) for v in raw_series.values() if isinstance(v, dict) and v.get("pool") in ("google", "claude") and v.get("window") in ("5h", "7d")]
    windows: dict[str, list[dict[str, Any]]] = {"5h": [], "7d": []}
    for item in sorted(_assign_window_hues(entries), key=lambda x: (0 if x["pool"] == "google" else 1, 0 if x["id"] == f"{x['pool']}_{x['window']}" else 1, x["id"])):
        pts, prev_raw, rem_v = _clean_points(item.get("points")), _sf(item.get("previous_remaining_pct")), _clamp_pct(_sf(item.get("remaining_pct"), 100.0) or 0.0)
        standby = bool(item["standby"]) if isinstance(item.get("standby"), bool) else (rem_v >= 99.9 and not item.get("reset_time"))
        windows[item["window"]].append({
            "id": str(item["id"]), "label": str(item.get("label") or item["id"]), "pool": str(item["pool"]), "window": str(item["window"]),
            "window_seconds": WINDOW_SECONDS.get(str(item["window"]), 18000), "hue_key": str(item.get("hue_key") or PALETTE_CONTRACT[item["pool"]][0]),
            "reset_time": item.get("reset_time") or None, "elapsed_pct": _clamp_pct(_sf(item.get("elapsed_pct"), 0.0) or 0.0), "remaining_pct": rem_v,
            "previous_remaining_pct": round(prev_raw, 2) if prev_raw is not None else None,
            "early_refill": bool(item.get("early_refill", False)), "standby": standby,
            "cycle_state": "STANDBY" if standby else ("COLD_START" if len(pts) < 2 else "ACTIVE"),
            "sample_count": len(pts), "points": pts, "convergence_target": [100.0, 0.0],
        })
    return {"windows": windows, "palette_contract": {"google": list(PALETTE_CONTRACT["google"]), "claude": list(PALETTE_CONTRACT["claude"])}}


def propagate_previous_remaining_to_pools(pools_out: dict[str, Any], snapshot: dict[str, Any] | None) -> None:
    """Propagate previous_remaining_pct onto google/claude 5h/weekly buckets and normalized pool items."""
    if not isinstance(pools_out, dict): return
    bd_series = ((snapshot.get("burndown") or {}).get("series") or {}) if isinstance(snapshot, dict) and isinstance(snapshot.get("burndown"), dict) else {}
    prev_map: dict[tuple[str, str], float | None] = {
        (str(it["pool"]), str(it["window"])): (round(pr, 2) if (pr := _sf(it.get("previous_remaining_pct"))) is not None else None)
        for it in (bd_series.values() if isinstance(bd_series, dict) else [])
        if isinstance(it, dict) and it.get("id") == f"{it.get('pool')}_{it.get('window')}"
    }
    for pk in ("google", "claude"):
        if not isinstance(dst := pools_out.get(pk), dict): continue
        for bk_key, win_k in (("bucket_5h", "5h"), ("bucket_weekly", "7d")):
            if isinstance(bk := dst.get(bk_key), dict):
                if not bk.get("standby") and bk.get("previous_remaining_pct") is None and (pk, win_k) in prev_map:
                    bk["previous_remaining_pct"] = prev_map[(pk, win_k)]
                elif "previous_remaining_pct" not in bk:
                    bk["previous_remaining_pct"] = None
        for list_k in ("models", "configs"):
            if isinstance(items := dst.get(list_k), list):
                for item in items:
                    if isinstance(item, dict) and "previous_remaining_pct" not in item:
                        item["previous_remaining_pct"] = prev_map.get((pk, _norm_window(item.get("window") or "5h")))
