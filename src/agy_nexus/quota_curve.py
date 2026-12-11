#!/usr/bin/env python3
"""agy_nexus.quota_curve — Lossless Plateau Compression, RDP Simplification & Gap Reconstruction."""
from __future__ import annotations

import heapq
import math
from typing import Any, Callable

from agy_nexus.model_pricing import (
    classify_model_key_status, get_model_specs_map, get_placeholder_map,
)
from agy_nexus.quota_burndown import _clamp_pct, _iso_utc, _parse_utc_epoch, _sf

_PARTNER_HINTS = ("claude", "sonnet", "opus", "anthropic", "gpt", "openai", "partner", "120b", "3p")
_GOOGLE_HINTS = ("gemini", "carbon", "neon", "argon", "hydrogen", "flash")


def _perp_chord_distance(x0: float, y0: float, x1: float, y1: float, x: float, y: float) -> float:
    dx, dy = x1 - x0, y1 - y0
    seg_sq = dx * dx + dy * dy
    if seg_sq <= 1e-12:
        return math.hypot(x - x0, y - y0)
    return abs((x - x0) * dy - (y - y0) * dx) / math.sqrt(seg_sq)


def _point_x_coords(points: list[dict[str, Any]]) -> list[float]:
    xs_raw = [_sf(pt.get("elapsed_pct")) for pt in points]
    if all(x is not None for x in xs_raw):
        return [float(x) for x in xs_raw]  # type: ignore[arg-type]
    eh_raw = [_sf(pt.get("elapsed_hours")) for pt in points]
    if all(eh is not None for eh in eh_raw):
        vals = [float(eh) for eh in eh_raw]  # type: ignore[arg-type]
    else:
        ts_raw = [_parse_utc_epoch(pt.get("epoch") if pt.get("epoch") is not None else pt.get("ts")) for pt in points]
        vals = [float(t) for t in ts_raw] if all(t is not None for t in ts_raw) else [float(i) for i in range(len(points))]  # type: ignore[arg-type]
    lo_v, hi_v = min(vals), max(vals)
    span = max(1e-9, hi_v - lo_v)
    return [100.0 * (v - lo_v) / span for v in vals]


def downsample_points(points: list[dict[str, Any]], max_pts: int) -> list[dict[str, Any]]:
    """Simplify curve points deterministically via Ramer-Douglas-Peucker in (elapsed_pct, remaining_pct)."""
    if max_pts <= 0:
        return []
    if len(points) <= max_pts:
        return list(points)
    if max_pts < 3:
        return list(points[-max_pts:])

    n = len(points)
    xs = _point_x_coords(points)
    ys = [float(v if (v := _sf(pt.get("remaining_pct"))) is not None else 100.0) for pt in points]
    selected = {0, n - 1}
    heap: list[tuple[float, int, int, int]] = []

    def _push_segment(lo: int, hi: int) -> None:
        if hi - lo <= 1:
            return
        x0, y0, x1, y1 = xs[lo], ys[lo], xs[hi], ys[hi]
        best_d, best_i = -1.0, -1
        for i in range(lo + 1, hi):
            d = _perp_chord_distance(x0, y0, x1, y1, xs[i], ys[i])
            if d > best_d:
                best_d, best_i = d, i
        if best_i > 0 and best_d > 1e-9:
            heapq.heappush(heap, (-best_d, best_i, lo, hi))

    _push_segment(0, n - 1)
    while heap and len(selected) < max_pts:
        _neg_d, best_i, lo, hi = heapq.heappop(heap)
        selected.add(best_i)
        _push_segment(lo, best_i)
        _push_segment(best_i, hi)
    return [points[i] for i in sorted(selected)]


def _point_obs_epoch(pt: dict[str, Any]) -> float:
    ep = _parse_utc_epoch(pt.get("epoch") if pt.get("epoch") is not None else pt.get("ts"))
    return float(ep) if ep is not None else 0.0


def append_or_compress_cycle_point(
    pts: list[dict[str, Any]],
    pt: dict[str, Any],
    obs_ep: float,
    max_pts: int,
) -> list[dict[str, Any]]:
    """Append pt or extend flat trailing plateau in place (<=0.02% delta with >=2 flat trailing pts)."""
    if not pts:
        pts.append(pt)
        return pts

    last = pts[-1]
    last_ts = _point_obs_epoch(last)
    last_rem = _sf(last.get("remaining_pct"), 100.0)
    if last_rem is None:
        last_rem = 100.0
    last_el = _sf(last.get("elapsed_pct"), 0.0)
    if last_el is None:
        last_el = 0.0
    curr_rem = float(pt["remaining_pct"])

    if abs(obs_ep - last_ts) < 1e-3 and abs(curr_rem - last_rem) < 1e-6:
        return pts

    if obs_ep > last_ts and len(pts) >= 2:
        prev2_rem = _sf(pts[-2].get("remaining_pct"))
        if (
            prev2_rem is not None
            and abs(curr_rem - last_rem) <= 0.02 + 1e-9
            and abs(last_rem - prev2_rem) <= 0.02 + 1e-9
            and abs(curr_rem - prev2_rem) <= 0.02 + 1e-9
        ):
            last["ts"] = pt["ts"]
            last["elapsed_hours"] = pt["elapsed_hours"]
            last["elapsed_pct"] = pt["elapsed_pct"]
            if "epoch" in last:
                last["epoch"] = pt.get("epoch", round(obs_ep, 3))
            return pts

    if (
        (len(pts) < 2 and obs_ep > last_ts)
        or abs(curr_rem - last_rem) >= 0.05
        or abs(float(pt["elapsed_pct"]) - last_el) >= 0.5
        or (obs_ep - last_ts) >= 300.0
    ):
        pts.append(pt)
        if len(pts) > max_pts:
            return downsample_points(pts, max_pts)
    return pts


def resolve_hourly_model_pool(
    raw_model: str,
    specs: dict[str, dict[str, Any]] | None = None,
    placeholder_map: dict[str, dict[str, str]] | None = None,
) -> str | None:
    """Resolve canonical model keys, aliases, or placeholder IDs to 'google' or 'claude'."""
    raw_s = str(raw_model or "").strip()
    if not raw_s:
        return None
    specs_map = specs if specs is not None else get_model_specs_map()
    ph_map = placeholder_map if placeholder_map is not None else get_placeholder_map()

    def _pool_from_key(mk: str) -> str | None:
        if not (spec := specs_map.get(mk)):
            return None
        return "google" if str(spec.get("pool_key") or "").lower() == "google" else "claude"

    low, up = raw_s.lower(), raw_s.upper()
    if low in specs_map:
        return _pool_from_key(low)
    if (ph := ph_map.get(up)) is not None:
        return _pool_from_key(ph.get("model_key", "")) or ("google" if str(ph.get("pool_key") or "").lower() == "google" else "claude")
    if up.startswith("M") and up[1:].isdigit() and (ph := ph_map.get(f"MODEL_PLACEHOLDER_{up}")) is not None:
        return _pool_from_key(ph.get("model_key", "")) or ("google" if str(ph.get("pool_key") or "").lower() == "google" else "claude")

    canon_mk, mapped = classify_model_key_status(raw_s, "")
    if mapped:
        return _pool_from_key(canon_mk)
    if any(tok in low for tok in _PARTNER_HINTS):
        return "claude"
    if any(tok in low for tok in _GOOGLE_HINTS):
        return "google"
    return None


def _point_coords(pt: dict[str, Any], started_ts: float, win_secs: float) -> tuple[float, float, float] | None:
    el_p, rem_p = _sf(pt.get("elapsed_pct")), _sf(pt.get("remaining_pct"))
    if el_p is None or rem_p is None:
        return None
    ep = _parse_utc_epoch(pt.get("epoch") if pt.get("epoch") is not None else pt.get("ts"))
    if ep is None:
        ep = started_ts + (el_p / 100.0) * win_secs
    return float(ep), float(el_p), float(rem_p)


def _make_backfilled_pt(ep: float, el_p: float, rem_p: float, started_ts: float) -> dict[str, Any]:
    r = _clamp_pct(rem_p)
    return {
        "ts": _iso_utc(ep),
        "epoch": round(ep, 3),
        "elapsed_hours": round(max(0.0, (ep - started_ts) / 3600.0), 3),
        "elapsed_pct": _clamp_pct(el_p),
        "remaining_pct": r,
        "used_pct": _clamp_pct(100.0 - r),
        "is_backfilled": True,
    }


def _bridge_gap_segment(
    t_left: float,
    el_left: float,
    rem_left: float,
    t_right: float,
    el_right: float,
    rem_right: float,
    started_ts: float,
    hourly_steps: dict[float, int],
) -> list[dict[str, Any]]:
    """Reconstruct flat idle plateaus and proportional step drops across [t_left, t_right]."""
    if t_right <= t_left or (consumed := max(0.0, rem_left - rem_right)) <= 0.0:
        return []
    overlaps: list[tuple[float, float, float, float]] = []
    for ep, cnt in sorted(hourly_steps.items()):
        if cnt <= 0:
            continue
        h_start, h_end = ep - 1800.0, ep + 1800.0
        eff_s, eff_e = max(t_left, h_start), min(t_right, h_end)
        if eff_e - eff_s > 1.0:
            weight = float(cnt) * ((eff_e - eff_s) / 3600.0)
            if weight > 0.0:
                overlaps.append((eff_s, eff_e, ep, weight))
    total_w = sum(w for _, _, _, w in overlaps)
    if total_w <= 0.0:
        return []

    dt = t_right - t_left
    out: list[dict[str, Any]] = []
    cum, prior_rem, prev_end = 0.0, rem_left, t_left
    for eff_s, eff_e, ep, w in overlaps:
        h_end = ep + 1800.0
        if eff_s > prev_end + 1.0 and eff_s < t_right - 1.0:
            st_el = el_left + ((eff_s - t_left) / dt) * (el_right - el_left)
            out.append(_make_backfilled_pt(eff_s, st_el, prior_rem, started_ts))
        cum += w
        next_rem = rem_left - consumed * (cum / total_w)
        step_ts = h_end if h_end < t_right - 1.0 else ep
        if eff_s < step_ts < t_right - 1.0:
            end_el = el_left + ((step_ts - t_left) / dt) * (el_right - el_left)
            out.append(_make_backfilled_pt(step_ts, end_el, next_rem, started_ts))
        prior_rem, prev_end = next_rem, eff_e
    return out


def backfill_cycle_points(
    pts: list[dict[str, Any]],
    started_ts: float | None,
    win_secs: float,
    *,
    early_refill: bool = False,
    hourly_steps: dict[float, int] | None = None,
    hourly_steps_loader: Callable[[], dict[float, int]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Bridge cycle-start prefix and interior drop gaps (>0.05%) using hourly step weights."""
    if not pts or started_ts is None or started_ts <= 0 or win_secs <= 0:
        return pts, False

    coords = [_point_coords(pt, started_ts, win_secs) for pt in pts]
    first_c = coords[0]
    need_prefix = (
        not early_refill
        and not pts[0].get("is_backfilled")
        and first_c is not None
        and (first_c[1] > 0.5 or (first_c[2] < 99.95 and first_c[1] > 0.05))
        and first_c[0] > started_ts
    )
    min_gap_secs = min(3600.0, win_secs * 0.05)
    qualifying_gaps: list[int] = []
    for i in range(len(pts) - 1):
        c0, c1 = coords[i], coords[i + 1]
        if c0 is None or c1 is None or (pts[i].get("is_backfilled") and pts[i + 1].get("is_backfilled")):
            continue
        if (c1[0] - c0[0]) > min_gap_secs and (c0[2] - c1[2]) > 0.05:
            qualifying_gaps.append(i)

    if not need_prefix and not qualifying_gaps:
        return pts, False

    steps = hourly_steps if hourly_steps is not None else (hourly_steps_loader() if hourly_steps_loader else {})
    out: list[dict[str, Any]] = []
    did_change = False
    if need_prefix and first_c is not None:
        out.append(_make_backfilled_pt(started_ts, 0.0, 100.0, started_ts))
        if (100.0 - first_c[2]) > 0.05:
            out.extend(_bridge_gap_segment(started_ts, 0.0, 100.0, first_c[0], first_c[1], first_c[2], started_ts, steps))
        did_change = True

    gap_set = set(qualifying_gaps)
    for i, pt in enumerate(pts):
        out.append(pt)
        if i in gap_set and (c0 := coords[i]) is not None and (c1 := coords[i + 1]) is not None:
            if bridged := _bridge_gap_segment(c0[0], c0[1], c0[2], c1[0], c1[1], c1[2], started_ts, steps):
                out.extend(bridged)
                did_change = True
    return out, did_change
