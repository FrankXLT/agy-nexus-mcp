#!/usr/bin/env python3
"""agy_nexus.quota_pacer_period — Period Bounds, Trailing Pace, 400d Bridging & API Pacer Summaries."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo
import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.quota_burndown import WINDOW_SECONDS, _parse_utc_epoch, _sf

def _display_tz() -> tzinfo:
    try:
        from agy_nexus.telemetry_scanner import DISPLAY_TZ

        return DISPLAY_TZ
    except ImportError:
        try:
            return ZoneInfo("America/New_York")
        except Exception:
            return datetime.now().astimezone().tzinfo or timezone.utc

_CLEAN_SEAM_STEPS = 320.0
_CONSERVATIVE_PCT_PER_STEP: dict[str, float] = {
    "google_5h": 0.03,
    "google_weekly": 0.005,
    "claude_5h": 0.05,
    "claude_weekly": 0.01,
}
_PACE_CAPS: dict[str, float] = {"5h": 2400.0, "7d": 100.0}
_MAX_STATS_CACHE_BYTES = 32 * 1024 * 1024


def _reject_nonfinite(tok: str) -> Any:
    raise ValueError(f"Non-finite JSON constant: {tok}")


def _parse_date_arg(raw: date | str) -> date:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    return date.fromisoformat(str(raw).strip()[:10])


def resolve_pacer_bounds(
    eval_ts: float,
    *,
    period: str = "current_month",
    timeframe: str = "",
    horizon_mode: str = "",
    offset: int = 0,
    anchor_date: str = "",
    start_d: date | str | None = None,
    end_d: date | str | None = None,
) -> dict[str, Any]:
    """Resolve period bounds relative to eval_ts in DISPLAY_TZ and return UTC epoch span."""
    tz = _display_tz()
    today = datetime.fromtimestamp(float(eval_ts), tz=tz).date()
    tf_clean = str(timeframe or "").strip()
    if start_d is not None and end_d is not None:
        s_d, e_d = _parse_date_arg(start_d), _parse_date_arg(end_d)
        if s_d > e_d:
            s_d, e_d = e_d, s_d
        p_label = f"{s_d.strftime('%b %d')}–{e_d.strftime('%b %d, %Y')}"
        if tf_clean:
            from agy_nexus.stats import _resolve_window_bounds

            s_res, e_res, res_label, _, _, _, anchor, _ = _resolve_window_bounds(
                period, tf_clean, horizon_mode, offset, anchor_date, today,
            )
            if (s_d, e_d) == (s_res, e_res):
                p_label = res_label
            pk, tf = str(period or "").strip() or "current_month", tf_clean
            hm, eff_offset = str(horizon_mode or "").strip() or "to_date", int(offset)
        else:
            pk, tf, hm, anchor, eff_offset = f"custom_{s_d.isoformat()}_{e_d.isoformat()}", "custom", "custom", e_d, 0
    else:
        from agy_nexus.stats import _resolve_window_bounds

        s_d, e_d, p_label, pk, tf, hm, anchor, eff_offset = _resolve_window_bounds(
            period, timeframe, horizon_mode, offset, anchor_date, today,
        )
    span_start_dt = datetime(s_d.year, s_d.month, s_d.day, 0, 0, 0, tzinfo=tz)
    span_end_dt = datetime(e_d.year, e_d.month, e_d.day, 0, 0, 0, tzinfo=tz) + timedelta(days=1)
    return {
        "key": pk,
        "label": p_label,
        "start_date": s_d.isoformat(),
        "end_date": e_d.isoformat(),
        "timeframe": tf,
        "horizon_mode": hm,
        "offset": int(eff_offset),
        "anchor_date": anchor.isoformat(),
        "span_start_ts": round(span_start_dt.timestamp(), 3),
        "span_end_ts": round(span_end_dt.timestamp(), 3),
    }


def _extract_curve_series(points: list[dict[str, Any]], started_ts: float | None) -> list[tuple[float, float]]:
    series: list[tuple[float, float]] = []
    for pt in points:
        if not isinstance(pt, dict):
            continue
        rem = _sf(pt.get("remaining_pct"))
        if rem is None:
            continue
        ep = _parse_utc_epoch(pt.get("epoch"))
        if ep is None:
            ep = _parse_utc_epoch(pt.get("ts"))
        if ep is None and started_ts is not None and (eh := _sf(pt.get("elapsed_hours"))) is not None:
            ep = float(started_ts) + max(0.0, eh) * 3600.0
        if ep is not None:
            series.append((ep, max(0.0, min(100.0, rem))))
    series.sort(key=lambda pair: pair[0])
    return series


def _interp_remaining(series: list[tuple[float, float]], target_ts: float) -> float:
    if target_ts <= series[0][0]:
        return series[0][1]
    if target_ts >= series[-1][0]:
        return series[-1][1]
    for idx in range(len(series) - 1):
        t0, r0 = series[idx]
        t1, r1 = series[idx + 1]
        if t0 <= target_ts <= t1:
            if t1 <= t0:
                return r1
            return r0 + ((target_ts - t0) / (t1 - t0)) * (r1 - r0)
    return series[-1][1]


def compute_trailing_pace(
    masked_act: list[dict[str, Any]],
    eval_ts: float,
    started_ts: float | None,
    win: str,
    *,
    standby: bool = False,
    cold_start: bool | None = None,
) -> float | None:
    """Compute linearly interpolated trailing burn pace (%/day) over 1h (5h) or 24h (7d)."""
    if standby or not isinstance(masked_act, list) or len(masked_act) < 2:
        return None
    if cold_start is True:
        return None
    series = _extract_curve_series(masked_act, started_ts)
    if len(series) < 2:
        return None
    trail_secs = 3600.0 if win == "5h" else 86400.0
    t_end = float(eval_ts)
    base_start = float(started_ts) if started_ts is not None else series[0][0]
    t_start = max(base_start, t_end - trail_secs)
    if t_end <= t_start:
        return 0.0
    r_start = _interp_remaining(series, t_start)
    r_end = _interp_remaining(series, t_end)
    dt_days = (t_end - t_start) / 86400.0
    if dt_days <= 0.0:
        return 0.0
    return round(max(0.0, r_start - r_end) / dt_days, 2)


def load_pool_hourly_steps(bg_dir: Path | None, pool: str) -> dict[float, int]:
    """Load hourly pool step counts from nexus_stats_cache.json keyed by hour-midpoint UTC epoch."""
    if bg_dir is None:
        return {}
    cp = Path(bg_dir).expanduser() / "nexus_stats_cache.json"
    if not cp.is_file() or cp.is_symlink():
        return {}
    try:
        if cp.stat().st_size > _MAX_STATS_CACHE_BYTES:
            return {}
        raw = json.loads(cp.read_text(encoding="utf-8"), parse_constant=_reject_nonfinite)
    except Exception:
        return {}
    convs = raw.get("conversations") if isinstance(raw, dict) else None
    if not isinstance(convs, dict):
        return {}
    specs, want_google, slot_totals = get_model_specs_map(), str(pool).lower() == "google", {}
    for conv in convs.values():
        s1m = conv.get("slot_1h_models") if isinstance(conv, dict) else None
        if not isinstance(s1m, dict):
            continue
        for slot_key, models in s1m.items():
            if not isinstance(slot_key, str) or not isinstance(models, dict):
                continue
            for mk, cnt in models.items():
                if isinstance(cnt, bool) or not isinstance(cnt, (int, float)) or int(cnt) <= 0:
                    continue
                spec = specs.get(str(mk)) or specs.get(classify_model_key(str(mk)))
                if spec is not None and (str(spec.get("pool_key") or "").lower() == "google") == want_google:
                    slot_totals[slot_key] = slot_totals.get(slot_key, 0) + int(cnt)
    out: dict[float, int] = {}
    tz = _display_tz()
    for slot_key, total in slot_totals.items():
        try:
            ep = datetime.strptime(slot_key, "%Y-%m-%dT%H").replace(tzinfo=tz).timestamp() + 1800.0
            out[ep] = out.get(ep, 0) + total
        except Exception:
            continue
    return out


def _cycle_epoch_bounds(cyc: dict[str, Any]) -> tuple[float | None, float | None]:
    c_start = _parse_utc_epoch(cyc.get("started_ts") if cyc.get("started_ts") is not None else cyc.get("started_at"))
    c_end = _parse_utc_epoch(cyc.get("close_ts") if cyc.get("close_ts") is not None else cyc.get("closed_at"))
    if c_start is None and c_end is not None:
        c_start = c_end
    if c_end is None and c_start is not None:
        c_end = c_start
    return c_start, c_end


def _overlaps_span(c_start: float | None, c_end: float | None, span_start: float, span_end: float) -> bool:
    if c_start is None or c_end is None:
        return False
    if c_start == c_end:
        return span_start <= c_start <= span_end
    return c_end > span_start and c_start < span_end


def _cycle_used_pct(cyc: dict[str, Any]) -> float:
    curve = cyc.get("active_curve") if isinstance(cyc.get("active_curve"), list) else cyc.get("points")
    rems = [r for pt in (curve or []) if isinstance(pt, dict) and (r := _sf(pt.get("remaining_pct"))) is not None]
    if not rems:
        return 0.0
    if bool(cyc.get("early_refill") or cyc.get("opened_by_early_refill")):
        return max(0.0, rems[0] - min(rems))
    return max(0.0, 100.0 - min(rems))


def _read_calibrator_pct_per_step(bg_dir: Path | None, bid: str, pool: str, win: str) -> float | None:
    if bg_dir is None:
        return None
    base = Path(bg_dir).expanduser()
    cal_pool = "partner" if pool == "claude" else "google"
    cal_win = "weekly" if win == "7d" else "5h"
    keys = (bid, f"{cal_pool}.{cal_win}", f"{pool}.{win}", f"{pool}_{win}")
    for fname in ("calibrator_state.json", "quota_calibrator.json"):
        fp = base / fname
        if not fp.is_file() or fp.is_symlink():
            continue
        try:
            doc = json.loads(fp.read_text(encoding="utf-8"), parse_constant=_reject_nonfinite)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        wins = doc.get("windows") if isinstance(doc.get("windows"), dict) else doc
        for k in keys:
            node = wins.get(k) if isinstance(wins, dict) else None
            if not isinstance(node, dict):
                continue
            if (pps := _sf(node.get("pct_per_step"))) is not None and pps > 0:
                return max(1e-5, min(5.0, pps))
            if (pcs := _sf(node.get("pct_per_clean_session"))) is not None and pcs > 0:
                return max(1e-5, min(5.0, pcs / _CLEAN_SEAM_STEPS))
    return None


def _resolve_pct_per_step(
    bid: str,
    pool: str,
    win: str,
    raw_bucket: dict[str, Any],
    hourly_steps: dict[float, int],
    eval_ts: float,
    bg_dir: Path | None,
) -> float:
    total_burn, total_steps = 0.0, 0
    cycles: list[tuple[dict[str, Any], bool]] = [
        (c, False) for c in (raw_bucket.get("closed_cycles") or []) if isinstance(c, dict)
    ]
    if isinstance(act := raw_bucket.get("active_cycle"), dict):
        cycles.append((act, True))
    for cyc, is_active in cycles:
        c_start = _parse_utc_epoch(cyc.get("started_ts") if cyc.get("started_ts") is not None else cyc.get("started_at"))
        c_end = eval_ts if is_active else _parse_utc_epoch(cyc.get("close_ts") if cyc.get("close_ts") is not None else cyc.get("closed_at"))
        if c_start is None or c_end is None or c_end <= c_start:
            continue
        burn = _cycle_used_pct(cyc)
        if burn <= 0.1:
            continue
        steps = sum(cnt for ep, cnt in hourly_steps.items() if c_start <= ep <= c_end and cnt > 0)
        if steps > 0:
            total_burn += burn
            total_steps += steps
    if total_steps > 0 and total_burn > 0.1:
        return max(1e-5, min(5.0, total_burn / float(total_steps)))
    if (cal_pps := _read_calibrator_pct_per_step(bg_dir, bid, pool, win)) is not None:
        return cal_pps
    return _CONSERVATIVE_PCT_PER_STEP.get(bid, 0.02)


def _earliest_recorded_epoch(raw_bucket: dict[str, Any]) -> float | None:
    candidates: list[float] = []
    for cyc in [*(raw_bucket.get("closed_cycles") or []), raw_bucket.get("active_cycle")]:
        if not isinstance(cyc, dict):
            continue
        if (st := _parse_utc_epoch(cyc.get("started_ts") if cyc.get("started_ts") is not None else cyc.get("started_at"))) is not None:
            candidates.append(st)
        for pt in cyc.get("points") or []:
            if isinstance(pt, dict) and (ep := _parse_utc_epoch(pt.get("epoch") if pt.get("epoch") is not None else pt.get("ts"))) is not None:
                candidates.append(ep)
    if isinstance(lo := raw_bucket.get("last_obs"), dict) and (lts := _parse_utc_epoch(lo.get("ts"))) is not None:
        candidates.append(lts)
    return min(candidates) if candidates else None


def _bridge_prehistory_paces(
    win: str,
    hourly_steps: dict[float, int],
    pct_per_step: float,
    bridge_start: float,
    bridge_end: float,
) -> list[float]:
    if bridge_end <= bridge_start or not hourly_steps:
        return []
    win_secs = float(WINDOW_SECONDS.get(win, 18000))
    min_dur = 3600.0 if win == "5h" else 86400.0
    cap_pace = _PACE_CAPS.get(win, 2400.0)
    pre_slots = sorted((ep, cnt) for ep, cnt in hourly_steps.items() if bridge_start <= ep < bridge_end and cnt > 0)
    paces: list[float] = []
    idx = 0
    while idx < len(pre_slots):
        w_start = max(bridge_start, pre_slots[idx][0] - 1800.0)
        w_end = w_start + win_secs
        steps_sum = 0
        while idx < len(pre_slots) and (pre_slots[idx][0] - 1800.0) < w_end:
            steps_sum += pre_slots[idx][1]
            idx += 1
        if steps_sum > 0:
            dur_days = max(min_dur, min(win_secs, bridge_end - w_start)) / 86400.0
            pace = min(cap_pace, (steps_sum * pct_per_step) / dur_days)
            if pace > 0.05:
                paces.append(pace)
    return paces


def apply_period_pacer_fields(
    buckets_out: dict[str, dict[str, Any]],
    raw_buckets: dict[str, dict[str, Any]],
    bounds: dict[str, Any],
    eval_ts: float,
    *,
    bg_dir: Path | None = None,
) -> None:
    """Filter closed_cycles to bounds and compute period_avg_pace_pct_per_day + bridged counts."""
    span_start, span_end = float(bounds["span_start_ts"]), float(bounds["span_end_ts"])
    steps_cache: dict[str, dict[float, int]] = {}
    for bid, b_out in buckets_out.items():
        pool, win = str(b_out["pool"]), str(b_out["window"])
        raw_b = raw_buckets.get(bid) if isinstance(raw_buckets.get(bid), dict) else {}
        filtered_closed = [
            c for c in (b_out.get("closed_cycles") or [])
            if isinstance(c, dict) and _overlaps_span(*_cycle_epoch_bounds(c), span_start, span_end)
        ]
        b_out["closed_cycles"] = filtered_closed
        obs_paces: list[float] = []
        for c in filtered_closed:
            pace = _sf(c.get("active_pace_pct_per_day"))
            if pace is not None and pace > 0.05 and _cycle_used_pct(c) > 0.1:
                obs_paces.append(pace)
        act_raw = raw_b.get("active_cycle") if isinstance(raw_b.get("active_cycle"), dict) else None
        if not b_out.get("standby") and not b_out.get("cold_start"):
            act_start = _sf(act_raw.get("started_ts")) if act_raw else None
            if _overlaps_span(act_start if act_start is not None else eval_ts, eval_ts, span_start, span_end):
                act_pace = _sf(b_out.get("active_pace_pct_per_day"))
                act_rem = _sf(b_out.get("remaining_pct"))
                if act_pace is not None and act_pace > 0.05 and (act_rem is None or (100.0 - act_rem) > 0.1):
                    obs_paces.append(act_pace)
        if pool not in steps_cache:
            steps_cache[pool] = load_pool_hourly_steps(bg_dir, pool)
        hourly_steps = steps_cache[pool]
        earliest_ts = _earliest_recorded_epoch(raw_b)
        bridge_end = min(span_end, eval_ts, earliest_ts) if earliest_ts is not None else min(span_end, eval_ts)
        pps = _resolve_pct_per_step(bid, pool, win, raw_b, hourly_steps, eval_ts, bg_dir)
        bridged = _bridge_prehistory_paces(win, hourly_steps, pps, span_start, bridge_end)
        all_paces = obs_paces + bridged
        b_out["active_cycle_count"] = len(obs_paces)
        b_out["bridged_cycles_count"] = len(bridged)
        b_out["period_avg_pace_pct_per_day"] = round(sum(all_paces) / len(all_paces), 2) if all_paces else None


def _synthesize_google_quota_info(buckets_out: dict[str, dict[str, Any]], eval_ts: float) -> dict[str, Any] | None:
    g_pool: dict[str, Any] = {}
    for bid, key in (("google_5h", "bucket_5h"), ("google_weekly", "bucket_weekly")):
        b = buckets_out.get(bid)
        if not isinstance(b, dict) or b.get("standby") or not b.get("reset_time"):
            continue
        rt_ep = _parse_utc_epoch(b.get("reset_time"))
        if rt_ep is not None and rt_ep > eval_ts:
            g_pool[key] = {"has_active_reset": True, "standby": False, "reset_time": b["reset_time"], "reset_epoch": rt_ep}
    return {"pools": {"google": g_pool}} if g_pool else None


def _api_period_avg_pace(
    entries: list[dict[str, Any]],
    entry_ts_fn: Any,
    lim_usd: float,
    win_secs: float,
    span_start: float,
    span_end: float,
) -> tuple[float | None, int]:
    if lim_usd <= 0.0 or span_end <= span_start:
        return None, 0
    span_entries = sorted(
        (ep, m)
        for e in entries
        if span_start <= (ep := entry_ts_fn(e)) <= span_end and (m := max(0, int(e.get("micros") or 0))) > 0
    )
    paces: list[float] = []
    win_days = win_secs / 86400.0
    idx = 0
    while idx < len(span_entries):
        w_start = span_entries[idx][0]
        w_end = w_start + win_secs
        micros_sum = 0
        while idx < len(span_entries) and span_entries[idx][0] < w_end:
            micros_sum += span_entries[idx][1]
            idx += 1
        pct_used = ((micros_sum / 1_000_000.0) / lim_usd) * 100.0
        if pct_used > 0.01:
            paces.append(pct_used / win_days)
    if not paces:
        return None, 0
    return round(sum(paces) / len(paces), 2), len(paces)


def build_api_pacer_summary(
    bg_dir: Path | None,
    snapshot: dict[str, Any] | None,
    eval_ts: float,
    bounds: dict[str, Any],
    buckets_out: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Compute api['5h'] and api['7d'] pacer summaries from 400d ledger and Google Pool clock."""
    from agy_nexus import gemini_budget

    eff_qinfo: dict[str, Any] | None = None
    if isinstance(snapshot, dict) and snapshot and snapshot.get("ls_alive") is not False:
        eff_qinfo = snapshot
    elif snapshot is None and (bg_dir is None or not (Path(bg_dir).expanduser() / "live_quota_snapshot.json").is_file()):
        eff_qinfo = _synthesize_google_quota_info(buckets_out, eval_ts)

    if bg_dir is None:
        ledger = gemini_budget._empty_ledger()
        g_pool = (eff_qinfo.get("pools") or {}).get("google", {}) if isinstance(eff_qinfo, dict) else {}
        clocks = {
            name: gemini_budget._resolve_window_clock(
                g_pool.get(gemini_budget._GOOGLE_BUCKET_KEYS[name]) if isinstance(g_pool, dict) else None,
                eval_ts, secs,
            )
            for name, secs in gemini_budget.WINDOWS.items()
        }
        base_windows = gemini_budget._summarize(ledger, eval_ts, clocks=clocks)
    else:
        eff_bg = Path(bg_dir).expanduser()
        status = gemini_budget.get_budget_status(now_ts=eval_ts, quota_info=eff_qinfo, bg_dir=eff_bg)
        base_windows = status["windows"]
        ledger = gemini_budget.get_ledger_entries_and_limits(bg_dir=eff_bg, now_ts=eval_ts)

    entries = ledger.get("entries") or []
    span_start, span_end = float(bounds["span_start_ts"]), min(float(bounds["span_end_ts"]), float(eval_ts))
    out: dict[str, dict[str, Any]] = {}
    for win in ("5h", "7d"):
        w = dict(base_windows[win])
        lim_usd = float(w.get("limit_usd") or 0.0)
        win_secs = float(gemini_budget.WINDOWS[win])
        trail_hours = 1.0 if win == "5h" else 24.0
        trail_secs = trail_hours * 3600.0
        period_avg, active_wins = _api_period_avg_pace(
            entries, gemini_budget._entry_ts, lim_usd, win_secs, span_start, span_end,
        )
        win_start_ep = float(w.get("window_start_epoch") or (eval_ts - win_secs))
        t_start = max(win_start_ep, eval_ts - trail_secs)
        dt_sec = eval_ts - t_start
        if lim_usd <= 0.0 or dt_sec <= 0.0:
            trail_pace = 0.0
        else:
            trail_micros = sum(
                max(0, int(e.get("micros") or 0))
                for e in entries
                if t_start <= gemini_budget._entry_ts(e) <= eval_ts
            )
            trail_pace = round((((trail_micros / 1_000_000.0) / lim_usd) * 100.0) / (dt_sec / 86400.0), 2)
        w["period_avg_pace_pct_per_day"] = period_avg
        w["trailing_pace_pct_per_day"] = trail_pace
        w["trailing_window_hours"] = trail_hours
        w["active_windows_count"] = active_wins
        out[win] = w
    return out
