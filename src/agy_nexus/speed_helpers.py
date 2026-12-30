#!/usr/bin/env python3
"""agy_nexus.speed_helpers — Pure turn-state accumulators, numeric guards, and quantile/effort helpers."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import threading
from typing import Any

_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "model_catalog.json"
_TIER_LOCK, _TIER_PH_CACHE = threading.Lock(), None
_EFFORT_NORM = {"l": "L", "low": "L", "m": "M", "med": "M", "medium": "M", "h": "H", "high": "H", "xhigh": "H"}
_EFFORT_LABELS = {"L": "Low", "M": "Medium", "H": "High"}
_EFFORT_SUFFIXES = (
    ("-xhigh", "H"), ("_xhigh", "H"), ("-high", "H"), ("_high", "H"),
    ("-medium", "M"), ("_medium", "M"), ("-med", "M"), ("_med", "M"),
    ("-low", "L"), ("_low", "L"),
)
_MAX_GAP_S = 180.0
DEFAULT_MAX_SCATTER_RUNS = 10000
SCATTER_RES_MAP: dict[str, tuple[int, str]] = {
    "1h": (3600, "1h"),
    "6h": (21600, "6h"),
    "12h": (43200, "12h"),
    "1d": (86400, "1d"),
    "2d": (172800, "2d"),
    "1w": (604800, "1w"),
    "7d": (604800, "1w"),
    "2w": (1209600, "2w"),
    "1mo": (2592000, "1mo"),
    "30d": (2592000, "1mo"),
}
_SCATTER_RES_ALIASES: dict[str, str] = {
    "1": "1h", "1h": "1h",
    "6": "6h", "6h": "6h",
    "12": "12h", "12h": "12h",
    "24": "1d", "1d": "1d",
    "48": "2d", "2d": "2d",
    "168": "1w", "7d": "1w", "1w": "1w",
    "336": "2w", "2w": "2w",
    "720": "1mo", "30d": "1mo", "1mo": "1mo",
}


def _load_tier_placeholder_map() -> dict[str, str]:
    """Load model_catalog.json tier_placeholders -> L/M/H once without ever raising."""
    global _TIER_PH_CACHE
    with _TIER_LOCK:
        if _TIER_PH_CACHE is not None:
            return _TIER_PH_CACHE
        loaded: dict[str, str] = {}
        try:
            doc = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
            for m in doc.get("models") or ():
                if isinstance(m, dict):
                    tiers = (m.get("antigravity_ide") or {}).get("tier_placeholders") or m.get("tier_placeholders") or {}
                    for tier_name, ph in tiers.items():
                        if (code := _EFFORT_NORM.get(str(tier_name or "").strip().lower())) and ph:
                            loaded[str(ph).strip().upper()] = code
        except Exception:
            loaded = {}
        _TIER_PH_CACHE = loaded
        return _TIER_PH_CACHE


def _resolve_step_effort(raw_model: str, fallback_effort: str = "") -> str:
    """Map -low/-medium/-high/-xhigh or catalog tier_placeholders to 'L', 'M', or 'H'."""
    if raw_s := str(raw_model or "").strip():
        tier_map, raw_up = _load_tier_placeholder_map(), raw_s.upper()
        if raw_up in tier_map:
            return tier_map[raw_up]
        if raw_up.startswith("M") and raw_up[1:].isdigit() and (hit := tier_map.get(f"MODEL_PLACEHOLDER_{raw_up}")):
            return hit
        raw_low = raw_s.lower()
        for suf, code in _EFFORT_SUFFIXES:
            if raw_low.endswith(suf):
                return code
        if raw_low in _EFFORT_NORM:
            return _EFFORT_NORM[raw_low]
    return _EFFORT_NORM.get(str(fallback_effort or "").strip().lower(), "")


def _fin(v: Any, fb: float = 0.0) -> float:
    """Return float(v) if convertible and finite, else fb."""
    if v is None or isinstance(v, bool):
        return fb
    try:
        f = float(v)
        return f if math.isfinite(f) else fb
    except (TypeError, ValueError, OverflowError):
        return fb


def _sint(v: Any, fb: int = 0) -> int:
    """Return int from finite numeric v (rejecting bool/NaN/Inf/unparseable)."""
    if v is None or isinstance(v, bool):
        return fb
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        try:
            return int(v.strip())
        except ValueError:
            pass
    return int(f) if math.isfinite(f := _fin(v, math.nan)) else fb


def _quantile(vals: list[float], q: float, ndigits: int) -> float | None:
    """Compute linear-interpolated quantile over finite values, or None when empty."""
    finite = sorted(float(v) for v in vals if v is not None and math.isfinite(float(v)))
    if not finite:
        return None
    if len(finite) == 1:
        return round(finite[0], ndigits)
    pos = max(0.0, min(1.0, q)) * (len(finite) - 1)
    lo = int(math.floor(pos))
    hi = min(len(finite) - 1, lo + 1)
    w = pos - lo
    spread = finite[hi] - finite[lo]
    interp = (finite[lo] + spread * w) if math.isfinite(spread) else (finite[lo] * (1.0 - w) + finite[hi] * w)
    return round(interp, ndigits) if math.isfinite(interp) else None


def _parse_iso_ts(raw: str, fallback: float = 0.0) -> float:
    """Parse an ISO-8601 timestamp string to UTC epoch seconds, returning fallback on error."""
    if s := str(raw or "").strip():
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp()
        except Exception:
            pass
    return fallback


def normalize_scatter_res(raw: str | int | None) -> str:
    """Normalize a scatter resolution string or numeric hours to a canonical SCATTER_RES_MAP key or ''."""
    if raw is None or isinstance(raw, bool):
        return ""
    return _SCATTER_RES_ALIASES.get(str(raw).strip().lower(), "")


def resolve_scatter_bucket(
    span_days: int, step_hours: int | None = None, resolution: str = "",
) -> tuple[int, str]:
    """Resolve (bucket_seconds, bucket_label) from explicit resolution or legacy step_hours/span_days."""
    if norm := normalize_scatter_res(resolution):
        return SCATTER_RES_MAP[norm]
    if 0 < _sint(step_hours, 0) <= 6:
        return 21600, "6h"
    if span_days <= 14:
        return 21600, "6h"
    if span_days <= 90:
        return 86400, "1d"
    return 604800, "7d"


def init_turn_state(
    day_s: str, step_ts: float, cur_mk: str, rw: dict[str, Any], *, model_explicit: bool = True,
) -> dict[str, Any]:
    """Initialize a dispatch turn accumulator with private voting, input/cache token, and timing state."""
    ts_val, rw_d = _fin(step_ts, 0.0), (rw if isinstance(rw, dict) else {})
    return {
        "date": day_s, "ts": ts_val, "start_ts": ts_val, "active_s": 0.0, "steps": 0,
        "tokens": 0, "cost_micros": 0, "in_tok": 0, "cache_tok": 0,
        "model_key": str((cur_mk or "") if model_explicit else ""), "effort": "",
        "edit_ops": 0, "rework_loops": 0, "failed_steps": 0, "gross_lines": 0, "surv_lines": 0,
        "_prev_ts": ts_val, "_m_votes": {}, "_e_votes": {},
        "_rw_base": (
            _sint(rw_d.get("edit_ops")), _sint(rw_d.get("rework_loops")),
            _sint(rw_d.get("failed_tool_steps")), _sint(rw_d.get("gross_edited_lines")),
            _sint(rw_d.get("surviving_total")),
        ),
    }


def step_turn_state(
    cur_turn: dict[str, Any] | None, day_s: str, step_ts: float, cur_mk: str, raw_m: str,
    is_planner: bool, est_tok: int, step_cost: int, rw: dict[str, Any], prev_rw: tuple[int, ...],
    *, model_explicit: bool = True, u_in: int = 0, c_in: int = 0,
) -> dict[str, Any]:
    """Advance turn counters, clamped inter-step active_s, input/cache tokens, rework deltas, and votes."""
    if cur_turn is None:
        cur_turn = init_turn_state(day_s, step_ts, cur_mk, rw, model_explicit=model_explicit)
    ts_val = _fin(step_ts, 0.0)
    prev_ts = _fin(cur_turn.get("_prev_ts"), 0.0) or ts_val
    if ts_val > prev_ts:
        cur_turn["active_s"] = _fin(cur_turn.get("active_s"), 0.0) + min(ts_val - prev_ts, _MAX_GAP_S)
    cur_turn["_prev_ts"] = max(prev_ts, ts_val)
    cur_start = _fin(cur_turn.get("start_ts"), 0.0) or ts_val
    cur_turn["start_ts"] = min(cur_start, ts_val) if ts_val > 0.0 else cur_start
    cur_turn["ts"], cur_turn["date"] = max(_fin(cur_turn.get("ts"), 0.0), ts_val), day_s
    cur_turn["steps"] = _sint(cur_turn.get("steps")) + 1
    cur_turn["tokens"] = _sint(cur_turn.get("tokens")) + _sint(est_tok)
    cur_turn["cost_micros"] = _sint(cur_turn.get("cost_micros")) + _sint(step_cost)
    u_val, c_val = max(0, _sint(u_in)), max(0, _sint(c_in))
    step_in = u_val + c_val
    cur_in = max(0, _sint(cur_turn.get("in_tok"))) + step_in
    cur_turn["in_tok"] = cur_in
    cur_turn["cache_tok"] = max(0, min(cur_in, max(0, _sint(cur_turn.get("cache_tok"))) + min(step_in, c_val)))
    if len(prev_rw) >= 6:
        rw_d = rw if isinstance(rw, dict) else {}
        cur_turn["edit_ops"] = _sint(cur_turn.get("edit_ops")) + max(0, _sint(rw_d.get("edit_ops")) - _sint(prev_rw[0]))
        cur_turn["rework_loops"] = _sint(cur_turn.get("rework_loops")) + max(0, _sint(rw_d.get("rework_loops")) - _sint(prev_rw[1]))
        cur_turn["failed_steps"] = _sint(cur_turn.get("failed_steps")) + max(0, _sint(rw_d.get("failed_tool_steps")) - _sint(prev_rw[3]))
        cur_turn["gross_lines"] = _sint(cur_turn.get("gross_lines")) + max(0, _sint(rw_d.get("gross_edited_lines")) - _sint(prev_rw[4]))
        cur_turn["surv_lines"] = _sint(cur_turn.get("surv_lines")) + (_sint(rw_d.get("surviving_total")) - _sint(prev_rw[5]))
    weight = 1000 if is_planner else 1
    if model_explicit and cur_mk:
        m_votes = cur_turn.setdefault("_m_votes", {})
        m_votes[cur_mk] = _sint(m_votes.get(cur_mk)) + weight
    if eff := _resolve_step_effort(raw_m):
        e_votes = cur_turn.setdefault("_e_votes", {})
        e_votes[eff] = _sint(e_votes.get(eff)) + weight
    return cur_turn


def finalize_turn_state(cur_turn: dict[str, Any]) -> dict[str, Any]:
    """Finalize turn metrics, resolve dominant model/effort from votes, and strip private keys."""
    m_votes, e_votes = cur_turn.get("_m_votes") or {}, cur_turn.get("_e_votes") or {}
    out = {k: v for k, v in cur_turn.items() if not str(k).startswith("_")}
    ts_val = _fin(out.get("ts"), 0.0)
    start_ts, active_s = (_fin(out.get("start_ts"), 0.0) or ts_val), _fin(out.get("active_s"), 0.0)
    if active_s <= 0.0 and ts_val > start_ts:
        active_s = min(_MAX_GAP_S, ts_val - start_ts)
    out["active_s"], out["start_ts"], out["ts"] = round(max(0.0, active_s), 2), start_ts, ts_val
    out["model_key"] = max(m_votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if m_votes else str(out.get("model_key") or "")
    out["effort"] = max(e_votes.items(), key=lambda kv: (kv[1], kv[0]))[0] if e_votes else str(out.get("effort") or "")
    for k in ("steps", "edit_ops", "rework_loops", "failed_steps", "gross_lines", "surv_lines", "in_tok", "tokens"):
        out[k] = max(0, _sint(out.get(k)))
    out["cache_tok"] = max(0, min(out["in_tok"], _sint(out.get("cache_tok"))))
    return out


def select_stratified_scatter_subset(
    runs: list[dict[str, Any]], cap: int, sort_key_fn: Any,
) -> list[dict[str, Any]]:
    """Select up to cap newest runs, preserving at least one run per unique r, m, and _pid."""
    if cap <= 0 or not runs:
        return []
    ordered = sorted(runs, key=sort_key_fn)
    if len(ordered) <= cap:
        return ordered
    sr, sm, sp, picked, chosen = set(), set(), set(), set(), []
    for idx, x in enumerate(ordered):
        rv = str(x.get("r") or "")
        mv = str(x.get("m") or "")
        pv = str(x.get("_pid") or x.get("p") or "")
        if rv not in sr or mv not in sm or pv not in sp:
            sr.add(rv)
            sm.add(mv)
            sp.add(pv)
            picked.add(idx)
            chosen.append(x)
            if len(chosen) >= cap:
                break
    for idx, x in enumerate(ordered):
        if len(chosen) >= cap:
            break
        if idx not in picked:
            chosen.append(x)
    chosen.sort(key=sort_key_fn)
    return chosen


def select_per_view_scatter_runs(
    all_runs: list[dict[str, Any]], cap: int, sort_key_fn: Any,
) -> list[dict[str, Any]]:
    """Apply cap independently to subagent (_main falsy) and main-chat (_main truthy) runs."""
    if cap <= 0 or not all_runs:
        return []
    sub_runs = [x for x in all_runs if not x.get("_main")]
    main_runs = [x for x in all_runs if x.get("_main")]
    chosen = (
        select_stratified_scatter_subset(sub_runs, cap, sort_key_fn)
        + select_stratified_scatter_subset(main_runs, cap, sort_key_fn)
    )
    chosen.sort(key=sort_key_fn)
    return chosen
