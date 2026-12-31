#!/usr/bin/env python3
"""agy_nexus.hourly_horizons — 24-Hour Span Average, IQR Bands, Trailing 7d/5h, Model Breakdown & Dayparts."""

from __future__ import annotations

from datetime import date, timedelta
import math
import re
from typing import Any

DAYPART_SPECS: tuple[tuple[str, str, str, int, int], ...] = (
    ("overnight", "Overnight", "00h–05h", 0, 5),
    ("morning", "Morning", "06h–11h", 6, 11),
    ("afternoon", "Afternoon", "12h–17h", 12, 17),
    ("evening", "Evening", "18h–23h", 18, 23),
)
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_MODEL_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]*$", re.IGNORECASE)
_HOST_SUFFIXES = (".lan", ".local", ".net", ".com", ".org", ".io", ".dev", ".internal")


def _safe_pos_int(raw: Any) -> int:
    if isinstance(raw, bool) or raw is None:
        return 0
    try:
        val = int(raw)
        return val if val > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _parse_slot_key(sl_k: Any) -> tuple[str, int] | None:
    if not isinstance(sl_k, str) or len(sl_k) < 13 or sl_k[10] != "T":
        return None
    ds = sl_k[:10]
    try:
        hr = int(sl_k[11:13])
    except ValueError:
        return None
    return (ds, hr) if 0 <= hr <= 23 else None


def _is_canonical_model_key(mk: Any, model_labels: dict[str, str] | None = None) -> bool:
    if not isinstance(mk, str) or not mk or "/" in mk or "\\" in mk or " " in mk:
        return False
    if _UUID_RE.match(mk):
        return False
    low = mk.lower()
    if ".." in low or low.endswith(_HOST_SUFFIXES):
        return False
    if model_labels and mk in model_labels:
        return True
    return bool(_MODEL_SLUG_RE.match(mk))


def _collect_slot_grid(
    s1_steps: dict[str, int] | None,
    s1_toks: dict[str, int] | None,
    lo_iso: str,
    hi_iso: str,
    *,
    exclude_keys: set[str] | None = None,
) -> tuple[dict[str, dict[int, tuple[int, int]]], set[str]]:
    """Aggregate active (date, hour) -> (steps, tokens) pairs within [lo_iso, hi_iso]."""
    st_map, tk_map = s1_steps or {}, s1_toks or {}
    excl = exclude_keys or set()
    by_day: dict[str, dict[int, list[int]]] = {}
    counted_slots: set[str] = set()
    for sl_k in set(st_map.keys()) | set(tk_map.keys()):
        parsed = _parse_slot_key(sl_k)
        if parsed is None:
            continue
        ds, hr = parsed
        if not (lo_iso <= ds <= hi_iso):
            continue
        canon_k = f"{ds}T{hr:02d}"
        if sl_k in excl or canon_k in excl:
            continue
        st = _safe_pos_int(st_map.get(sl_k))
        tk = _safe_pos_int(tk_map.get(sl_k))
        if st <= 0 and tk <= 0:
            continue
        counted_slots.add(canon_k)
        cell = by_day.setdefault(ds, {}).setdefault(hr, [0, 0])
        cell[0] += st
        cell[1] += tk
    frozen = {ds: {hr: (vals[0], vals[1]) for hr, vals in hrs.items()} for ds, hrs in by_day.items()}
    return frozen, counted_slots


def _percentile_linear(sorted_vals: list[int], q: float) -> int:
    """Linear-interpolated percentile (R-7 / numpy default) rounded to int."""
    n = len(sorted_vals)
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return int(round(sorted_vals[lo]))
    frac = pos - lo
    return int(round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac))


def _summarize_metric(
    day_hours: dict[str, dict[int, tuple[int, int]]],
    metric_idx: int,
    active_days_by_hour: list[int],
    *,
    is_live: bool,
    has_7d: bool,
    live_7d_hours: dict[str, dict[int, tuple[int, int]]],
    last_5h_vals: list[int | None],
) -> tuple[dict[str, Any], list[int]]:
    """Compute span_avg, last_7d_avg, last_5h, p25, p75 for steps (idx=0) or tokens (idx=1)."""
    span_avg: list[float] = []
    p25: list[int | None] = []
    p75: list[int | None] = []
    last_7d_avg: list[float] | None = [] if (is_live and has_7d) else None
    nz_counts: list[int] = []

    for h in range(24):
        nz_obs = sorted(
            vals[metric_idx]
            for dmap in day_hours.values()
            if h in dmap and (vals := dmap[h])[metric_idx] > 0
        )
        nz_counts.append(len(nz_obs))
        span_avg.append(round(sum(nz_obs) / len(nz_obs), 1) if nz_obs else 0.0)
        if active_days_by_hour[h] >= 4 and len(nz_obs) >= 4:
            p25.append(_percentile_linear(nz_obs, 0.25))
            p75.append(_percentile_linear(nz_obs, 0.75))
        else:
            p25.append(None)
            p75.append(None)

        if last_7d_avg is not None:
            obs_7d = [
                vals[metric_idx]
                for dmap in live_7d_hours.values()
                if h in dmap and (vals := dmap[h])[metric_idx] > 0
            ]
            last_7d_avg.append(round(sum(obs_7d) / len(obs_7d), 1) if obs_7d else 0.0)

    return {
        "span_avg": span_avg,
        "last_7d_avg": last_7d_avg,
        "last_5h": last_5h_vals,
        "p25": p25,
        "p75": p75,
    }, nz_counts


def _compute_last_5h(
    s1_steps: dict[str, int] | None,
    s1_toks: dict[str, int] | None,
    trailing_steps: dict[str, int] | None,
    trailing_toks: dict[str, int] | None,
    s_iso: str,
    e_iso: str,
    today_d: date,
    now_hour: int,
    is_live: bool,
    exclude_keys: set[str] | None = None,
) -> tuple[bool, list[int | None], list[int | None]]:
    """Populate 5 trailing hours ending at now_hour with midnight wrap onto yesterday."""
    has_5h = bool(is_live and 0 <= now_hour <= 23)
    l5_toks: list[int | None] = [None] * 24
    l5_steps: list[int | None] = [None] * 24
    if not has_5h:
        return False, l5_toks, l5_steps

    excl = exclude_keys or set()
    today_iso = today_d.strftime("%Y-%m-%d")
    yest_iso = (today_d - timedelta(days=1)).strftime("%Y-%m-%d")
    st_src, tk_src = s1_steps or {}, s1_toks or {}
    for offset in range(5):
        h = (now_hour - offset) % 24
        ds_slot = yest_iso if h > now_hour else today_iso
        slot_k = f"{ds_slot}T{h:02d}"
        if slot_k in excl:
            continue
        if s_iso <= ds_slot <= e_iso:
            st_val = _safe_pos_int(st_src.get(slot_k)) or _safe_pos_int((trailing_steps or {}).get(slot_k))
            tk_val = _safe_pos_int(tk_src.get(slot_k)) or _safe_pos_int((trailing_toks or {}).get(slot_k))
        else:
            st_val = _safe_pos_int((trailing_steps if trailing_steps is not None else st_src).get(slot_k))
            tk_val = _safe_pos_int((trailing_toks if trailing_toks is not None else tk_src).get(slot_k))
        l5_steps[h] = st_val
        l5_toks[h] = tk_val
    return (any(v is not None for v in l5_steps) or any(v is not None for v in l5_toks)), l5_toks, l5_steps


def _build_by_model(
    s1_mod_steps: dict[str, dict[str, int]] | None,
    s1_mod_toks: dict[str, dict[str, int]] | None,
    s_iso: str,
    e_iso: str,
    tok_denom_by_hour: list[int],
    stp_denom_by_hour: list[int],
    model_labels: dict[str, str] | None,
) -> dict[str, dict[str, Any]]:
    """Build sparse per-model 24h span averages omitting models with zero activity."""
    m_st_map, m_tk_map = s1_mod_steps or {}, s1_mod_toks or {}
    labels = model_labels or {}
    out: dict[str, dict[str, Any]] = {}
    for mk in sorted(set(m_st_map.keys()) | set(m_tk_map.keys())):
        if not _is_canonical_model_key(mk, labels):
            continue
        day_hours, _ = _collect_slot_grid(m_st_map.get(mk), m_tk_map.get(mk), s_iso, e_iso)
        if not day_hours:
            continue
        tok_avgs: list[float] = []
        stp_avgs: list[float] = []
        for h in range(24):
            h_stp = [dmap[h][0] for dmap in day_hours.values() if h in dmap and dmap[h][0] > 0]
            h_tok = [dmap[h][1] for dmap in day_hours.values() if h in dmap and dmap[h][1] > 0]
            d_stp = stp_denom_by_hour[h] if stp_denom_by_hour[h] > 0 else len(h_stp)
            d_tok = tok_denom_by_hour[h] if tok_denom_by_hour[h] > 0 else len(h_tok)
            stp_avgs.append(round(sum(h_stp) / d_stp, 1) if (h_stp and d_stp > 0) else 0.0)
            tok_avgs.append(round(sum(h_tok) / d_tok, 1) if (h_tok and d_tok > 0) else 0.0)
        if any(v > 0 for v in tok_avgs) or any(v > 0 for v in stp_avgs):
            out[mk] = {
                "label": str(labels.get(mk) or mk),
                "tokens_span_avg": tok_avgs,
                "steps_span_avg": stp_avgs,
            }
    return out


def _build_dayparts(tok_totals: dict[str, Any], stp_totals: dict[str, Any]) -> list[dict[str, Any]]:
    """Aggregate 24h totals into 4 canonical 6h daypart summaries."""
    tok_span, stp_span = tok_totals["span_avg"], stp_totals["span_avg"]
    tok_7d, stp_7d = tok_totals["last_7d_avg"], stp_totals["last_7d_avg"]
    tok_5h, stp_5h = tok_totals["last_5h"], stp_totals["last_5h"]
    dayparts: list[dict[str, Any]] = []
    for dp_id, label, rng, lo, hi in DAYPART_SPECS:
        t_sp = round(sum(tok_span[lo : hi + 1]), 1)
        s_sp = round(sum(stp_span[lo : hi + 1]), 1)
        t_7d = round(sum(tok_7d[lo : hi + 1]), 1) if tok_7d is not None else None
        s_7d = round(sum(stp_7d[lo : hi + 1]), 1) if stp_7d is not None else None
        t_5h_vals = [v for v in tok_5h[lo : hi + 1] if v is not None]
        s_5h_vals = [v for v in stp_5h[lo : hi + 1] if v is not None]
        t_5h = sum(t_5h_vals) if t_5h_vals else None
        s_5h = sum(s_5h_vals) if s_5h_vals else None
        if (t_5h or 0) <= 0 and (s_5h or 0) <= 0:
            t_5h = s_5h = None
        dayparts.append({
            "id": dp_id,
            "label": label,
            "range": rng,
            "hours": [lo, hi],
            "tokens_span_avg": t_sp,
            "steps_span_avg": s_sp,
            "tok_per_step": round(t_sp / s_sp, 1) if s_sp > 0 else 0.0,
            "tokens_7d_avg": t_7d,
            "steps_7d_avg": s_7d,
            "tokens_7d_delta_pct": round(((t_7d - t_sp) / t_sp) * 100.0, 1) if (t_sp > 0 and t_7d is not None) else None,
            "steps_7d_delta_pct": round(((s_7d - s_sp) / s_sp) * 100.0, 1) if (s_sp > 0 and s_7d is not None) else None,
            "tokens_5h": t_5h,
            "steps_5h": s_5h,
        })
    return dayparts


def extract_trailing_live_s1(
    conv_cache: dict[str, dict[str, Any]] | None,
    today_d: date,
) -> tuple[dict[str, int], dict[str, int]]:
    """Extract true-1h live slot_1h_steps and slot_1h_tokens across [today_d - 6d, today_d]."""
    lo_iso = (today_d - timedelta(days=6)).strftime("%Y-%m-%d")
    hi_iso = today_d.strftime("%Y-%m-%d")
    steps_out: dict[str, int] = {}
    toks_out: dict[str, int] = {}
    for cdata in (conv_cache or {}).values():
        if not isinstance(cdata, dict):
            continue
        s1_st = cdata.get("slot_1h_steps")
        if isinstance(s1_st, dict):
            for sl_k, raw_v in s1_st.items():
                parsed = _parse_slot_key(sl_k)
                if parsed is not None and lo_iso <= parsed[0] <= hi_iso:
                    if (val := _safe_pos_int(raw_v)) > 0:
                        canon_k = f"{parsed[0]}T{parsed[1]:02d}"
                        steps_out[canon_k] = steps_out.get(canon_k, 0) + val
        s1_tk = cdata.get("slot_1h_tokens") if isinstance(cdata.get("slot_1h_tokens"), dict) else cdata.get("slot_1h_toks")
        if isinstance(s1_tk, dict):
            for sl_k, raw_v in s1_tk.items():
                parsed = _parse_slot_key(sl_k)
                if parsed is not None and lo_iso <= parsed[0] <= hi_iso:
                    if (val := _safe_pos_int(raw_v)) > 0:
                        canon_k = f"{parsed[0]}T{parsed[1]:02d}"
                        toks_out[canon_k] = toks_out.get(canon_k, 0) + val
    return steps_out, toks_out


def compute_hourly_horizons(
    s1_steps: dict[str, int],
    s1_toks: dict[str, int],
    start_d: date,
    end_d: date,
    today_d: date,
    now_hour: int,
    *,
    s1_mod_steps: dict[str, dict[str, int]] | None = None,
    s1_mod_toks: dict[str, dict[str, int]] | None = None,
    trailing_live_steps: dict[str, int] | None = None,
    trailing_live_toks: dict[str, int] | None = None,
    interpolated_6h_keys: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
    model_labels: dict[str, str] | None = None,
    active_days_count: int | None = None,
    is_live_window: bool | None = None,
) -> dict[str, Any]:
    """Compute 24h hourly horizons with span avg, p25/p75 IQR, live 7d/5h overlays, model breakdown & dayparts."""
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    is_live = bool(is_live_window) if is_live_window is not None else (start_d <= today_d <= end_d)
    eff_now_hour = int(now_hour)
    interp_set = {f"{p[0]}T{p[1]:02d}" for k in (interpolated_6h_keys or ()) if (p := _parse_slot_key(str(k))) is not None}

    day_hours, counted_slots = _collect_slot_grid(s1_steps, s1_toks, s_iso, e_iso)
    interp_cnt = sum(1 for k in counted_slots if k in interp_set)
    has_6h_interp = interp_cnt > 0
    interp_share_pct = round((interp_cnt / len(counted_slots)) * 100.0, 1) if (has_6h_interp and counted_slots) else 0.0

    active_days_by_hour = [sum(1 for dmap in day_hours.values() if h in dmap) for h in range(24)]
    hourly_days = len(day_hours)
    eff_active_days = max(hourly_days, int(active_days_count)) if (active_days_count is not None and int(active_days_count) > 0) else hourly_days

    if is_live:
        src_7d_st = s1_steps if (trailing_live_steps is None and trailing_live_toks is None) else trailing_live_steps
        src_7d_tk = s1_toks if (trailing_live_steps is None and trailing_live_toks is None) else trailing_live_toks
        lo_7d = (today_d - timedelta(days=6)).strftime("%Y-%m-%d")
        hi_7d = today_d.strftime("%Y-%m-%d")
        live_7d_hours, live_7d_slots = _collect_slot_grid(src_7d_st, src_7d_tk, lo_7d, hi_7d, exclude_keys=interp_set)
        has_last_7d = bool(live_7d_slots)
    else:
        live_7d_hours, has_last_7d = {}, False

    has_last_5h, l5_toks, l5_steps = _compute_last_5h(
        s1_steps, s1_toks, trailing_live_steps, trailing_live_toks, s_iso, e_iso, today_d, eff_now_hour, is_live,
        exclude_keys=interp_set,
    )
    tok_totals, tok_nz_days = _summarize_metric(
        day_hours, 1, active_days_by_hour, is_live=is_live, has_7d=has_last_7d, live_7d_hours=live_7d_hours, last_5h_vals=l5_toks,
    )
    stp_totals, stp_nz_days = _summarize_metric(
        day_hours, 0, active_days_by_hour, is_live=is_live, has_7d=has_last_7d, live_7d_hours=live_7d_hours, last_5h_vals=l5_steps,
    )
    by_model = _build_by_model(
        s1_mod_steps, s1_mod_toks, s_iso, e_iso, tok_nz_days, stp_nz_days, model_labels,
    )
    return {
        "hours": [f"{h:02d}h" for h in range(24)],
        "is_live": is_live,
        "has_last_7d": has_last_7d,
        "has_last_5h": has_last_5h,
        "now_hour": eff_now_hour if (is_live and 0 <= eff_now_hour <= 23) else None,
        "has_6h_interpolated": has_6h_interp,
        "interpolated_6h_share_pct": interp_share_pct,
        "active_days_count": eff_active_days,
        "active_days_by_hour": active_days_by_hour,
        "totals": {"tokens": tok_totals, "steps": stp_totals},
        "by_model": by_model,
        "dayparts": _build_dayparts(tok_totals, stp_totals),
    }
