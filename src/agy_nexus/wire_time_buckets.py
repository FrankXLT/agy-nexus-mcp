#!/usr/bin/env python3
"""
agy-nexus-mcp — Time-Domain Wire Telemetry Bucketing, Recency Windows & Sparse Index Slices
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from typing import Any, Callable, Sequence

MAX_WIRE_BUCKETS = 420
MAX_SUBTOOL_BUCKETS = 48
STEP_HOURS: dict[str, int] = {"1h": 1, "6h": 6, "12h": 12, "1d": 24, "1w": 168}
_RES_ORDER: tuple[str, ...] = ("1h", "6h", "12h", "1d", "1w")
_RECENCY_WINDOWS: tuple[tuple[str, float], ...] = (("5h", 5.0 * 3600.0), ("7d", 7.0 * 86400.0))


def _finite_nonneg(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        num = float(val)
        return max(0.0, num) if math.isfinite(num) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _valid_ep(ep: Any) -> float | None:
    if ep is None or isinstance(ep, bool):
        return None
    try:
        val = float(ep)
        return val if (math.isfinite(val) and val > 0.0) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _parse_iso_date(raw: str) -> date | None:
    txt = str(raw or "").strip()[:10]
    if len(txt) != 10:
        return None
    try:
        return date.fromisoformat(txt)
    except ValueError:
        return None


def resolve_base_res(start_date: str, end_date: str) -> str:
    """Resolve canonical base bucket resolution ('1h', '6h', or '1d') from ISO date bounds."""
    d_start, d_end = _parse_iso_date(start_date), _parse_iso_date(end_date)
    if d_start is None or d_end is None:
        return "6h"
    days = max(1, (d_end - d_start).days + 1)
    if days <= 8:
        return "1h"
    return "6h" if days <= 105 else "1d"


def _compute_pcts(
    ms_vals: Sequence[float],
    kb_vals: Sequence[float],
    pct_fn: Callable[[list[float], float], float],
) -> tuple[float | None, float | None, float | None, float | None]:
    if not ms_vals and not kb_vals:
        return None, None, None, None
    ms_s, kb_s = sorted(ms_vals), sorted(kb_vals)
    p50_ms = round(max(0.0, pct_fn(ms_s, 50.0)), 1) if ms_s else None
    p95_ms = round(max(0.0, pct_fn(ms_s, 95.0)), 1) if ms_s else None
    p50_kb = round(max(0.0, pct_fn(kb_s, 50.0)), 2) if kb_s else None
    p95_kb = round(max(0.0, pct_fn(kb_s, 95.0)), 2) if kb_s else None
    return p50_ms, p95_ms, p50_kb, p95_kb


def _cohort_counts_and_pcts(
    rows: Sequence[tuple[bool, bool, float, float]],
    pct_fn: Callable[[list[float], float], float],
) -> tuple[int, int, int, int, int, tuple[float | None, float | None, float | None, float | None]]:
    gem_c, gem_ok, gem_over, ide_c = 0, 0, 0, 0
    ms_vals: list[float] = []
    kb_vals: list[float] = []
    for is_gem, is_u20, kb, ms in rows:
        ms_vals.append(ms); kb_vals.append(kb)
        if is_gem:
            gem_c += 1
            if is_u20:
                gem_ok += 1
            else:
                gem_over += 1
        else:
            ide_c += 1
    return len(rows), gem_c, gem_ok, gem_over, ide_c, _compute_pcts(ms_vals, kb_vals, pct_fn)


def _summarize_window_slice(
    rows: Sequence[tuple[bool, bool, float, float]],
    pct_fn: Callable[[list[float], float], float],
) -> dict[str, Any]:
    calls, gem_c, gem_ok, gem_over, ide_c, (p50_m, p95_m, p50_k, p95_k) = _cohort_counts_and_pcts(rows, pct_fn)
    return {
        "calls": calls, "gem_calls": gem_c, "gem_ok_calls": gem_ok,
        "gem_over_20kb_calls": gem_over, "ide_calls": ide_c,
        "p50_ms": p50_m, "p95_ms": p95_m, "p50_kb": p50_k, "p95_kb": p95_k,
    }


def empty_wire_time_payload() -> dict[str, Any]:
    """Return an empty time-domain wire payload for zero-record windows."""
    empty_win = {
        "calls": 0, "gem_calls": 0, "gem_ok_calls": 0, "gem_over_20kb_calls": 0, "ide_calls": 0,
        "p50_ms": 0.0, "p95_ms": 0.0, "p50_kb": 0.0, "p95_kb": 0.0,
    }
    return {
        "window_anchor_ts": 0.0,
        "recency_summary": {k: dict(empty_win) for k, _ in _RECENCY_WINDOWS},
        "time_buckets": {"base_res": "6h", "available_res": [], "by_res": {}, "by_server_res": {}, "by_subtool_res": {}, "server_horizons": {}},
    }


def _grid_spec(res: str, d_lo: date, h_lo: int, d_hi: date, h_hi: int, *, clamp: bool = False) -> tuple[int, int, Any]:
    """Compute (raw_count, clamped_count, metadata) for a continuous bucket grid."""
    step_h = STEP_HOURS[res]
    if res == "1w":
        mon_lo, mon_hi = d_lo - timedelta(days=d_lo.weekday()), d_hi - timedelta(days=d_hi.weekday())
        raw_count = max(1, (mon_hi - mon_lo).days // 7 + 1)
        if clamp and raw_count > MAX_WIRE_BUCKETS:
            mon_lo = mon_hi - timedelta(days=(MAX_WIRE_BUCKETS - 1) * 7)
        return raw_count, (min(raw_count, MAX_WIRE_BUCKETS) if clamp else raw_count), mon_lo
    if res == "1d":
        raw_count = max(1, (d_hi - d_lo).days + 1)
        if clamp and raw_count > MAX_WIRE_BUCKETS:
            d_lo = d_hi - timedelta(days=MAX_WIRE_BUCKETS - 1)
        return raw_count, (min(raw_count, MAX_WIRE_BUCKETS) if clamp else raw_count), d_lo
    slots_per_day = 24 // step_h
    start_slot = d_lo.toordinal() * slots_per_day + (h_lo // step_h)
    end_slot = d_hi.toordinal() * slots_per_day + (h_hi // step_h)
    raw_count = max(1, end_slot - start_slot + 1)
    if clamp and raw_count > MAX_WIRE_BUCKETS:
        start_slot = end_slot - (MAX_WIRE_BUCKETS - 1)
    return raw_count, (min(raw_count, MAX_WIRE_BUCKETS) if clamp else raw_count), (start_slot, slots_per_day, step_h)


def _build_grid_dates_and_locator(res: str, count: int, meta: Any) -> tuple[list[str], Callable[[datetime], int]]:
    if res == "1w":
        mon_lo: date = meta
        dates = [(mon_lo + timedelta(days=7 * i)).isoformat() for i in range(count)]
        return dates, lambda dt: max(0, min(count - 1, ((dt.date() - timedelta(days=dt.weekday())) - mon_lo).days // 7))
    if res == "1d":
        d_lo: date = meta
        dates = [(d_lo + timedelta(days=i)).isoformat() for i in range(count)]
        return dates, lambda dt: max(0, min(count - 1, (dt.date() - d_lo).days))
    start_slot, slots_per_day, step_h = meta
    dates = [
        f"{date.fromordinal(day_ord).isoformat()} {slot_in_day * step_h:02d}:00"
        for day_ord, slot_in_day in (divmod(start_slot + i, slots_per_day) for i in range(count))
    ]
    return dates, lambda dt: max(0, min(count - 1, dt.date().toordinal() * slots_per_day + (dt.hour // step_h) - start_slot))


def _accum_sparse_bin(
    bins: dict[int, dict[int, list[Any]]],
    idx: int,
    b: int,
    is_gem: bool,
    is_u20: bool,
    ms: float,
    kb: float,
) -> None:
    """Accumulate cohort counts and transport-split ms/kb samples into a sparse bin."""
    sb = bins.setdefault(idx, {}).setdefault(b, [0, 0, 0, [], [], [], []])
    if is_gem:
        sb[1 if is_u20 else 2] += 1
        sb[5].append(ms)
        sb[6].append(kb)
    else:
        sb[0] += 1
        sb[3].append(ms)
        sb[4].append(kb)


def _finalize_sparse_bins(
    bins: dict[int, dict[int, list[Any]]],
    pct_fn: Callable[[list[float], float], float],
) -> dict[str, list[list[Any]]]:
    """Finalize sparse per-entity bins into 16-element transport-split percentile tuples."""
    by_ent: dict[str, list[list[Any]]] = {}
    for idx in sorted(bins):
        rows: list[list[Any]] = []
        for b in sorted(bins[idx]):
            ic, gok, gov, ims, ikb, gms, gkb = bins[idx][b]
            p50_m, p95_m, p50_k, p95_k = _compute_pcts(ims + gms, ikb + gkb, pct_fn)
            ip50_m, ip95_m, ip50_k, ip95_k = _compute_pcts(ims, ikb, pct_fn)
            gp50_m, gp95_m, gp50_k, gp95_k = _compute_pcts(gms, gkb, pct_fn)
            rows.append([b, ic, gok, gov, p50_m, p95_m, p50_k, p95_k, ip50_m, ip95_m, gp50_m, gp95_m, ip50_k, ip95_k, gp50_k, gp95_k])
        by_ent[str(idx)] = rows
    return by_ent


def _roll_resolution(
    res: str,
    records: list[tuple[datetime, bool, bool, float, float, int | None, int | None]],
    d_lo: date, h_lo: int, d_hi: date, h_hi: int,
    pct_fn: Callable[[list[float], float], float],
) -> tuple[dict[str, Any], dict[str, list[list[Any]]], dict[str, list[list[Any]]]]:
    """Aggregate all timestamped records for a single resolution grid."""
    _, count, meta = _grid_spec(res, d_lo, h_lo, d_hi, h_hi, clamp=True)
    dates, locate = _build_grid_dates_and_locator(res, count, meta)

    g_ide_c, g_gem_ok_c, g_gem_over_c = [0] * count, [0] * count, [0] * count
    g_ide_kb_sum, g_gem_kb_sum = [0.0] * count, [0.0] * count
    g_ide_ms: list[list[float]] = [[] for _ in range(count)]
    g_ide_kb: list[list[float]] = [[] for _ in range(count)]
    g_gem_ms: list[list[float]] = [[] for _ in range(count)]
    g_gem_kb: list[list[float]] = [[] for _ in range(count)]
    srv_bins: dict[int, dict[int, list[Any]]] = {}
    sub_bins: dict[int, dict[int, list[Any]]] = {}

    for dt_loc, is_gem, is_u20, kb, ms, srv_idx, tool_idx in records:
        b = locate(dt_loc)
        if is_gem:
            if is_u20:
                g_gem_ok_c[b] += 1
            else:
                g_gem_over_c[b] += 1
            g_gem_kb_sum[b] += kb; g_gem_ms[b].append(ms); g_gem_kb[b].append(kb)
        else:
            g_ide_c[b] += 1; g_ide_kb_sum[b] += kb; g_ide_ms[b].append(ms); g_ide_kb[b].append(kb)
        if srv_idx is not None:
            _accum_sparse_bin(srv_bins, srv_idx, b, is_gem, is_u20, ms, kb)
        if tool_idx is not None:
            _accum_sparse_bin(sub_bins, tool_idx, b, is_gem, is_u20, ms, kb)

    p50_ms_l, p95_ms_l, p50_kb_l, p95_kb_l = [], [], [], []
    ide_p50_ms_l, ide_p95_ms_l, gem_p50_ms_l, gem_p95_ms_l = [], [], [], []
    ide_p50_kb_l, ide_p95_kb_l, gem_p50_kb_l, gem_p95_kb_l = [], [], [], []
    for b in range(count):
        p50_m, p95_m, p50_k, p95_k = _compute_pcts(g_ide_ms[b] + g_gem_ms[b], g_ide_kb[b] + g_gem_kb[b], pct_fn)
        ip50_m, ip95_m, ip50_k, ip95_k = _compute_pcts(g_ide_ms[b], g_ide_kb[b], pct_fn)
        gp50_m, gp95_m, gp50_k, gp95_k = _compute_pcts(g_gem_ms[b], g_gem_kb[b], pct_fn)
        p50_ms_l.append(p50_m); p95_ms_l.append(p95_m); p50_kb_l.append(p50_k); p95_kb_l.append(p95_k)
        ide_p50_ms_l.append(ip50_m); ide_p95_ms_l.append(ip95_m); ide_p50_kb_l.append(ip50_k); ide_p95_kb_l.append(ip95_k)
        gem_p50_ms_l.append(gp50_m); gem_p95_ms_l.append(gp95_m); gem_p50_kb_l.append(gp50_k); gem_p95_kb_l.append(gp95_k)

    col_res = {
        "step_hours": STEP_HOURS[res], "dates": dates,
        "ide_calls": g_ide_c, "gem_ok_calls": g_gem_ok_c, "gem_over_calls": g_gem_over_c,
        "ide_kb": [round(x, 1) for x in g_ide_kb_sum], "gem_kb": [round(x, 1) for x in g_gem_kb_sum],
        "p50_ms": p50_ms_l, "p95_ms": p95_ms_l, "p50_kb": p50_kb_l, "p95_kb": p95_kb_l,
        "ide_p50_ms": ide_p50_ms_l, "ide_p95_ms": ide_p95_ms_l, "gem_p50_ms": gem_p50_ms_l, "gem_p95_ms": gem_p95_ms_l,
        "ide_p50_kb": ide_p50_kb_l, "ide_p95_kb": ide_p95_kb_l, "gem_p50_kb": gem_p50_kb_l, "gem_p95_kb": gem_p95_kb_l,
    }
    return col_res, _finalize_sparse_bins(srv_bins, pct_fn), _finalize_sparse_bins(sub_bins, pct_fn)


def _horizon_stats(ms_vals: list[float], kb_vals: list[float], pct_fn: Callable[[list[float], float], float]) -> dict[str, Any]:
    """Compute exact calls/p50_ms/p50_kb for one server horizon slice."""
    if not ms_vals:
        return {"calls": 0, "p50_ms": None, "p50_kb": None}
    p50_m, _, p50_k, _ = _compute_pcts(ms_vals, kb_vals, pct_fn)
    return {"calls": len(ms_vals), "p50_ms": p50_m, "p50_kb": p50_k}


def _compute_server_horizons(
    extracted: Sequence[tuple[float, datetime, bool, bool, float, float, int | None, int | None]],
    anchor_ts: float,
    by_server: dict[str, Any],
    pct_fn: Callable[[list[float], float], float],
) -> dict[str, dict[str, Any]]:
    """Compute exact 100%-window per-server span, last_7d, and last_5h horizon metrics keyed by str(srv_idx)."""
    cuts = (("span", None), ("last_7d", anchor_ts - 7.0 * 86400.0), ("last_5h", anchor_ts - 5.0 * 3600.0))
    n_srv = len(by_server)
    acc: list[tuple[dict[str, tuple[list[float], list[float]]], list[int]]] = [
        ({label: ([], []) for label, _ in cuts}, [0, 0]) for _ in range(n_srv)
    ]
    for ep, _, is_gem, _, kb, ms, srv_idx, _ in extracted:
        if srv_idx is None or not (0 <= srv_idx < n_srv):
            continue
        slots, tr_cnt = acc[srv_idx]
        for label, cut in cuts:
            if cut is None or ep >= cut:
                slots[label][0].append(ms); slots[label][1].append(kb)
        tr_cnt[0 if is_gem else 1] += 1

    horizons: dict[str, dict[str, Any]] = {}
    for idx, srv_meta in enumerate(by_server.values()):
        slots, (gem_c, ide_c) = acc[idx]
        raw_tr = srv_meta.get("transport") if isinstance(srv_meta, dict) else None
        tr = str(raw_tr) if raw_tr in ("gemini_cap", "local_ide", "mixed") else (
            "mixed" if gem_c > 0 and ide_c > 0 else ("gemini_cap" if gem_c > 0 else "local_ide")
        )
        horizons[str(idx)] = {"transport": tr, **{k: _horizon_stats(v[0], v[1], pct_fn) for k, v in slots.items()}}
    return horizons


def compute_wire_time_payload(
    matched: list[tuple[float | None, dict[str, Any]]],
    *,
    start_date: str, end_date: str, display_tz: Any,
    eff_prod: Callable[[dict[str, Any]], str],
    classify_transport_fn: Callable[[str], str],
    parse_subtool_fn: Callable[[dict[str, Any]], tuple[str, str]],
    rec_kb_fn: Callable[[dict[str, Any]], float],
    rec_under_20kb_fn: Callable[[dict[str, Any], float], bool],
    percentile_fn: Callable[[list[float], float], float],
    by_server: dict[str, Any],
    top_subtools: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute window_anchor_ts, recency_summary, and multi-resolution time_buckets over 100% of timestamped calls."""
    tz = display_tz or timezone.utc
    srv_idx_map = {str(srv): i for i, srv in enumerate(by_server.keys())}
    sub_idx_map = {
        (str(r.get("server") or ""), str(r.get("subtool") or "")): i
        for i, r in enumerate(top_subtools[:MAX_SUBTOOL_BUCKETS])
    }

    extracted: list[tuple[float, datetime, bool, bool, float, float, int | None, int | None]] = []
    anchor_ts = 0.0
    for ep_raw, rec in matched:
        ep = _valid_ep(ep_raw)
        if ep is None or not isinstance(rec, dict):
            continue
        try:
            dt_loc = datetime.fromtimestamp(ep, tz=timezone.utc).astimezone(tz)
        except (OverflowError, OSError, ValueError):
            continue
        if ep > anchor_ts:
            anchor_ts = ep
        srv, sub = parse_subtool_fn(rec)
        kb, ms = _finite_nonneg(rec_kb_fn(rec)), _finite_nonneg(rec.get("duration_ms"))
        is_gem = classify_transport_fn(eff_prod(rec)) == "gemini_cap"
        is_u20 = bool(rec_under_20kb_fn(rec, kb))
        extracted.append((ep, dt_loc, is_gem, is_u20, kb, ms, srv_idx_map.get(srv), sub_idx_map.get((srv, sub))))

    if not extracted:
        return empty_wire_time_payload()

    recency_summary = {
        label: _summarize_window_slice(
            [(is_gem, is_u20, kb, ms) for ep, _, is_gem, is_u20, kb, ms, _, _ in extracted if ep >= anchor_ts - secs],
            percentile_fn,
        )
        for label, secs in _RECENCY_WINDOWS
    }

    min_dt, max_dt = min(item[1] for item in extracted), max(item[1] for item in extracted)
    s_dt, e_dt = _parse_iso_date(start_date), _parse_iso_date(end_date)
    d_lo = min(s_dt, min_dt.date()) if s_dt is not None else min_dt.date()
    d_hi = max(e_dt, max_dt.date()) if e_dt is not None else max_dt.date()
    h_lo = 0 if (s_dt is not None and s_dt <= min_dt.date()) else min_dt.hour
    h_hi = 23 if (e_dt is not None and e_dt >= max_dt.date()) else max_dt.hour
    base_res = resolve_base_res(
        s_dt.isoformat() if s_dt is not None else min_dt.date().isoformat(),
        e_dt.isoformat() if e_dt is not None else max_dt.date().isoformat(),
    )
    start_pos = _RES_ORDER.index(base_res) if base_res in _RES_ORDER else 0
    available_res = [
        res for res in _RES_ORDER[start_pos:]
        if _grid_spec(res, d_lo, h_lo, d_hi, h_hi, clamp=False)[0] <= MAX_WIRE_BUCKETS
    ] or ["1w"]

    bucket_recs = [(dt_loc, is_gem, is_u20, kb, ms, s_idx, t_idx) for _, dt_loc, is_gem, is_u20, kb, ms, s_idx, t_idx in extracted]
    by_res, by_server_res, by_subtool_res = {}, {}, {}
    for res in available_res:
        by_res[res], by_server_res[res], by_subtool_res[res] = _roll_resolution(res, bucket_recs, d_lo, h_lo, d_hi, h_hi, percentile_fn)

    return {
        "window_anchor_ts": float(anchor_ts),
        "recency_summary": recency_summary,
        "time_buckets": {
            "base_res": available_res[0], "available_res": available_res, "by_res": by_res,
            "by_server_res": by_server_res, "by_subtool_res": by_subtool_res,
            "server_horizons": _compute_server_horizons(extracted, anchor_ts, by_server, percentile_fn),
        },
    }


def _subtool_recency_stats(
    rows: Sequence[tuple[bool, bool, float, float]],
    tot_window_calls: int,
    pct_fn: Callable[[list[float], float], float],
) -> dict[str, Any]:
    calls, gem_c, gem_ok, gem_over, _, (p50_m, p95_m, p50_k, p95_k) = _cohort_counts_and_pcts(rows, pct_fn)
    return {
        "calls": calls,
        "share_pct": round((calls / tot_window_calls) * 100.0, 1) if tot_window_calls > 0 else 0.0,
        "p50_ms": p50_m, "p95_ms": p95_m, "p50_kb": p50_k, "p95_kb": p95_k,
        "gem_calls": gem_c, "gem_over_20kb_count": gem_over,
        "gem_under_20kb_pct": round((gem_ok / gem_c) * 100.0, 1) if gem_c > 0 else None,
    }


def enrich_subtools_recency(
    top_subtools: list[dict[str, Any]],
    matched: list[tuple[float | None, dict[str, Any]]],
    anchor_ts: float,
    *,
    total_calls: int,
    eff_prod: Callable[[dict[str, Any]], str],
    classify_transport_fn: Callable[[str], str],
    parse_subtool_fn: Callable[[dict[str, Any]], tuple[str, str]],
    rec_kb_fn: Callable[[dict[str, Any]], float],
    rec_under_20kb_fn: Callable[[dict[str, Any], float], bool],
    percentile_fn: Callable[[list[float], float], float],
) -> list[dict[str, Any]]:
    """Return a shallow-copied subtools list enriched with window share_pct plus 5h/7d recency metrics."""
    anchor = _valid_ep(anchor_ts) or 0.0
    cut_5h, cut_7d = anchor - 5.0 * 3600.0, anchor - 7.0 * 86400.0
    by_key_5h: dict[tuple[str, str], list[tuple[bool, bool, float, float]]] = {}
    by_key_7d: dict[tuple[str, str], list[tuple[bool, bool, float, float]]] = {}
    tot_5h, tot_7d = 0, 0

    if anchor > 0.0:
        for ep_raw, rec in matched:
            ep = _valid_ep(ep_raw)
            if ep is None or ep < cut_7d or not isinstance(rec, dict):
                continue
            key = parse_subtool_fn(rec)
            kb, ms = _finite_nonneg(rec_kb_fn(rec)), _finite_nonneg(rec.get("duration_ms"))
            entry = (classify_transport_fn(eff_prod(rec)) == "gemini_cap", bool(rec_under_20kb_fn(rec, kb)), kb, ms)
            tot_7d += 1
            by_key_7d.setdefault(key, []).append(entry)
            if ep >= cut_5h:
                tot_5h += 1
                by_key_5h.setdefault(key, []).append(entry)

    out: list[dict[str, Any]] = []
    for row in top_subtools:
        key = (str(row.get("server") or ""), str(row.get("subtool") or ""))
        calls = max(0, int(row.get("calls") or 0))
        out.append({
            **row,
            "share_pct": round((calls / total_calls) * 100.0, 1) if total_calls > 0 else 0.0,
            "last_5h": _subtool_recency_stats(by_key_5h.get(key) or [], tot_5h, percentile_fn),
            "last_7d": _subtool_recency_stats(by_key_7d.get(key) or [], tot_7d, percentile_fn),
        })
    return out
