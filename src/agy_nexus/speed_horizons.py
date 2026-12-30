#!/usr/bin/env python3
"""agy_nexus.speed_horizons — Multi-Horizon Speed Metrics & Project/Session Rollups."""
from __future__ import annotations

from collections import Counter
import math
from typing import Any

from agy_nexus.model_pricing import is_model_sunset
from agy_nexus.speed_helpers import (
    DEFAULT_MAX_SCATTER_RUNS, _EFFORT_LABELS, _fin, _quantile, _sint, select_per_view_scatter_runs,
)

WINDOW_5H_S, WINDOW_7D_S = 18000.0, 604800.0
SCATTER_KEYS = ("r", "m", "ml", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "sv", "sf", "rl", "fs", "eo", "ch", "dep", "n", "tk")
SCATTER_COLS: tuple[str, ...] = ("r", "m", "e", "b", "ts", "st", "sps", "dm", "rw", "fp", "sv", "sf", "rl", "fs", "eo", "ch", "tk", "p", "c", "mn", "cu", "cs")
_BUCKET_CODES = {"5h": 0, "7d": 1, "older": 2}
_EFFORT_ORDER = ("L", "M", "H")


def _safe_round(val: Any, ndigits: int) -> float | None:
    """Round finite numeric values to ndigits, rejecting NaN, Inf, bool, and None."""
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return round(f, ndigits) if math.isfinite(f) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _max_run_ts(items: list[dict[str, Any]]) -> float:
    """Return the maximum finite positive timestamp across run items, or 0.0."""
    best = 0.0
    for x in items:
        if not isinstance(x, dict):
            continue
        for k in ("ts", "_ts", "last_ts"):
            v = _safe_round(x.get(k), 3)
            if v is not None and v > best:
                best = v
    return best if math.isfinite(best) and best > 0.0 else 0.0


def attach_share_pcts(
    rows: list[dict[str, Any]], total_5h: int | float, total_7d: int | float,
) -> list[dict[str, Any]]:
    """Attach finite share_5h_pct and share_7d_pct fields onto every cohort row."""
    t5 = _safe_round(total_5h, 6)
    t7 = _safe_round(total_7d, 6)
    t5_pos = t5 if (t5 is not None and t5 > 0.0) else 0.0
    t7_pos = t7 if (t7 is not None and t7 > 0.0) else 0.0
    for row in rows:
        r5 = max(0.0, _fin(row.get("runs_5h"), 0.0))
        r7 = max(0.0, _fin(row.get("runs_7d"), 0.0))
        s5 = _safe_round((r5 / t5_pos) * 100.0, 1) if t5_pos > 0.0 else 0.0
        s7 = _safe_round((r7 / t7_pos) * 100.0, 1) if t7_pos > 0.0 else 0.0
        row["share_5h_pct"] = s5 if (s5 is not None and math.isfinite(s5)) else 0.0
        row["share_7d_pct"] = s7 if (s7 is not None and math.isfinite(s7)) else 0.0
    return rows


def _horizon_slice(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute core speed/rework/cache/survival aggregates for a single horizon slice."""
    runs = len(items)
    if runs == 0:
        return {
            "runs": 0, "clean_pct": 0.0, "cache_pct": None, "survival_pct": 0.0,
            "rework_rate_pct": 0.0, "sec_per_step": None, "median_dur_min": None, "avg_steps": 0.0,
            "total_tokens": 0, "tokens_per_run": 0, "median_tokens": 0,
        }
    rw_items = [x for x in items if not x.get("_no_rw")]
    if rw_items:
        rework_runs = sum(_sint(x.get("rw")) for x in rw_items)
        gross_lines = sum(max(0, _sint(x.get("_gl"))) for x in rw_items)
        surv_lines = sum(max(0, _sint(x.get("_sl"))) for x in rw_items)
        rework_rate_pct = _safe_round((rework_runs / len(rw_items)) * 100.0, 1)
        clean_pct = _safe_round(max(0.0, 100.0 - (rework_rate_pct if rework_rate_pct is not None else 0.0)), 1)
        survival_pct = _safe_round((surv_lines / gross_lines) * 100.0, 1) if gross_lines > 0 else clean_pct
    else:
        rework_rate_pct = clean_pct = survival_pct = None
    tot_in = sum(max(0, _sint(x.get("_in"))) for x in items)
    tot_ch = sum(max(0, _sint(x.get("_ch"))) for x in items)
    cache_pct = _safe_round(max(0.0, min(100.0, (tot_ch / tot_in) * 100.0)), 1) if tot_in > 0 else None
    dur_items = [x for x in items if _fin(x.get("_active_s"), 0.0) > 0.0]
    tot_dur_steps = sum(max(0, _sint(x.get("st"))) for x in dur_items)
    tot_active_s = sum(_fin(x.get("_active_s"), 0.0) for x in dur_items)
    sec_per_step = _safe_round(tot_active_s / tot_dur_steps, 2) if (tot_dur_steps > 0 and math.isfinite(tot_active_s)) else None
    dm_vals = [f for x in items if x.get("dm") is not None and math.isfinite(f := _fin(x.get("dm"), math.nan))]
    step_vals = [float(max(0, _sint(x.get("st")))) for x in items]
    toks = [t for x in items if (t := _sint(x.get("_tok"))) > 0]
    med_tok = _quantile([float(t) for t in toks], 0.5, 0) if toks else None
    return {
        "runs": runs,
        "clean_pct": clean_pct,
        "cache_pct": cache_pct,
        "survival_pct": survival_pct,
        "rework_rate_pct": rework_rate_pct,
        "sec_per_step": sec_per_step,
        "median_dur_min": _quantile(dm_vals, 0.5, 2),
        "avg_steps": _safe_round(sum(step_vals) / runs, 1),
        "total_tokens": sum(toks),
        "tokens_per_run": round(sum(toks) / len(toks)) if toks else 0,
        "median_tokens": round(med_tok) if med_tok is not None else 0,
    }


def compute_horizon_stats(
    items: list[dict[str, Any]], window_5h_s: float = WINDOW_5H_S, window_7d_s: float = WINDOW_7D_S,
) -> dict[str, Any]:
    """Compute span, 7d, and 5h horizon dicts; 7d and 5h are None when empty."""
    w5 = _fin(window_5h_s, WINDOW_5H_S)
    w7 = _fin(window_7d_s, WINDOW_7D_S)
    items_5h = [x for x in items if math.isfinite(a := _fin(x.get("_age_s"), math.nan)) and a <= w5]
    items_7d = [x for x in items if math.isfinite(a := _fin(x.get("_age_s"), math.nan)) and a <= w7]
    return {
        "span": _horizon_slice(items),
        "7d": _horizon_slice(items_7d) if items_7d else None,
        "5h": _horizon_slice(items_5h) if items_5h else None,
    }


def attach_horizons_to_cohort(coh: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach computed multi-horizon stats onto coh while preserving all existing cohort fields."""
    coh["horizons"] = compute_horizon_stats(items)
    return coh


def summarize_cohort(
    items: list[dict[str, Any]], window_5h_s: float = WINDOW_5H_S, window_7d_s: float = WINDOW_7D_S,
) -> dict[str, Any]:
    """Compute exact cohort aggregates, cache hit rates, and IQR quantiles across runs in a group."""
    w5, w7 = _fin(window_5h_s, WINDOW_5H_S), _fin(window_7d_s, WINDOW_7D_S)
    items_5h = [x for x in items if math.isfinite(a := _fin(x.get("_age_s"), math.nan)) and a <= w5]
    items_7d = [x for x in items if math.isfinite(a := _fin(x.get("_age_s"), math.nan)) and a <= w7]
    rw_items = [x for x in items if not x.get("_no_rw")]
    rw_5h, rw_7d = [x for x in items_5h if not x.get("_no_rw")], [x for x in items_7d if not x.get("_no_rw")]
    span = _horizon_slice(items)
    runs, runs_5h, runs_7d = span["runs"], len(items_5h), len(items_7d)
    gross_lines = sum(max(0, _sint(x.get("_gl"))) for x in rw_items)
    surv_lines = sum(max(0, _sint(x.get("_sl"))) for x in rw_items)
    clean_5h = _safe_round(max(0.0, 100.0 - (sum(_sint(x.get("rw")) for x in rw_5h) / len(rw_5h)) * 100.0), 1) if rw_5h else None
    clean_7d = _safe_round(max(0.0, 100.0 - (sum(_sint(x.get("rw")) for x in rw_7d) / len(rw_7d)) * 100.0), 1) if rw_7d else None
    sps_vals = [float(x["sps"]) for x in items if x.get("sps") is not None and math.isfinite(_fin(x.get("sps"), math.nan))]
    dm_vals = [float(x["dm"]) for x in items if x.get("dm") is not None and math.isfinite(_fin(x.get("dm"), math.nan))]
    step_vals = [float(max(0, _sint(x.get("st")))) for x in items]
    fp_vals = [float(_fin(x.get("fp"), 0.0)) for x in rw_items]
    sv_vals = [float(_fin(x.get("sv"), 0.0)) for x in rw_items]
    ch_vals = [float(x["ch"]) for x in items if x.get("ch") is not None and math.isfinite(_fin(x.get("ch"), math.nan))]
    real_sv = [float(_fin(x.get("sv"), 0.0)) for x in rw_items if not x.get("sf")]
    sv_q_vals = real_sv or sv_vals
    rw_pct_vals = [round(100.0 - v, 1) for v in fp_vals]
    toks = [float(t) for x in items if (t := _sint(x.get("_tok"))) > 0]
    return {
        "runs": runs, "runs_5h": runs_5h, "runs_7d": runs_7d,
        "rework_runs": sum(_sint(x.get("rw")) for x in rw_items) if rw_items else None,
        "rework_loops": sum(max(0, _sint(x.get("rl"))) for x in items),
        "failed_steps": sum(max(0, _sint(x.get("fs"))) for x in items),
        "edit_ops": sum(max(0, _sint(x.get("eo"))) for x in items),
        "gross_lines": gross_lines, "surv_lines": surv_lines,
        "rework_rate_pct": span["rework_rate_pct"], "clean_pct": span["clean_pct"],
        "clean_5h_pct": clean_5h, "clean_7d_pct": clean_7d,
        "survival_pct": span["survival_pct"], "survival_is_fallback": gross_lines <= 0,
        "cache_pct": span["cache_pct"], "median_cache_pct": _quantile(ch_vals, 0.5, 1),
        "p25_cache_pct": _quantile(ch_vals, 0.25, 1), "p75_cache_pct": _quantile(ch_vals, 0.75, 1),
        "avg_steps": span["avg_steps"], "sec_per_step": span["sec_per_step"],
        "median_dur_min": span["median_dur_min"],
        "median_clean_pct": _quantile(fp_vals, 0.5, 1), "median_survival_pct": _quantile(sv_q_vals, 0.5, 1),
        "median_rework_pct": _quantile(rw_pct_vals, 0.5, 1),
        "p25_sps": _quantile(sps_vals, 0.25, 2), "p75_sps": _quantile(sps_vals, 0.75, 2),
        "p25_dur_min": _quantile(dm_vals, 0.25, 2), "p75_dur_min": _quantile(dm_vals, 0.75, 2),
        "p25_steps": _quantile(step_vals, 0.25, 1), "p75_steps": _quantile(step_vals, 0.75, 1),
        "p25_clean_pct": _quantile(fp_vals, 0.25, 1), "p75_clean_pct": _quantile(fp_vals, 0.75, 1),
        "p25_survival_pct": _quantile(sv_q_vals, 0.25, 1), "p75_survival_pct": _quantile(sv_q_vals, 0.75, 1),
        "p25_rework_pct": _quantile(rw_pct_vals, 0.25, 1), "p75_rework_pct": _quantile(rw_pct_vals, 0.75, 1),
        "total_tokens": int(round(sum(toks))),
        "tokens_per_run": int(round(sum(toks) / len(toks))) if toks else 0,
        "median_tokens": int(round(_quantile(toks, 0.5, 0) or 0.0)) if toks else 0,
        "p25_tokens": int(round(_quantile(toks, 0.25, 0) or 0.0)) if toks else 0,
        "p75_tokens": int(round(_quantile(toks, 0.75, 0) or 0.0)) if toks else 0,
    }


def bucket_scatter_runs(
    runs: list[dict[str, Any]], bucket_s: int, now_ep: float, model_labels: dict[str, str],
    *, group_mode: str = "role",
) -> list[dict[str, Any]]:
    """Aggregate runs into continuous time-bucketed slices by (entity_key, effort, time_bucket)."""
    b_sec = max(1, _sint(bucket_s, 21600))
    grouped: dict[tuple[str, str, int], list[dict[str, Any]]] = {}
    for x in runs:
        if group_mode == "model":
            g_key = str(x["m"])
        elif group_mode == "project":
            g_key = str(x["_pid"])
        elif group_mode == "session":
            g_key = str(x["_cid"])
        else:
            g_key = str(x["r"])
        grouped.setdefault((g_key, str(x.get("e") or ""), int(_sint(x.get("ts")) // b_sec)), []).append(x)
    out: list[dict[str, Any]] = []
    now_f = _fin(now_ep, 0.0)
    for (g_key, eff, _b_idx), items in grouped.items():
        n = len(items)
        rl = sum(max(0, _sint(x.get("rl"))) for x in items)
        fs = sum(max(0, _sint(x.get("fs"))) for x in items)
        eo = sum(max(0, _sint(x.get("eo"))) for x in items)
        rw = sum(_sint(x.get("rw")) for x in items)
        gl_sum = sum(max(0, _sint(x.get("_gl"))) for x in items)
        sl_sum = sum(max(0, _sint(x.get("_sl"))) for x in items)
        in_sum = sum(max(0, _sint(x.get("_in"))) for x in items)
        ch_sum = sum(max(0, _sint(x.get("_ch"))) for x in items)
        b_toks = [t for x in items if (t := _sint(x.get("_tok"))) > 0]
        fp = round(max(0.0, min(100.0, 100.0 * (1.0 - (rl / eo)))), 1) if eo > 0 else round(max(0.0, min(100.0, 100.0 * (1.0 - (rw / n)))), 1)
        sv = round(max(0.0, min(100.0, (sl_sum / gl_sum) * 100.0)), 1) if gl_sum > 0 else fp
        ch = round(max(0.0, min(100.0, (ch_sum / in_sum) * 100.0)), 1) if in_sum > 0 else None
        st_med = _quantile([float(_sint(x.get("st"))) for x in items], 0.5, 1)
        st: int | float = int(st_med) if (st_med is not None and st_med.is_integer()) else (st_med if st_med is not None else 0)
        max_ts = max(_sint(x.get("ts")) for x in items)
        age_s = max(0.0, now_f - max_ts)
        b_lbl = "5h" if age_s <= WINDOW_5H_S else ("7d" if age_s <= WINDOW_7D_S else "older")
        mk = g_key if group_mode == "model" else sorted(Counter(str(x["m"]) for x in items).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        rk = g_key if group_mode == "role" else sorted(Counter(str(x["r"]) for x in items).items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        rec: dict[str, Any] = {
            "r": rk, "m": mk, "ml": model_labels.get(mk, mk), "e": eff, "b": b_lbl, "ts": max_ts, "st": st,
            "sps": _quantile([float(x["sps"]) for x in items if x.get("sps") is not None], 0.5, 2),
            "dm": _quantile([float(x["dm"]) for x in items if x.get("dm") is not None], 0.5, 2),
            "rw": rw, "fp": fp, "sv": sv, "sf": gl_sum <= 0, "rl": rl, "fs": fs, "eo": eo,
            "ch": ch, "dep": bool(is_model_sunset(mk)), "n": n,
            "tk": int(round(sum(b_toks) / len(b_toks))) if b_toks else 0,
        }
        if group_mode == "project":
            c_cnt = Counter(str(x.get("_cid") or "") for x in items if x.get("_cid"))
            rec["p"] = g_key
            rec["pl"] = str(items[0].get("_pname") or g_key)
            rec["cid"] = sorted(c_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if c_cnt else ""
        elif group_mode == "session":
            rec["cid"] = g_key
            rec["sl"] = str(items[0].get("_stitle") or g_key[:8])
        out.append(rec)
    return out


def stratified_scatter_runs(
    all_runs: list[dict[str, Any]], max_scatter_runs: int, key_field: str = "r",
    extra_keys: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Select up to max_scatter_runs newest slices while ensuring per-entity representation."""
    cap = max(0, _sint(max_scatter_runs, 0))
    if cap == 0 or not all_runs:
        return []
    ordered = sorted(all_runs, key=lambda x: (-x["ts"], -x["st"], x["r"], x["m"], str(x.get(key_field) or "")))
    if len(ordered) <= cap:
        chosen = ordered
    else:
        seen, picked_ids, chosen = set(), set(), []
        for idx, x in enumerate(ordered):
            if x[key_field] not in seen:
                seen.add(x[key_field]); picked_ids.add(idx); chosen.append(x)
                if len(chosen) >= cap:
                    break
        for idx, x in enumerate(ordered):
            if len(chosen) >= cap:
                break
            if idx not in picked_ids:
                chosen.append(x)
        chosen.sort(key=lambda x: (-x["ts"], -x["st"], x["r"], x["m"], str(x.get(key_field) or "")))
    keep_keys = (*SCATTER_KEYS, *extra_keys)
    return [{k: (x.get("n", 1) if k == "n" else (x["tk"] if x.get("tk") is not None else max(0, _sint(x.get("_tok")))) if k == "tk" else x[k]) for k in keep_keys} for x in chosen]


def _ind_sort_key(x: dict[str, Any]) -> tuple[int, int, str, str, str, str]:
    """Newest-first sort key for individual scatter runs."""
    return (-_sint(x.get("ts")), -_sint(x.get("st")), str(x.get("r") or ""), str(x.get("m") or ""), str(x.get("_pid") or x.get("p") or ""), str(x.get("_cid") or x.get("cid") or ""))


def pack_individual_scatter_runs(
    all_runs: list[dict[str, Any]], max_scatter_runs: int = DEFAULT_MAX_SCATTER_RUNS,
) -> dict[str, Any]:
    """Pack up to max_scatter_runs newest individual runs into interned 22-col arrays."""
    cap = max(0, _sint(max_scatter_runs, 0))
    if cap == 0 or not all_runs:
        return {"scatter_mode": "individual", "scatter_cap": cap, "scatter_tables": {"r": [], "m": [], "p": [], "c": []}, "scatter_cols": list(SCATTER_COLS), "scatter_runs": []}
    chosen = select_per_view_scatter_runs(all_runs, cap, _ind_sort_key)
    tbls: dict[str, list[str]] = {"r": [], "m": [], "p": [], "c": []}
    maps: dict[str, dict[str, int]] = {"r": {}, "m": {}, "p": {}, "c": {}}

    def _intern(k: str, val: str) -> int:
        if (i := maps[k].get(val)) is not None:
            return i
        maps[k][val] = (i := len(tbls[k]))
        tbls[k].append(val)
        return i

    rows: list[list[Any]] = []
    for x in chosen:
        cid = str(x.get("_cid") or x.get("cid") or "")
        no_rw = bool(x.get("_no_rw"))
        fp_v, sv_v = (None, None) if no_rw else (_safe_round(x.get("fp"), 1), _safe_round(x.get("sv"), 1))
        rows.append([
            _intern("r", str(x.get("r") or "")), _intern("m", str(x.get("m") or "")), str(x.get("e") or ""),
            _BUCKET_CODES.get(str(x.get("b") or ""), 2), _sint(x.get("ts")), max(0, _sint(x.get("st"))),
            _safe_round(x.get("sps"), 2), _safe_round(x.get("dm"), 2), 1 if _sint(x.get("rw")) else 0,
            None if no_rw else (0.0 if fp_v is None else fp_v), None if no_rw else (0.0 if sv_v is None else sv_v), 1 if x.get("sf") else 0,
            max(0, _sint(x.get("rl"))), max(0, _sint(x.get("fs"))), max(0, _sint(x.get("eo"))),
            _safe_round(x.get("ch"), 1), max(0, _sint(x.get("_tok") if x.get("_tok") is not None else x.get("tk"))),
            _intern("p", str(x.get("_pid") or x.get("p") or "")), _intern("c", cid) if cid else -1, 1 if x.get("_main") else 0,
            round(_fin(x.get("cu"), 0.0), 6), round(_fin(x.get("cs"), 0.0), 6),
        ])
    return {"scatter_mode": "individual", "scatter_cap": cap, "scatter_tables": tbls, "scatter_cols": list(SCATTER_COLS), "scatter_runs": rows}


def _resolve_run_identity(
    x: dict[str, Any], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]],
) -> tuple[str, str, str, str]:
    """Return (project_id, project_name, root_cid, session_title) for a run record."""
    cid = str(x.get("_cid") or x.get("cid") or "").strip()
    pid = str(x.get("_pid") or x.get("p") or "").strip()
    pname = str(x.get("_pname") or x.get("pl") or "").strip()
    stitle = str(x.get("_stitle") or x.get("sl") or "").strip()
    if pid and pname and (stitle or not cid):
        return pid, pname, cid, stitle or cid[:8]
    raw_meta = (db_convs.get(cid) if cid else None) or {}
    root_meta = raw_meta if isinstance(raw_meta, dict) else {}
    if not root_meta.get("workspace") and root_meta.get("workspace_path"):
        root_meta = {**root_meta, "workspace": root_meta.get("workspace_path")}
    from agy_nexus.stats_series import resolve_canonical_project
    c_pid, c_pname, _ = resolve_canonical_project(root_meta, projects_map)
    eff_pid = pid or c_pid
    eff_pname = pname or c_pname
    eff_title = stitle or str(root_meta.get("title") or "").strip() or (cid[:8] if cid else "session")
    return eff_pid, eff_pname, cid, eff_title


def _extract_color_slots(p_hier: dict[str, Any] | None) -> dict[str, int]:
    """Extract canonical project_id -> color_slot map from p_hier.top_projects."""
    slots: dict[str, int] = {}
    if isinstance(p_hier, dict):
        for tp in p_hier.get("top_projects") or ():
            if isinstance(tp, dict) and tp.get("project_id") and tp.get("color_slot") is not None:
                slots[str(tp["project_id"])] = _sint(tp["color_slot"])
    return slots


def _entity_meta_fields(items: list[dict[str, Any]], model_labels: dict[str, str]) -> dict[str, Any]:
    """Compute dominant effort, active models summary, and top roles summary for a cohort."""
    e_cnt = Counter(str(x["e"]) for x in items if x.get("e") in _EFFORT_LABELS)
    dom_eff = sorted(e_cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if e_cnt else ""
    m_cnt = Counter(str(x["m"]) for x in items if x.get("m"))
    r_cnt = Counter(str(x["r"]) for x in items if x.get("r"))
    active_models = [mk for mk, _ in sorted(m_cnt.items(), key=lambda kv: (-kv[1], kv[0]))]
    top_roles = [rk for rk, _ in sorted(r_cnt.items(), key=lambda kv: (-kv[1], kv[0]))]
    m_names = [model_labels.get(mk, mk) for mk in active_models[:3]]
    return {
        "effort": dom_eff,
        "effort_label": _EFFORT_LABELS.get(dom_eff, ""),
        "active_models": active_models,
        "active_models_summary": ", ".join(m_names) + (f" +{len(active_models) - 3}" if len(active_models) > 3 else ""),
        "top_roles_summary": ", ".join(top_roles[:3]) + (f" +{len(top_roles) - 3}" if len(top_roles) > 3 else ""),
    }


def _build_entity_effort_rows(
    grouped: dict[tuple[str, str], list[dict[str, Any]]], *, is_session: bool, target_pid: str = "",
) -> list[dict[str, Any]]:
    """Build per-(project|session, effort) cohort rings with attached multi-horizon stats."""
    rows: list[dict[str, Any]] = []
    for (ent_key, eff), items in grouped.items():
        if eff not in _EFFORT_LABELS:
            continue
        coh = attach_horizons_to_cohort(summarize_cohort(items), items)
        max_ts = round(_max_run_ts(items), 3)
        if is_session:
            title = str(items[0].get("_stitle") or ent_key[:8])
            head = {
                "key": ent_key, "conversation_id": ent_key, "short_id": ent_key[:8],
                "project_id": target_pid, "label": f"{title} ({eff})",
            }
        else:
            pname = str(items[0].get("_pname") or ent_key)
            head = {"key": ent_key, "project_id": ent_key, "label": f"{pname} ({eff})"}
        rows.append({
            **head, "effort": eff, "effort_label": _EFFORT_LABELS[eff],
            "deprecated": False, "sunset_date": None, "last_updated_ts": max_ts, **coh,
        })
    rows.sort(key=lambda r: (-r["runs"], r["key"], _EFFORT_ORDER.index(r["effort"])))
    return attach_share_pcts(
        rows, sum(_sint(r.get("runs_5h")) for r in rows), sum(_sint(r.get("runs_7d")) for r in rows),
    )


def build_project_and_session_speed(
    all_runs: list[dict[str, Any]], *,
    db_convs: dict[str, dict[str, Any]] | None = None,
    projects_map: dict[str, dict[str, Any]] | None = None,
    model_labels: dict[str, str] | None = None,
    bucket_s: int = 21600,
    now_ep: float = 0.0,
    max_scatter_runs: int = DEFAULT_MAX_SCATTER_RUNS,
    target_pid: str = "",
    p_hier: dict[str, Any] | None = None,
    include_legacy_slices: bool = True,
) -> dict[str, Any]:
    """Build by_project, project_runs, effort_medians_projects, and target-scoped session speed cohorts."""
    db_map, p_map, m_labels = db_convs or {}, projects_map or {}, model_labels or {}
    color_slots = _extract_color_slots(p_hier)
    clean_target_pid = str(target_pid or "").strip()

    proj_groups: dict[str, list[dict[str, Any]]] = {}
    proj_eff_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    sess_groups: dict[str, list[dict[str, Any]]] = {}
    sess_eff_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    norm_runs: list[dict[str, Any]] = []
    target_runs: list[dict[str, Any]] = []

    for raw_x in all_runs:
        pid, pname, cid, stitle = _resolve_run_identity(raw_x, db_map, p_map)
        x = raw_x if (raw_x.get("_pid") == pid and raw_x.get("_pname") == pname and raw_x.get("_cid") == cid and raw_x.get("_stitle") == stitle) else {
            **raw_x, "_pid": pid, "_pname": pname, "_cid": cid, "_stitle": stitle,
        }
        norm_runs.append(x)
        proj_groups.setdefault(pid, []).append(x)
        if x.get("e") in _EFFORT_LABELS:
            proj_eff_groups.setdefault((pid, str(x["e"])), []).append(x)
        if clean_target_pid and pid == clean_target_pid and cid:
            target_runs.append(x)
            sess_groups.setdefault(cid, []).append(x)
            if x.get("e") in _EFFORT_LABELS:
                sess_eff_groups.setdefault((cid, str(x["e"])), []).append(x)

    by_project: list[dict[str, Any]] = []
    for pid, items in sorted(
        proj_groups.items(), key=lambda kv: (-round(_max_run_ts(kv[1]), 3), -len(kv[1]), kv[0]),
    ):
        pname = str(items[0].get("_pname") or pid)
        coh = attach_horizons_to_cohort(summarize_cohort(items), items)
        by_project.append({
            "key": pid, "label": pname, "project_id": pid, "color_slot": color_slots.get(pid),
            "session_count": len({str(x.get("_cid") or "") for x in items if x.get("_cid")}),
            "deprecated": False, "sunset_date": None, "is_read_only": False,
            "last_updated_ts": round(_max_run_ts(items), 3),
            **_entity_meta_fields(items, m_labels), **coh,
        })
    attach_share_pcts(
        by_project, sum(_sint(r.get("runs_5h")) for r in by_project), sum(_sint(r.get("runs_7d")) for r in by_project),
    )

    project_runs = (
        stratified_scatter_runs(bucket_scatter_runs(norm_runs, bucket_s, now_ep, m_labels, group_mode="project"), max_scatter_runs, "p", extra_keys=("p", "pl", "cid"))
        if include_legacy_slices else []
    )
    effort_medians_projects = _build_entity_effort_rows(proj_eff_groups, is_session=False)

    if not clean_target_pid:
        return {
            "by_project": by_project, "effort_medians_projects": effort_medians_projects, "project_runs": project_runs,
            "by_session": [], "effort_medians_sessions": [], "session_runs": [],
        }

    by_session: list[dict[str, Any]] = []
    for cid, items in sorted(sess_groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        stitle = str(items[0].get("_stitle") or cid[:8])
        coh = attach_horizons_to_cohort(summarize_cohort(items), items)
        by_session.append({
            "key": cid, "label": stitle, "short_id": cid[:8],
            "conversation_id": cid, "project_id": clean_target_pid,
            "deprecated": False, "sunset_date": None, "is_read_only": False,
            "last_updated_ts": round(_max_run_ts(items), 3),
            **_entity_meta_fields(items, m_labels), **coh,
        })
    attach_share_pcts(
        by_session, sum(_sint(r.get("runs_5h")) for r in by_session), sum(_sint(r.get("runs_7d")) for r in by_session),
    )

    session_runs = (
        stratified_scatter_runs(bucket_scatter_runs(target_runs, bucket_s, now_ep, m_labels, group_mode="session"), max_scatter_runs, "cid", extra_keys=("cid", "sl"))
        if include_legacy_slices else []
    )
    effort_medians_sessions = _build_entity_effort_rows(sess_eff_groups, is_session=True, target_pid=clean_target_pid)
    return {
        "by_project": by_project, "effort_medians_projects": effort_medians_projects, "project_runs": project_runs,
        "by_session": by_session, "effort_medians_sessions": effort_medians_sessions, "session_runs": session_runs,
    }
