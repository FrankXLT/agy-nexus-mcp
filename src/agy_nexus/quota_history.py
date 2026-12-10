#!/usr/bin/env python3
"""agy_nexus.quota_history — Persistent 400-Day Quota History, Boundary Detection, Pacer & Bins."""
from __future__ import annotations

from contextlib import contextmanager
import copy, fcntl, json, os, tempfile, time
from pathlib import Path
from typing import Any, Iterator

from agy_nexus.quota_burndown import (
    WINDOW_SECONDS, _clamp_pct, _compute_elapsed_pct, _extract_rem_pct, _extract_reset,
    _iso_utc, _parse_utc_epoch, _resolve_obs_epoch, _resolve_pool_container, _sf,
)
from agy_nexus.quota_pacer_period import (
    apply_period_pacer_fields, build_api_pacer_summary, build_stitched_window_samples,
    compute_monotonic_burn_from_series, compute_trailing_pace, load_pool_hourly_steps, resolve_pacer_bounds,
)

QUOTA_HISTORY_FILENAME, LEGACY_QUOTA_HISTORY_FILENAME, RETENTION_DAYS = "quota_history_400d.json", "quota_history_35d.json", 400
RETENTION_SECONDS, SCHEMA_VERSION = RETENTION_DAYS * 86400, 1
MAX_HISTORY_BYTES, MAX_ACTIVE_POINTS, MAX_CLOSED_CYCLES, MAX_CLOSED_CYCLE_POINTS = 16 * 1024 * 1024, 288, 2048, 48
_BUCKET_DEFS: tuple[tuple[str, str, str, str], ...] = (
    ("google_5h", "google", "5h", "Gemini 5h"), ("google_weekly", "google", "7d", "Gemini 7d"),
    ("claude_5h", "claude", "5h", "Partner 5h"), ("claude_weekly", "claude", "7d", "Partner 7d"),
)
_BUCKET_MAP: dict[str, tuple[str, str, str]] = {bid: (pool, win, lbl) for bid, pool, win, lbl in _BUCKET_DEFS}


def _reject_nonfinite(tok: str) -> Any: raise ValueError(f"Non-finite JSON constant: {tok}")
def _window_hours(win: str) -> float: return float(WINDOW_SECONDS.get(win, 18000)) / 3600.0

def _empty_bucket_doc(bid: str) -> dict[str, Any]:
    pool, win, lbl = _BUCKET_MAP[bid]
    return {"id": bid, "label": lbl, "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win], "last_obs": None, "active_cycle": None, "closed_cycles": []}

def _empty_history_doc() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "updated_at": None, "updated_epoch": None, "buckets": {bid: _empty_bucket_doc(bid) for bid, *_ in _BUCKET_DEFS}}

def _normalize_loaded_doc(raw: Any) -> dict[str, Any]:
    doc = _empty_history_doc()
    if not isinstance(raw, dict): return doc
    doc["updated_at"] = raw.get("updated_at") if isinstance(raw.get("updated_at"), str) else None
    doc["updated_epoch"] = _sf(raw.get("updated_epoch"))
    raw_buckets = raw.get("buckets") if isinstance(raw.get("buckets"), dict) else {}
    for bid, *_ in _BUCKET_DEFS:
        if not isinstance(src := raw_buckets.get(bid), dict): continue
        dst = doc["buckets"][bid]
        for key in ("last_obs", "active_cycle"):
            if isinstance(src.get(key), dict): dst[key] = copy.deepcopy(src[key])
        if isinstance(src.get("closed_cycles"), list):
            dst["closed_cycles"] = [copy.deepcopy(c) for c in src["closed_cycles"] if isinstance(c, dict)]
    return doc

def _atomic_write_json_600(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write UTF-8 JSON with mode 0600 using a sibling temp file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = -1
            json.dump(payload, fh, separators=(",", ":"), allow_nan=False)
            fh.write("\n"); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        for fn in ((lambda: os.close(fd)) if fd >= 0 else None, lambda: os.unlink(tmp_name)):
            if fn:
                try: fn()
                except OSError: pass
        raise

def _history_path(bg_dir: Path | str | None) -> Path | None:
    return None if bg_dir is None else (Path(bg_dir).expanduser() / QUOTA_HISTORY_FILENAME)

def _read_unlocked(base_dir: Path) -> dict[str, Any]:
    hist_path, legacy_path = _history_path(base_dir), base_dir / LEGACY_QUOTA_HISTORY_FILENAME
    src = hist_path if (hist_path and hist_path.is_file() and not hist_path.is_symlink()) else (
        legacy_path if (hist_path and not hist_path.exists() and not hist_path.is_symlink() and legacy_path.is_file() and not legacy_path.is_symlink()) else None
    )
    if src is not None:
        try:
            if src.stat().st_size <= MAX_HISTORY_BYTES:
                return _normalize_loaded_doc(json.loads(src.read_text(encoding="utf-8"), parse_constant=_reject_nonfinite))
        except Exception:
            pass
    return _empty_history_doc()

@contextmanager
def _locked_history_doc(bg_dir: Path | None, *, write: bool) -> Iterator[tuple[dict[str, Any], dict[str, bool]]]:
    state = {"save": False}
    if bg_dir is None:
        yield _empty_history_doc(), state; return
    base_dir = Path(bg_dir).expanduser()
    hist_path, legacy_path = _history_path(base_dir), base_dir / LEGACY_QUOTA_HISTORY_FILENAME
    has_src = bool(hist_path and ((hist_path.is_file() and not hist_path.is_symlink()) or (not hist_path.exists() and not hist_path.is_symlink() and legacy_path.is_file() and not legacy_path.is_symlink())))
    if (not write and not has_src) or hist_path is None or hist_path.is_symlink():
        yield _empty_history_doc(), state; return
    base_dir.mkdir(parents=True, exist_ok=True)
    with (base_dir / f".{QUOTA_HISTORY_FILENAME}.lock").open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            doc = _read_unlocked(base_dir)
            yield doc, state
            if write and state["save"] and not hist_path.is_symlink(): _atomic_write_json_600(hist_path, doc)
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def detect_bucket_boundary(
    prev_obs: dict[str, Any] | None, curr_rem: float | None, curr_rt_ep: float | None,
    prev_has_reset: bool | None = None, curr_has_reset: bool | None = None, now_ts: float | None = None,
) -> dict[str, Any]:
    """Detect bucket cycle boundaries: early refill (+2% jump), >15m reset shift, or Standby transition."""
    c_rem, c_rt = _sf(curr_rem), _sf(curr_rt_ep)
    c_has = curr_has_reset if isinstance(curr_has_reset, bool) else (c_rt is not None)
    empty = {"boundary": False, "closed_reason": None, "early_refill": False, "rem_jumped": False, "rt_shifted": False, "standby_transition": None}
    if not isinstance(prev_obs, dict): return empty

    p_rem = _sf(prev_obs.get("remaining_pct") if prev_obs.get("remaining_pct") is not None else prev_obs.get("rem"))
    p_rt = _sf(prev_obs.get("reset_epoch") if prev_obs.get("reset_epoch") is not None else prev_obs.get("rt_ep"))
    if p_rt is None and prev_obs.get("reset_time"): p_rt = _parse_utc_epoch(prev_obs.get("reset_time"))
    p_has = prev_has_reset if isinstance(prev_has_reset, bool) else (bool(prev_obs["has_active_reset"]) if isinstance(prev_obs.get("has_active_reset"), bool) else (p_rt is not None))
    if p_rem is None or c_rem is None: return empty

    p_standby, c_standby = (p_rem >= 99.9 and not p_has), (c_rem >= 99.9 and not c_has)
    rem_jumped = (c_rem - p_rem) > 2.0
    rt_shifted = p_rt is not None and c_rt is not None and abs(c_rt - p_rt) > 900.0
    if p_standby and c_standby: return empty
    if p_standby and not c_standby:
        return {"boundary": True, "closed_reason": None, "early_refill": False, "rem_jumped": rem_jumped, "rt_shifted": rt_shifted, "standby_transition": "standby_to_active"}
    if not p_standby and c_standby:
        return {"boundary": True, "closed_reason": "natural_reset", "early_refill": False, "rem_jumped": rem_jumped, "rt_shifted": rt_shifted, "standby_transition": "active_to_standby"}

    timer_changed = (not p_has and c_has) or (p_has and not c_has and (rem_jumped or c_rem >= 99.9))
    if not (rem_jumped or rt_shifted or timer_changed): return empty

    eff_now = _sf(now_ts)
    if eff_now is not None and p_rt is not None and eff_now >= (p_rt - 60.0):
        return {"boundary": True, "closed_reason": "natural_reset", "early_refill": False, "rem_jumped": rem_jumped, "rt_shifted": rt_shifted, "standby_transition": None}
    is_early = bool(rem_jumped or (rt_shifted and p_rem < 99.0 and c_rem > p_rem))
    return {"boundary": True, "closed_reason": "early_refill" if is_early else "natural_reset", "early_refill": is_early, "rem_jumped": rem_jumped, "rt_shifted": rt_shifted, "standby_transition": None}


def _extract_snapshot_buckets(snapshot: dict[str, Any], obs_ep: float) -> dict[str, dict[str, Any]]:
    extracted: dict[str, dict[str, Any]] = {}
    for pool in ("google", "claude"):
        p_obj = _resolve_pool_container(snapshot, pool)
        for win, keys in (("5h", ("bucket_5h",)), ("7d", ("bucket_weekly", "bucket_7d"))):
            bk = next((p_obj[k] for k in keys if isinstance(p_obj.get(k), dict)), None)
            if bk is None or (rem := _extract_rem_pct(bk)) is None:
                continue
            rt_raw, rt_ep = _extract_reset(bk)
            has_reset = bool(bk.get("has_active_reset")) if isinstance(bk.get("has_active_reset"), bool) else (rt_ep is not None)
            bid = f"{pool}_{'5h' if win == '5h' else 'weekly'}"
            extracted[bid] = {
                "id": bid, "pool": pool, "window": win, "ts": round(obs_ep, 3), "remaining_pct": rem,
                "reset_time": rt_raw, "reset_epoch": round(rt_ep, 3) if rt_ep is not None else None,
                "has_active_reset": has_reset, "standby": bool(rem >= 99.9 and not has_reset),
                "elapsed_pct": _compute_elapsed_pct(win, rt_ep, obs_ep, bk.get("elapsed_pct")),
            }
    return extracted


def _downsample_points(points: list[dict[str, Any]], max_pts: int) -> list[dict[str, Any]]:
    if len(points) <= max_pts or max_pts < 3: return points[-max_pts:]
    n = len(points)
    rems = [float(v if (v := _sf(pt.get("remaining_pct"))) is not None else 100.0) for pt in points]
    corners = [(max(abs(rems[i] - rems[i - 1]), abs(rems[i + 1] - rems[i])), i) for i in range(1, n - 1) if (abs(rems[i] - rems[i - 1]) <= 1e-6) != (abs(rems[i + 1] - rems[i]) <= 1e-6)]
    if len(corners) > max_pts - 2: corners = sorted(corners, key=lambda t: (-t[0], -t[1]))[: max_pts - 2]
    selected = {0, n - 1, *(i for _, i in corners)}
    if (need := max_pts - len(selected)) > 0:
        rem_idxs = [i for i in range(1, n - 1) if i not in selected]
        selected.update(rem_idxs if len(rem_idxs) <= need else ([rem_idxs[len(rem_idxs) // 2]] if need == 1 else (rem_idxs[int(round(k * (len(rem_idxs) - 1) / float(need - 1)))] for k in range(need))))
    return [points[i] for i in sorted(selected)]

def _cycle_started_ts(obs_ep: float, rt_ep: float | None, win: str) -> float:
    if rt_ep is not None and (cand := rt_ep - float(WINDOW_SECONDS[win])) <= obs_ep:
        return round(cand, 3)
    return round(obs_ep, 3)

def _make_cycle_point(win: str, started_ts: float, obs_ep: float, rem: float, rt_ep: float | None, el_pct_fallback: Any = None) -> dict[str, Any]:
    win_h = _window_hours(win)
    el_h = round(min(win_h, max(0.0, (obs_ep - started_ts) / 3600.0)), 4)
    fb = _sf(el_pct_fallback)
    el_pct = _compute_elapsed_pct(win, rt_ep, obs_ep, fb) if rt_ep is not None else (_clamp_pct(fb) if (fb is not None and fb > 0.0) else round(min(100.0, (el_h / win_h) * 100.0), 2))
    if rt_ep is None and fb is not None and fb > 0.0 and el_h == 0.0:
        el_h = round((el_pct / 100.0) * win_h, 4)
    return {"ts": round(obs_ep, 3), "elapsed_hours": el_h, "elapsed_pct": _clamp_pct(el_pct), "remaining_pct": _clamp_pct(rem), "used_pct": _clamp_pct(100.0 - rem)}

def _point_abs_epoch(pt: dict[str, Any]) -> float | None:
    return ep if (ep := _parse_utc_epoch(pt.get("epoch"))) is not None else _parse_utc_epoch(pt.get("ts"))

def _compute_active_pace_pct_per_day(points: list[dict[str, Any]]) -> float | None:
    valid = [pt for pt in points if isinstance(pt, dict) and _sf(pt.get("remaining_pct")) is not None]
    if len(valid) < 2: return None
    p0, p1 = valid[0], valid[-1]
    t0, t1 = _point_abs_epoch(p0), _point_abs_epoch(p1)
    eh0, eh1 = _sf(p0.get("elapsed_hours")), _sf(p1.get("elapsed_hours"))
    dt_sec = (t1 - t0) if (t0 is not None and t1 is not None) else ((eh1 - eh0) * 3600.0 if (eh0 is not None and eh1 is not None) else 0.0)
    if dt_sec <= 0.0: return None
    series = [(ep if (ep := _point_abs_epoch(pt)) is not None else ((eh * 3600.0) if (eh := _sf(pt.get("elapsed_hours"))) is not None else float(i)), max(0.0, min(100.0, float(_sf(pt.get("remaining_pct")))))) for i, pt in enumerate(valid)]
    return round(compute_monotonic_burn_from_series(series) / (dt_sec / 86400.0), 2)

def _mask_curve(points: list[dict[str, Any]], max_hours: float, max_pct: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pt in points:
        if not isinstance(pt, dict): continue
        eh, ep, rem = _sf(pt.get("elapsed_hours")), _sf(pt.get("elapsed_pct")), _sf(pt.get("remaining_pct"))
        if None in (eh, ep, rem) or eh > max_hours + 1e-6 or ep > max_pct + 1e-6: continue
        ts_val = _point_abs_epoch(pt)
        out.append({**({"ts": _iso_utc(ts_val)} if ts_val is not None else {}), "elapsed_hours": round(max(0.0, eh), 3), "elapsed_pct": _clamp_pct(ep), "remaining_pct": _clamp_pct(rem), "used_pct": _clamp_pct(100.0 - rem)})
    out.sort(key=lambda x: (x["elapsed_hours"], x["elapsed_pct"]))
    return out

def _close_cycle(cycle: dict[str, Any], win: str, close_ts: float, closed_reason: str, early_refill: bool) -> dict[str, Any] | None:
    raw_pts = [p for p in (cycle.get("points") or []) if isinstance(p, dict)]
    if not raw_pts: return None
    started_ts = _sf(cycle.get("started_ts"), close_ts) or close_ts
    win_h = _window_hours(win)
    closed_el_h = round(min(win_h, max(0.0, (close_ts - started_ts) / 3600.0)), 3)
    rt_ep = _sf(cycle.get("reset_epoch"))
    closed_el_pct = _compute_elapsed_pct(win, rt_ep, close_ts) if rt_ep is not None else round(min(100.0, (closed_el_h / win_h) * 100.0), 2)
    masked = _mask_curve(raw_pts, closed_el_h, closed_el_pct)
    kept_raw = [p for p in raw_pts if (_sf(p.get("elapsed_hours"), 99999.0) or 0.0) <= closed_el_h + 1e-6 and (_sf(p.get("elapsed_pct"), 999.0) or 0.0) <= closed_el_pct + 1e-6]
    slope_pts = [p for p in kept_raw if ((ep := _point_abs_epoch(p)) is None or ep <= close_ts)]
    if not early_refill and not cycle.get("opened_by_early_refill") and slope_pts and (_sf(slope_pts[0].get("elapsed_pct"), 0.0) or 0.0) > 2.0:
        slope_pts = [{"ts": round(started_ts, 3), "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0}] + slope_pts
    return {
        "cycle_id": str(cycle.get("cycle_id") or f"{win}_{int(started_ts)}"), "started_ts": round(started_ts, 3), "started_at": _iso_utc(started_ts),
        "close_ts": round(close_ts, 3), "closed_at": _iso_utc(close_ts), "closed_reason": closed_reason, "early_refill": bool(early_refill), "opened_by_early_refill": bool(cycle.get("opened_by_early_refill", False)),
        "closed_elapsed_hours": closed_el_h, "closed_elapsed_pct": _clamp_pct(closed_el_pct), "sample_count": len(masked),
        "active_pace_pct_per_day": _compute_active_pace_pct_per_day(slope_pts), "points": _downsample_points(kept_raw, MAX_CLOSED_CYCLE_POINTS),
    }


def _apply_bucket_observation(b_doc: dict[str, Any], obs: dict[str, Any], obs_ep: float) -> tuple[bool, bool, list[tuple[str, float]]]:
    win = str(b_doc["window"])
    prev_obs = b_doc.get("last_obs") if isinstance(b_doc.get("last_obs"), dict) else None
    prev_ts = _sf(prev_obs.get("ts")) if isinstance(prev_obs, dict) else None
    if prev_ts is not None and obs_ep < prev_ts - 1e-3: return False, False, []
    prev_rem = _sf(prev_obs.get("remaining_pct") if prev_obs.get("remaining_pct") is not None else prev_obs.get("rem")) if isinstance(prev_obs, dict) else None
    bnd = detect_bucket_boundary(prev_obs, obs["remaining_pct"], obs["reset_epoch"], curr_has_reset=obs["has_active_reset"], now_ts=obs_ep)
    boundary_hit, early_refill, curr_rem = bool(bnd["boundary"]), bool(bnd["early_refill"]), float(obs["remaining_pct"])
    alerts: list[tuple[str, float]] = []
    if not obs["standby"]:
        if prev_rem is not None and prev_rem >= 20.0 and curr_rem < 20.0: alerts.append(("low_20", curr_rem))
        if early_refill: alerts.append(("early_refill", curr_rem))

    if boundary_hit and isinstance(act := b_doc.get("active_cycle"), dict):
        if bnd["closed_reason"] in ("early_refill", "natural_reset") and (closed := _close_cycle(act, win, obs_ep, str(bnd["closed_reason"]), early_refill)):
            b_doc.setdefault("closed_cycles", []).append(closed)
        b_doc["active_cycle"] = None

    if obs["standby"]:
        b_doc["active_cycle"], b_doc["last_obs"] = None, obs
        return boundary_hit, False, []

    act = b_doc.get("active_cycle") if isinstance(b_doc.get("active_cycle"), dict) else None
    if act is None:
        act = {"cycle_id": f"{b_doc['id']}_{int(obs_ep)}", "started_ts": round(obs_ep, 3) if early_refill else _cycle_started_ts(obs_ep, obs["reset_epoch"], win), "reset_epoch": obs["reset_epoch"], "reset_time": obs["reset_time"], "opened_by_early_refill": early_refill, "points": []}
        b_doc["active_cycle"] = act
    elif obs["reset_epoch"] is not None:
        if act.get("reset_epoch") is None: act["started_ts"] = _cycle_started_ts(obs_ep, obs["reset_epoch"], win)
        act["reset_epoch"], act["reset_time"] = obs["reset_epoch"], obs["reset_time"]

    pts = act.setdefault("points", [])
    pt = _make_cycle_point(win, _sf(act.get("started_ts"), obs_ep) or obs_ep, obs_ep, obs["remaining_pct"], obs["reset_epoch"], obs["elapsed_pct"])
    if not pts:
        pts.append(pt)
    else:
        last = pts[-1]
        last_ts, last_rem, last_el = _sf(last.get("ts"), 0.0) or 0.0, _sf(last.get("remaining_pct"), 100.0) or 0.0, _sf(last.get("elapsed_pct"), 0.0) or 0.0
        same_obs = abs(obs_ep - last_ts) < 1e-3 and abs(obs["remaining_pct"] - last_rem) < 1e-6
        if not same_obs and ((len(pts) < 2 and obs_ep > last_ts) or abs(obs["remaining_pct"] - last_rem) >= 0.05 or abs(pt["elapsed_pct"] - last_el) >= 0.5 or (obs_ep - last_ts) >= 300.0):
            pts.append(pt)
            if len(pts) > MAX_ACTIVE_POINTS: act["points"] = _downsample_points(pts, MAX_ACTIVE_POINTS)

    b_doc["last_obs"] = obs
    return boundary_hit, early_refill, alerts


def _prune_bucket_cycles(b_doc: dict[str, Any], cutoff_ts: float) -> None:
    b_doc["closed_cycles"] = [c for c in (b_doc.get("closed_cycles") or []) if isinstance(c, dict) and (_sf(c.get("close_ts") if c.get("close_ts") is not None else c.get("started_ts"), -1.0) or -1.0) >= cutoff_ts][-MAX_CLOSED_CYCLES:]


def record_quota_history_snapshot(snapshot: dict[str, Any] | None, bg_dir: Path | None, now_ts: float | None = None) -> dict[str, Any]:
    """Persist a live quota snapshot into 400-day quota history (mode 0600, atomic replace)."""
    if not isinstance(snapshot, dict) or not snapshot or snapshot.get("ls_alive") is False:
        reason = "ls_offline" if isinstance(snapshot, dict) and snapshot.get("ls_alive") is False else "empty_snapshot"
        return {"ok": True, "schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "recorded": False, "persisted": False, "reason": reason, "boundaries_triggered": 0, "early_refills_detected": 0, "buckets": {}}

    eff_now = float(now_ts) if _sf(now_ts) is not None else _resolve_obs_epoch(snapshot)
    if not (obs_map := _extract_snapshot_buckets(snapshot, eff_now)):
        return {"ok": True, "schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "recorded": False, "persisted": False, "reason": "no_buckets", "boundaries_triggered": 0, "early_refills_detected": 0, "buckets": {}}

    cutoff_ts, boundaries, early_refills, pending_alerts = eff_now - float(RETENTION_SECONDS), 0, 0, []
    with _locked_history_doc(bg_dir, write=(bg_dir is not None)) as (doc, state):
        for bid, obs in obs_map.items():
            bnd, er, b_alerts = _apply_bucket_observation(doc["buckets"][bid], obs, eff_now)
            _prune_bucket_cycles(doc["buckets"][bid], cutoff_ts)
            boundaries, early_refills = boundaries + int(bnd), early_refills + int(er)
            pending_alerts.extend((bid, kind, rem_val) for kind, rem_val in b_alerts)
        doc["updated_at"], doc["updated_epoch"], state["save"] = _iso_utc(eff_now), round(eff_now, 3), (bg_dir is not None)
        summary = {
            bid: {
                "cycle_state": "STANDBY" if (b["last_obs"] or {}).get("standby") else ("ACTIVE" if isinstance(b["active_cycle"], dict) and len(b["active_cycle"].get("points") or []) >= 2 else "COLD_START"),
                "remaining_pct": (b["last_obs"] or {}).get("remaining_pct"),
                "sample_count": len((b["active_cycle"] or {}).get("points") or []) if isinstance(b["active_cycle"], dict) else 0,
                "closed_cycle_count": len(b.get("closed_cycles") or []),
                "early_refill_detected": bool((b["active_cycle"] or {}).get("opened_by_early_refill")) if isinstance(b["active_cycle"], dict) else False,
            }
            for bid, b in doc["buckets"].items()
        }
    if bg_dir is not None and pending_alerts:
        try:
            from agy_nexus import relay_bus
            for bid, kind, rem_val in pending_alerts:
                lbl = _BUCKET_MAP[bid][2]
                title = f"{lbl} Low ({rem_val:.0f}%)" if kind == "low_20" else f"{lbl} Early Refill"
                body = f"{lbl} dropped below 20% ({rem_val:.1f}% remaining)." if kind == "low_20" else f"{lbl} refilled early ({rem_val:.1f}% remaining)."
                relay_bus.publish_event("quota_alert", title, body, severity="warn" if kind == "low_20" else "info", url="/web#analytics", data={"bucket": bid, "remaining_pct": rem_val, "alert_kind": kind}, dedupe_key=f"quota_{kind}:{bid}", bg_dir=bg_dir)
        except Exception:
            pass
    return {"ok": True, "schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "recorded": True, "persisted": bg_dir is not None, "updated_at": _iso_utc(eff_now), "updated_epoch": round(eff_now, 3), "boundaries_triggered": boundaries, "early_refills_detected": early_refills, "buckets": summary}


def load_quota_history(bg_dir: Path | None, max_days: int = RETENTION_DAYS, now_ts: float | None = None) -> dict[str, Any]:
    """Load persisted 400-day quota history filtered to the requested retention window."""
    eff_days = max(1, min(RETENTION_DAYS, int(max_days)))
    cutoff_ts = (float(now_ts) if _sf(now_ts) is not None else time.time()) - float(eff_days * 86400)
    with _locked_history_doc(bg_dir, write=False) as (doc, _):
        for b_doc in doc["buckets"].values():
            _prune_bucket_cycles(b_doc, cutoff_ts)
        doc["retention_days"] = eff_days
        return doc


def _ideal_curve(win: str) -> list[dict[str, Any]]:
    return [{"elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": 100.0, "used_pct": 0.0}, {"elapsed_hours": round(_window_hours(win), 3), "elapsed_pct": 100.0, "remaining_pct": 0.0, "used_pct": 100.0}]


def _prepare_doc_for_query(bg_dir: Path | None, snapshot: dict[str, Any] | None, now_ts: float | None) -> tuple[dict[str, Any], float]:
    doc = load_quota_history(bg_dir, max_days=RETENTION_DAYS, now_ts=now_ts)
    wall_ts = float(now_ts) if _sf(now_ts) is not None else time.time()
    if isinstance(snapshot, dict) and snapshot and snapshot.get("ls_alive") is not False:
        eff_now = float(now_ts) if _sf(now_ts) is not None else _resolve_obs_epoch(snapshot)
        for bid, obs in _extract_snapshot_buckets(snapshot, eff_now).items():
            _apply_bucket_observation(doc["buckets"][bid], obs, eff_now)
            _prune_bucket_cycles(doc["buckets"][bid], eff_now - float(RETENTION_SECONDS))
        return doc, max(eff_now, wall_ts) if _sf(now_ts) is None else eff_now
    return doc, wall_ts


def _load_telemetry_pool_hourly_steps(bg_dir: Path | None, pool: str) -> dict[float, int]:
    """Load hourly pool step counts from nexus_stats_cache.json keyed by hour-midpoint UTC epoch."""
    return load_pool_hourly_steps(bg_dir, pool)


def _backfill_cycle_points(pts: list[dict[str, Any]], started_ts: float | None, win_secs: float, pool: str, bg_dir: Path | None, early_refill: bool) -> tuple[list[dict[str, Any]], bool]:
    """Prepend [0.0, 100.0] cycle-start anchor and telemetry-weighted points with flat idle plateaus."""
    if not pts or early_refill or started_ts is None or started_ts <= 0 or win_secs <= 0 or pts[0].get("is_backfilled"): return pts, False
    earliest_el, earliest_rem = _sf(pts[0].get("elapsed_pct")), _sf(pts[0].get("remaining_pct"))
    if earliest_el is None or earliest_rem is None or earliest_el <= 2.0: return pts, False
    earliest_ts = _parse_utc_epoch(pts[0].get("epoch") if pts[0].get("epoch") is not None else pts[0].get("ts"))
    if earliest_ts is None: earliest_ts = started_ts + (earliest_el / 100.0) * win_secs
    if earliest_ts <= started_ts: return pts, False
    def _bf_pt(ep: float, el_p: float, rem_p: float) -> dict[str, Any]:
        r = _clamp_pct(rem_p)
        return {"ts": _iso_utc(ep), "epoch": round(ep, 3), "elapsed_hours": round(max(0.0, (ep - started_ts) / 3600.0), 3), "elapsed_pct": _clamp_pct(el_p), "remaining_pct": r, "used_pct": _clamp_pct(100.0 - r), "is_backfilled": True}
    in_range = sorted((ep, cnt) for ep, cnt in _load_telemetry_pool_hourly_steps(bg_dir, pool).items() if started_ts < ep <= earliest_ts and cnt > 0)
    prefix = [_bf_pt(started_ts, 0.0, 100.0)]
    if total_steps := sum(cnt for _, cnt in in_range):
        consumed, cum, prior_rem, prev_end = max(0.0, 100.0 - earliest_rem), 0, 100.0, started_ts
        for ep, cnt in in_range:
            h_start, h_end = max(started_ts, ep - 1800.0), ep + 1800.0
            if h_start > prev_end + 1.0 and 0.0 < (st_el := _clamp_pct(100.0 * (h_start - started_ts) / win_secs)) < earliest_el:
                prefix.append(_bf_pt(h_start, st_el, prior_rem))
            cum += cnt
            next_rem = 100.0 - consumed * (cum / float(total_steps))
            step_ts = h_end if h_end < earliest_ts - 1.0 else ep
            if 0.0 < (pt_el := _clamp_pct(100.0 * (step_ts - started_ts) / win_secs)) < earliest_el:
                prefix.append(_bf_pt(step_ts, pt_el, next_rem))
            prior_rem, prev_end = next_rem, h_end
    return prefix + list(pts), True


def _build_pacer_bucket(bid: str, b_doc: dict[str, Any], eval_ts: float, bg_dir: Path | None = None) -> dict[str, Any]:
    pool, win, lbl = _BUCKET_MAP[bid]
    win_h, trail_h = _window_hours(win), (1.0 if win == "5h" else 24.0)
    last_obs = b_doc.get("last_obs") if isinstance(b_doc.get("last_obs"), dict) else None
    act = b_doc.get("active_cycle") if isinstance(b_doc.get("active_cycle"), dict) else None
    closed_out = [
        {
            "cycle_id": str(c.get("cycle_id") or ""), "started_at": c.get("started_at") or (_iso_utc(st_ep) if (st_ep := _sf(c.get("started_ts"))) is not None else None),
            "closed_at": c.get("closed_at") or (_iso_utc(cl_ep) if (cl_ep := _sf(c.get("close_ts"))) is not None else None),
            "closed_reason": c.get("closed_reason") or "natural_reset", "early_refill": bool(c.get("early_refill", False)), "opened_by_early_refill": bool(c.get("opened_by_early_refill", False)),
            "closed_elapsed_hours": (ceh := round(_sf(c.get("closed_elapsed_hours"), 0.0) or 0.0, 3)),
            "closed_elapsed_pct": (cep := _clamp_pct(_sf(c.get("closed_elapsed_pct"), 0.0) or 0.0)),
            "sample_count": len(masked := _mask_curve(c.get("points") or [], ceh, cep)),
            "active_pace_pct_per_day": _sf(c.get("active_pace_pct_per_day")), "active_curve": masked,
        }
        for c in (b_doc.get("closed_cycles") or []) if isinstance(c, dict)
    ]
    def _standby_bucket(rem_pct: float) -> dict[str, Any]:
        return {
            "id": bid, "label": lbl, "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win], "window_hours": round(win_h, 2),
            "cycle_state": "STANDBY", "standby": True, "cold_start": False, "early_refill_detected": False, "backfilled": False,
            "sample_count": 0, "reset_time": None, "elapsed_hours": 0.0, "elapsed_pct": 0.0, "remaining_pct": rem_pct,
            "active_pace_pct_per_day": None, "trailing_pace_pct_per_day": None, "trailing_window_hours": trail_h,
            "active_curve": [], "ideal_curve": _ideal_curve(win), "closed_cycles": closed_out,
        }
    if last_obs and last_obs.get("standby"):
        return _standby_bucket(_clamp_pct(_sf(last_obs.get("remaining_pct"), 100.0) or 100.0))

    raw_pts = [p for p in ((act or {}).get("points") or []) if isinstance(p, dict)]
    last_obs_ts = _sf(last_obs.get("ts")) if last_obs else None
    rt_ep = (_sf(last_obs.get("reset_epoch")) if last_obs else None) or _sf((act or {}).get("reset_epoch"))
    rt_raw = ((last_obs.get("reset_time") if last_obs else None) or (act or {}).get("reset_time")) or (_iso_utc(rt_ep) if rt_ep is not None else None)
    if rt_ep is None and rt_raw: rt_ep = _parse_utc_epoch(rt_raw)
    if rt_ep is not None and eval_ts >= (rt_ep + 60.0) and (last_obs_ts is None or last_obs_ts < rt_ep): return _standby_bucket(100.0)
    started_ts = _sf((act or {}).get("started_ts"))
    if started_ts is not None:
        el_h = round(min(win_h, max(0.0, (eval_ts - started_ts) / 3600.0)), 3)
        el_pct = _compute_elapsed_pct(win, rt_ep, eval_ts) if rt_ep is not None else round(min(100.0, (el_h / win_h) * 100.0), 2)
    else:
        el_h, el_pct = 0.0, 0.0
    early_refill = bool((act or {}).get("opened_by_early_refill", False))
    masked_act, did_backfill = _backfill_cycle_points(_mask_curve(raw_pts, el_h, el_pct), started_ts, float(WINDOW_SECONDS[win]), pool, bg_dir, early_refill)
    cold_start = len(masked_act) < 2
    rem_val = _sf(last_obs.get("remaining_pct")) if last_obs else (_sf(masked_act[-1].get("remaining_pct")) if masked_act else None)
    return {
        "id": bid, "label": lbl, "pool": pool, "window": win, "window_seconds": WINDOW_SECONDS[win], "window_hours": round(win_h, 2),
        "cycle_state": "COLD_START" if cold_start else "ACTIVE", "standby": False, "cold_start": cold_start,
        "early_refill_detected": early_refill, "backfilled": bool(did_backfill),
        "sample_count": len(masked_act), "reset_time": rt_raw, "elapsed_hours": el_h, "elapsed_pct": _clamp_pct(el_pct),
        "remaining_pct": _clamp_pct(rem_val) if rem_val is not None else None,
        "active_pace_pct_per_day": None if cold_start else _compute_active_pace_pct_per_day(masked_act),
        "trailing_pace_pct_per_day": None if cold_start else compute_trailing_pace(masked_act, eval_ts, started_ts, win),
        "trailing_window_hours": trail_h, "active_curve": masked_act, "ideal_curve": _ideal_curve(win), "closed_cycles": closed_out,
    }


def build_pacer_response(
    bg_dir: Path | None, snapshot: dict[str, Any] | None = None, now_ts: float | None = None, *,
    period: str = "current_month", timeframe: str = "", horizon_mode: str = "", offset: int = 0,
    anchor_date: str = "", start_d: Any = None, end_d: Any = None,
) -> dict[str, Any]:
    """Build /web/api/quota/pacer payload with period bounds, trailing pace, 400d bridging & API summary."""
    doc, eval_ts = _prepare_doc_for_query(bg_dir, snapshot, now_ts)
    win_out: dict[str, list[dict[str, Any]]] = {"5h": [], "7d": []}
    buckets_out = {bid: _build_pacer_bucket(bid, doc["buckets"][bid], eval_ts, bg_dir=bg_dir) for bid, *_ in _BUCKET_DEFS}
    for bid, _, win, _ in _BUCKET_DEFS: win_out[win].append(buckets_out[bid])
    bounds = resolve_pacer_bounds(eval_ts, period=period, timeframe=timeframe, horizon_mode=horizon_mode, offset=offset, anchor_date=anchor_date, start_d=start_d, end_d=end_d)
    apply_period_pacer_fields(buckets_out, doc["buckets"], bounds, eval_ts, bg_dir=bg_dir)
    api_summary = build_api_pacer_summary(bg_dir, snapshot, eval_ts, bounds, buckets_out)
    return {"schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "generated_at": _iso_utc(eval_ts), "generated_epoch": round(eval_ts, 3), "period": bounds, "windows": win_out, "buckets": buckets_out, "api": api_summary}


def _aggregate_bin_samples(samples: list[tuple[float, float, float]], count: int, width: float, is_pct: bool, win: str) -> list[dict[str, Any]]:
    grouped: list[list[float]] = [[] for _ in range(count)]
    win_h, unit = _window_hours(win), ("h" if win == "5h" else "d")
    for el_pct, el_h, rem in samples:
        grouped[min(count - 1, max(0, int((el_pct if is_pct else (el_h if win == "5h" else el_h / 24.0)) // width)))].append(rem)
    out: list[dict[str, Any]] = []
    for i, vals in enumerate(grouped):
        s_pct, e_pct = (i * 10, (i + 1) * 10) if is_pct else (round((i * width / (5.0 if win == "5h" else 7.0)) * 100.0, 1), round(((i + 1) * width / (5.0 if win == "5h" else 7.0)) * 100.0, 1))
        s_h, e_h = (round((s_pct / 100.0) * win_h, 2), round((e_pct / 100.0) * win_h, 2)) if is_pct else (round(i * (1.0 if win == "5h" else 24.0), 2), round((i + 1) * (1.0 if win == "5h" else 24.0), 2))
        t_lbl = f"{i * 0.5:g}h-{(i + 1) * 0.5:g}h" if (is_pct and win == "5h") else (f"{i * 0.7:g}d-{(i + 1) * 0.7:g}d" if is_pct else f"{i}{unit}-{i + 1}{unit}")
        p_lbl = f"{s_pct:g}-{e_pct:g}%"
        out.append({"bin_index": i, "label": p_lbl if is_pct else t_lbl, "pct_label": p_lbl, "time_label": t_lbl, "start_pct": s_pct, "end_pct": e_pct, "start_hours": s_h, "end_hours": e_h, "sample_count": len(vals), "avg_remaining_pct": round(sum(vals) / len(vals), 2) if vals else None, "min_remaining_pct": round(min(vals), 2) if vals else None, "max_remaining_pct": round(max(vals), 2) if vals else None})
    return out


def _aggregate_timeline(ts_samples: list[tuple[float, float]], span_sec: int) -> list[dict[str, Any]]:
    grouped: dict[int, list[float]] = {}
    for ts, rem in ts_samples: grouped.setdefault(int(ts // span_sec) * span_sec, []).append(rem)
    return [{"start_epoch": b_start, "end_epoch": (b_end := b_start + span_sec), "start_iso": _iso_utc(b_start), "end_iso": _iso_utc(b_end), "avg_remaining_pct": round(sum(vals) / len(vals), 2), "min_remaining_pct": round(min(vals), 2), "max_remaining_pct": round(max(vals), 2), "sample_count": len(vals)} for b_start in sorted(grouped) for vals in (grouped[b_start],)]


def build_quota_bins_response(bg_dir: Path | None, snapshot: dict[str, Any] | None = None, now_ts: float | None = None) -> dict[str, Any]:
    """Build /web/api/quota/bins payload computing avg/min/max remaining % per progress & time bin."""
    doc, eval_ts = _prepare_doc_for_query(bg_dir, snapshot, now_ts)
    win_out, pools_out = {"5h": [], "7d": []}, {"google": {}, "claude": {}}
    for bid, pool, win, lbl in _BUCKET_DEFS:
        b_doc, ts_samples = doc["buckets"][bid], []
        samples = build_stitched_window_samples([*(b_doc.get("closed_cycles") or []), b_doc.get("active_cycle")], win)
        for cyc in [*(b_doc.get("closed_cycles") or []), b_doc.get("active_cycle")]:
            if not isinstance(cyc, dict): continue
            st_ts = _sf(cyc.get("started_ts"))
            for pt in cyc.get("points") or []:
                if not isinstance(pt, dict) or (rem := _sf(pt.get("remaining_pct"))) is None: continue
                eh, rem_c = _sf(pt.get("elapsed_hours")), _clamp_pct(rem)
                ts_ep = _point_abs_epoch(pt)
                if ts_ep is None and st_ts is not None and eh is not None: ts_ep = st_ts + max(0.0, eh) * 3600.0
                if ts_ep is not None: ts_samples.append((ts_ep, rem_c))
        entry = {"id": bid, "label": lbl, "pool": pool, "window": win, "total_samples": len(samples), "bins": _aggregate_bin_samples(samples, 10, 10.0, True, win), "time_bins": _aggregate_bin_samples(samples, 5 if win == "5h" else 7, 1.0, False, win), "hourly_timeline": _aggregate_timeline(ts_samples, 3600), "daily_timeline": _aggregate_timeline(ts_samples, 86400)}
        win_out[win].append(entry); pools_out[pool][win] = entry
    return {"schema_version": SCHEMA_VERSION, "retention_days": RETENTION_DAYS, "generated_at": _iso_utc(eval_ts), "generated_epoch": round(eval_ts, 3), "windows": win_out, "pools": pools_out}
