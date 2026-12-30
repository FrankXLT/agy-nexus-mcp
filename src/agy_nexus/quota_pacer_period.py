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


def compute_monotonic_burn_from_series(series: list[tuple[float, float]]) -> float:
    """Sum downward remaining_pct drops across consecutive (ts, remaining_pct) points."""
    if len(series) < 2:
        return 0.0
    return sum(max(0.0, series[i - 1][1] - series[i][1]) for i in range(1, len(series)))


def compute_trailing_pace(
    masked_act: list[dict[str, Any]],
    eval_ts: float,
    started_ts: float | None,
    win: str,
    *,
    standby: bool = False,
    cold_start: bool | None = None,
) -> float | None:
    """Compute monotonic downward trailing burn pace (%/day) over 1h (5h) or 24h (7d)."""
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
    dt_days = (t_end - t_start) / 86400.0
    if dt_days <= 0.0:
        return 0.0
    window_series = [(t_start, _interp_remaining(series, t_start))]
    window_series.extend((t, r) for t, r in series if t_start < t < t_end)
    window_series.append((t_end, _interp_remaining(series, t_end)))
    return round(compute_monotonic_burn_from_series(window_series) / dt_days, 2)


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
    from agy_nexus.model_pricing import get_placeholder_map
    from agy_nexus.quota_curve import resolve_hourly_model_pool

    specs, ph_map = get_model_specs_map(), get_placeholder_map()
    want_pool = "google" if str(pool).lower() == "google" else "claude"
    slot_totals: dict[str, int] = {}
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
                if resolve_hourly_model_pool(str(mk), specs=specs, placeholder_map=ph_map) == want_pool:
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


def _extract_raw_cycle_points(cyc: dict[str, Any], *, is_active: bool = False, eval_ts: float | None = None) -> tuple[list[tuple[float, float]], float | None, bool]:
    started_ts = _parse_utc_epoch(cyc.get("started_ts") if cyc.get("started_ts") is not None else cyc.get("started_at"))
    opened_early = bool(cyc.get("opened_by_early_refill") or cyc.get("early_refill_detected") or (cyc.get("early_refill") and cyc.get("closed_reason") != "early_refill"))
    raw_pts = cyc.get("active_curve") if isinstance(cyc.get("active_curve"), list) else cyc.get("points")
    pts = _extract_curve_series(raw_pts or [], started_ts)
    if is_active and eval_ts is not None:
        pts = [(t, r) for t, r in pts if t <= float(eval_ts) + 1e-3]
    return pts, started_ts, opened_early


def extract_cycle_obs_points(cyc: dict[str, Any], *, is_active: bool = False, eval_ts: float | None = None) -> tuple[list[tuple[float, float]], bool]:
    """Return (sorted_ts_rem_pairs, opened_early), prepending (started_ts, 100.0) when natural."""
    pts, started_ts, opened_early = _extract_raw_cycle_points(cyc, is_active=is_active, eval_ts=eval_ts)
    if not opened_early and started_ts is not None and (not pts or pts[0][0] > started_ts + 1e-3):
        pts = [(started_ts, 100.0), *pts]
    return pts, opened_early


def measure_cycle_in_span(cyc: dict[str, Any], span_start: float, span_end: float, *, is_active: bool = False, eval_ts: float | None = None) -> tuple[float, float | None, float | None, int]:
    """Slice a cycle to [span_start, span_end] and return (burn, t0, t1, obs_in_span)."""
    raw_pts, started_ts, opened_early = _extract_raw_cycle_points(cyc, is_active=is_active, eval_ts=eval_ts)
    obs_in_span = sum(1 for t, _ in raw_pts if span_start <= t <= span_end)
    pts = [(started_ts, 100.0), *raw_pts] if (not opened_early and started_ts is not None and (not raw_pts or raw_pts[0][0] > started_ts + 1e-3)) else raw_pts
    if not pts or span_end < span_start:
        return 0.0, None, None, obs_in_span
    in_pts = [(t, r) for t, r in pts if span_start <= t <= span_end]
    has_before, has_after = pts[0][0] < span_start, pts[-1][0] > span_end
    sliced: list[tuple[float, float]] = []
    if has_before and (in_pts or has_after) and (not in_pts or in_pts[0][0] > span_start):
        sliced.append((span_start, _interp_remaining(pts, span_start)))
    sliced.extend(in_pts)
    if has_after and (in_pts or has_before) and (not in_pts or in_pts[-1][0] < span_end):
        sliced.append((span_end, _interp_remaining(pts, span_end)))
    if not sliced:
        return 0.0, None, None, obs_in_span
    if len(sliced) >= 2:
        burn = compute_monotonic_burn_from_series(sliced)
    elif not opened_early and pts[0][0] >= span_start:
        burn = max(0.0, 100.0 - sliced[0][1])
    else:
        burn = 0.0
    return burn, sliced[0][0], sliced[-1][0], obs_in_span


def _merged_interval_seconds(intervals: list[tuple[float, float]]) -> float:
    if not intervals:
        return 0.0
    ordered = sorted(intervals)
    ms, me = ordered[0]
    total = 0.0
    for s, e in ordered[1:]:
        if s <= me:
            me = max(me, e)
        else:
            total += me - ms
            ms, me = s, e
    return total + (me - ms)


def apply_period_pacer_fields(buckets_out: dict[str, dict[str, Any]], raw_buckets: dict[str, dict[str, Any]], bounds: dict[str, Any], eval_ts: float, *, bg_dir: Path | None = None) -> None:
    """Filter closed_cycles to bounds and compute monotonic period burn, samples, and pace."""
    span_start, span_end = float(bounds["span_start_ts"]), float(bounds["span_end_ts"])
    for bid, b_out in buckets_out.items():
        raw_b = raw_buckets.get(bid) if isinstance(raw_buckets.get(bid), dict) else {}
        filtered_closed = [c for c in (b_out.get("closed_cycles") or []) if isinstance(c, dict) and _overlaps_span(*_cycle_epoch_bounds(c), span_start, span_end)]
        b_out["closed_cycles"] = filtered_closed
        cycle_entries: list[tuple[dict[str, Any], bool, float]] = [(c, False, float(eval_ts)) for c in filtered_closed]
        act_raw = raw_b.get("active_cycle") if isinstance(raw_b.get("active_cycle"), dict) else None
        active_overlaps = False
        if act_raw is not None:
            if b_out.get("standby"):
                act_rt = _parse_utc_epoch(act_raw.get("reset_epoch") if act_raw.get("reset_epoch") is not None else act_raw.get("reset_time"))
                if act_rt is not None:
                    act_eval_ts = min(float(eval_ts), act_rt)
                else:
                    raw_act_pts, _ = extract_cycle_obs_points(act_raw)
                    act_eval_ts = min(float(eval_ts), raw_act_pts[-1][0]) if raw_act_pts else float(eval_ts)
            else:
                act_eval_ts = float(eval_ts)
            act_pts, _ = extract_cycle_obs_points(act_raw, is_active=True, eval_ts=act_eval_ts)
            act_start = _parse_utc_epoch(act_raw.get("started_ts") if act_raw.get("started_ts") is not None else act_raw.get("started_at"))
            if act_start is None and act_pts:
                act_start = act_pts[0][0]
            act_end = max(act_eval_ts, act_pts[-1][0]) if act_pts else (act_start if act_start is not None else act_eval_ts)
            if _overlaps_span(act_start, act_end, span_start, span_end):
                active_overlaps = True
                cycle_entries.append((act_raw, True, act_eval_ts))
        elif not b_out.get("standby") and isinstance(b_out.get("active_curve"), list) and b_out["active_curve"]:
            fb_act = {"active_curve": [p for p in b_out["active_curve"] if isinstance(p, dict) and not p.get("is_backfilled")], "early_refill_detected": bool(b_out.get("early_refill_detected"))}
            act_pts, _ = extract_cycle_obs_points(fb_act, is_active=True, eval_ts=eval_ts)
            if act_pts and _overlaps_span(act_pts[0][0], max(float(eval_ts), act_pts[-1][0]), span_start, span_end):
                active_overlaps = True
                cycle_entries.append((fb_act, True, float(eval_ts)))

        cumulative_burn, active_burn, active_cycle_count, total_obs_in_span = 0.0, 0.0, 0, 0
        intervals: list[tuple[float, float]] = []
        for cyc, is_act, cyc_eval_ts in cycle_entries:
            burn, t0, t1, obs_cnt = measure_cycle_in_span(cyc, span_start, span_end, is_active=is_act, eval_ts=cyc_eval_ts)
            cumulative_burn += burn
            total_obs_in_span += obs_cnt
            if burn > 0.1 and t0 is not None and t1 is not None and t1 > t0:
                active_burn += burn
                active_cycle_count += 1
                intervals.append((t0, t1))

        active_elapsed_days = _merged_interval_seconds(intervals) / 86400.0
        cum_val = round(cumulative_burn, 2) if (total_obs_in_span > 0 or filtered_closed or active_overlaps) else None
        b_out["active_cycle_count"] = active_cycle_count
        b_out["bridged_cycles_count"] = 0
        b_out["period_sample_count"] = total_obs_in_span
        b_out["cumulative_used_pct"] = cum_val
        b_out["period_cumulative_used_pct"] = cum_val
        b_out["period_avg_pace_pct_per_day"] = round(active_burn / active_elapsed_days, 2) if (active_elapsed_days > 0.0 and active_burn > 0.1) else None


def build_stitched_window_samples(cycles: list[dict[str, Any]], win: str) -> list[tuple[float, float, float]]:
    """Stitch early_refill chains into continuous 5h/7d windows and emit (el_pct, el_h, eff_rem)."""
    win_secs = float(WINDOW_SECONDS.get(win, 18000))
    prepared: list[tuple[float, dict[str, Any], list[tuple[float, float]], bool]] = []
    for cyc in cycles:
        if not isinstance(cyc, dict):
            continue
        pts, opened_early = extract_cycle_obs_points(cyc)
        started_ts = _parse_utc_epoch(cyc.get("started_ts") if cyc.get("started_ts") is not None else cyc.get("started_at"))
        if not pts and started_ts is None:
            continue
        prepared.append((started_ts if started_ts is not None else pts[0][0], cyc, pts, opened_early))
    prepared.sort(key=lambda item: item[0])

    samples: list[tuple[float, float, float]] = []
    w_start: float | None = None
    cum_burn, prev_rem, prev_closed_early, prev_close_ts = 0.0, 100.0, False, None
    for cyc_start, cyc, pts, opened_early in prepared:
        close_ts = _parse_utc_epoch(cyc.get("close_ts") if cyc.get("close_ts") is not None else cyc.get("closed_at"))
        if not pts:
            prev_closed_early = bool(cyc.get("early_refill") or cyc.get("closed_reason") == "early_refill")
            prev_close_ts = close_ts
            continue
        contiguous_er = prev_closed_early and prev_close_ts is not None and abs(cyc_start - prev_close_ts) <= 300.0
        is_er_chain = opened_early or contiguous_er
        if w_start is None or not is_er_chain:
            w_start = cyc_start
            cum_burn, prev_rem = 0.0, (100.0 if not opened_early else pts[0][1])
        for ts, rem in pts:
            if is_er_chain and ts >= w_start + win_secs:
                while ts >= w_start + win_secs:
                    w_start += win_secs
                cum_burn, prev_rem = 0.0, rem
            cum_burn += max(0.0, prev_rem - rem)
            prev_rem = rem
            el_h = round(max(0.0, (ts - w_start) / 3600.0), 4)
            el_pct = round(max(0.0, min(100.0, ((ts - w_start) / win_secs) * 100.0)), 2)
            samples.append((el_pct, el_h, round(max(0.0, min(100.0, 100.0 - cum_burn)), 2)))
        prev_closed_early = bool(cyc.get("early_refill") or cyc.get("closed_reason") == "early_refill")
        prev_close_ts = close_ts
    return samples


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
        status = gemini_budget.get_budget_status(now_ts=eval_ts, quota_info=eff_qinfo, bg_dir=eff_bg, persist_expired=False)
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
