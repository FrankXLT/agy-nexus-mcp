#!/usr/bin/env python3
"""agy_nexus.stats_budget_views — /web/api/stats Budget, Run Advisor & Rolling Pool-Split Views."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agy_nexus.model_pricing import get_model_specs_map
from agy_nexus.role_aliases import (
    READONLY_CANONICAL_ROLES,
    get_legacy_and_canonical_names,
    resolve_canonical_role,
)


def _pct_pair(google_val: int | float, partner_val: int | float) -> dict[str, float]:
    """Return rounded google_pct / partner_pct summing to 100.0, or both 0.0 when empty."""
    g = max(0.0, float(google_val or 0.0))
    p = max(0.0, float(partner_val or 0.0))
    tot = g + p
    if tot <= 0.0:
        return {"google_pct": 0.0, "partner_pct": 0.0}
    g_pct = round((g / tot) * 100.0, 1)
    p_pct = round(max(0.0, 100.0 - g_pct), 1)
    return {"google_pct": g_pct, "partner_pct": p_pct}


def _split_for_window(mod_map: dict[str, Any], specs: dict[str, dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Aggregate Google vs Partner pool steps, tokens, and cost for one rolling window."""
    g_st = g_tk = g_cm = p_st = p_tk = p_cm = 0
    for mk, vals in (mod_map or {}).items():
        if not isinstance(vals, (list, tuple)) or len(vals) < 3:
            continue
        st, tk, cm = int(vals[0] or 0), int(vals[1] or 0), int(vals[2] or 0)
        pool_key = str((specs.get(mk) or {}).get("pool_key") or "google").strip().lower()
        if pool_key == "google":
            g_st += st
            g_tk += tk
            g_cm += cm
        else:
            p_st += st
            p_tk += tk
            p_cm += cm
    return {
        "steps": _pct_pair(g_st, p_st),
        "tokens": _pct_pair(g_tk, p_tk),
        "cost": _pct_pair(g_cm, p_cm),
    }


def build_pool_split_recent(
    mod_acc: dict[str, dict[str, Any]],
    specs: dict[str, dict[str, Any]] | None = None,
    *,
    is_live: bool = True,
) -> dict[str, Any]:
    """Build rolling 5h/7d Gemini IDE Pool vs Partner IDE Pool shares from Pass A model accumulators."""
    eff_specs = specs if specs is not None else get_model_specs_map()
    return {
        "5h": _split_for_window((mod_acc or {}).get("5h") or {}, eff_specs),
        "7d": _split_for_window((mod_acc or {}).get("7d") or {}, eff_specs),
        "live": bool(is_live),
    }


def _pool_split_from_model_rows(bundle: dict[str, Any]) -> dict[str, Any]:
    """Fallback builder from bundle['model_usage_vs_target'] when called outside enrich_bundle_with_recent_windows."""
    specs = get_model_specs_map()
    mod_acc: dict[str, dict[str, list[int]]] = {"5h": {}, "7d": {}}
    for row in bundle.get("model_usage_vs_target") or []:
        if not isinstance(row, dict):
            continue
        mk = str(row.get("model_key") or "")
        for wk, rkey in (("5h", "last_5h"), ("7d", "last_7d")):
            w = row.get(rkey) if isinstance(row.get(rkey), dict) else {}
            mod_acc[wk][mk] = [int(w.get("steps") or 0), int(w.get("tokens") or 0), int(w.get("cost_micros") or 0)]
    return build_pool_split_recent(mod_acc, specs, is_live=bool(bundle.get("live", True)))


def safe_gemini_api_budget(
    *,
    quota_info: dict[str, Any] | None = None,
    bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Return Gemini API Budget status without ever raising."""
    fallback = {"state": "Not Configured", "configured": False, "windows": {}}
    try:
        from agy_nexus.gemini_budget import get_budget_status

        res = get_budget_status(quota_info=quota_info, bg_dir=bg_dir)
        if isinstance(res, dict) and "state" in res and "configured" in res and isinstance(res.get("windows"), dict):
            return res
    except Exception:
        pass
    return fallback


def resolve_api_metered_usd(*, bg_dir: Path, quota_info: dict[str, Any], start_d: Any, end_d: Any, now_loc: Any) -> float:
    """Sum recent metered settled spend from gemini_budget within [start_d, end_d], defaulting cleanly to 0.0."""
    try:
        from datetime import datetime
        from agy_nexus import gemini_budget

        tz = now_loc.tzinfo
        s_ep = datetime(start_d.year, start_d.month, start_d.day, 0, 0, 0, tzinfo=tz).timestamp()
        e_ep = max(datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59, 999999, tzinfo=tz).timestamp(), now_loc.timestamp() if end_d >= now_loc.date() else 0.0)
        doc = gemini_budget.get_ledger_entries_and_limits(bg_dir=bg_dir, now_ts=now_loc.timestamp())
        entries = doc.get("entries") if isinstance(doc, dict) else None
        if isinstance(entries, list) and entries:
            tot_m = 0
            for e in entries:
                if isinstance(e, dict) and (ep := gemini_budget._entry_ts(e)) > 0.0 and s_ep <= ep <= e_ep:
                    try:
                        m_val = 0 if isinstance(e.get("micros"), bool) else int(e.get("micros") or 0)
                        tot_m += max(0, m_val)
                    except (TypeError, ValueError, OverflowError):
                        continue
            return round(tot_m / 1_000_000.0, 2)
        if end_d >= now_loc.date() and gemini_budget.is_configured():
            st = gemini_budget.get_budget_status(now_ts=now_loc.timestamp(), quota_info=quota_info, bg_dir=bg_dir)
            w7 = ((st.get("windows") or {}).get("7d") or {}) if isinstance(st, dict) else {}
            return round(max(0.0, float(w7.get("spent_usd") or 0.0)), 2)
    except Exception:
        return 0.0
    return 0.0


def _resolve_api_budget_flag(api_budget: Any) -> bool | None:
    """Convert a gemini_api_budget dict/bool into an explicit api_budget_ok flag."""
    if not isinstance(api_budget, dict):
        return None if api_budget is None else bool(api_budget)
    if "api_budget_ok" in api_budget:
        return bool(api_budget["api_budget_ok"])
    if "configured" in api_budget or "windows" in api_budget:
        wins = api_budget.get("windows")
        return bool(api_budget.get("configured")) and isinstance(wins, dict) and bool(wins) and all(isinstance(w, dict) and bool(w.get("headroom_ok")) for w in wins.values())
    return bool(api_budget.get("ok", False))


def _strip_schema_warning(payload: dict[str, Any]) -> dict[str, Any]:
    """Defensively ensure mcp_schema_warning never appears anywhere in advisor output."""
    payload.pop("mcp_schema_warning", None)
    if isinstance(payload.get("recommended_setup"), dict):
        payload["recommended_setup"].pop("mcp_schema_warning", None)
    for cand in payload.get("launch_candidates") or ():
        if isinstance(cand, dict):
            cand.pop("mcp_schema_warning", None)
            if isinstance(cand.get("recommended_setup"), dict):
                cand["recommended_setup"].pop("mcp_schema_warning", None)
    return payload


def safe_run_advisor(
    quota_info: dict[str, Any] | None, *, project_id: str = "", project_name: str = "",
    bg_dir: Path | None = None, api_budget: dict[str, Any] | None = None,
    schema_servers: Any = None, data_dir: Path | None = None, brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Return scope-aware {recommended_setup, launch_card, launch_candidates, scope_mode} safely."""
    eff_pid, eff_pname = str(project_id or "").strip(), str(project_name or "").strip()
    scope_mode, budget_ok = ("project" if eff_pid else "home"), _resolve_api_budget_flag(api_budget)
    eff_quota = quota_info if isinstance(quota_info, dict) else ({} if quota_info is not None else None)
    try:
        from agy_nexus.run_advisor_scope import select_scoped_launch_context

        res = select_scoped_launch_context(eff_quota, project_id=eff_pid, project_name=eff_pname, bg_dir=bg_dir, brain_dir=brain_dir, api_budget=budget_ok, schema_servers=schema_servers, data_dir=data_dir)
        if isinstance(res, dict) and isinstance(res.get("recommended_setup"), dict) and isinstance(res.get("launch_card"), str):
            return _strip_schema_warning({"scope_mode": str(res.get("scope_mode") or scope_mode), "recommended_setup": dict(res["recommended_setup"]), "launch_card": res["launch_card"], "launch_candidates": list(res.get("launch_candidates") or [])})
    except Exception:
        pass
    try:
        from agy_nexus.run_advisor import build_launch_card, build_recommended_setup

        q_info, lbl = (quota_info if isinstance(quota_info, dict) else {}), (eff_pname or eff_pid)
        fb = build_recommended_setup("", "", quota_info=q_info, api_budget_ok=bool(budget_ok), execution_mode="plan", create_new_session=True, branch="develop", project_name=eff_pname, schema_servers=schema_servers, data_dir=data_dir)
        setup = {**dict(fb.get("recommended_setup") or {}), "project_id": eff_pid, "project_name": lbl, "handoff_id": "", "path_label": "Project New IDE Session" if eff_pid else "General New IDE Session", "paste_prompt": f"Continue {lbl} in a New IDE Chat" if eff_pid else "Open a New IDE Chat"}
        card = build_launch_card(setup, project_name=eff_pname, schema_servers=schema_servers)
        return _strip_schema_warning({"scope_mode": scope_mode, "recommended_setup": setup, "launch_card": (f"**Project:** {lbl}\n{card}" if eff_pid and lbl else card), "launch_candidates": []})
    except Exception:
        return {"scope_mode": scope_mode, "recommended_setup": {}, "launch_card": "", "launch_candidates": []}


def attach_budget_and_advisor_views(
    bundle: dict[str, Any], *, quota_info: dict[str, Any] | None = None, bg_dir: Path | None = None,
    data_dir: Path | None = None, persist_history: bool = True, project_id: str = "",
    project_name: str = "", brain_dir: Path | None = None,
) -> dict[str, Any]:
    """Attach gemini_api_budget, run_advisor, and pool_split_recent onto a stats bundle."""
    _ = persist_history
    budget = safe_gemini_api_budget(quota_info=quota_info, bg_dir=bg_dir)
    bundle["gemini_api_budget"] = budget
    sc = bundle.get("scope") if isinstance(bundle.get("scope"), dict) else {}
    ps = bundle.get("project_scope") if isinstance(bundle.get("project_scope"), dict) else {}
    eff_pid = str(project_id or sc.get("project_id") or ps.get("project_id") or "").strip()
    eff_pname = str(project_name or sc.get("project_name") or ps.get("project_name") or "").strip()
    wt = bundle.get("wire_telemetry") if isinstance(bundle.get("wire_telemetry"), dict) else {}
    bundle["run_advisor"] = safe_run_advisor(quota_info, project_id=eff_pid, project_name=eff_pname, bg_dir=bg_dir, api_budget=budget, schema_servers=wt.get("schema_servers"), data_dir=data_dir, brain_dir=brain_dir)
    if "pool_split_recent" not in bundle:
        bundle["pool_split_recent"] = _pool_split_from_model_rows(bundle)
    return bundle


def record_and_attach_pacer_summary(
    quota_info: dict[str, Any], base_snap: dict[str, Any], lq: dict[str, Any], bg_dir: Path | None, *,
    period: str = "current_month", timeframe: str = "", horizon_mode: str = "",
    offset: int = 0, anchor_date: str = "", start_d: Any = None, end_d: Any = None,
    persist_history: bool = True,
) -> None:
    """Safely persist live quota snapshot (when persist_history=True) and attach compact pacer_summary."""
    try:
        from agy_nexus.quota_history import build_pacer_response, record_quota_history_snapshot

        pools = base_snap.get("pools") if isinstance(base_snap, dict) else None
        has_buckets = isinstance(pools, dict) and any(
            isinstance(pools.get(p), dict) and any(k in pools[p] for k in ("bucket_5h", "bucket_weekly", "bucket_7d"))
            for p in ("google", "claude")
        )
        if not has_buckets:
            return
        is_alive = lq.get("ls_alive", base_snap.get("ls_alive", True)) is not False
        is_fresh = bool(lq.get("is_fresh", base_snap.get("is_fresh", True)))
        snap_in = {**base_snap, "ls_alive": is_alive}
        recorded_now = bool(
            persist_history and is_alive and is_fresh and bg_dir is not None and record_quota_history_snapshot(snap_in, bg_dir).get("recorded")
        )
        pacer_doc = build_pacer_response(
            bg_dir,
            snapshot=snap_in if (is_alive and is_fresh and not recorded_now) else None,
            period=period,
            timeframe=timeframe,
            horizon_mode=horizon_mode,
            offset=offset,
            anchor_date=anchor_date,
            start_d=start_d,
            end_d=end_d,
        )
        if isinstance(pacer_doc, dict) and isinstance(pacer_doc.get("buckets"), dict):
            summary: dict[str, Any] = {
                "retention_days": int(pacer_doc.get("retention_days") or 400),
                "generated_at": pacer_doc.get("generated_at"),
                "buckets": {
                    bid: {
                        "cycle_state": b.get("cycle_state"),
                        "remaining_pct": b.get("remaining_pct"),
                        "elapsed_pct": b.get("elapsed_pct"),
                        "active_pace_pct_per_day": b.get("active_pace_pct_per_day"),
                        "trailing_pace_pct_per_day": b.get("trailing_pace_pct_per_day"),
                        "period_avg_pace_pct_per_day": b.get("period_avg_pace_pct_per_day"),
                        "active_cycle_count": int(b.get("active_cycle_count") or 0),
                        "bridged_cycles_count": int(b.get("bridged_cycles_count") or 0),
                        "early_refill_detected": bool(b.get("early_refill_detected")),
                        "sample_count": int(b.get("sample_count") or 0),
                        "period_sample_count": int(b.get("period_sample_count") if b.get("period_sample_count") is not None else (b.get("sample_count") or 0)),
                        "closed_cycle_count": len(b.get("closed_cycles") or []),
                        "cumulative_used_pct": b.get("cumulative_used_pct"),
                        "period_cumulative_used_pct": b.get("period_cumulative_used_pct"),
                    }
                    for bid, b in pacer_doc["buckets"].items() if isinstance(b, dict)
                },
            }
            if pacer_doc.get("period") is not None:
                summary["period"] = pacer_doc["period"]
            if pacer_doc.get("api") is not None:
                summary["api"] = pacer_doc["api"]
            quota_info["pacer_summary"] = summary
    except Exception:
        pass


def session_epf_sample(rs: dict[str, Any] | None) -> float | None:
    """Return per-session edits-per-file ratio for a root session, or None when unavailable."""
    if not isinstance(rs, dict):
        return None
    s_rw = rs.get("rework_counters") if isinstance(rs.get("rework_counters"), dict) else {}
    s_edit_ops = max(0, int(s_rw.get("edit_ops") or 0))
    s_hashes = rs.get("_edited_file_hashes")
    s_unique_files = len(s_hashes) if s_hashes else max(0, int(s_rw.get("unique_files_edited") or 0))
    if s_edit_ops > 0 and s_unique_files > 0:
        return s_edit_ops / float(s_unique_files)
    return None


def compute_efficiency_metrics(
    rw: dict[str, Any] | None,
    *,
    steps: int = 0,
    tools: int = 0,
    surviving_lines: int | None = None,
    has_survival_data: bool | None = None,
    is_read_only: bool = False,
    epf_sum: float | None = None,
    epf_sessions: int | None = None,
) -> dict[str, Any]:
    """Compute rework, context-read, per-session edits-per-file, and exact tool-success efficiency metrics."""
    _ = is_read_only
    src = rw if isinstance(rw, dict) else {}
    edit_ops = max(0, int(src.get("edit_ops") or 0))
    unique_files_edited = max(0, int(src.get("unique_files_edited") or 0))
    rework_loops = max(0, int(src.get("rework_loops") or 0))
    read_bytes = max(0, int(src.get("read_bytes") or 0))
    failed_tool_steps = max(0, int(src.get("failed_tool_steps") or 0))
    gross_edited_lines = max(0, int(src.get("gross_edited_lines") or 0))

    if has_survival_data is not None:
        eff_has_surv = bool(has_survival_data)
    elif src.get("has_survival_data") is not None:
        eff_has_surv = bool(src.get("has_survival_data"))
    else:
        eff_has_surv = (surviving_lines is not None) or (src.get("surviving_edited_lines") is not None)
    raw_surv = surviving_lines if surviving_lines is not None else (src.get("surviving_edited_lines") or 0)
    surv_clamped = max(0, min(gross_edited_lines, int(raw_surv or 0))) if (eff_has_surv and gross_edited_lines > 0) else 0

    eff_steps = max(0, int(steps or 0))
    eff_tools = max(0, int(tools or 0))
    eff_epf_sum = float(epf_sum) if epf_sum is not None else float(src.get("epf_sum") or 0.0)
    eff_epf_sessions = max(0, int(epf_sessions)) if epf_sessions is not None else max(0, int(src.get("epf_sessions") or 0))
    edits_per_file_per_session = (
        round(eff_epf_sum / eff_epf_sessions, 2) if eff_epf_sessions > 0
        else (round(edit_ops / unique_files_edited, 2) if unique_files_edited > 0 else None)
    )
    rework_rate_pct = round((rework_loops / edit_ops) * 100.0, 1) if edit_ops > 0 else 0.0
    read_kb_raw = read_bytes / 1024.0
    tool_denom = eff_tools if eff_tools > 0 else failed_tool_steps
    return {
        "edit_ops": edit_ops,
        "unique_files_edited": unique_files_edited,
        "rework_loops": rework_loops,
        "read_bytes": read_bytes,
        "failed_tool_steps": failed_tool_steps,
        "gross_edited_lines": gross_edited_lines,
        "surviving_edited_lines": surv_clamped,
        "rework_rate_pct": rework_rate_pct,
        "first_pass_clean_pct": round(max(0.0, min(100.0, 100.0 - rework_rate_pct)), 1) if edit_ops > 0 else None,
        "edits_per_file": edits_per_file_per_session,
        "edits_per_file_per_session": edits_per_file_per_session,
        "read_kb": round(read_kb_raw, 1),
        "read_kb_per_edit": round(read_kb_raw / edit_ops, 1) if edit_ops > 0 else None,
        "read_kb_per_step": round(read_kb_raw / eff_steps, 2) if eff_steps > 0 else None,
        "tool_calls": eff_tools,
        "total_steps": eff_steps,
        "tool_success_pct": round(max(0.0, min(100.0, ((tool_denom - failed_tool_steps) / tool_denom) * 100.0)), 1) if tool_denom > 0 else None,
    }


def build_rework_summary(
    agg: dict[str, Any],
    *,
    window_steps: int | None = None,
    window_tools: int | None = None,
) -> dict[str, Any]:
    """Aggregate window rework counters alongside sessions_with_edits and efficiency metrics."""
    raw = agg.get("rework_summary") or agg.get("rework_counters") or {}
    root_stats = agg.get("root_sess_stats") or {}
    eff_steps = (
        int(window_steps) if window_steps is not None
        else int(agg.get("window_steps") or sum(int((rs.get("win_steps") or 0)) for rs in root_stats.values()) or 0)
    )
    eff_tools = (
        int(window_tools) if window_tools is not None
        else int(agg.get("window_tools") or sum(int((rs.get("win_tools") or 0)) for rs in root_stats.values()) or 0)
    )
    surv_val = raw.get("surviving_edited_lines") if "surviving_edited_lines" in raw else agg.get("surviving_edited_lines")
    has_surv = raw.get("has_survival_data") if "has_survival_data" in raw else agg.get("has_survival_data")
    s_epf_vals = [epf for rs in root_stats.values() if (epf := session_epf_sample(rs)) is not None]
    out = compute_efficiency_metrics(
        raw,
        steps=eff_steps,
        tools=eff_tools,
        surviving_lines=int(surv_val) if surv_val is not None else None,
        has_survival_data=bool(has_surv) if has_surv is not None else None,
        epf_sum=sum(s_epf_vals),
        epf_sessions=len(s_epf_vals),
    )
    out["sessions_with_edits"] = sum(
        1 for rs in root_stats.values()
        if int(((rs.get("rework_counters") or {}).get("edit_ops")) or 0) > 0
    )
    return out


REWORK_COUNTER_KEYS = ("edit_ops", "unique_files_edited", "rework_loops", "read_bytes", "failed_tool_steps", "gross_edited_lines")
READONLY_SUBAGENT_ROLES: frozenset[str] = frozenset(
    name
    for canonical in READONLY_CANONICAL_ROLES
    for name in get_legacy_and_canonical_names(canonical)
)
EFFICIENCY_METRIC_KEYS = (
    "edit_ops", "unique_files_edited", "rework_loops", "read_bytes",
    "failed_tool_steps", "gross_edited_lines", "surviving_edited_lines",
    "first_pass_clean_pct", "edits_per_file", "edits_per_file_per_session",
    "read_kb_per_edit", "tool_calls", "tool_success_pct",
)
_PUBLIC_EFF_KEYS = EFFICIENCY_METRIC_KEYS


def empty_rework_counters() -> dict[str, int]:
    """Return a zeroed rework counter dict covering all canonical counter keys."""
    return {k: 0 for k in REWORK_COUNTER_KEYS}


def extract_window_rework(cdata: dict[str, Any], s_iso: str, e_iso: str) -> tuple[Any, int, bool, set[str]]:
    """Aggregate per-day rework counters, surviving lines, and file hashes within [s_iso, e_iso]."""
    day_rw = cdata.get("day_rework")
    if not isinstance(day_rw, dict):
        return cdata.get("rework_counters"), int(cdata.get("surviving_edited_lines") or 0), ("surviving_edited_lines" in cdata), set()
    rw, surv, hashes = empty_rework_counters(), 0, set()
    for ds, entry in day_rw.items():
        if not (isinstance(entry, dict) and s_iso <= ds <= e_iso):
            continue
        for k in ("edit_ops", "rework_loops", "read_bytes", "failed_tool_steps", "gross_edited_lines"):
            rw[k] += int(entry.get(k) or 0)
        surv += int(entry.get("surviving_edited_lines") or 0)
        if "file_hashes" in entry and entry["file_hashes"] is not None:
            hashes.update(str(h) for h in entry["file_hashes"] if h)
        else:
            rw["unique_files_edited"] += int(entry.get("unique_files_edited") or 0)
    if hashes:
        rw["unique_files_edited"] = len(hashes)
    return rw, surv, True, hashes


def merge_rework_fields(dst_rw: dict[str, int], dst_hashes: set[str], src_rw: Any, src_hashes: Any) -> None:
    """Merge rework counters and edited-file hashes into destination accumulators."""
    has_hashes = bool(src_hashes)
    if has_hashes and src_hashes is not None:
        dst_hashes.update(src_hashes)
    if isinstance(src_rw, dict):
        for k in REWORK_COUNTER_KEYS:
            if not (k == "unique_files_edited" and has_hashes):
                dst_rw[k] = int(dst_rw.get(k) or 0) + int(src_rw.get(k) or 0)
    if has_hashes:
        dst_rw["unique_files_edited"] = len(dst_hashes)


def merge_rework_into(
    dst: dict[str, Any],
    src_rw: Any,
    *,
    surv: int | None = None,
    has_surv: bool = False,
    file_hashes: set[str] | list[str] | None = None,
) -> None:
    """Merge rework counters, surviving lines, and deduped file hashes into a container dict."""
    box = dst.setdefault("rework_counters", empty_rework_counters())
    hashes_box = dst.setdefault("_edited_file_hashes", set())
    merge_rework_fields(box, hashes_box, src_rw, file_hashes)
    if "rework_summary" in dst and isinstance(dst["rework_summary"], dict):
        dst["rework_summary"].update(box)
    if surv is not None:
        dst["surviving_edited_lines"] = int(dst.get("surviving_edited_lines") or 0) + int(surv or 0)
    if has_surv:
        dst["has_survival_data"] = True


def extract_efficiency_fields(
    rw: dict[str, Any] | None,
    *,
    steps: int = 0,
    tools: int = 0,
    surviving_lines: int | None = None,
    has_survival_data: bool | None = None,
    is_read_only: bool = False,
    include_step_read: bool = False,
    epf_sum: float | None = None,
    epf_sessions: int | None = None,
) -> dict[str, Any]:
    """Return the serialized efficiency metric subset for a project or subagent row."""
    eff = compute_efficiency_metrics(
        rw, steps=steps, tools=tools, surviving_lines=surviving_lines,
        has_survival_data=has_survival_data, is_read_only=is_read_only,
        epf_sum=epf_sum, epf_sessions=epf_sessions,
    )
    keys = EFFICIENCY_METRIC_KEYS + (("read_kb_per_step",) if include_step_read else ())
    return {k: eff[k] for k in keys if k in eff}


_WRITE_TOOLS = frozenset({
    "replace_file_content", "multi_replace_file_content", "write_to_file",
    "replace_content", "replace_in_files", "replace_symbol_body",
    "insert_after_symbol", "insert_before_symbol", "edit_file",
})


def is_read_only_agent_frontmatter(stem: str, fm: dict[str, Any]) -> bool:
    """Return True if an agent template declares no write tools or matches a canonical read-only role."""
    raw_tools = fm.get("tools")
    tools_list = (
        [str(t).strip() for t in raw_tools if str(t).strip()] if isinstance(raw_tools, list)
        else ([p.strip().strip("[]\"'") for p in raw_tools.split(",") if p.strip().strip("[]\"'")] if isinstance(raw_tools, str) and raw_tools.strip() else [])
    )
    return (not any(str(t).strip().lower() in _WRITE_TOOLS for t in tools_list)) if tools_list else (resolve_canonical_role(stem) in READONLY_CANONICAL_ROLES)
