#!/usr/bin/env python3
"""agy_nexus.task_size_stats — Pure constants, run normalization, and cohort accumulators."""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from agy_nexus.speed_helpers import _fin, _quantile, _sint
from agy_nexus.speed_horizons import WINDOW_5H_S as _WINDOW_5H_S, WINDOW_7D_S as _WINDOW_7D_S

_QUANTILES: tuple[float, ...] = (0.10, 0.25, 0.50, 0.75, 0.90)
_EFFORT_ORDER: tuple[str, ...] = ("L", "M", "H")
_MAX_RETRY_SAMPLES = 8

# Role step caps are discovered dynamically by agy_nexus.task_size_zones.discover_agent_step_caps.
ROLE_STEP_LIMITS: dict[str, int] = {}


def resolve_role_step_limit(
    role_key: str, step_caps: Mapping[str, int | tuple[int | None, str] | None] | None = None,
) -> int | None:
    """Resolve an optional step cap from a caller-supplied map without hardcoded fallbacks."""
    if not step_caps or not role_key:
        return None
    raw = step_caps.get(role_key)
    if raw is None:
        raw = step_caps.get(role_key.strip().lower())
    val = raw[0] if isinstance(raw, tuple) and raw else raw
    return int(val) if isinstance(val, int) and not isinstance(val, bool) and val > 0 else None



def _clean_pct(clean: int, editable: int) -> float | None:
    """Return rounded non-reworked run percentage or None when no editable runs exist."""
    return round((clean / editable) * 100.0, 1) if editable > 0 else None


def _is_measured_run(x: dict[str, Any]) -> bool:
    """Return True if rework/first-pass was measured (matches summarize_cohort)."""
    return not x.get("_no_rw") and not ("fp" in x and x.get("fp") is None)


def _run_active_s(x: dict[str, Any]) -> float:
    """Extract finite positive duration in seconds for a run."""
    if "_active_s" in x:
        return max(0.0, _fin(x.get("_active_s"), 0.0))
    dm = max(0.0, _fin(x.get("dm"), 0.0))
    return dm * 60.0 if dm > 0.0 else 0.0


def _run_sps(x: dict[str, Any], steps: int, active_s: float) -> float | None:
    """Extract finite positive seconds/step for a run, or None."""
    if steps <= 0:
        return None
    if (raw := x.get("sps")) is not None:
        v = _fin(raw, math.nan)
        return v if (math.isfinite(v) and v > 0.0) else None
    if active_s <= 0.0:
        return None
    raw_sps = active_s / steps
    return (round(raw_sps, 3) or raw_sps) if (math.isfinite(raw_sps) and raw_sps > 0.0) else None


def _run_age_flags(x: dict[str, Any]) -> tuple[bool, bool]:
    """Return (in_7d, in_5h) flags for a run record."""
    if "_age_s" in x and math.isfinite(age := _fin(x.get("_age_s"), math.nan)):
        return age <= _WINDOW_7D_S, age <= _WINDOW_5H_S
    b = str(x.get("b") or "").strip()
    return b in ("5h", "7d"), b == "5h"


def _normalize_run(x: dict[str, Any]) -> tuple[int, float, float | None, str, bool, bool, bool, bool]:
    """Extract (steps, active_s, sps, effort, measured, is_retry, in_7d, in_5h) once per run."""
    steps = max(0, _sint(x.get("st")))
    active_s = _run_active_s(x)
    sps = _run_sps(x, steps, active_s)
    eff_raw = str(x.get("e") or "").strip().upper()
    eff = eff_raw if eff_raw in _EFFORT_ORDER else ""
    measured = _is_measured_run(x)
    is_retry = measured and (_sint(x.get("rw")) > 0)
    in_7d, in_5h = _run_age_flags(x)
    return steps, active_s, sps, eff, measured, is_retry, in_7d, in_5h


def _quantiles_5(vals: list[float], dp: int = 1) -> list[float] | None:
    """Compute [p10, p25, p50, p75, p90] rounded to `dp` places, or None when empty."""
    if not vals:
        return None
    out = [qv for q in _QUANTILES if (qv := _quantile(vals, q, dp)) is not None]
    return out if len(out) == len(_QUANTILES) else None


def _quantiles_sps(vals: list[float]) -> list[float] | None:
    """Compute [p10, p25, p50, p75, p90] sec/step rounded 3dp, or None when empty."""
    clean = [fv for v in vals if not isinstance(v, bool) and math.isfinite(fv := _fin(v, math.nan)) and fv > 0.0]
    return _quantiles_5(clean, 3)


def _sample_sorted(vals: list[float | int], limit: int = _MAX_RETRY_SAMPLES) -> list[float | int]:
    """Return sorted values capped to at most `limit` evenly spaced samples."""
    ordered = sorted(vals)
    n = len(ordered)
    return ordered if n <= limit else [ordered[round(i * (n - 1) / (limit - 1))] for i in range(limit)]


class _HorizonAcc:
    """Minimal accumulator for a sub-window horizon slice (7d or 5h)."""

    __slots__ = ("runs", "ed", "cl", "steps", "dur", "sps")

    def __init__(self) -> None:
        self.runs = self.ed = self.cl = 0
        self.steps: list[float] = []
        self.dur: list[float] = []
        self.sps: list[float] = []

    def add(self, steps: int, active_s: float, sps: float | None, measured: bool, is_retry: bool) -> None:
        self.runs += 1
        if steps > 0: self.steps.append(float(steps))
        if active_s > 0.0: self.dur.append(active_s)
        if sps is not None and sps > 0.0: self.sps.append(sps)
        if measured:
            self.ed += 1; self.cl += int(not is_retry)

    def to_dict(self) -> dict[str, Any]:
        return {
            "runs": self.runs, "p50_steps": _quantile(self.steps, 0.5, 1),
            "p50_dur_s": _quantile(self.dur, 0.5, 1), "p50_sps": _quantile(self.sps, 0.5, 3),
            "clean_pct": _clean_pct(self.cl, self.ed),
        }


class _StatsAcc:
    """Single-pass accumulator for cohort metrics, quantiles, retries, and horizons."""

    __slots__ = (
        "runs", "editable", "clean", "retry", "timed", "sum_steps",
        "pos_steps", "pos_dur_s", "pos_sps", "retry_steps", "retry_dur_s", "h7", "h5",
    )

    def __init__(self) -> None:
        self.runs = self.editable = self.clean = self.retry = self.timed = self.sum_steps = 0
        self.pos_steps: list[float] = []
        self.pos_dur_s: list[float] = []
        self.pos_sps: list[float] = []
        self.retry_steps: list[int] = []
        self.retry_dur_s: list[float] = []
        self.h7, self.h5 = _HorizonAcc(), _HorizonAcc()

    def add(self, steps: int, active_s: float, sps: float | None, measured: bool, is_retry: bool, in_7d: bool, in_5h: bool) -> None:
        self.runs += 1; self.sum_steps += steps
        if steps > 0: self.pos_steps.append(float(steps))
        if active_s > 0.0: self.timed += 1; self.pos_dur_s.append(active_s)
        if sps is not None and sps > 0.0: self.pos_sps.append(sps)
        if measured:
            self.editable += 1
            if is_retry:
                self.retry += 1; self.retry_steps.append(steps)
                if active_s > 0.0: self.retry_dur_s.append(round(active_s, 1))
            else:
                self.clean += 1
        if in_7d: self.h7.add(steps, active_s, sps, measured, is_retry)
        if in_5h: self.h5.add(steps, active_s, sps, measured, is_retry)

    def to_dict(self) -> dict[str, Any]:
        steps_q, dur_s_q, sps_q = _quantiles_5(self.pos_steps), _quantiles_5(self.pos_dur_s), _quantiles_sps(self.pos_sps)
        median_sps = sps_q[2] if sps_q else None
        span_h = {"runs": self.runs, "p50_steps": steps_q[2] if steps_q else None, "p50_dur_s": dur_s_q[2] if dur_s_q else None, "p50_sps": median_sps, "clean_pct": _clean_pct(self.clean, self.editable)}
        return {
            "runs": self.runs, "editable_runs": self.editable, "clean_runs": self.clean, "retry_runs": self.retry,
            "clean_pct": _clean_pct(self.clean, self.editable), "timed_runs": self.timed,
            "avg_steps": round(self.sum_steps / self.runs, 1) if self.runs > 0 else 0.0,
            "steps_q": steps_q, "dur_s_q": dur_s_q, "sps_q": sps_q,
            "p25_sps": sps_q[1] if sps_q else None, "p75_sps": sps_q[3] if sps_q else None, "median_sps": median_sps,
            "retry_steps": _sample_sorted(self.retry_steps), "retry_dur_s": _sample_sorted(self.retry_dur_s),
            "horizons": {"span": span_h, "7d": self.h7.to_dict(), "5h": self.h5.to_dict()},
        }
