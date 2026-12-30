#!/usr/bin/env python3
"""agy_nexus.speed_cost — Effective-Dated Per-Run Cost, Cache Savings & Cohort Billing Rollups."""
from __future__ import annotations

from datetime import datetime, timezone
import math
from pathlib import Path
import statistics
from typing import Any

from agy_nexus.model_pricing import (
    _BUILTIN_IMAGE_MODELS,
    _resolve_rate_epoch_raw,
    split_estimated_tokens,
)
from agy_nexus.speed_helpers import _fin, _sint

_DEFAULT_WINDOW_5H_S = 18000.0
_DEFAULT_WINDOW_7D_S = 604800.0
_HORIZON_COST_KEYS = (
    "cost_usd",
    "avg_cost_usd",
    "median_cost_usd",
    "eff_usd_per_1m",
    "cache_saved_usd",
)


def epoch_to_display_date(ts: int | float, tz: Any = None) -> str:
    """Convert a Unix epoch timestamp to YYYY-MM-DD in DISPLAY_TZ (UTC fallback)."""
    eff_tz = tz
    if eff_tz is None:
        try:
            from agy_nexus.telemetry_scanner import DISPLAY_TZ

            eff_tz = DISPLAY_TZ
        except Exception:
            eff_tz = timezone.utc
    try:
        ts_f = float(ts)
        if not math.isfinite(ts_f):
            return ""
        return datetime.fromtimestamp(ts_f, tz=eff_tz).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _resolve_token_split(run: dict[str, Any]) -> tuple[int, int, int]:
    """Resolve (uncached_input, cached_input, output) token counts for a single run."""
    in_tok = max(0, _sint(run.get("_in")))
    cache_tok = max(0, _sint(run.get("_ch")))
    tot_tok = max(0, _sint(run.get("_tok")))
    out_raw = run.get("_out")
    if out_raw is None:
        if in_tok > 0:
            cached = max(0, min(cache_tok, in_tok))
            return in_tok - cached, cached, max(0, tot_tok - in_tok)
        if tot_tok > 0:
            return split_estimated_tokens(tot_tok)
        return 0, 0, 0
    out_tok = max(0, _sint(out_raw))
    if in_tok > 0:
        cached = max(0, min(cache_tok, in_tok))
        return in_tok - cached, cached, out_tok
    if out_tok == 0 and tot_tok > 0:
        return split_estimated_tokens(tot_tok)
    return 0, 0, out_tok


def _resolve_rate_tuple(
    model_key: str,
    date_iso: str,
    cache: dict[tuple[str, str], tuple[int, int, int]],
    *,
    bg_dir: Path | str | None = None,
) -> tuple[int, int, int]:
    """Cache and return (input_micros, output_micros, cache_read_micros) per (model, date)."""
    ck = (model_key, date_iso)
    if (hit := cache.get(ck)) is not None:
        return hit
    if not model_key or model_key in _BUILTIN_IMAGE_MODELS:
        rates = (0, 0, 0)
    else:
        ep, _ = _resolve_rate_epoch_raw(model_key, date_iso, forecast=False, bg_dir=bg_dir)
        if not ep:
            rates = (0, 0, 0)
        else:
            rates = (
                max(0, int(ep.get("input_micros") or 0)),
                max(0, int(ep.get("output_micros") or 0)),
                max(0, int(ep.get("cache_read_micros") or 0)),
            )
    cache[ck] = rates
    return rates


def attach_run_costs(
    runs: list[dict[str, Any]],
    *,
    bg_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Compute effective-dated USD cost (cu) and cache savings (cs) in-place on each run."""
    rate_cache: dict[tuple[str, str], tuple[int, int, int]] = {}
    has_cost = False
    sum_cu = 0.0
    sum_cs = 0.0
    for r in runs:
        if not isinstance(r, dict):
            continue
        model = str(r.get("m") or "")
        date_iso = epoch_to_display_date(int(_sint(r.get("ts"))))
        in_m, out_m, cache_m = _resolve_rate_tuple(model, date_iso, rate_cache, bg_dir=bg_dir)
        uncached, cached, out_tok = _resolve_token_split(r)
        cu_fix = r.get("_cu_fixed")
        if r.get("_arch") and cu_fix is not None and (cu_fix_f := _fin(cu_fix, -1.0)) >= 0.0:
            cu = round(cu_fix_f, 6)
        else:
            total_raw = uncached * in_m + out_tok * out_m + cached * cache_m
            cost_micros = 0 if total_raw <= 0 else (total_raw + 500_000) // 1_000_000
            cu = round(cost_micros / 1_000_000.0, 6)
        saved_micros = round(cached * max(0, in_m - cache_m) / 1_000_000) if cached > 0 else 0
        cs = round(saved_micros / 1_000_000.0, 6)
        r["cu"] = cu
        r["cs"] = cs
        if cu > 0.0:
            has_cost = True
        sum_cu += cu
        sum_cs += cs
    return {
        "has_cost_data": has_cost,
        "total_cost_usd": round(sum_cu, 6),
        "total_cache_saved_usd": round(sum_cs, 6),
    }


def _in_windows(item: dict[str, Any], w5: float, w7: float) -> tuple[bool, bool]:
    """Return (in_5h, in_7d) using finite _age_s or bucket label fallback."""
    age = _fin(item.get("_age_s"), math.nan)
    if math.isfinite(age):
        return age <= w5, age <= w7
    b_lbl = str(item.get("b") or "")
    return b_lbl == "5h", b_lbl in ("5h", "7d")


def summarize_cohort_cost(
    items: list[dict[str, Any]],
    window_5h_s: float = _DEFAULT_WINDOW_5H_S,
    window_7d_s: float = _DEFAULT_WINDOW_7D_S,
) -> dict[str, Any]:
    """Summarize USD cost, cache savings, mean/median run cost, $/1M tokens, and 5h/7d windows."""
    if not items:
        return {
            "cost_usd": 0.0,
            "cache_saved_usd": 0.0,
            "avg_cost_usd": None,
            "median_cost_usd": None,
            "eff_usd_per_1m": None,
            "cost_5h": 0.0,
            "cost_7d": 0.0,
        }
    w5 = _fin(window_5h_s, _DEFAULT_WINDOW_5H_S)
    w7 = _fin(window_7d_s, _DEFAULT_WINDOW_7D_S)
    cost_sum = 0.0
    saved_sum = 0.0
    cost_5h = 0.0
    cost_7d = 0.0
    tot_tok = 0
    cu_vals: list[float] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        cu_raw = item.get("cu", 0.0)
        cu = _fin(0.0 if cu_raw is None else cu_raw, math.nan)
        cs_raw = item.get("cs", 0.0)
        cs = _fin(0.0 if cs_raw is None else cs_raw, 0.0)
        if math.isfinite(cu):
            cu_vals.append(cu)
            cost_sum += cu
            in_5h, in_7d = _in_windows(item, w5, w7)
            if in_5h:
                cost_5h += cu
            if in_7d:
                cost_7d += cu
            tok_raw = item.get("_tok") if item.get("_tok") is not None else item.get("tk")
            tot_tok += max(0, _sint(tok_raw))
        saved_sum += cs
    n = len(cu_vals)
    cost_usd = round(cost_sum, 6)
    return {
        "cost_usd": cost_usd,
        "cache_saved_usd": round(saved_sum, 6),
        "avg_cost_usd": round(cost_usd / n, 6) if n > 0 else None,
        "median_cost_usd": round(statistics.median(cu_vals), 6) if n > 0 else None,
        "eff_usd_per_1m": round((cost_usd * 1_000_000.0) / tot_tok, 4) if tot_tok > 0 else None,
        "cost_5h": round(cost_5h, 6),
        "cost_7d": round(cost_7d, 6),
    }


def _apply_cohort_cost(
    row: dict[str, Any],
    items: list[dict[str, Any]],
    window_5h_s: float,
    window_7d_s: float,
) -> None:
    """Attach summarize_cohort_cost metrics onto row and its span/7d/5h horizon dicts."""
    w5 = _fin(window_5h_s, _DEFAULT_WINDOW_5H_S)
    w7 = _fin(window_7d_s, _DEFAULT_WINDOW_7D_S)
    summary = summarize_cohort_cost(items, window_5h_s=w5, window_7d_s=w7)
    row.update(summary)
    horizons = row.get("horizons")
    if not isinstance(horizons, dict):
        return
    if isinstance(horizons.get("span"), dict):
        for k in _HORIZON_COST_KEYS:
            horizons["span"][k] = summary[k]
    for h_key, idx in (("7d", 1), ("5h", 0)):
        h_slice = horizons.get(h_key)
        if not isinstance(h_slice, dict):
            continue
        sub_items = [x for x in items if _in_windows(x, w5, w7)[idx]]
        sub_sum = summarize_cohort_cost(sub_items, window_5h_s=w5, window_7d_s=w7)
        for k in _HORIZON_COST_KEYS:
            h_slice[k] = sub_sum[k]


def _filter_session_project(row: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Scope session items to row's project_id when both carry explicit project IDs."""
    pid = str(row.get("project_id") or "")
    if not pid or not items or not any(x.get("_pid") is not None for x in items):
        return items
    return [x for x in items if str(x.get("_pid") or "") == pid]


def attach_billing_cohorts(
    payload: dict[str, Any],
    sub_runs: list[dict[str, Any]],
    all_runs: list[dict[str, Any]],
    *,
    window_5h_s: float = _DEFAULT_WINDOW_5H_S,
    window_7d_s: float = _DEFAULT_WINDOW_7D_S,
) -> None:
    """Populate cost and cache-savings metrics onto speed cohort rows and horizon slices."""
    if not isinstance(payload, dict):
        return
    by_model_grp: dict[str, list[dict[str, Any]]] = {}
    by_role_grp: dict[str, list[dict[str, Any]]] = {}
    by_proj_grp: dict[str, list[dict[str, Any]]] = {}
    by_sess_grp: dict[str, list[dict[str, Any]]] = {}
    eff_sub_grp: dict[tuple[str, str], list[dict[str, Any]]] = {}
    eff_mod_grp: dict[tuple[str, str], list[dict[str, Any]]] = {}
    eff_proj_grp: dict[tuple[str, str], list[dict[str, Any]]] = {}
    eff_sess_grp: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for r in sub_runs:
        if not isinstance(r, dict):
            continue
        rk = str(r.get("r") or "")
        eff = str(r.get("e") or "")
        by_role_grp.setdefault(rk, []).append(r)
        if eff:
            eff_sub_grp.setdefault((rk, eff), []).append(r)

    for r in all_runs:
        if not isinstance(r, dict):
            continue
        mk = str(r.get("m") or "")
        pid = str(r.get("_pid") or r.get("p") or "")
        cid = str(r.get("_cid") or r.get("cid") or "")
        eff = str(r.get("e") or "")
        by_model_grp.setdefault(mk, []).append(r)
        by_proj_grp.setdefault(pid, []).append(r)
        if eff:
            eff_mod_grp.setdefault((mk, eff), []).append(r)
            eff_proj_grp.setdefault((pid, eff), []).append(r)
        if cid:
            by_sess_grp.setdefault(cid, []).append(r)
            if eff:
                eff_sess_grp.setdefault((cid, eff), []).append(r)

    for row in payload.get("by_model") or ():
        if isinstance(row, dict):
            key = str(row.get("key") or row.get("model_key") or "")
            _apply_cohort_cost(row, by_model_grp.get(key, []), window_5h_s, window_7d_s)
    for row in payload.get("by_role") or ():
        if isinstance(row, dict):
            key = str(row.get("key") or row.get("role_key") or "")
            _apply_cohort_cost(row, by_role_grp.get(key, []), window_5h_s, window_7d_s)
    for row in payload.get("by_project") or ():
        if isinstance(row, dict):
            key = str(row.get("key") or row.get("project_id") or "")
            _apply_cohort_cost(row, by_proj_grp.get(key, []), window_5h_s, window_7d_s)
    for row in payload.get("by_session") or ():
        if isinstance(row, dict):
            key = str(row.get("key") or row.get("conversation_id") or "")
            _apply_cohort_cost(row, _filter_session_project(row, by_sess_grp.get(key, [])), window_5h_s, window_7d_s)

    eff_med = payload.get("effort_medians")
    if isinstance(eff_med, dict):
        eff_specs = (
            ("subagents", eff_sub_grp, ("key", "role"), False),
            ("models", eff_mod_grp, ("key", "model_key"), False),
            ("projects", eff_proj_grp, ("key", "project_id"), False),
            ("sessions", eff_sess_grp, ("key", "conversation_id"), True),
        )
        for list_name, grp_map, key_fields, is_sess in eff_specs:
            for row in eff_med.get(list_name) or ():
                if not isinstance(row, dict):
                    continue
                ek = str(row.get(key_fields[0]) or row.get(key_fields[1]) or "")
                eff = str(row.get("effort") or "")
                items = grp_map.get((ek, eff), [])
                if is_sess:
                    items = _filter_session_project(row, items)
                _apply_cohort_cost(row, items, window_5h_s, window_7d_s)
