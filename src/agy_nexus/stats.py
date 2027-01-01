#!/usr/bin/env python3
"""agy-nexus-mcp — Usage, Quota, 1h Adaptive Stacked Series, Token Metering & Three-Tier ASCII Engine (v2.7.0)"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import inspect
from pathlib import Path
from typing import Any

from agy_nexus.ascii_default import render_ascii_default, render_ascii_quick
from agy_nexus.ascii_rich import render_ascii_rich
from . import __version__
from agy_nexus.api_digest import collect_digest_evidence, get_digest_summary
from agy_nexus import config as cfg, telemetry_scanner
from .code_health import get_code_health_summary
from .pulse_sync import read_pulse_web_summary
from agy_nexus.error_telemetry import attach_error_summary
from agy_nexus.cost_ledger import compute_hourly_whiskers, load_cost_ledger, merge_and_persist_cost_ledger, read_model_drift_status
from agy_nexus.execution_mode import build_hourly_horizons_safe
from agy_nexus.hourly_horizons import extract_trailing_live_s1
from agy_nexus.model_pricing import build_billing_comparison, build_calibrator_and_sync_billing, compute_step_cost_micros, get_canonical_model_keys, get_model_specs_map, resolve_rate_epoch, split_estimated_tokens
from agy_nexus.pool_cost_series import build_daily_cost_by_pool, build_three_pool_split_summary, compute_project_three_pool_splits
from agy_nexus.project_billing import attach_project_billing
from agy_nexus.project_stats import build_fleet_project_index, build_project_scope_payload, build_project_sessions_series, compact_project_hierarchy_sessions, filter_project_conversations, resolve_target_project_id, sync_project_pool_and_scope
from agy_nexus.billing_reconcile import filter_direct_api_summary_for_project, get_window_direct_api_summary, strip_direct_api_usage
from agy_nexus.catalog_report import build_unmapped_issue_url, finalize_unmapped_models
from agy_nexus.catalog_sync import get_catalog_sync_status
from agy_nexus.retirement import is_session_retired
from agy_nexus.stats_aggregator import fold_direct_api_tokens, fold_live_conversations, fold_orphaned_and_archived, init_agg_state, load_agent_role_specs, load_agent_target_map, load_db_conversations
from agy_nexus.stats_metrics import build_model_comparison_rows, build_subagent_list_rows, compute_pool_window_burn, compute_trailing_24h_slots
from agy_nexus.stats_budget_views import attach_budget_and_advisor_views, build_rework_summary, record_and_attach_pacer_summary, resolve_api_metered_usd
from agy_nexus.stats_recent import enrich_bundle_with_recent_windows; from agy_nexus.speed_telemetry import build_speed_first_pass_payload, reconcile_subagent_model_badges
from agy_nexus.difficulty_telemetry import attach_difficulty_workload
from agy_nexus.stats_series import MODEL_SHORT_LABELS, build_series_and_project_hierarchy, load_projects_meta, resolve_root_conversation, resolve_subagent_model
from agy_nexus.ls_quota_probe import read_quota_snapshot
from agy_nexus.quota_burndown import build_burndown_payload, merge_burndown_observations, propagate_previous_remaining_to_pools, update_snapshot_burndown
from agy_nexus.telemetry_scanner import (
    CACHE_VERSION, DISPLAY_TZ, MAX_WIRE_RING, MODEL_TARGET_ALLOCATION, WIRE_TELEMETRY_RING, classify_model_key, detect_product_name,
    extract_pending_approval, get_live_quota_and_pool_status, get_wire_telemetry_summary, normalize_workspace_name, record_wire_telemetry, scan_transcript_stats, to_1h_slot, to_4h_slot,
)
from agy_nexus.usage_calibrator import MODEL_SUNSET_SCHEDULE, load_calibrator_store

__all__ = ["CACHE_VERSION", "MAX_WIRE_RING", "MODEL_TARGET_ALLOCATION", "WIRE_TELEMETRY_RING", "build_nexus_stats_bundle", "classify_model_key", "detect_product_name", "extract_pending_approval", "get_live_quota_and_pool_status", "get_wire_telemetry_summary", "record_wire_telemetry", "render_ascii_default", "render_ascii_quick", "render_ascii_rich", "render_ascii_stats", "to_4h_slot"]

_ORIG_STATS_HOOKS: dict[str, Any] = {
    "datetime": datetime, "scan_transcript_stats": scan_transcript_stats, "load_db_conversations": load_db_conversations, "load_projects_meta": load_projects_meta, "load_agent_target_map": load_agent_target_map,
    "load_agent_role_specs": load_agent_role_specs, "get_live_quota_and_pool_status": get_live_quota_and_pool_status, "get_code_health_summary": get_code_health_summary, "merge_and_persist_cost_ledger": merge_and_persist_cost_ledger, "load_cost_ledger": load_cost_ledger,
}


def render_ascii_stats(bundle: dict[str, Any], style: str = "default") -> str:
    """Dispatch telemetry bundle to the requested ASCII style: 'default' (72c), 'quick' (40c), or 'rich' (76c)."""
    st = (style or "default").strip().lower()
    if st in ("quick", "compact", "narrow", "40", "mobile"): return render_ascii_quick(bundle)
    if st in ("rich", "wide", "desktop", "full", "76"): return render_ascii_rich(bundle)
    return render_ascii_default(bundle)


def _resolve_window_bounds(period: str, timeframe: str, horizon_mode: str, offset: int, anchor_date: str, today: date) -> tuple[date, date, str, str, str, str, date, int]:
    try: anchor = datetime.strptime(anchor_date.strip()[:10], "%Y-%m-%d").date() if anchor_date else today
    except Exception: anchor = today
    pk_raw, tf_raw, hm_raw = (period or "last_90d").strip().lower(), (timeframe or "").strip().lower(), (horizon_mode or "").strip().lower()
    offset = max(-120, min(120, int(offset)))
    day_aliases, week_aliases = {"today", "1d", "day", "daily", "today_to_date"}, {"7d", "last_7d"}
    if tf_raw in day_aliases or (not tf_raw and pk_raw in day_aliases):
        end_d = anchor + timedelta(days=offset)
        return end_d, end_d, (f"Today ({end_d.strftime('%b %d')})" if offset == 0 else end_d.strftime("%b %d, %Y")), "today", "day", "to_date", anchor, offset
    if tf_raw in week_aliases or (not tf_raw and pk_raw in week_aliases) or (tf_raw in ("week", "weekly") and hm_raw != "to_date"):
        end_d = anchor + timedelta(days=7 * offset)
        return end_d - timedelta(days=6), end_d, "Last 7d", "last_7d", "week", "rolling", anchor, offset
    pk_map = {
        "current_month": ("month", "to_date"), "this_month": ("month", "to_date"), "mtd": ("month", "to_date"),
        "30d": ("month", "rolling"), "last_30d": ("month", "rolling"), "wtd": ("week", "to_date"), "this_week": ("week", "to_date"),
        "last_year": ("year", "rolling"), "rolling_52w": ("year", "rolling"), "52w": ("year", "rolling"),
        "ytd": ("year", "to_date"), "year": ("year", "to_date"), "quarter": ("quarter", "to_date"), "qtr": ("quarter", "to_date"),
    }
    if tf_raw: tf, hm = ("week" if tf_raw in ("week", "weekly") else tf_raw), (hm_raw or "to_date")
    elif pk_raw == "last_month": tf, hm, offset = "month", "to_date", -1
    else: tf, hm = pk_map.get(pk_raw, ("quarter", "rolling"))
    hm, tf = (hm if hm in ("to_date", "rolling") else "to_date"), (tf if tf in ("week", "month", "quarter", "year") else "quarter")
    if hm == "to_date":
        if tf == "week":
            start_d = anchor - timedelta(days=anchor.weekday()) + timedelta(weeks=offset); last_d = start_d + timedelta(days=6)
            end_d = min(today, last_d) if start_d <= today <= last_d else last_d
            return start_d, end_d, f"WTD ({start_d.strftime('%b %d')}–{end_d.strftime('%b %d')})", ("wtd" if start_d <= today <= last_d else f"week_{start_d.isoformat()}"), tf, hm, anchor, offset
        if tf == "month":
            m_idx = anchor.year * 12 + (anchor.month - 1) + offset; ty, tm = m_idx // 12, (m_idx % 12) + 1; start_d, nm = date(ty, tm, 1), m_idx + 1
            last_d = date(nm // 12, (nm % 12) + 1, 1) - timedelta(days=1)
            end_d = min(today, last_d) if (ty == today.year and tm == today.month) else last_d
            return start_d, end_d, start_d.strftime("%b %Y"), ("current_month" if (ty == today.year and tm == today.month) else f"month_{ty}_{tm:02d}"), tf, hm, anchor, offset
        if tf == "quarter":
            q_idx = anchor.year * 4 + ((anchor.month - 1) // 3) + offset; ty, tq = q_idx // 4, (q_idx % 4) + 1; sm = (tq - 1) * 3 + 1; start_d, em = date(ty, sm, 1), sm + 2
            last_d = (date(ty + 1, 1, 1) if em == 12 else date(ty, em + 1, 1)) - timedelta(days=1)
            end_d = min(today, last_d) if (ty == today.year and ((today.month - 1) // 3 + 1) == tq) else last_d
            return start_d, end_d, f"{ty} Q{tq}", f"quarter_{ty}_q{tq}", tf, hm, anchor, offset
        ty = anchor.year + offset; start_d, last_d = date(ty, 1, 1), date(ty, 12, 31)
        return start_d, (min(today, last_d) if ty == today.year else last_d), f"{ty}", ("ytd" if ty == today.year else f"year_{ty}"), tf, hm, anchor, offset
    if tf == "month":
        end_d = min(today, anchor + timedelta(days=offset * 30)); start_d = end_d - timedelta(days=29)
        return start_d, end_d, f"Rolling 30D ({start_d.strftime('%b %d')}–{end_d.strftime('%b %d')})", "month_rolling", tf, hm, anchor, offset
    if tf == "quarter":
        end_d = min(today, anchor + timedelta(days=offset * 91)); start_d = end_d - timedelta(days=90)
        return start_d, end_d, ("Rolling 90 Days" if offset == 0 else f"Rolling 91D ({start_d.strftime('%b %d')}–{end_d.strftime('%b %d')})"), ("last_90d" if offset == 0 else "quarter_rolling"), tf, hm, anchor, offset
    end_d = min(today, anchor + timedelta(days=offset * 364)); start_d = end_d - timedelta(days=363)
    return start_d, end_d, ("Rolling 52 Weeks" if offset == 0 else f"Rolling 52W ({start_d.strftime('%b %d, %Y')}–{end_d.strftime('%b %d, %Y')})"), ("last_year" if offset == 0 else "year_rolling"), tf, hm, anchor, offset


def _build_heatmap_and_tables(
    agg: dict[str, Any], *, start_d: date, end_d: date, today: date, now_hour: int, hm: str, quota_info: dict[str, Any],
    parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path, agent_role_specs: dict[str, dict[str, Any]] | None = None,
    target_proj_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    api_sum = get_window_direct_api_summary(bg_dir, start_d, end_d)
    if target_proj_meta is not None: api_sum = filter_direct_api_summary_for_project(api_sum, target_proj_meta)
    fold_direct_api_tokens(agg, api_sum, s_iso=s_iso, e_iso=e_iso)
    cur, win_st, win_tl, win_tk, win_cs, act_days, peak = start_d, 0, 0, 0, 0, 0, {"date": "", "steps": 0}
    while cur <= end_d:
        ds = cur.strftime("%Y-%m-%d")
        st_c, tl_c, tk_c, cs_c = agg["daily_steps"].get(ds, 0), agg["daily_tools"].get(ds, 0), agg["daily_tokens"].get(ds, 0), agg["daily_cost"].get(ds, 0)
        win_st, win_tl, win_tk, win_cs = win_st + st_c, win_tl + tl_c, win_tk + tk_c, win_cs + cs_c
        if st_c > 0: act_days += 1
        if st_c >= peak["steps"]: peak = {"date": ds, "steps": st_c}
        cur += timedelta(days=1)
    h_cal_s, h_cal_e = (date(end_d.year, 1, 1), date(end_d.year, 12, 31)) if hm == "to_date" else (min(start_d, end_d - timedelta(days=363)), end_d)
    h_cur, h_end = h_cal_s - timedelta(days=h_cal_s.weekday()), h_cal_e + timedelta(days=(6 - h_cal_e.weekday()))
    s_strip_iso, e_strip_iso = h_cur.strftime("%Y-%m-%d"), min(h_end, today).strftime("%Y-%m-%d")
    s_win_iso, e_win_iso = s_iso, min(end_d, today).strftime("%Y-%m-%d")
    in_win_nz = sorted(v for ds, v in agg["daily_steps"].items() if v > 0 and s_win_iso <= ds <= e_win_iso)
    strip_nz = sorted(v for ds, v in agg["daily_steps"].items() if v > 0 and s_strip_iso <= ds <= e_strip_iso)
    nz = in_win_nz if len(in_win_nz) >= 4 else (strip_nz or sorted(v for v in agg["daily_steps"].values() if v > 0))
    q1, q2, q3 = (nz[max(0, int(len(nz) * 0.25) - 1)], nz[max(0, int(len(nz) * 0.50) - 1)], nz[max(0, int(len(nz) * 0.75) - 1)]) if nz else (25, 100, 300)
    heatmap_series: list[dict[str, Any]] = []
    while h_cur <= h_end:
        ds, is_fut = h_cur.strftime("%Y-%m-%d"), h_cur > today
        st_c = 0 if is_fut else agg["daily_steps"].get(ds, 0)
        lvl = -1 if is_fut else (0 if st_c == 0 else (1 if st_c <= q1 else (2 if st_c <= q2 else (3 if st_c <= q3 else 4))))
        heatmap_series.append({"date": ds, "weekday": h_cur.weekday(), "steps": st_c, "tools": 0 if is_fut else agg["daily_tools"].get(ds, 0), "tokens": 0 if is_fut else agg["daily_tokens"].get(ds, 0), "cost_usd": 0.0 if is_fut else round(agg["daily_cost"].get(ds, 0) / 1_000_000.0, 4), "sessions": 0 if is_fut else len(agg["daily_sessions"].get(ds, set())), "level": lvl, "future": is_fut, "in_window": start_d <= h_cur <= end_d})
        h_cur += timedelta(days=1)
    act_d, act_w = max(1, act_days), max(1.0, max(1, act_days) / 7.0)
    ws_sum = max(1, sum(int(w.get("steps", 0)) for w in agg["ws_map"].values()))
    all_ws_list = sorted(agg["ws_map"].values(), key=lambda x: x["steps"], reverse=True)
    for w in all_ws_list:
        tk, st_w, cm_w = int(w.get("tokens", 0)), int(w.get("steps", 0)), int(w.get("cost_usd_micros", 0))
        w.update({"tok_per_day": round(tk / act_d), "tok_per_week": round(tk / act_w), "share_pct": round((st_w / ws_sum) * 100.0, 1), "est_cost_usd": round(cm_w / 1_000_000.0, 2)})
    has_l24, l24_slots = compute_trailing_24h_slots(start_d, end_d, today, now_hour)
    subagent_list = build_subagent_list_rows(agg, act_d, act_w, l24_slots, has_l24, resolve_model_fn=resolve_subagent_model, short_labels=MODEL_SHORT_LABELS, e_iso=e_iso, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, agent_role_specs=agent_role_specs)
    model_comp = build_model_comparison_rows(agg, quota_info, e_iso, l24_slots, has_l24, canonical_keys=get_canonical_model_keys(), specs=get_model_specs_map(), short_labels=MODEL_SHORT_LABELS, resolve_rate_epoch_fn=resolve_rate_epoch, bg_dir=bg_dir, model_tok_splits=agg.get("model_tok_splits"), model_cache_savings=agg.get("model_cache_savings"), end_d_iso=e_iso)
    _attach_post_sunset_calls(model_comp, agg)
    return {"win_steps_sum": win_st, "win_tools_sum": win_tl, "win_tokens_sum": win_tk, "win_cost_sum": win_cs, "active_days": act_days, "act_d": act_d, "act_w": act_w, "peak": peak, "has_last_24h": has_l24, "l24_slots": l24_slots, "heatmap_series": heatmap_series, "all_ws_list": all_ws_list, "subagent_list": subagent_list, "model_comp": model_comp, "direct_api_summary": api_sum}


def _attach_pool_burn_and_shares(
    quota_info: dict[str, Any], full_conv_cache: dict[str, dict[str, Any]], full_db_convs: dict[str, dict[str, Any]], model_comp: list[dict[str, Any]],
    now_loc: datetime, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, agent_target_map: dict[str, str], bg_dir: Path,
) -> None:
    burn_map = compute_pool_window_burn(
        full_conv_cache, full_db_convs, quota_info, now_loc, specs=get_model_specs_map(), classify_fn=classify_model_key,
        compute_cost_fn=compute_step_cost_micros, split_fn=split_estimated_tokens, resolve_root_fn=resolve_root_conversation, resolve_subagent_fn=resolve_subagent_model,
        parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, display_tz=DISPLAY_TZ, bg_dir=bg_dir,
    )
    g_shr = round(sum(float(m.get("actual_pct", 0.0)) for m in model_comp if str(m.get("pool_key") or "").lower() == "google"), 1)
    p_raw = sum(float(m.get("actual_pct", 0.0)) for m in model_comp if str(m.get("pool_key") or "").lower() != "google")
    p_shr = round(max(0.0, 100.0 - g_shr), 1) if (g_shr + p_raw) > 0.0 else 0.0
    pools = quota_info.setdefault("pools", {})
    for pk, shr in (("google", g_shr), ("claude", p_shr)):
        po = pools.setdefault(pk, {})
        po["call_share_pct"] = shr
        po.update(burn_map.get(pk) or {})


def _attach_burndown_and_prev_remaining(
    quota_info: dict[str, Any], *, base_data: Path | None, bg_dir: Path | None, period: str = "current_month",
    timeframe: str = "", horizon_mode: str = "", offset: int = 0, anchor_date: str = "", start_d: date | None = None, end_d: date | None = None,
    persist_history: bool = True,
) -> None:
    """Populate quota_and_pools['burndown'] and previous_remaining_pct without overwriting richer snapshot history."""
    if not isinstance(quota_info, dict): return
    snap_doc = read_quota_snapshot(bg_dir) if bg_dir else None
    lq = quota_info.get("live_quota") if isinstance(quota_info.get("live_quota"), dict) else {}
    if isinstance(snap_doc, dict) and snap_doc.get("state") != "UNAVAILABLE":
        if lq.get("source") == "host_snapshot" or not quota_info.get("pools"): base_snap = snap_doc
        else:
            cand = {k: v for k, v in snap_doc.items() if k not in ("last_live_epoch", "captured_epoch", "last_live_at", "checked_epoch", "checked_at", "burndown", "client_model_configs")}
            cand["pools"], cand["ls_alive"] = quota_info.get("pools") or snap_doc.get("pools"), lq.get("ls_alive", snap_doc.get("ls_alive", True))
            if lq.get("captured_at"): cand["captured_at"] = cand["last_live_at"] = lq["captured_at"]
            base_snap = update_snapshot_burndown(cand, snap_doc)
    else: base_snap = {**quota_info, "ls_alive": lq.get("ls_alive", True)}
    record_and_attach_pacer_summary(quota_info, base_snap, lq, bg_dir, period=period, timeframe=timeframe, horizon_mode=horizon_mode, offset=offset, anchor_date=anchor_date, start_d=start_d, end_d=end_d, persist_history=persist_history)
    cal_doc = load_calibrator_store(base_data)
    merged_snap = merge_burndown_observations(base_snap, cal_doc)
    quota_info["burndown"] = build_burndown_payload(merged_snap, cal_doc)
    propagate_previous_remaining_to_pools(quota_info.setdefault("pools", {}), merged_snap)


def _populate_daily_models(
    agg: dict[str, Any], conv_cache: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]],
    ledger: dict[str, Any] | None, full_live_cids: set[str], *, s_iso: str, e_iso: str, target_pid: str,
) -> None:
    """Ensure agg['daily_models'] ({date_iso: {model_key: calls}}) is populated from slots, day_models, and archived ledger."""
    if isinstance(agg.get("daily_models"), dict) and agg["daily_models"]: return
    dm: dict[str, dict[str, int]] = {}
    for mk, slots in (agg.get("s1_mod_steps") or {}).items():
        for sl_k, cnt in (slots.items() if isinstance(slots, dict) else ()):
            if len(ds := str(sl_k)[:10]) == 10 and (c_i := int(cnt or 0)) > 0: dm.setdefault(ds, {})[mk] = dm.get(ds, {}).get(mk, 0) + c_i
    for cid, cdata in (conv_cache or {}).items():
        if isinstance(cdata, dict) and not bool(db_convs.get(cid, {}).get("is_subagent")) and not cdata.get("slot_1h_models"):
            for ds, dmap in (cdata.get("day_models") or {}).items():
                for mk_r, mv in (dmap.items() if s_iso <= ds <= e_iso and isinstance(dmap, dict) else ()):
                    if (mv_i := int(mv or 0)) > 0:
                        mk = classify_model_key(mk_r)
                        dm.setdefault(ds, {})[mk] = dm.get(ds, {}).get(mk, 0) + mv_i
    for cid, entry in ((ledger or {}).get("conversations") or {}).items():
        if cid not in full_live_cids and isinstance(entry, dict) and (not target_pid or str(entry.get("project_id") or "") == target_pid):
            for ds, dmap in (entry.get("by_date_model") or {}).items():
                for mk_r, mv in (dmap.items() if s_iso <= ds <= e_iso and isinstance(dmap, dict) else ()):
                    if isinstance(mv, dict) and (st_i := int(mv.get("steps") or 0)) > 0:
                        mk = classify_model_key(mk_r)
                        dm.setdefault(ds, {})[mk] = dm.get(ds, {}).get(mk, 0) + st_i
    agg["daily_models"] = dm


def _attach_post_sunset_calls(model_comp: list[dict[str, Any]], agg: dict[str, Any]) -> None:
    """Attach post_sunset_calls from agg['daily_models'] strictly on ds >= effective_date."""
    dm = agg.get("daily_models") if isinstance(agg.get("daily_models"), dict) else {}
    for row in model_comp:
        mk = str(row.get("model_key") or "")
        if mk in MODEL_SUNSET_SCHEDULE:
            eff_dt = str(MODEL_SUNSET_SCHEDULE[mk].get("effective_date") or MODEL_SUNSET_SCHEDULE[mk]["sunset_date"])[:10]
            row["post_sunset_calls"] = sum(int(d.get(mk) or 0) for ds, d in dm.items() if isinstance(d, dict) and str(ds)[:10] >= eff_dt)


def build_nexus_stats_bundle(
    brain_dir: Path | None = None, db_file: Path | None = None, agy_config_dir: Path | None = None, bg_dir: Path | None = None,
    period: str = "last_90d", *, style: str = "default", data_dir: Path | None = None, config_dir: Path | None = None,
    timeframe: str = "", horizon_mode: str = "", offset: int = 0, anchor_date: str = "", project_id: str = "", include_ascii: bool = True, compact_sessions: bool = False,
    persist_async: bool = True, allow_stale_sidecars: bool = True, quota_override: dict[str, Any] | None = None, resolution: str = "",
) -> dict[str, Any]:
    """Build complete multi-window telemetry, 8-model USD ledger, whiskers, canonical hierarchy & ASCII reports."""
    if not any(globals().get(k) is not orig for k, orig in _ORIG_STATS_HOOKS.items()):
        from agy_nexus.fleet_index import get_or_slice_stats_bundle
        return get_or_slice_stats_bundle(brain_dir=brain_dir, db_file=db_file, agy_config_dir=agy_config_dir, bg_dir=bg_dir, period=period, style=style, data_dir=data_dir, config_dir=config_dir, timeframe=timeframe, horizon_mode=horizon_mode, offset=offset, anchor_date=anchor_date, project_id=project_id, include_ascii=include_ascii, compact_sessions=compact_sessions, persist_async=persist_async, allow_stale_sidecars=allow_stale_sidecars, quota_override=quota_override, **({"resolution": resolution} if resolution else {}))
    base_data = data_dir or Path.home() / ".gemini/antigravity"
    brain_dir, db_file = brain_dir or (base_data / "brain"), db_file or (base_data / "conversation_summaries.db")
    agy_config_dir, bg_dir = agy_config_dir or config_dir or (Path.home() / ".gemini/config"), bg_dir or (base_data / "sidecar_data/ag-bridge-bg")
    now_loc = datetime.now(DISPLAY_TZ)
    today = now_loc.date()

    start_d, end_d, p_label, pk, tf, hm, anchor, offset = _resolve_window_bounds(period, timeframe, horizon_mode, offset, anchor_date, today)
    s_iso, e_iso = start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d")
    quota_info = dict(quota_override) if isinstance(quota_override, dict) else get_live_quota_and_pool_status(base_data, agy_config_dir, bg_dir=bg_dir)
    main_info = quota_info.get("active_mainchat_model") or {}
    main_mk, main_switch_date = str(main_info.get("model_key") or "hydrogen"), str(main_info.get("state_updated_date") or "")

    full_conv_cache, full_db_convs = scan_transcript_stats(brain_dir, bg_dir=bg_dir), load_db_conversations(db_file)
    projects_map, agent_target_map, agent_role_specs = load_projects_meta(agy_config_dir), load_agent_target_map(agy_config_dir), load_agent_role_specs(agy_config_dir)
    default_live_bg = (Path.home() / ".gemini/antigravity/sidecar_data/ag-bridge-bg").resolve()
    can_persist = (bg_dir.resolve() != default_live_bg) or any((brain_dir / cid).is_dir() for cid in full_conv_cache)
    parent_model_map = {cid: str(cd.get("last_conv_model") or "") for cid, cd in full_conv_cache.items() if cd.get("last_conv_model")}
    ledger = merge_and_persist_cost_ledger(bg_dir, full_conv_cache, full_db_convs, projects_map=projects_map, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map) if can_persist else load_cost_ledger(bg_dir)
    full_live_cids = set(full_conv_cache.keys())

    from agy_nexus.session_tree import build_project_session_tree
    tree_bundle = build_project_session_tree(active_only=False, limit=180, bg_dir=bg_dir, brain_dir=brain_dir)
    live_sess_map = {str(s["conversation_id"]): s for tp in (tree_bundle.get("projects") or []) for s in (tp.get("sessions") or []) if s.get("conversation_id")}
    conv_cache, db_convs, fleet_idx, target_pid = full_conv_cache, full_db_convs, None, ""
    if (project_id or "").strip():
        fleet_idx = build_fleet_project_index(full_conv_cache, full_db_convs, live_sess_map, projects_map, tree_bundle, s_iso, e_iso, bg_dir=bg_dir, brain_dir=brain_dir, ledger=ledger)
        target_pid = resolve_target_project_id(project_id, fleet_idx["proj_meta"], projects_map)
        conv_cache, db_convs = filter_project_conversations(full_conv_cache, full_db_convs, live_sess_map, projects_map, target_pid)

    agg = init_agg_state()
    fold_live_conversations(agg, conv_cache, db_convs, s_iso=s_iso, e_iso=e_iso, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=bg_dir)
    archived_convs = fold_orphaned_and_archived(agg, db_convs, conv_cache, ledger, full_live_cids, s_iso=s_iso, e_iso=e_iso, target_pid=target_pid, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=bg_dir, projects_map=projects_map)
    _populate_daily_models(agg, conv_cache, db_convs, ledger, full_live_cids, s_iso=s_iso, e_iso=e_iso, target_pid=target_pid)
    target_proj_meta = ((fleet_idx.get("proj_meta") or {}).get(target_pid) or {"project_id": target_pid}) if target_pid and fleet_idx is not None else None
    tbl = _build_heatmap_and_tables(agg, start_d=start_d, end_d=end_d, today=today, now_hour=now_loc.hour, hm=hm, quota_info=quota_info, parent_model_map=parent_model_map, main_mk=main_mk, main_switch_date=main_switch_date, agent_target_map=agent_target_map, bg_dir=bg_dir, agent_role_specs=agent_role_specs, target_proj_meta=target_proj_meta)
    _attach_pool_burn_and_shares(quota_info, full_conv_cache, full_db_convs, tbl["model_comp"], now_loc, parent_model_map, main_mk, main_switch_date, agent_target_map, bg_dir)
    heatmap_series = tbl["heatmap_series"]
    chart_days = [x for x in heatmap_series if not x.get("future") and s_iso <= x["date"] <= e_iso]
    trimmed_days = [x["date"] for x in chart_days] if tf == "year" else [x["date"] for x in (chart_days[max(0, next((idx for idx, x in enumerate(chart_days) if x["steps"] > 0), 0) - 1) :] if len(chart_days) > 7 else chart_days)]
    tree_for_series = {"projects": [tp for tp in (tree_bundle.get("projects") or []) if str(tp.get("project_id") or "") == target_pid]} if target_pid else tree_bundle
    cand_cids = set(agg["root_sess_stats"]) | {str(s.get("conversation_id") or "") for tp in (tree_for_series.get("projects") or []) for s in (tp.get("sessions") or [])}
    retired_cids = {cid for cid in cand_cids if cid and is_session_retired(cid, brain_dir)}
    sess_s1_steps = {rcid: rs["s1_steps"] for rcid, rs in agg["root_sess_stats"].items()} if target_pid else {}
    sess_s1_toks = {rcid: rs["s1_toks"] for rcid, rs in agg["root_sess_stats"].items()} if target_pid else {}
    sess_s1_cost = {rcid: rs["s1_cost"] for rcid, rs in agg["root_sess_stats"].items()} if target_pid else {}
    series_pkg = build_series_and_project_hierarchy(period_key=pk, trimmed_days=trimmed_days, today_iso=today.strftime("%Y-%m-%d"), now_hour=now_loc.hour, s1_tot_steps=agg["s1_tot_steps"], s1_tot_toks=agg["s1_tot_toks"], s1_tot_cost=agg["s1_tot_cost"], s1_mod_steps=agg["s1_mod_steps"], s1_mod_toks=agg["s1_mod_toks"], s1_mod_cost=agg["s1_mod_cost"], s1_sub_steps=agg["s1_sub_steps"], s1_sub_toks=agg["s1_sub_toks"], s1_sub_cost=agg["s1_sub_cost"], s1_ws_steps=agg["s1_ws_steps"], all_ws_list=tbl["all_ws_list"], subagent_list=tbl["subagent_list"], root_sess_stats=agg["root_sess_stats"], db_convs=db_convs, projects_map=projects_map, tree_bundle=tree_for_series, l24_slots=tbl["l24_slots"], has_l24=tbl["has_last_24h"], retired_cids=retired_cids, bg_dir=bg_dir, brain_dir=brain_dir, archived_projects=agg.get("archived_projects"))
    slot_groups, p_hier = series_pkg.pop("groups", []), series_pkg["project_hierarchy"]
    if target_pid and fleet_idx is not None: p_hier["total_sessions_count"], p_hier["latest_session_id"] = fleet_idx["total_sessions_count"], fleet_idx["latest_session_id"]
    elif compact_sessions: compact_project_hierarchy_sessions(p_hier)
    is_live_win = (start_d <= today <= end_d and offset == 0)
    tl_steps, tl_toks = extract_trailing_live_s1(conv_cache, today) if is_live_win else (None, None)
    return _assemble_stats_output(
        agg=agg, tbl=tbl, series_pkg=series_pkg, slot_groups=slot_groups, p_hier=p_hier, heatmap_series=heatmap_series, tree_bundle=tree_bundle, quota_info=quota_info,
        db_convs=db_convs, projects_map=projects_map, fleet_idx=fleet_idx, target_pid=target_pid, archived_convs=archived_convs, sess_s1_steps=sess_s1_steps, sess_s1_toks=sess_s1_toks, sess_s1_cost=sess_s1_cost,
        start_d=start_d, end_d=end_d, today=today, now_loc=now_loc, anchor=anchor, pk=pk, p_label=p_label, s_iso=s_iso, e_iso=e_iso, tf=tf, hm=hm, offset=offset,
        style=style, bg_dir=bg_dir, include_ascii=include_ascii, base_data=base_data, config_dir=agy_config_dir, full_conv_cache=full_conv_cache, ledger=ledger, conv_cache=conv_cache, live_sess_map=live_sess_map, trimmed_days=trimmed_days,
        recent_ctx={"conv_cache": conv_cache, "full_live_cids": full_live_cids, "parent_model_map": parent_model_map, "main_mk": main_mk, "main_switch_date": main_switch_date, "agent_target_map": agent_target_map, "agent_role_specs": agent_role_specs, "brain_dir": brain_dir, "project_id": project_id}, resolution=resolution,
        trailing_live_steps=tl_steps, trailing_live_toks=tl_toks, interpolated_6h_keys=agg.get("interpolated_6h_keys"), is_live_window=is_live_win,
    )


def _build_api_digest_summary(
    bundle: dict[str, Any], *, bg_dir: Path, base_data: Path | None, eff_pid: str, p_key: str, start_d: date, end_d: date,
    conv_cache: dict[str, Any] | None, db_convs: dict[str, Any] | None, projects_map: dict[str, Any] | None,
) -> dict[str, Any]:
    try: params = inspect.signature(get_digest_summary).parameters
    except Exception: params = {}
    has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if has_varkw or any(k in params for k in ("project_id", "period", "window_evidence")):
        kw = {"bg_dir": bg_dir, "data_dir": base_data, "project_id": eff_pid, "period": p_key, "window_evidence": collect_digest_evidence(bundle, bg_dir=bg_dir, data_dir=base_data, project_id=eff_pid, period=p_key, start_d=start_d, end_d=end_d, conv_cache=conv_cache, db_convs=db_convs, projects_map=projects_map, wire_telemetry=bundle.get("wire_telemetry"), error_summary=bundle.get("error_summary"))}
        return get_digest_summary(**(kw if has_varkw else {k: v for k, v in kw.items() if k in params}))
    return get_digest_summary(**({"bg_dir": bg_dir} if (has_varkw or "bg_dir" in params) else {}))


def _attach_reconciled_billing(
    bundle: dict[str, Any], *, agg: dict[str, Any], tbl: dict[str, Any], start_d: date, end_d: date,
    now_ep: float, fleet_billing_ctx: dict[str, Any] | None, bg_dir: Path,
) -> None:
    """Invoke attach_project_billing without double-counting direct API tokens already folded into agg."""
    api_by_m, splits = (tbl.get("direct_api_summary") or {}).get("by_model") or {}, agg.get("model_tok_splits")
    if not any(int((mb or {}).get("tokens") or 0) > 0 for mb in api_by_m.values()):
        attach_project_billing(bundle, start_d=start_d, end_d=end_d, now_ep=now_ep, root_sess_stats=agg.get("root_sess_stats"), model_tok_splits=splits, model_cache_savings=agg.get("model_cache_savings"), fleet_billing_ctx=fleet_billing_ctx, bg_dir=bg_dir)
        return
    orig_rows = bundle["model_usage_vs_target"]
    ide_rows, ide_splits, _ = strip_direct_api_usage(orig_rows, api_by_m, splits)
    bundle["model_usage_vs_target"] = ide_rows
    try: attach_project_billing(bundle, start_d=start_d, end_d=end_d, now_ep=now_ep, root_sess_stats=agg.get("root_sess_stats"), model_tok_splits=ide_splits, model_cache_savings=agg.get("model_cache_savings"), fleet_billing_ctx=fleet_billing_ctx, bg_dir=bg_dir)
    finally: bundle["model_usage_vs_target"] = orig_rows
    rc_by_mk = {str(r.get("model_key") or ""): r for r in (bundle.get("model_rate_card") or []) if isinstance(r, dict)}
    tok_k = ("uncached_input_tokens", "cached_input_tokens", "output_tokens", "input_tokens", "total_input_tokens", "cache_hit_pct")
    for r, ir in zip(orig_rows, ide_rows):
        rc_r = rc_by_mk.get(str(r.get("model_key") or "")) or {}
        r.update({k: v for k, v in ir.items() if k not in {"est_tokens", "tokens", *tok_k}})
        r.update({k: rc_r[k] for k in tok_k if k in rc_r})


def _assemble_stats_output(
    *, agg: dict[str, Any], tbl: dict[str, Any], series_pkg: dict[str, Any], slot_groups: list[list[str]], p_hier: dict[str, Any], heatmap_series: list[dict[str, Any]],
    tree_bundle: dict[str, Any], quota_info: dict[str, Any], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]], fleet_idx: dict[str, Any] | None,
    target_pid: str, archived_convs: int, sess_s1_steps: dict[str, dict[str, int]], sess_s1_toks: dict[str, dict[str, int]], sess_s1_cost: dict[str, dict[str, int]],
    start_d: date, end_d: date, today: date, now_loc: datetime, anchor: date, pk: str, p_label: str, s_iso: str, e_iso: str, tf: str, hm: str, offset: int,
    style: str, bg_dir: Path, include_ascii: bool, base_data: Path | None = None, config_dir: Path | None = None, full_conv_cache: dict[str, dict[str, Any]] | None = None,
    ledger: dict[str, Any] | None = None, recent_ctx: dict[str, Any] | None = None,
    conv_cache: dict[str, Any] | None = None, live_sess_map: dict[str, Any] | None = None, trimmed_days: list[str] | None = None, resolution: str = "",
    trailing_live_steps: dict[str, int] | None = None, trailing_live_toks: dict[str, int] | None = None, interpolated_6h_keys: Any = None, is_live_window: bool | None = None,
) -> dict[str, Any]:
    rc = recent_ctx or {}
    persist_hist = bool(rc.get("persist_history", True))
    win_cost_micros = max(int(tbl["win_cost_sum"]), sum(int(v) for v in agg["model_cost"].values()))
    win_fore_micros = max(win_cost_micros, sum(int(v) for v in agg["model_fore"].values()))
    parent_cnt = (agg["active_parent_convs"] + archived_convs) or sum(1 for v in db_convs.values() if not v.get("is_subagent"))
    act_d, act_w = tbl["act_d"], tbl["act_w"]
    drift_status = read_model_drift_status(bg_dir)
    unmapped_models = finalize_unmapped_models(agg.get("unmapped_models") or {}, drift_status=drift_status)
    cat_sync = get_catalog_sync_status(data_dir=base_data, bg_dir=bg_dir, allow_network=False, refresh=not bool(rc.get("allow_stale_sidecars", True)))
    hourly_whiskers = compute_hourly_whiskers(agg["s1_tot_steps"], agg["s1_tot_toks"], agg["s1_tot_cost"], start_d, end_d, today, now_loc.hour, active_days_count=tbl["active_days"])
    eff_interp_6h = interpolated_6h_keys if interpolated_6h_keys is not None else agg.get("interpolated_6h_keys")
    hourly_horizons = build_hourly_horizons_safe(agg=agg, tbl=tbl, quota_info=quota_info, conv_cache=(conv_cache if conv_cache is not None else (rc["conv_cache"] if "conv_cache" in rc else (full_conv_cache or {}))), ledger=ledger, bg_dir=bg_dir, start_d=start_d, end_d=end_d, today=today, now_loc=now_loc, trailing_live_steps=trailing_live_steps, trailing_live_toks=trailing_live_toks, eff_interp_6h=eff_interp_6h, is_live_window=is_live_window, model_labels=MODEL_SHORT_LABELS, display_tz=DISPLAY_TZ, target_pid=target_pid)
    api_sum = tbl.get("direct_api_summary") or {}
    api_by_m = api_sum.get("by_model") or {}
    api_metered_usd = round(int(api_sum.get("total_micros") or 0) / 1_000_000.0, 2) if target_pid else resolve_api_metered_usd(bg_dir=bg_dir, quota_info=quota_info, start_d=start_d, end_d=end_d, now_loc=now_loc)
    has_api_toks = any(int((mb or {}).get("tokens") or 0) > 0 for mb in api_by_m.values())
    ide_rows, _, ide_tok_sum = strip_direct_api_usage(tbl["model_comp"], api_by_m) if has_api_toks else (tbl["model_comp"], None, tbl["win_tokens_sum"])
    ide_tbl = {**tbl, "model_comp": ide_rows} if has_api_toks else tbl
    _attach_burndown_and_prev_remaining(quota_info, base_data=base_data, bg_dir=bg_dir, period=pk, timeframe=tf, horizon_mode=hm, offset=offset, anchor_date=anchor.isoformat(), start_d=start_d, end_d=end_d, persist_history=persist_hist)
    billing_cmp = build_billing_comparison(win_cost_micros, win_fore_micros, window_days=max(1, (end_d - start_d).days + 1), active_days=tbl["active_days"], active_profile=str(quota_info.get("active_tier_profile") or quota_info.get("active_profile") or "ultra-20x"), drift_status=drift_status, model_token_splits=ide_rows, total_tokens=ide_tok_sum, date_iso=e_iso, bg_dir=bg_dir, quota_info=quota_info, api_metered_usd=api_metered_usd)
    cal_summary = build_calibrator_and_sync_billing(agg=agg, tbl=ide_tbl, quota_info=quota_info, billing_cmp=billing_cmp, base_data=base_data, config_dir=config_dir, bg_dir=bg_dir, today=today, end_d=end_d, e_iso=e_iso, target_pid=target_pid, full_conv_cache=full_conv_cache, ledger=ledger)
    win_cost_usd = round(win_cost_micros / 1_000_000.0, 2)
    kpis_obj = {
        "total_conversations": parent_cnt, "total_subagents_spawned": sum(v["runs"] for v in agg["subagent_roles"].values()),
        "window_steps": tbl["win_steps_sum"], "period_steps": tbl["win_steps_sum"], "window_tool_calls": tbl["win_tools_sum"], "period_tool_calls": tbl["win_tools_sum"],
        "window_tokens": tbl["win_tokens_sum"], "active_days": tbl["active_days"], "avg_daily_steps": round(tbl["win_steps_sum"] / act_d, 1),
        "tok_per_day": round(tbl["win_tokens_sum"] / act_d), "tok_per_week": round(tbl["win_tokens_sum"] / act_w), "peak_day": tbl["peak"],
        "window_cost_micros": win_cost_micros, "window_cost_usd": win_cost_usd, "forecast_cost_micros": win_fore_micros, "forecast_cost_usd": round(win_fore_micros / 1_000_000.0, 2),
        "cost_per_day_usd": round(win_cost_usd / act_d, 2), "cost_per_week_usd": round(win_cost_usd / act_w, 2),
        "uncached_input_tokens": int(agg["tok_split"][0]), "cached_input_tokens": int(agg["tok_split"][1]), "output_tokens": int(agg["tok_split"][2]),
    }
    agg.pop("_edited_file_hashes", None)
    for rv in (agg.get("subagent_roles") or {}).values(): rv.pop("_edited_file_hashes", None)
    res_label = series_pkg["resolution"]
    bundle: dict[str, Any] = {
        "server": "agy-nexus-mcp", "version": __version__, "generated_at": now_loc.isoformat(), "style": (style or "default").strip().lower(),
        "period": {"key": pk, "label": p_label, "start_date": s_iso, "end_date": e_iso, "total_days": len([x for x in heatmap_series if x.get("in_window")]), "active_days": tbl["active_days"], "resolution": res_label, "timeframe": tf, "horizon_mode": hm, "offset": int(offset), "anchor_date": anchor.strftime("%Y-%m-%d")},
        "kpis": kpis_obj, "summary": kpis_obj, "rework_summary": build_rework_summary(agg, window_steps=tbl["win_steps_sum"], window_tools=tbl["win_tools_sum"]),
        "quota_and_pools": quota_info, "model_usage_vs_target": tbl["model_comp"], "subagent_role_breakdown": agg["subagent_roles"], "subagent_list": tbl["subagent_list"],
        "unmapped_models": unmapped_models, "unmapped_issue_url": build_unmapped_issue_url(unmapped_models), "catalog_sync": cat_sync,
        "all_workspaces": tbl["all_ws_list"], "top_workspaces": tbl["all_ws_list"][:10], "velocity_series": series_pkg["velocity_series"],
        "model_series": series_pkg["model_series"], "workspace_series": series_pkg["workspace_series"], "subagent_series": series_pkg["subagent_series"],
        "project_hierarchy": p_hier, "heatmap_series": heatmap_series, "hourly_whiskers": hourly_whiskers, "hourly_horizons": hourly_horizons, "billing_comparison": billing_cmp,
        "usage_calibrator": cal_summary, "model_drift_status": drift_status,
        "wire_telemetry": {},
        "routing_telemetry": tree_bundle.get("routing_telemetry", {}), "backup_321": tree_bundle.get("backup_321", {}),
        "code_health": rc["code_health"] if "code_health" in rc else get_code_health_summary(bg_dir=bg_dir), "pulse_pricing": read_pulse_web_summary(bg_dir),
    }
    eff_bg, eff_brain = Path(bg_dir or cfg.AGY_BG_DIR), Path(rc.get("brain_dir") or ((base_data / "brain") if base_data else cfg.AGY_BRAIN_DIR))
    eff_conv_cache = rc["conv_cache"] if "conv_cache" in rc else (full_conv_cache or {})
    err_scope_kw, fleet_billing_ctx = {}, None
    if target_pid and fleet_idx is not None:
        pb_match = next((p for p in [*(p_hier.get("top_projects") or []), *(p_hier.get("idle_projects") or [])] if p.get("project_id") == target_pid), None)
        proj_meta = (fleet_idx.get("proj_meta") or {}).get(target_pid) or {"project_id": target_pid, "project_name": (projects_map.get(target_pid) or {}).get("name") or target_pid}
        bundle["project_sessions_series"] = build_project_sessions_series(pb_match, series_pkg["velocity_series"]["dates"], slot_groups, series_pkg["step_hours"], res_label, sess_s1_steps, sess_s1_toks, sess_s1_cost)
        scope_kw = {"win_cost_micros": win_cost_micros, "bg_dir": eff_bg, "brain_dir": eff_brain, **({"allow_stale_health": True} if rc.get("allow_stale_sidecars") else {})}
        proj_scope = rc["project_scope_fn"](target_pid, proj_meta, fleet_idx, pb_match, tbl["win_steps_sum"], tbl["win_tokens_sum"], tbl["active_days"], **scope_kw) if "project_scope_fn" in rc else build_project_scope_payload(target_pid, proj_meta, fleet_idx, pb_match, tbl["win_steps_sum"], tbl["win_tokens_sum"], tbl["active_days"], win_cost_micros=win_cost_micros, bg_dir=eff_bg, brain_dir=eff_brain)
        bundle["project_scope"] = proj_scope
        scoped_ws = {str(w) for w in [proj_scope.get("workspace_path"), *(proj_scope.get("workspaces") or ()), proj_meta.get("workspace_path"), *(proj_meta.get("workspaces") or ())] if w}
        err_scope_kw = {"scoped_project_id": target_pid, "scoped_cids": set(eff_conv_cache.keys()) | set(db_convs.keys()), "scoped_workspaces": scoped_ws}
        fleet_billing_ctx = {k: fleet_idx.get(k) or {} for k in ("proj_retail_micros", "proj_steps", "proj_meta", "color_slots")}
    wire_scope_kw = {"start_date": s_iso, "end_date": e_iso, "project_id": target_pid or "", "limit": 10000, "data_dir": base_data, **({"scoped_cids": err_scope_kw["scoped_cids"], "scoped_workspaces": err_scope_kw["scoped_workspaces"]} if err_scope_kw else {})}
    if not target_pid and isinstance((rc_wt := rc.get("wire_telemetry")), dict) and not (reuse_wt := (rc_wt.get("window_start") == s_iso and rc_wt.get("window_end") == e_iso)) and not (eff_bg / "mcp_telemetry_ledger.jsonl").exists():
        with telemetry_scanner._WIRE_RING_LOCK: reuse_wt = not telemetry_scanner.WIRE_TELEMETRY_RING
    bundle["wire_telemetry"] = rc_wt if (not target_pid and isinstance(rc_wt, dict) and reuse_wt) else get_wire_telemetry_summary(eff_bg, **wire_scope_kw)
    enrich_bundle_with_recent_windows(bundle, conv_cache=eff_conv_cache, db_convs=db_convs, ledger=ledger, full_live_cids=rc.get("full_live_cids") or set((full_conv_cache or {}).keys()), tree_bundle=tree_bundle, projects_map=projects_map, now_loc=now_loc, tf=tf, offset=offset, target_pid=target_pid, parent_model_map=rc.get("parent_model_map") or {}, main_mk=str(rc.get("main_mk") or "hydrogen"), main_switch_date=str(rc.get("main_switch_date") or ""), agent_target_map=rc.get("agent_target_map") or {}, bg_dir=eff_bg)
    attach_error_summary(bundle, brain_dir=eff_brain, db_convs=db_convs, quota_info=quota_info, bg_dir=eff_bg, start_d=start_d, end_d=end_d, now_loc=now_loc, conv_cache=eff_conv_cache, persist=bool(rc.get("persist_errors", True)), ram_events_cache=rc.get("ram_events_cache"), pre_statted=rc.get("pre_statted"), **err_scope_kw)
    bundle["speed_first_pass"] = build_speed_first_pass_payload(eff_conv_cache or {}, db_convs, s_iso=s_iso, e_iso=e_iso, now_ep=now_loc.timestamp(), parent_model_map=rc.get("parent_model_map") or {}, main_mk=str(rc.get("main_mk") or "hydrogen"), main_switch_date=str(rc.get("main_switch_date") or ""), agent_target_map=rc.get("agent_target_map") or {}, agent_role_specs=rc.get("agent_role_specs"), agy_config_dir=config_dir, step_hours=series_pkg.get("step_hours"), projects_map=projects_map, target_pid=target_pid, p_hier=p_hier, resolution=resolution, bg_dir=eff_bg, ledger=ledger, live_cids=(rc.get("full_live_cids") or set((full_conv_cache or {}).keys())) | set((eff_conv_cache or {}).keys()))
    reconcile_subagent_model_badges(bundle)
    attach_difficulty_workload(bundle, conv_cache=eff_conv_cache or {}, db_convs=db_convs, projects_map=projects_map, trimmed_days=trimmed_days, slot_groups=slot_groups, dates=series_pkg["velocity_series"]["dates"], s_iso=s_iso, e_iso=e_iso, target_pid=target_pid, parent_model_map=rc.get("parent_model_map") or {}, main_mk=str(rc.get("main_mk") or "hydrogen"), main_switch_date=str(rc.get("main_switch_date") or ""), agent_target_map=rc.get("agent_target_map") or {}, model_series=bundle["model_series"], subagent_series=bundle["subagent_series"], now_ep=now_loc.timestamp())
    eff_pid = str(target_pid or str(rc.get("project_id") or "").strip())
    ps_obj = bundle.get("project_scope") if isinstance(bundle.get("project_scope"), dict) else {}
    eff_pname = str(ps_obj.get("project_name") or (((fleet_idx or {}).get("proj_meta") or {}).get(eff_pid) or {}).get("project_name") or ((projects_map or {}).get(eff_pid) or {}).get("name") or "").strip() if eff_pid else ""
    attach_budget_and_advisor_views(bundle, quota_info=quota_info, bg_dir=eff_bg, data_dir=base_data, persist_history=persist_hist, project_id=eff_pid, project_name=eff_pname, brain_dir=eff_brain)
    _attach_reconciled_billing(bundle, agg=agg, tbl=tbl, start_d=start_d, end_d=end_d, now_ep=now_loc.timestamp(), fleet_billing_ctx=fleet_billing_ctx, bg_dir=eff_bg)
    pb_src = bundle.get("project_billing") if (target_pid or isinstance(bundle.get("project_scope"), dict)) else bundle.get("home_billing")
    bundle["daily_cost_by_pool"] = (pb_src or {}).get("daily_cost_by_pool") or build_daily_cost_by_pool(bundle.get("model_series"), tbl["model_comp"], bg_dir=eff_bg, start_d=start_d, end_d=end_d, now_ep=now_loc.timestamp(), period=bundle["period"], project_id=eff_pid)
    api_usd = float(pb_src["direct_api_usd"]) if (target_pid and isinstance(pb_src, dict) and "direct_api_usd" in pb_src) else (float(((bundle["daily_cost_by_pool"]).get("totals") or {}).get("api") or 0.0) if target_pid else api_metered_usd)
    bundle["pool_split"] = build_three_pool_split_summary(tbl["model_comp"], api_metered_usd=api_usd); quota_info["pool_split"] = dict(bundle["pool_split"])
    sync_project_pool_and_scope(bundle, p_hier, agg.get("root_sess_stats"), compute_fn=compute_project_three_pool_splits, model_rows=tbl["model_comp"])
    eff_dig_cc = conv_cache if conv_cache is not None else (rc["conv_cache"] if "conv_cache" in rc else full_conv_cache)
    bundle["api_digest"] = _build_api_digest_summary(bundle, bg_dir=bg_dir, base_data=base_data, eff_pid=eff_pid, p_key=pk, start_d=start_d, end_d=end_d, conv_cache=eff_dig_cc, db_convs=db_convs, projects_map=projects_map)
    if include_ascii:
        bundle["project_session_tree"] = tree_bundle
        bundle["ascii_report_default"], bundle["ascii_report_quick"], bundle["ascii_report_rich"] = render_ascii_default(bundle), render_ascii_quick(bundle), render_ascii_rich(bundle)
        bundle["ascii_mobile_dashboard"] = bundle["ascii_mobile_report"] = render_ascii_stats(bundle, style=style)
    else:
        bundle["ascii_report_default"] = bundle["ascii_report_quick"] = bundle["ascii_report_rich"] = bundle["ascii_mobile_dashboard"] = bundle["ascii_mobile_report"] = ""
    return bundle

get_quota_and_stats_bundle = build_nexus_stats_bundle
