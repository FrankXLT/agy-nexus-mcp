#!/usr/bin/env python3
"""agy_nexus.stats_slices — Base-Bucket Series Rollups, Core Stage Stripping & Deferred Slice Extractors."""
from __future__ import annotations

from collections import OrderedDict
import copy
from datetime import date, timedelta
import json
import math
import threading
from typing import Any

from agy_nexus.speed_helpers import normalize_scatter_res, resolve_scatter_bucket

_EPOCH_DATE = date(1970, 1, 1)
_MON_EPOCH = 4  # 1970-01-05 is UTC Monday (day index 4), matching v9_bucket_rollup.js.
_STAGE_BYTES_MAX = 32
_STAGE_BYTES_LOCK = threading.Lock()
_STAGE_BYTES_CACHE: OrderedDict[tuple[Any, ...], bytes] = OrderedDict()

_SHORT_SPANS = frozenset({"24h", "day", "7d", "week", "last_7d"})
_MED_SPANS = frozenset({"30d", "month", "current_month", "last_month", "mtd", "quarter", "last_90d", "qtd"})
_LONG_SPANS = frozenset({"year", "ytd", "last_year", "52w", "all"})
_SCATTER_COHORTS = frozenset({"models", "subagents", "projects", "sessions", "billing", "all"})
_ASCII_KEYS = (
    "ascii_mobile_report", "ascii_quick_report", "ascii_rich_report",
    "ascii_report_default", "ascii_report_quick", "ascii_report_rich", "ascii_mobile_dashboard",
)


def _classify_span(tok: str) -> str:
    if not tok: return ""
    if tok in _SHORT_SPANS: return "1h"
    if tok in _MED_SPANS: return "6h"
    return "1d" if (tok in _LONG_SPANS or tok.startswith("year_")) else ""


def canonical_base_res(timeframe: str = "", horizon_mode: str = "", period: str = "") -> str:
    """Map timeframe, horizon_mode, and period to canonical base resolution ('1h', '6h', or '1d')."""
    for raw in (timeframe, period, horizon_mode):
        if hit := _classify_span(str(raw or "").strip().lower()): return hit
    return "6h"


def _bucket_key_for_step(label: str, step_hours: int) -> str:
    """Map an hourly or ISO slot label (e.g. 'YYYY-MM-DD HH:00') to a target step_hours bucket key."""
    s, step = str(label or "").strip(), max(1, int(step_hours))
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        day = s[:10]
        if step < 24 and len(s) >= 13 and s[10] in (" ", "T") and s[11:13].isdigit():
            return f"{day} {(int(s[11:13]) // step) * step:02d}:00"
        if step >= 24:
            if step >= 720: return f"{day[:7]}-01"
            if step in (48, 168, 336):
                try: dt = date.fromisoformat(day)
                except ValueError: return day
                day_num = (dt - _EPOCH_DATE).days
                if step == 48: return (_EPOCH_DATE + timedelta(days=(day_num // 2) * 2)).isoformat()
                mon_day = day_num - dt.weekday()
                b_day = mon_day if step == 168 else (((mon_day - _MON_EPOCH) // 14) * 14 + _MON_EPOCH)
                return (_EPOCH_DATE + timedelta(days=b_day)).isoformat()
            return day
    return s


def _build_bucket_map(dates: list[Any], target_step_hours: int) -> tuple[list[str], list[int]]:
    """Build ordered unique bucket date labels and input-to-output index mapping."""
    key_idx: dict[str, int] = {}
    new_dates: list[str] = []
    slot_to_idx: list[int] = []
    for d in dates:
        bk = _bucket_key_for_step(str(d), target_step_hours)
        if (idx := key_idx.get(bk)) is None:
            idx = len(new_dates)
            key_idx[bk] = idx
            new_dates.append(bk)
        slot_to_idx.append(idx)
    return new_dates, slot_to_idx


def _rollup_numeric_array(vals: Any, slot_to_idx: list[int], n_out: int, *, is_cost: bool = False) -> list[Any]:
    """Sum numeric series values into target buckets preserving exact int/cost totals."""
    if not isinstance(vals, (list, tuple)):
        return []
    n = min(len(vals), len(slot_to_idx))
    use_float = is_cost or any(isinstance(v, float) for v in vals[:n])
    if use_float:
        acc_f = [0.0] * n_out
        for i in range(n):
            v = vals[i]
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                acc_f[slot_to_idx[i]] += float(v)
        return [round(x, 6) if x else 0.0 for x in acc_f]
    acc_i = [0] * n_out
    for i in range(n):
        v = vals[i]
        if isinstance(v, int) and not isinstance(v, bool):
            acc_i[slot_to_idx[i]] += v
    return acc_i


def _copy_series_shallow(series: dict[str, Any]) -> dict[str, Any]:
    out = dict(series)
    for k in ("dates", "keys", "values", "token_values", "cost_values"):
        if isinstance(series.get(k), list):
            out[k] = list(series[k])
    for lk in ("layers", "token_layers", "cost_layers"):
        if isinstance(src := series.get(lk), dict):
            out[lk] = {mk: (list(v) if isinstance(v, list) else v) for mk, v in src.items()}
    for dk in ("labels", "totals"):
        if isinstance(series.get(dk), dict):
            out[dk] = dict(series[dk])
    return out


def rollup_series_to_step(series: dict[str, Any] | None, target_step_hours: int) -> dict[str, Any] | None:
    """Roll up a 1h velocity or layered series to target_step_hours without mutating input."""
    if series is None or not isinstance(series, dict):
        return series
    cur_step, dates, t_step = series.get("step_hours"), series.get("dates"), int(target_step_hours)
    if t_step <= 1 or not isinstance(cur_step, (int, float)) or isinstance(cur_step, bool) or int(cur_step) >= t_step or not isinstance(dates, list) or not dates:
        return _copy_series_shallow(series)
    new_dates, slot_to_idx = _build_bucket_map(dates, t_step)
    n_out, out = len(new_dates), _copy_series_shallow(series)
    out["dates"], out["step_hours"], out["resolution"] = new_dates, t_step, ("24h daily" if t_step == 24 else f"{t_step}h")
    if "cadence" in out:
        out["cadence"] = "daily" if t_step == 24 else f"{t_step}h"
    for k, is_cost in (("values", False), ("token_values", False), ("cost_values", True)):
        if isinstance(series.get(k), list):
            out[k] = _rollup_numeric_array(series[k], slot_to_idx, n_out, is_cost=is_cost)
    for lk, is_cost in (("layers", False), ("token_layers", False), ("cost_layers", True)):
        if isinstance(src_layers := series.get(lk), dict):
            out[lk] = {mk: (_rollup_numeric_array(arr, slot_to_idx, n_out, is_cost=is_cost) if isinstance(arr, (list, tuple)) else arr) for mk, arr in src_layers.items()}
    return out


def _rollup_proj_node(item: dict[str, Any], slot_to_idx: list[int], n_out: int) -> dict[str, Any]:
    node = dict(item)
    for k, is_cost in (("steps_series", False), ("tokens_series", False), ("cost_series", True)):
        if isinstance(item.get(k), list):
            node[k] = _rollup_numeric_array(item[k], slot_to_idx, n_out, is_cost=is_cost)
    if isinstance(ovf := item.get("overflow_sessions_series"), dict):
        ovf_c = dict(ovf)
        for k, is_cost in (("steps_series", False), ("tokens_series", False), ("cost_series", True)):
            if isinstance(ovf.get(k), list):
                ovf_c[k] = _rollup_numeric_array(ovf[k], slot_to_idx, n_out, is_cost=is_cost)
        node["overflow_sessions_series"] = ovf_c
    if isinstance(sess := item.get("sessions"), list):
        node["sessions"] = [_rollup_proj_node(s, slot_to_idx, n_out) if isinstance(s, dict) else s for s in sess]
    if isinstance(projs := item.get("projects"), list):
        node["projects"] = [_rollup_proj_node(cp, slot_to_idx, n_out) if isinstance(cp, dict) else cp for cp in projs]
    return node


def rollup_project_hierarchy(p_hier: dict[str, Any] | None, target_step_hours: int) -> dict[str, Any] | None:
    """Roll up project_hierarchy dates, top_projects, sessions, and other_projects to target_step_hours."""
    if p_hier is None or not isinstance(p_hier, dict):
        return p_hier
    cur_step, dates, t_step = p_hier.get("step_hours"), p_hier.get("dates"), int(target_step_hours)
    if t_step <= 1 or not isinstance(cur_step, (int, float)) or isinstance(cur_step, bool) or int(cur_step) >= t_step or not isinstance(dates, list) or not dates:
        return copy.deepcopy(p_hier)
    new_dates, slot_to_idx = _build_bucket_map(dates, t_step)
    n_out, out = len(new_dates), dict(p_hier)
    out["dates"], out["step_hours"], out["resolution"] = new_dates, t_step, ("24h daily" if t_step == 24 else f"{t_step}h")
    if isinstance(p_hier.get("top_projects"), list):
        out["top_projects"] = [_rollup_proj_node(p, slot_to_idx, n_out) if isinstance(p, dict) else p for p in p_hier["top_projects"]]
    if isinstance(p_hier.get("other_projects"), dict):
        out["other_projects"] = _rollup_proj_node(p_hier["other_projects"], slot_to_idx, n_out)
    if isinstance(p_hier.get("idle_projects"), list):
        out["idle_projects"] = [dict(ip) if isinstance(ip, dict) else ip for ip in p_hier["idle_projects"]]
    return out


def _infer_span_and_step(period: dict[str, Any], sfp: dict[str, Any], vel: dict[str, Any] | None) -> tuple[int, int | None]:
    s_raw, e_raw = str(period.get("start_date") or sfp.get("window_start") or "")[:10], str(period.get("end_date") or sfp.get("window_end") or "")[:10]
    span_days = 0
    if len(s_raw) == 10 and len(e_raw) == 10:
        try: span_days = max(1, (date.fromisoformat(e_raw) - date.fromisoformat(s_raw)).days + 1)
        except ValueError: span_days = 0
    if span_days <= 0:
        td = period.get("total_days")
        span_days = int(td) if isinstance(td, (int, float)) and not isinstance(td, bool) and int(td) > 0 else 30
    sh = vel.get("step_hours") if isinstance(vel, dict) else None
    return span_days, (int(sh) if isinstance(sh, (int, float)) and not isinstance(sh, bool) else None)


def strip_bundle_for_core_stage(bundle: dict[str, Any], *, requested_res: str = "") -> dict[str, Any]:
    """Return a non-mutating core-stage bundle rolled up to canonical base_res with deferred scatter/wire payloads."""
    out = dict(bundle)
    period = dict(bundle.get("period") if isinstance(bundle.get("period"), dict) else {})
    base_res = canonical_base_res(str(period.get("timeframe") or ""), str(period.get("horizon_mode") or ""), str(period.get("key") or ""))
    if base_res == "6h":
        for sk in ("velocity_series", "model_series", "subagent_series", "workspace_series", "project_sessions_series"):
            if isinstance(bundle.get(sk), dict):
                out[sk] = rollup_series_to_step(bundle[sk], 6)
        if isinstance(bundle.get("project_hierarchy"), dict):
            out["project_hierarchy"] = rollup_project_hierarchy(bundle["project_hierarchy"], 6)
        if isinstance(dcp := bundle.get("daily_cost_by_pool"), dict) and dcp.get("step_hours") == 1:
            out["daily_cost_by_pool"] = rollup_series_to_step(dcp, 6)
    for ak in _ASCII_KEYS:
        if ak in out: out[ak] = ""
    req_clean = str(requested_res or "").strip()
    if isinstance(raw_sfp := bundle.get("speed_first_pass"), dict):
        sfp = {**raw_sfp, "scatter_runs": [], "runs": [], "model_runs": [], "project_runs": [], "session_runs": [], "scatter_deferred": True}
        if req_clean:
            vel = out.get("velocity_series") if isinstance(out.get("velocity_series"), dict) else None
            span_days, step_h = _infer_span_and_step(period, raw_sfp, vel)
            sfp["bucket_seconds"], sfp["bucket_label"] = resolve_scatter_bucket(span_days, step_h, req_clean)
        out["speed_first_pass"] = sfp
    if isinstance(raw_wt := bundle.get("wire_telemetry"), dict):
        out["wire_telemetry"] = {**raw_wt, "window_calls": [], "recent_calls": [], "wire_deferred": True}
    period["base_resolution"] = base_res
    if req_clean:
        period["resolution"] = normalize_scatter_res(req_clean) or req_clean
    out["period"] = period
    out["smart_load"] = {"stage": "core", "base_resolution": base_res, "deferred": ["scatter", "wire"]}
    return out


def extract_scatter_slice(bundle: dict[str, Any], *, cohort: str = "models", requested_res: str = "") -> dict[str, Any]:
    """Extract a non-mutating scatter payload slice for the requested cohort and optional resolution."""
    c_raw = str(cohort or "").strip().lower()
    norm_cohort = c_raw if c_raw in _SCATTER_COHORTS else "models"
    raw_sfp = bundle.get("speed_first_pass") if isinstance(bundle, dict) and isinstance(bundle.get("speed_first_pass"), dict) else {}
    raw_period = bundle.get("period") if isinstance(bundle, dict) and isinstance(bundle.get("period"), dict) else {}
    vel = bundle.get("velocity_series") if isinstance(bundle, dict) and isinstance(bundle.get("velocity_series"), dict) else None
    if req_clean := str(requested_res or "").strip():
        span_days, step_h = _infer_span_and_step(raw_period, raw_sfp, vel)
        bucket_s, bucket_lbl = resolve_scatter_bucket(span_days, step_h, req_clean)
    else:
        bucket_s, bucket_lbl = int(raw_sfp.get("bucket_seconds") or 21600), str(raw_sfp.get("bucket_label") or "6h")
    scatter_cols = list(raw_sfp.get("scatter_cols") or ())
    raw_tables = raw_sfp.get("scatter_tables") if isinstance(raw_sfp.get("scatter_tables"), dict) else {}
    scatter_tables = {k: (list(v) if isinstance(v, list) else v) for k, v in raw_tables.items()}
    raw_runs = raw_sfp.get("scatter_runs") if isinstance(raw_sfp.get("scatter_runs"), list) else []
    if norm_cohort == "subagents":
        mn_idx = scatter_cols.index("mn") if "mn" in scatter_cols else -1
        scatter_runs = [row for row in raw_runs if isinstance(row, (list, tuple)) and (len(row) <= mn_idx or row[mn_idx] in (0, False, None))] if mn_idx >= 0 else list(raw_runs)
    else:
        scatter_runs = list(raw_runs)
    eff_all = raw_sfp.get("effort_medians") if isinstance(raw_sfp.get("effort_medians"), dict) else {}
    effort_median = dict(eff_all) if norm_cohort == "all" else list(eff_all.get(norm_cohort, [])) if isinstance(eff_all.get(norm_cohort), list) else eff_all.get(norm_cohort, [])
    return {
        "ok": True, "slice": "scatter", "cohort": norm_cohort,
        "window_start": raw_sfp.get("window_start") or raw_period.get("start_date") or "",
        "window_end": raw_sfp.get("window_end") or raw_period.get("end_date") or "",
        "scatter_mode": raw_sfp.get("scatter_mode") or "individual", "scatter_cap": raw_sfp.get("scatter_cap", 0),
        "bucket_seconds": bucket_s, "bucket_label": bucket_lbl, "scatter_cols": scatter_cols,
        "scatter_tables": scatter_tables, "scatter_runs": scatter_runs, "effort_median": effort_median,
    }


def extract_wire_slice(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return a non-mutating shallow copy of wire_telemetry including window_calls and recent_calls."""
    raw_wt = bundle.get("wire_telemetry") if isinstance(bundle, dict) and isinstance(bundle.get("wire_telemetry"), dict) else {}
    wt_copy = dict(raw_wt)
    wt_copy.setdefault("window_calls", [])
    wt_copy.setdefault("recent_calls", [])
    return {"ok": True, "slice": "wire", "wire_telemetry": wt_copy}


def clear_stage_bytes_cache() -> None:
    """Clear the pre-serialized stage/slice byte LRU cache."""
    with _STAGE_BYTES_LOCK:
        _STAGE_BYTES_CACHE.clear()


def serialize_stage_payload(
    bundle: dict[str, Any], *, stage: str, slice_name: str = "", cohort: str = "models",
    requested_res: str = "", cache_tag: tuple[Any, ...] | None = None,
) -> bytes:
    """Extract and compact-JSON-serialize a core or deferred slice payload with optional LRU caching."""
    stg, slc = str(stage or "").strip().lower(), str(slice_name or "").strip().lower()
    coh = str(cohort or "models").strip().lower() or "models"
    req_raw = str(requested_res or "").strip()
    req_res = normalize_scatter_res(req_raw) or req_raw
    lkey = (*cache_tag, stg, slc, coh, req_res) if cache_tag is not None else None
    if lkey is not None:
        with _STAGE_BYTES_LOCK:
            if (hit := _STAGE_BYTES_CACHE.get(lkey)) is not None:
                _STAGE_BYTES_CACHE.move_to_end(lkey)
                return hit
    if stg == "core":
        payload = strip_bundle_for_core_stage(bundle, requested_res=req_res)
    elif slc == "wire" or stg == "wire":
        payload = extract_wire_slice(bundle)
    else:
        payload = extract_scatter_slice(bundle, cohort=coh, requested_res=req_res)
    raw = json.dumps({"ok": True, **payload}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if lkey is not None:
        with _STAGE_BYTES_LOCK:
            _STAGE_BYTES_CACHE[lkey] = raw
            _STAGE_BYTES_CACHE.move_to_end(lkey)
            while len(_STAGE_BYTES_CACHE) > _STAGE_BYTES_MAX:
                _STAGE_BYTES_CACHE.popitem(last=False)
    return raw
