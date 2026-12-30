#!/usr/bin/env python3
"""agy_nexus.pool_cost_series — 3-Pool Cadence Cost Series & Project 3-Pool Splits."""
from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, timedelta
from pathlib import Path
import re, time
from typing import Any

from agy_nexus import gemini_budget
from agy_nexus.model_pricing import classify_model_key, get_model_specs_map
from agy_nexus.telemetry_scanner import DISPLAY_TZ

MICRO_PER_USD = 1_000_000.0
POOL_KEYS = ("google", "partner", "api")
POOL_LABELS = {"google": "Antigravity Gemini Pool", "partner": "Partner Pool", "api": "Metered Gemini API"}


def _nni(v: Any) -> int:
    try: return 0 if (isinstance(v, bool) or v is None) else max(0, int(v))
    except (TypeError, ValueError, OverflowError): return 0


def _nnf(v: Any) -> float:
    try: return max(0.0, n) if (n := (0.0 if (isinstance(v, bool) or v is None) else float(v))) == n else 0.0
    except (TypeError, ValueError, OverflowError): return 0.0


def _coerce_date(v: Any, fb: date) -> date:
    if isinstance(v, (datetime, date)): return v.date() if isinstance(v, datetime) else v
    try: return date.fromisoformat(str(v).strip()[:10]) if isinstance(v, str) and v.strip() else fb
    except ValueError: return fb


def _norm_pk(raw: Any) -> str:
    return s[3:].strip() if (s := str(raw or "").strip().lower()).startswith("ws:") else s


def _slugify(raw: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", str(raw or "").strip()).strip("-")[:64]


def _project_slug(proj: dict[str, Any]) -> str:
    if raw := str(proj.get("slug") or "").strip(): return _slugify(raw)
    ws = [str(w) for w in (proj.get("workspaces") or ()) if w] or ([str(proj["workspace_path"])] if proj.get("workspace_path") else [])
    if ws:
        w0 = ws[0].rstrip("/")
        if rs := (Path(w0).parent.name if "/worktrees/" in w0 else Path(w0).name):
            return _slugify(rs)
    return _slugify(str(proj.get("project_id") or proj.get("project_name") or "").lower())


def _pool_lookup(model_rows: Any) -> dict[str, str]:
    pm = {str(mk): ("google" if str((sp or {}).get("pool_key") or "google").strip().lower() == "google" else "partner") for mk, sp in (get_model_specs_map() or {}).items()}
    for r in model_rows or ():
        if isinstance(r, dict) and (mk := str(r.get("model_key") or "").strip()) and (pk := str(r.get("pool_key") or "").strip().lower()):
            pm[mk] = "google" if pk == "google" else "partner"
    return pm


def _resolve_pool(mk: str, pm: dict[str, str]) -> str:
    return pm[mk] if mk in pm else pm.get(classify_model_key(mk), "google")


def _row_retail_usd(row: dict[str, Any]) -> float:
    if (cm := row.get("cost_usd_micros")) is not None and _nni(cm) > 0: return _nni(cm) / MICRO_PER_USD
    for k in ("est_cost_usd", "api_retail_usd", "api_retail_value_usd"):
        if row.get(k) is not None: return _nnf(row.get(k))
    return 0.0


def _three_way_pcts(g: float, p: float, a: float) -> tuple[float, float, float]:
    vals = [max(0.0, float(g)), max(0.0, float(p)), max(0.0, float(a))]
    if (tot := sum(vals)) <= 0.0: return 0.0, 0.0, 0.0
    pcts = [round((v / tot) * 100.0, 1) for v in vals]
    if abs(diff := round(100.0 - sum(pcts), 1)) >= 0.05:
        idx = max((i for i in range(3) if vals[i] > 0.0), key=lambda i: (vals[i], -i))
        pcts[idx] = round(max(0.0, pcts[idx] + diff), 1)
    return pcts[0], pcts[1], pcts[2]


def build_three_pool_split_summary(model_rows: list[dict[str, Any]] | None, api_metered_usd: float = 0.0) -> dict[str, float]:
    """Return 3-pool USD and percentage split summary across Google, Partner, and Metered API."""
    pm = _pool_lookup(model_rows)
    g_raw = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) == "google")
    p_raw = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) != "google")
    g_usd, p_usd, a_usd = round(g_raw, 2), round(p_raw, 2), round(_nnf(api_metered_usd), 2)
    g_pct, p_pct, a_pct = _three_way_pcts(g_usd, p_usd, a_usd)
    return {"google_usd": g_usd, "partner_usd": p_usd, "api_usd": a_usd, "google_pct": g_pct, "partner_pct": p_pct, "api_pct": a_pct, "total_usd": round(g_usd + p_usd + a_usd, 2)}


def _aggregate_ms_if_needed(ms: dict[str, Any] | None) -> dict[str, Any] | None:
    """Adaptively bin 1h base slots (or >420d daily series) to daily or weekly without mutating ms."""
    if not isinstance(ms, dict) or not isinstance(ms.get("dates"), list) or not ms["dates"]: return ms
    dates, sh, res = [str(d) for d in ms["dates"]], ms.get("step_hours"), str(ms.get("resolution") or "").strip().lower()
    if sh == 168 or "week" in res: return ms
    is_hourly = any(len(d) > 10 and (":" in d or "T" in d) for d in dates) or sh == 1 or "hour" in res or "1h" in res
    unique_days = len({d[:10] for d in dates})
    if (is_hourly and unique_days <= 3) or (not is_hourly and unique_days <= 420): return ms
    target_res, target_sh = ("daily", 24) if (is_hourly and unique_days <= 420) else ("weekly", 168)
    def _monday(ds: str) -> str:
        try: dt = date.fromisoformat(ds[:10]); return (dt - timedelta(days=dt.weekday())).isoformat()
        except ValueError: return ds[:10]
    slot_keys = [_monday(d) if target_sh == 168 else d[:10] for d in dates]
    new_dates = sorted(set(slot_keys)); key_idx = {k: i for i, k in enumerate(new_dates)}; slot_to_idx = [key_idx[k] for k in slot_keys]
    out = {**ms, "resolution": target_res, "step_hours": target_sh, "dates": new_dates}
    for field in ("cost_layers", "token_layers", "layers"):
        if not isinstance(src := ms.get(field), dict): continue
        agg: dict[str, list[float]] = {}
        for mk, vals in src.items():
            if not isinstance(vals, (list, tuple)): continue
            acc = [0.0] * len(new_dates)
            for i in range(min(len(dates), len(vals))): acc[slot_to_idx[i]] += _nnf(vals[i])
            agg[mk] = acc
        out[field] = agg
    return out


def _resolve_cadence_and_dates(ms: dict[str, Any] | None, start_d: date, end_d: date, now_ep: float, period: Any) -> tuple[str, int, list[str]]:
    ms = _aggregate_ms_if_needed(ms)
    if isinstance(ms, dict) and isinstance(ms.get("dates"), list) and ms["dates"]:
        dates, sh, res = [str(d) for d in ms["dates"]], ms.get("step_hours"), str(ms.get("resolution") or "").strip().lower()
        if sh == 168 or "week" in res: return "weekly", 168, dates
        if sh == 24 or "daily" in res or "24h" in res: return "daily", 24, dates
        if sh == 1 or "hour" in res or "1h" in res: return "hourly", 1, dates
        return ("hourly", 1, dates) if (len(dates[0]) > 10 and (":" in dates[0] or "T" in dates[0])) else ("daily", 24, dates)
    pk = str((period.get("key") or period.get("timeframe") or "") if isinstance(period, dict) else (period or "")).strip().lower()
    p_res, p_sh = (str(period.get("resolution") or "").strip().lower(), period.get("step_hours")) if isinstance(period, dict) else ("", None)
    n_days, now_dt = max(1, (end_d - start_d).days + 1), datetime.fromtimestamp(now_ep, tz=DISPLAY_TZ)
    if p_sh == 168 or "week" in p_res or (n_days > 420 and p_sh != 24 and "daily" not in p_res):
        dates, cur = [], start_d
        while cur <= end_d: dates.append(cur.isoformat()); cur += timedelta(days=7)
        return "weekly", 168, dates
    if p_sh == 1 or "hour" in p_res or (n_days <= 3 and p_sh != 24 and "daily" not in p_res and pk not in ("week", "7d")):
        return "hourly", 1, [f"{(start_d + timedelta(days=o)).isoformat()} {h:02d}:00" for o in range(n_days) for h in range((now_dt.hour if (start_d + timedelta(days=o)) == now_dt.date() else 23) + 1)]
    return "daily", 24, [(start_d + timedelta(days=i)).isoformat() for i in range(n_days)]


def build_cadence_dates_and_bin(
    ms: dict[str, Any] | None = None, start_d: date | str | None = None, end_d: date | str | None = None,
    now_ep: float | None = None, period: Any = None,
) -> tuple[str, int, list[str], Any]:
    """Resolve cadence, step_hours, date labels, and a timestamp/date-to-bin-index mapper."""
    eff_now = float(now_ep) if now_ep is not None else time.time()
    today_d = datetime.fromtimestamp(eff_now, tz=DISPLAY_TZ).date()
    p_s, p_e = (period.get("start_date"), period.get("end_date")) if isinstance(period, dict) else (None, None)
    ms_d = ms.get("dates") if isinstance(ms, dict) and isinstance(ms.get("dates"), list) else None
    s_d = _coerce_date(start_d if start_d is not None else (p_s or (str(ms_d[0])[:10] if ms_d else None)), today_d)
    e_d = _coerce_date(end_d if end_d is not None else (p_e or (str(ms_d[-1])[:10] if ms_d else None)), today_d)
    if e_d < s_d: s_d, e_d = e_d, s_d
    res, step_h, dates = _resolve_cadence_and_dates(_aggregate_ms_if_needed(ms), s_d, e_d, eff_now, period)
    n_bins = len(dates)
    h_idx = {(l[:10], int(l[11:13])): i for i, l in enumerate(dates) if step_h == 1 and len(l) >= 13 and l[11:13].isdigit()}
    d_idx = {l[:10]: i for i, l in enumerate(dates) if step_h == 24 and len(l) >= 10}
    w_starts = [_coerce_date(l[:10], s_d) for l in dates] if step_h == 168 else []
    def _bin(ts: Any) -> int | None:
        if n_bins <= 0 or ts is None or isinstance(ts, bool): return None
        if isinstance(ts, (int, float)):
            if ts <= 0.0: return None
            dt = datetime.fromtimestamp(float(ts), tz=DISPLAY_TZ); d_val, hr = dt.date(), dt.hour
        elif isinstance(ts, datetime):
            dt = ts.astimezone(DISPLAY_TZ) if ts.tzinfo else ts; d_val, hr = dt.date(), dt.hour
        elif isinstance(ts, date): d_val, hr = ts, 0
        elif isinstance(ts, str) and (s := ts.strip()) and (d_val := _coerce_date(s[:10], date.min)) != date.min:
            hr = int(s[11:13]) if len(s) >= 13 and s[11:13].isdigit() else 0
        else: return None
        if d_val < s_d or d_val > e_d: return None
        if step_h == 1: return h_idx.get((d_val.isoformat(), hr))
        if step_h == 24: return d_idx.get(d_val.isoformat())
        return pos if 0 <= (pos := bisect_right(w_starts, d_val) - 1) < n_bins else None
    return res, step_h, dates, _bin


def _ws_repo_name(raw_ws: Any) -> str:
    w0 = str(raw_ws or "").strip().rstrip("/")
    return (Path(w0).parent.name if "/worktrees/" in w0 else Path(w0).name) if w0 else ""


def _alias_variants(vals: Any) -> set[str]:
    out: set[str] = set()
    for raw in vals or ():
        if not (s := str(raw or "").strip()): continue
        ws_n = _ws_repo_name(s) if ("/" in s or "\\" in s) else ""
        for item in (s, ws_n):
            if item:
                out.update(c for c in (item, item.lower(), _norm_pk(item), _slugify(item), _slugify(item).lower(), _slugify(_norm_pk(item)).lower()) if c)
    return out


def _entry_matches_project(entry: dict[str, Any], targets: set[str]) -> bool:
    rp = str(entry.get("project_id") or entry.get("pid") or "").strip()
    wn = _ws_repo_name(entry.get("workspace"))
    rw = str(entry.get("workspace_slug") or entry.get("slug") or entry.get("ws_slug") or "").strip() or wn
    return bool(_alias_variants((rp, rw, wn)) & targets)


def _bucket_api_entries(*, dates: list[str], step_hours: int, start_d: date | str, end_d: date | str, now_ep: float, bg_dir: Path | None, project_id: str, direct_api_entries: Any, project_aliases: tuple[str, ...] | list[str] = (), bin_fn: Any = None) -> list[float]:
    if not (n_bins := len(dates)): return []
    if direct_api_entries is not None:
        raw = direct_api_entries.get("entries") if isinstance(direct_api_entries, dict) else direct_api_entries
    else:
        try: raw = (gemini_budget.get_ledger_entries_and_limits(bg_dir=bg_dir, now_ts=now_ep) or {}).get("entries") or []
        except Exception: raw = []
    if not (entries := raw if isinstance(raw, list) else list(raw or ())): return [0.0] * n_bins
    if bin_fn is None:
        _, _, _, bin_fn = build_cadence_dates_and_bin({"dates": dates, "step_hours": step_hours}, start_d, end_d, now_ep)
    targets = _alias_variants((project_id, *(project_aliases or ())))
    bins = [0] * n_bins
    for entry in entries:
        if not isinstance(entry, dict) or (ep := gemini_budget._entry_ts(entry)) <= 0.0 or (targets and not _entry_matches_project(entry, targets)): continue
        if (idx := bin_fn(ep)) is not None: bins[idx] += _nni(entry.get("micros"))
    return [m / MICRO_PER_USD for m in bins]


def _sum_pool_layers(layer_map: Any, n_bins: int, pm: dict[str, str]) -> tuple[list[float], list[float]]:
    g_arr, p_arr = [0.0] * n_bins, [0.0] * n_bins
    if not isinstance(layer_map, dict): return g_arr, p_arr
    for mk, vals in layer_map.items():
        if isinstance(vals, (list, tuple)):
            dst = g_arr if _resolve_pool(str(mk), pm) == "google" else p_arr
            for i in range(min(n_bins, len(vals))): dst[i] += _nnf(vals[i])
    return g_arr, p_arr


def _derive_pool_cost_layers(ms: dict[str, Any] | None, model_rows: Any, n_bins: int, pm: dict[str, str], share_ratio: Any) -> tuple[list[float], list[float]]:
    if n_bins <= 0: return [], []
    g_arr, p_arr = _sum_pool_layers(ms.get("cost_layers") if isinstance(ms, dict) else None, n_bins, pm)
    g_ret = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) == "google")
    p_ret = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) != "google")
    if (sum(g_arr) + sum(p_arr)) <= 0.0 and (g_ret > 0.0 or p_ret > 0.0):
        g_act, p_act = _sum_pool_layers(ms.get("token_layers") if isinstance(ms, dict) else None, n_bins, pm)
        if (sum(g_act) + sum(p_act)) <= 0.0: g_act, p_act = _sum_pool_layers(ms.get("layers") if isinstance(ms, dict) else None, n_bins, pm)
        g_tot, p_tot = sum(g_act), sum(p_act)
        g_arr = [g_ret * (v / g_tot) for v in g_act] if g_tot > 0.0 else ([g_ret / n_bins] * n_bins if g_ret > 0.0 else [0.0] * n_bins)
        p_arr = [p_ret * (v / p_tot) for v in p_act] if p_tot > 0.0 else ([p_ret / n_bins] * n_bins if p_ret > 0.0 else [0.0] * n_bins)
    if isinstance(share_ratio, dict):
        g_sr, p_sr = _nnf(share_ratio.get("google", 1.0)), _nnf(share_ratio.get("partner", 1.0))
        return [v * g_sr for v in g_arr], [v * p_sr for v in p_arr]
    if share_ratio is not None and not isinstance(share_ratio, bool):
        sr = _nnf(share_ratio)
        return [v * sr for v in g_arr], [v * sr for v in p_arr]
    return g_arr, p_arr


def build_daily_cost_by_pool(
    model_series: dict[str, Any] | None, model_usage_rows: list[dict[str, Any]] | None, *,
    bg_dir: Path | None = None, start_d: date | str, end_d: date | str, now_ep: float | None = None,
    period: Any = None, project_id: str = "", direct_api_entries: Any = None, share_ratio: Any = None,
    project_aliases: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Build cadence-aware 3-pool stacked cost series (Google, Partner, Metered Gemini API)."""
    eff_now = float(now_ep) if now_ep is not None else time.time()
    eff_ms = _aggregate_ms_if_needed(model_series)
    res, step_h, dates, bin_fn = build_cadence_dates_and_bin(eff_ms, start_d, end_d, eff_now, period)
    g_raw, p_raw = _derive_pool_cost_layers(eff_ms, model_usage_rows, len(dates), _pool_lookup(model_usage_rows), share_ratio)
    a_raw = _bucket_api_entries(dates=dates, step_hours=step_h, start_d=start_d, end_d=end_d, now_ep=eff_now, bg_dir=bg_dir, project_id=project_id, direct_api_entries=direct_api_entries, project_aliases=project_aliases, bin_fn=bin_fn)
    g_tot, p_tot, a_tot = round(sum(g_raw), 2), round(sum(p_raw), 2), round(sum(a_raw), 2)
    return {
        "resolution": res, "step_hours": step_h, "dates": dates, "keys": list(POOL_KEYS), "labels": dict(POOL_LABELS),
        "layers": {"google": [round(v, 4) for v in g_raw], "partner": [round(v, 4) for v in p_raw], "api": [round(v, 4) for v in a_raw]},
        "totals": {"google": g_tot, "partner": p_tot, "api": a_tot, "all": round(g_tot + p_tot + a_tot, 2)},
    }


def _match_api_micros(projects: list[dict[str, Any]], by_proj_api_micros: dict[str, int]) -> dict[str, int]:
    matched, consumed = {}, set()
    if not by_proj_api_micros: return matched
    norm_keys = {str(k): _norm_pk(k) for k in by_proj_api_micros}
    def _claim(pid: str, cands: tuple[str, ...]) -> None:
        cset = {c for c in cands if c}
        for rk, val in by_proj_api_micros.items():
            if (rks := str(rk)) not in consumed and (rks in cset or norm_keys[rks] in cset):
                matched[pid] = matched.get(pid, 0) + _nni(val); consumed.add(rks)
    for p in projects: _claim(pid := str(p.get("project_id") or ""), (pid, pid.lower(), _norm_pk(pid)))
    for p in projects: _claim(pid := str(p.get("project_id") or ""), (sl := _project_slug(p), sl.lower(), _slugify(p.get("project_name")).lower()))
    return matched


def _project_pool_shares(proj: dict[str, Any], pm: dict[str, str], fleet_shares: tuple[float, float]) -> tuple[float, float]:
    g_acc = p_acc = 0.0
    def _fold(m_map: Any) -> None:
        nonlocal g_acc, p_acc
        if not isinstance(m_map, dict): return
        for mk, val in m_map.items():
            amt = _nnf(val.get("cost_micros") or val.get("est_cost_usd") or val.get("tokens") or val.get("steps")) if isinstance(val, dict) else _nnf(val)
            if _resolve_pool(str(mk), pm) == "google": g_acc += amt
            else: p_acc += amt
    _fold(proj.get("model_cost_micros") or proj.get("model_splits"))
    for s in proj.get("sessions") or ():
        if not isinstance(s, dict): continue
        if s.get("model_cost_micros") or s.get("model_splits"): _fold(s.get("model_cost_micros") or s.get("model_splits"))
        elif mk := str(s.get("model_key") or s.get("dominant_model_key") or "").strip():
            amt = _nnf(s.get("window_cost_micros") or s.get("window_cost_usd") or s.get("window_tokens") or s.get("window_steps"))
            if _resolve_pool(mk, pm) == "google": g_acc += amt
            else: p_acc += amt
    return (g_acc / tot, p_acc / tot) if (tot := g_acc + p_acc) > 0.0 else fleet_shares


def compute_project_three_pool_splits(
    proj_rows: list[dict[str, Any]], model_rows: list[dict[str, Any]] | None, *, by_proj_api_micros: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Enrich project rows (top_projects or project_cost_rows) with factual 3-pool USD and % splits."""
    if not proj_rows: return proj_rows
    pm = _pool_lookup(model_rows)
    fg = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) == "google")
    fp = sum(_row_retail_usd(r) for r in (model_rows or ()) if isinstance(r, dict) and _resolve_pool(str(r.get("model_key") or ""), pm) != "google")
    fleet_shares = (fg / ftot, fp / ftot) if (ftot := fg + fp) > 0.0 else (1.0, 0.0)
    flat = [p for p in proj_rows if isinstance(p, dict)]
    for p in list(flat):
        if isinstance(p.get("projects"), list): flat.extend(cp for cp in p["projects"] if isinstance(cp, dict))
    api_matched = _match_api_micros(flat, by_proj_api_micros) if by_proj_api_micros is not None else {}
    for proj in flat:
        pid = str(proj.get("project_id") or "")
        api_usd = round((api_matched.get(pid, 0) or (sum(api_matched.get(str(cp.get("project_id") or ""), 0) for cp in proj["projects"] if isinstance(cp, dict)) if isinstance(proj.get("projects"), list) else 0)) / MICRO_PER_USD, 2) if by_proj_api_micros is not None else round(_nnf(proj.get("direct_api_usd")), 2)
        retail = _nnf(proj["api_retail_value_usd"]) if proj.get("api_retail_value_usd") is not None else (_nni(proj["window_cost_micros"]) / MICRO_PER_USD if proj.get("window_cost_micros") is not None else _nnf(proj.get("window_cost_usd")))
        g_sh, p_sh = _project_pool_shares(proj, pm, fleet_shares)
        g_usd, p_usd = round(retail * g_sh, 2), round(retail * p_sh, 2)
        if retail > 0.0 and abs(diff := round(round(retail, 2) - (g_usd + p_usd), 2)) >= 0.005:
            if g_sh >= p_sh: g_usd = round(max(0.0, g_usd + diff), 2)
            else: p_usd = round(max(0.0, p_usd + diff), 2)
        g_pct, p_pct, a_pct = _three_way_pcts(g_usd, p_usd, api_usd)
        proj["pool_breakdown"] = {"google_usd": g_usd, "partner_usd": p_usd, "api_usd": api_usd, "google_pct": g_pct, "partner_pct": p_pct, "api_pct": a_pct, "total_usd": round(g_usd + p_usd + api_usd, 2)}
        proj["google_pct"], proj["partner_pct"], proj["api_pct"] = g_pct, p_pct, a_pct
    return proj_rows


def _fit_len(vals: Any, n_bins: int) -> list[float]:
    arr = [_nnf(v) for v in (vals or ())]
    return (arr[:n_bins] + [0.0] * max(0, n_bins - len(arr))) if n_bins > 0 else []


def _project_ide_usd(proj: dict[str, Any] | None) -> float:
    if not isinstance(proj, dict): return 0.0
    for k in ("ide_retail_usd", "api_retail_value_usd", "total_usd", "window_cost_usd"):
        if proj.get(k) is not None: return _nnf(proj.get(k))
    return (_nni(proj.get("window_cost_micros")) / MICRO_PER_USD) if proj.get("window_cost_micros") is not None else 0.0


def _project_label(row: dict[str, Any] | None, hier_p: dict[str, Any] | None, pid: str) -> str:
    for src in (row, hier_p):
        if not isinstance(src, dict): continue
        for k in ("label", "project_name", "slug"):
            if val := str(src.get(k) or "").strip(): return val
    return pid


def _dominant_pool_for_project(row: dict[str, Any] | None, hier_p: dict[str, Any] | None, pm: dict[str, str]) -> str:
    for src in (row, hier_p):
        if isinstance(src, dict) and (dp := str(src.get("dominant_pool") or "").strip().lower()) in POOL_KEYS:
            return dp
    for src in (row, hier_p):
        if not isinstance(src, dict): continue
        if isinstance(pb := src.get("pool_breakdown"), dict):
            vals = [("google", _nnf(pb.get("google_usd") if pb.get("google_usd") is not None else pb.get("google_pct"))), ("partner", _nnf(pb.get("partner_usd") if pb.get("partner_usd") is not None else pb.get("partner_pct"))), ("api", _nnf(pb.get("api_usd") if pb.get("api_usd") is not None else pb.get("api_pct")))]
            if sum(v for _, v in vals) > 0.0: return max(vals, key=lambda x: x[1])[0]
        pcts = [("google", _nnf(src.get("google_pct"))), ("partner", _nnf(src.get("partner_pct"))), ("api", _nnf(src.get("api_pct")))]
        if sum(v for _, v in pcts) > 0.0: return max(pcts, key=lambda x: x[1])[0]
    for src in (hier_p, row):
        if not isinstance(src, dict): continue
        if _nnf(src.get("direct_api_usd")) > _project_ide_usd(src) and _nnf(src.get("direct_api_usd")) > 0.0: return "api"
        g_sh, p_sh = _project_pool_shares(src, pm, (1.0, 0.0))
        return "google" if g_sh >= p_sh else "partner"
    return "google"


def _coerce_api_bins(val: Any, out_dates: list[str], bin_fn: Any, alloc_fn: Any) -> list[float]:
    if (n_bins := len(out_dates)) <= 0 or val is None: return [0.0] * max(0, n_bins)
    if isinstance(val, (list, tuple)): return _fit_len(val, n_bins)
    if isinstance(val, dict):
        for k in ("data", "series", "daily"):
            if isinstance(val.get(k), (list, tuple)): return _fit_len(val[k], n_bins)
        bins, is_h = [0.0] * n_bins, bool(len(out_dates[0]) > 10 and (":" in out_dates[0] or "T" in out_dates[0]))
        for dk, dv in val.items():
            if (amt := _nnf(dv)) <= 0.0: continue
            d_s = str(dk).strip()
            if not (is_h and len(d_s) <= 10) and bin_fn is not None and (idx := bin_fn(d_s)) is not None: bins[idx] += amt
            elif matches := [i for i, od in enumerate(out_dates) if od[:10] == d_s[:10]]:
                for i in matches: bins[i] += amt / len(matches)
        return bins
    return alloc_fn(_nnf(val)) if isinstance(val, (int, float)) and not isinstance(val, bool) else [0.0] * n_bins


def _match_direct_api_map(api_map: dict[str, Any], cand_ids: list[str], meta_fn: Any, out_dates: list[str], bin_fn: Any, alloc_fn: Any) -> tuple[dict[str, list[float]], set[str]]:
    matched, consumed, n_bins = {}, set(), len(out_dates)
    if not api_map or n_bins <= 0: return matched, consumed
    norm_k = {str(k): _norm_pk(k) for k in api_map}
    def _claim(pid: str, cands: tuple[str, ...]) -> None:
        cset = {c for c in cands if c}
        for rk, rv in api_map.items():
            if (rks := str(rk)) not in consumed and (rks in cset or norm_k[rks] in cset):
                consumed.add(rks); bv = _coerce_api_bins(rv, out_dates, bin_fn, alloc_fn)
                cur = matched.setdefault(pid, [0.0] * n_bins)
                for i in range(n_bins): cur[i] += bv[i]
    for pid in cand_ids: _claim(pid, (pid, pid.lower(), _norm_pk(pid)))
    for pid in cand_ids: _claim(pid, meta_fn(pid))
    return matched, consumed


def _collect_ranked_project_series(
    hier_top: list[dict[str, Any]], hier_other: dict[str, Any] | None, row_by_id: dict[str, dict[str, Any]],
    agg_layers: dict[str, list[float]], has_hier_dates: bool, n_bins: int, curve: list[float], pm: dict[str, str],
    direct_api_by_project: dict[str, Any] | None = None, out_dates: list[str] | None = None, bin_fn: Any = None,
) -> tuple[list[dict[str, Any]], list[float], int]:
    """Collect non-zero per-project series (IDE + optional direct API additions) plus tail series."""
    curve_sum = sum(curve)
    def _alloc(tot: float) -> list[float]:
        if n_bins <= 0 or tot <= 0.0: return [0.0] * n_bins
        return [tot * (c / curve_sum) for c in curve] if curve_sum > 0.0 else [tot / n_bins] * n_bins

    hier_by_id = {str(hp["project_id"]): hp for hp in hier_top}
    other_children = {str(op["project_id"]): op for op in ((hier_other or {}).get("projects") or (hier_other or {}).get("sessions") or ()) if isinstance(op, dict) and op.get("project_id")}
    has_other = bool(hier_other and isinstance(hier_other.get("cost_series"), (list, tuple)) and "__other__" in agg_layers)
    other_data = _fit_len(agg_layers["__other__"], n_bins) if has_other else [0.0] * n_bins
    other_count = (len(other_children) or _nni((hier_other or {}).get("projects_count")) or 1) if (has_other and sum(other_data) > 0.0) else 0
    cand_ids = [p for p in dict.fromkeys([*row_by_id.keys(), *hier_by_id.keys(), *([] if has_other else other_children.keys())]) if not (has_other and p in other_children and p not in hier_by_id)]
    api_map = direct_api_by_project if isinstance(direct_api_by_project, dict) else {}
    dates_ref = out_dates if out_dates is not None else [""] * n_bins
    def _meta(pid: str) -> tuple[str, ...]:
        src = row_by_id.get(pid) or hier_by_id.get(pid) or other_children.get(pid)
        sl = _project_slug(src) if isinstance(src, dict) else ""
        return (sl, sl.lower(), _slugify(_project_label(row_by_id.get(pid), hier_by_id.get(pid) or other_children.get(pid), pid)).lower())
    api_by_pid, consumed = _match_direct_api_map(api_map, cand_ids, _meta, dates_ref, bin_fn, _alloc)
    items: list[dict[str, Any]] = []
    for pid in cand_ids:
        r, hp, oc = row_by_id.get(pid), hier_by_id.get(pid), other_children.get(pid)
        raw_data = _fit_len(agg_layers[pid], n_bins) if (has_hier_dates and pid in agg_layers) else _alloc(_project_ide_usd(r) if r is not None else _project_ide_usd(hp or oc))
        if av := api_by_pid.get(pid): raw_data = [raw_data[i] + av[i] for i in range(n_bins)]
        if (tot := sum(raw_data)) <= 0.0: continue
        items.append({"project_id": pid, "label": _project_label(r, hp or oc, pid), "dominant_pool": _dominant_pool_for_project(r, hp or oc, pm), "_raw_total": tot, "_raw_data": raw_data})
    for rk, rv in api_map.items():
        if (rks := str(rk)) in consumed: continue
        bv = _coerce_api_bins(rv, dates_ref, bin_fn, _alloc)
        if rks in ("__other__", "__other_projects__") or (has_other and rks in other_children):
            other_data = [other_data[i] + bv[i] for i in range(n_bins)]
            if other_count == 0 and sum(other_data) > 0.0: other_count = len(other_children) or _nni((hier_other or {}).get("projects_count")) or 1
        elif (tot := sum(bv)) > 0.0:
            items.append({"project_id": rks, "label": rks, "dominant_pool": "api", "_raw_total": tot, "_raw_data": bv})
    items.sort(key=lambda it: (-round(it["_raw_total"], 4), -it["_raw_total"], it["label"].lower(), it["project_id"]))
    return items, other_data, other_count


def build_daily_cost_by_project(
    project_hierarchy: dict[str, Any] | None = None, project_rows: list[dict[str, Any]] | dict[str, Any] | None = None, *,
    home_billing: dict[str, Any] | None = None, daily_cost_by_pool: dict[str, Any] | None = None,
    model_series: dict[str, Any] | None = None, model_usage_rows: list[dict[str, Any]] | None = None,
    start_d: date | str | None = None, end_d: date | str | None = None, now_ep: float | None = None,
    period: Any = None, top_n: int = 6, direct_api_by_project: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build cadence-aware stacked Project Cost Over Time payload (top_n projects + Other)."""
    eff_now = float(now_ep) if now_ep is not None else time.time()
    p_hier = project_hierarchy if isinstance(project_hierarchy, dict) else {}
    hier_top = [p for p in (p_hier.get("top_projects") or ()) if isinstance(p, dict) and p.get("project_id") and p.get("project_id") != "__other_projects__" and not p.get("is_rollup")]
    hier_other = p_hier.get("other_projects") if isinstance(p_hier.get("other_projects"), dict) else None
    has_hier_dates = isinstance(p_hier.get("dates"), list) and len(p_hier["dates"]) > 0
    raw_layers = {str(hp["project_id"]): [_nnf(v) for v in hp["cost_series"]] for hp in hier_top if isinstance(hp.get("cost_series"), (list, tuple))}
    if hier_other and isinstance(hier_other.get("cost_series"), (list, tuple)):
        raw_layers["__other__"] = [_nnf(v) for v in hier_other["cost_series"]]
    if has_hier_dates: src_ms: dict[str, Any] | None = {"dates": list(p_hier["dates"]), "step_hours": p_hier.get("step_hours"), "resolution": p_hier.get("resolution"), "cost_layers": raw_layers}
    elif isinstance(model_series, dict) and model_series.get("dates"): src_ms = model_series
    elif isinstance(daily_cost_by_pool, dict) and daily_cost_by_pool.get("dates"):
        src_ms = {"dates": list(daily_cost_by_pool["dates"]), "step_hours": daily_cost_by_pool.get("step_hours"), "resolution": daily_cost_by_pool.get("resolution"), "cost_layers": daily_cost_by_pool.get("layers") if isinstance(daily_cost_by_pool.get("layers"), dict) else {}}
    else: src_ms = None

    agg_ms = _aggregate_ms_if_needed(src_ms)
    cadence, step_hours, out_dates, bin_fn = build_cadence_dates_and_bin(agg_ms, start_d, end_d, eff_now, period)
    n_bins, pm, curve = len(out_dates), _pool_lookup(model_usage_rows), []
    if isinstance(daily_cost_by_pool, dict) and isinstance(daily_cost_by_pool.get("layers"), dict) and len(daily_cost_by_pool.get("dates") or ()) == n_bins:
        g_l, p_l = daily_cost_by_pool["layers"].get("google") or (), daily_cost_by_pool["layers"].get("partner") or ()
        curve = [(_nnf(g_l[i]) if i < len(g_l) else 0.0) + (_nnf(p_l[i]) if i < len(p_l) else 0.0) for i in range(n_bins)]
    elif isinstance(model_series, dict) and isinstance((ms_agg := _aggregate_ms_if_needed(model_series)), dict) and len(ms_agg.get("dates") or ()) == n_bins:
        g_arr, p_arr = _derive_pool_cost_layers(ms_agg, model_usage_rows, n_bins, pm, None)
        curve = [g_arr[i] + p_arr[i] for i in range(n_bins)]

    rows_in = (home_billing.get("project_cost_rows") or home_billing.get("projects") or ()) if (isinstance(home_billing, dict) and project_rows is None) else ((project_rows.get("project_cost_rows") or project_rows.get("projects") or ()) if isinstance(project_rows, dict) else (project_rows or ()))
    row_by_id = {str(r["project_id"]): r for r in rows_in if isinstance(r, dict) and r.get("project_id") and r.get("project_id") != "__other_projects__"}
    agg_layers = ((agg_ms or {}).get("cost_layers") or {}) if has_hier_dates else {}
    items, other_hier_data, other_hier_count = _collect_ranked_project_series(hier_top, hier_other, row_by_id, agg_layers, has_hier_dates, n_bins, curve, pm, direct_api_by_project=direct_api_by_project, out_dates=out_dates, bin_fn=bin_fn)
    eff_top_n = max(1, _nni(top_n)) if top_n is not None else 6
    top_items, rem_items = items[:eff_top_n], items[eff_top_n:]
    series = [{"project_id": it["project_id"], "label": it["label"], "dominant_pool": it["dominant_pool"], "total_usd": round(it["_raw_total"], 4), "data": [round(v, 4) for v in it["_raw_data"]]} for it in top_items]
    rem_count, other_series = len(rem_items) + other_hier_count, None
    if rem_count > 0:
        o_raw = [other_hier_data[i] + sum(it["_raw_data"][i] for it in rem_items) for i in range(n_bins)]
        if (o_tot := sum(o_raw)) > 0.0: other_series = {"project_id": "__other__", "label": "Other", "dominant_pool": "mixed", "total_usd": round(o_tot, 4), "project_count": rem_count, "data": [round(v, 4) for v in o_raw]}
        else: rem_count = 0
    return {"cadence": cadence, "step_hours": step_hours, "dates": out_dates, "top_n": eff_top_n, "total_projects": len(series) + rem_count, "series": series, "other_series": other_series}

