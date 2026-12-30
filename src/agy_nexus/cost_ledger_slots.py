#!/usr/bin/env python3
"""agy_nexus.cost_ledger_slots — Sum-Preserving 6h Archived Ledger Slot Distribution."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

SLOT_6H_KEYS: tuple[str, ...] = ("00", "06", "12", "18")
_DEFAULT_WEIGHTS: tuple[int, ...] = (15, 30, 35, 20)


def _safe_signed_int(raw: Any) -> int:
    """Coerce raw value to int, rejecting bool, None, and non-finite floats."""
    if isinstance(raw, bool) or raw is None:
        return 0
    if isinstance(raw, float) and not math.isfinite(raw):
        return 0
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return 0


def _safe_nonneg_int(raw: Any) -> int:
    """Coerce raw value to a non-negative int, rejecting bool, None, and non-finite floats."""
    return max(0, _safe_signed_int(raw))


def resolve_effective_now(today_iso: str = "", now_hour: int | None = None) -> tuple[str, int]:
    """Return (today_iso, now_hour) using DISPLAY_TZ (UTC fallback) when omitted."""
    if today_iso:
        return today_iso, (23 if now_hour is None else int(now_hour))
    try:
        from agy_nexus.telemetry_scanner import DISPLAY_TZ
        eff_tz = DISPLAY_TZ
    except Exception:
        eff_tz = timezone.utc
    now_loc = datetime.now(eff_tz)
    return now_loc.date().isoformat(), (int(now_loc.hour) if now_hour is None else int(now_hour))


def init_s1_buckets(m_keys: tuple[str, ...] | list[str]) -> dict[str, Any]:
    """Initialize slot series dictionaries for archived ledger aggregation."""
    return {
        "s1_tot_steps": {}, "s1_tot_toks": {}, "s1_tot_cost": {},
        "s1_mod_steps": {k: {} for k in m_keys}, "s1_mod_toks": {k: {} for k in m_keys},
        "s1_mod_cost": {k: {} for k in m_keys},
        "s1_sub_steps": {}, "s1_sub_toks": {}, "s1_sub_cost": {}, "s1_ws_steps": {},
    }


def extract_day_slot_6h(cdata: dict[str, Any], ds: str) -> dict[str, int]:
    """Sum hourly slot_1h_steps for date ds into non-zero 6h buckets ('00','06','12','18')."""
    s1_steps = cdata.get("slot_1h_steps")
    if not isinstance(s1_steps, dict) or not s1_steps or not ds:
        return {}
    prefix = f"{ds}T"
    expected_len = len(prefix) + 2
    buckets: dict[str, int] = {}
    for k, v in s1_steps.items():
        if not isinstance(k, str) or len(k) != expected_len or not k.startswith(prefix):
            continue
        try:
            hr = int(k[len(prefix):])
        except (TypeError, ValueError):
            continue
        val = _safe_nonneg_int(v)
        if 0 <= hr <= 23 and val > 0:
            sk = f"{(hr // 6) * 6:02d}"
            buckets[sk] = buckets.get(sk, 0) + val
    return {sk: buckets[sk] for sk in SLOT_6H_KEYS if buckets.get(sk, 0) > 0}


def extract_session_day_weights(entry: dict[str, Any], ds: str) -> dict[str, int] | None:
    """Read persisted non-zero 6h slot weights for date ds from an archived ledger entry."""
    by_6h = entry.get("by_slot_6h")
    day_w = by_6h.get(ds) if isinstance(by_6h, dict) else None
    if not isinstance(day_w, dict) or not day_w:
        return None
    out: dict[str, int] = {}
    for sk in SLOT_6H_KEYS:
        iv = _safe_nonneg_int(day_w.get(sk))
        if iv > 0:
            out[sk] = iv
    return out or None


def split_int_by_weights(
    total: int, weights: list[int], keys: list[str], remainder_key: str,
) -> dict[str, int]:
    """Split integer total proportionally across keys, placing exact remainder into remainder_key."""
    if not keys:
        return {}
    eff_w = [_safe_nonneg_int(w) for w in weights]
    if len(eff_w) != len(keys) or sum(eff_w) <= 0:
        eff_w = [1] * len(keys)
    w_sum = sum(eff_w)
    tot = _safe_signed_int(total)
    sign, mag = (-1 if tot < 0 else 1), abs(tot)
    out = {k: sign * ((mag * w) // w_sum) for k, w in zip(keys, eff_w)}
    rem_k = remainder_key if remainder_key in out else keys[-1]
    out[rem_k] += tot - sum(out.values())
    return out


def distribute_day_to_6h_slots(
    ds: str, steps: int, tokens: int, cost_micros: int, fcost_micros: int,
    *, slot_weights: dict[str, int] | None = None, today_iso: str = "", now_hour: int = 23,
) -> list[tuple[str, int, int, int, int]]:
    """Distribute daily metrics across active 6h slots with zero drift on every metric."""
    is_today = bool(today_iso and ds == today_iso)
    active_pairs = [(sk, dw) for sk, dw in zip(SLOT_6H_KEYS, _DEFAULT_WEIGHTS) if not (is_today and int(sk) > now_hour)]
    if not active_pairs:
        active_pairs = [("00", _DEFAULT_WEIGHTS[0])]
    active_keys = [sk for sk, _ in active_pairs]
    weights = [dw for _, dw in active_pairs]
    if isinstance(slot_weights, dict):
        custom_w = [_safe_nonneg_int(slot_weights.get(sk)) for sk in active_keys]
        if sum(custom_w) > 0:
            weights = custom_w
    pos_keys = [sk for sk, w in zip(active_keys, weights) if w > 0]
    rem_k = "12" if "12" in pos_keys else (pos_keys[-1] if pos_keys else active_keys[-1])
    st_m = split_int_by_weights(steps, weights, active_keys, rem_k)
    tk_m = split_int_by_weights(tokens, weights, active_keys, rem_k)
    cm_m = split_int_by_weights(cost_micros, weights, active_keys, rem_k)
    fm_m = split_int_by_weights(fcost_micros, weights, active_keys, rem_k)
    return [(f"{ds}T{sk}", st_m[sk], tk_m[sk], cm_m[sk], fm_m[sk]) for sk in active_keys if st_m[sk] or tk_m[sk] or cm_m[sk] or fm_m[sk]]


def accumulate_day_model_to_6h_slots(
    s1: dict[str, Any], c_s1: tuple[dict[str, int], dict[str, int], dict[str, int]],
    ds: str, mk: str, ws_n: str, role: str, is_sub: bool,
    st: int, tk: int, cm: int, fm: int,
    *, slot_weights: dict[str, int] | None, today_iso: str, now_hour: int,
) -> None:
    """Fold one archived (date, model) record across active 6h slots into aggregate and session maps."""
    c_s1_st, c_s1_tk, c_s1_cs = c_s1
    for sl_k, s_st, s_tk, s_cm, _ in distribute_day_to_6h_slots(
        ds, st, tk, cm, fm, slot_weights=slot_weights, today_iso=today_iso, now_hour=now_hour,
    ):
        for k_s, val in (("s1_tot_steps", s_st), ("s1_tot_toks", s_tk), ("s1_tot_cost", s_cm)):
            s1[k_s][sl_k] = s1[k_s].get(sl_k, 0) + val
        for k_s, val in (("s1_mod_steps", s_st), ("s1_mod_toks", s_tk), ("s1_mod_cost", s_cm)):
            s1[k_s].setdefault(mk, {})[sl_k] = s1[k_s].get(mk, {}).get(sl_k, 0) + val
        s1["s1_ws_steps"].setdefault(ws_n, {})[sl_k] = s1["s1_ws_steps"].get(ws_n, {}).get(sl_k, 0) + s_st
        if is_sub:
            for k_s, val in (("s1_sub_steps", s_st), ("s1_sub_toks", s_tk), ("s1_sub_cost", s_cm)):
                s1[k_s].setdefault(role, {})[sl_k] = s1[k_s].get(role, {}).get(sl_k, 0) + val
        c_s1_st[sl_k], c_s1_tk[sl_k], c_s1_cs[sl_k] = c_s1_st.get(sl_k, 0) + s_st, c_s1_tk.get(sl_k, 0) + s_tk, c_s1_cs.get(sl_k, 0) + s_cm
