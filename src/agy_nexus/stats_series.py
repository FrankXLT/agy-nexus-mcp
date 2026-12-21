#!/usr/bin/env python3
"""
agy_nexus.stats_series — 1h Adaptive Slot Grids, Stacked Model/Subagent/Cost Series & Top-10 Project Hierarchy.
"""

from __future__ import annotations

import json, re, time
from pathlib import Path
from typing import Any

from agy_nexus.git_remote import count_project_captures_fast, read_project_git_remote, read_relay_cockpit_signals
from agy_nexus.git_topology import compute_registered_git_rollup, discover_registered_repos, merge_git_summaries, summarize_project_git_cached
from agy_nexus.media_discovery import clean_truncated_backticks, format_relative_age, parse_iso_epoch
from agy_nexus.model_pricing import classify_model_key, get_canonical_model_keys, load_model_catalog
from agy_nexus.role_aliases import SUBAGENT_TOP_CAP, resolve_canonical_role, rollup_slot_map_by_canonical_role
from agy_nexus.stats_budget_views import empty_rework_counters, extract_efficiency_fields, merge_rework_fields, session_epf_sample
from agy_nexus.stats_metrics import compute_daily_range_metrics, sum_slots_in_set
from agy_nexus.telemetry_scanner import normalize_workspace_name

MODEL_KEYS = get_canonical_model_keys()
MODEL_SHORT_LABELS = {str(m["key"]): str(m["short_label"]) for m in (load_model_catalog().get("models") or [])}


def load_projects_meta(agy_config_dir: Path) -> dict[str, dict[str, Any]]:
    """Read Antigravity project definitions from AGY_CONFIG_DIR/projects/*.json."""
    proj_map: dict[str, dict[str, Any]] = {}
    proj_dir = agy_config_dir / "projects"
    if not proj_dir.is_dir():
        return proj_map
    for pfile in sorted(proj_dir.glob("*.json")):
        try:
            data = json.loads(pfile.read_text(encoding="utf-8"))
            pid, name = str(data.get("id") or pfile.stem), str(data.get("name") or pfile.stem)
            paths = [str(uri).replace("file://", "").rstrip("/") for res in (data.get("projectResources") or {}).get("resources") or [] if (uri := (res.get("gitFolder") or {}).get("folderUri") or res.get("folderUri") or "")]
            proj_map[pid] = {"project_id": pid, "name": name, "workspace_paths": paths}
        except Exception:
            continue
    return proj_map


def resolve_subagent_model(agent_role: str, parent_id: str, parent_model_map: dict[str, str], main_mk: str, main_switch_date: str, day_or_slot: str, agent_target_map: dict[str, str] | None = None) -> tuple[str, bool]:
    """Return (canonical_model_key, is_inherited) for a subagent conversation."""
    r_low = (agent_role or "").strip().lower()
    if agent_target_map and r_low in agent_target_map:
        tgt = agent_target_map[r_low]
        if tgt != "inherit": return tgt, False
    elif any(k in r_low for k in ("opus", "sonnet", "claude", "gpt", "120b", "neon", "hydrogen", "flash", "argon", "carbon", "helium")):
        return classify_model_key(r_low, r_low), False
    if parent_id and parent_model_map.get(parent_id):
        return classify_model_key(parent_model_map[parent_id]), True
    if main_mk and (not main_switch_date or (day_or_slot or "")[:10] >= main_switch_date) and (agent_target_map and r_low in agent_target_map or main_switch_date):
        return classify_model_key(main_mk), True
    return "hydrogen", True


def resolve_root_conversation(cid: str, db_convs: dict[str, dict[str, Any]]) -> str:
    """Walk parent_id pointers (up to 6 hops) to locate the root main-chat session ID."""
    cur, seen = cid, {cid}
    for _ in range(6):
        p_id = str((db_convs.get(cur) or {}).get("parent_id") or "")
        if not p_id or p_id in seen or p_id not in db_convs: break
        seen.add(p_id); cur = p_id
    return cur


_TITLE_ACRONYMS = frozenset({"AGY", "MCP", "API", "AI", "UI", "CLI", "SDK", "DB", "QA"})


def friendly_project_title(raw_slug: str) -> str:
    """Format a workspace/project slug into a friendly title while preserving tech acronyms."""
    s = (raw_slug or "").strip().removeprefix("ws:").strip()
    words = [w for w in re.split(r"[-_\s]+", s) if w] if s and s.lower() != "unassigned" else []
    if not words: return "Unassigned Workspace"
    return " ".join(w.upper() if w.upper() in _TITLE_ACRONYMS else (w[0].upper() + w[1:] if not w.isupper() and any(c.isupper() for c in w) else w.capitalize()) for w in words)


def _is_raw_slug_or_path(name: str, *raw_tokens: str) -> bool:
    n = name.strip()
    return not n or n.startswith(("ws:", "/")) or n in {t for t in raw_tokens if t} or (" " not in n and ("-" in n or "_" in n) and n.lower() == n)


def resolve_canonical_project(meta: dict[str, Any], projects_map: dict[str, dict[str, Any]]) -> tuple[str, str, str]:
    """Resolve canonical (project_id, project_name, workspace_path) matching session_tree.py."""
    pid, wpath = str(meta.get("project_id") or "").strip(), str(meta.get("workspace") or "").rstrip("/")
    cand_slug = pid.removeprefix("ws:").strip().lower()
    if not wpath and pid in projects_map and (p_paths := projects_map[pid].get("workspace_paths") or []): wpath = str(p_paths[0]).rstrip("/")
    norm_repo = normalize_workspace_name(wpath) if wpath else "unassigned"
    if pid not in projects_map and (wpath or cand_slug):
        norm_low, cand_tok = norm_repo.lower(), re.sub(r"[^a-z0-9]+", "-", cand_slug).strip("-") if cand_slug else ""
        for cid, p in projects_map.items():
            p_paths = [str(pw).rstrip("/") for pw in (p.get("workspace_paths") or []) if pw]
            p_slug = re.sub(r"[^a-z0-9]+", "-", str(p.get("name") or "").lower()).strip("-")
            if (wpath and any(wpath == pw or normalize_workspace_name(pw).lower() == norm_low for pw in p_paths)) or (cand_slug and ((p_slug and p_slug in (cand_slug, cand_tok)) or any(normalize_workspace_name(pw).lower() == cand_slug or Path(pw).name.lower() == cand_slug for pw in p_paths))):
                pid = cid
                if not wpath and p_paths: wpath, norm_repo = p_paths[0], normalize_workspace_name(p_paths[0]) or "unassigned"
                break
    reg_name = str((projects_map.get(pid) or {}).get("name") or "").strip()
    pname = reg_name if (reg_name and not _is_raw_slug_or_path(reg_name, wpath, norm_repo, cand_slug, pid)) else friendly_project_title(norm_repo if norm_repo != "unassigned" else (cand_slug or "Unassigned Workspace"))
    return (pid or f"ws:{norm_repo}"), pname, wpath


def build_base_slot_grid(period_key: str, trimmed_days: list[str], today_iso: str, now_hour: int) -> tuple[list[str], list[list[str]], int, str]:
    """Generate calendar-aligned base slot groups (1h for Month/Quarter, 24h for Year) for adaptive client binning."""
    n_days, pk_low = len(trimmed_days), (period_key or "").strip().lower()
    if pk_low in ("ytd", "last_year", "year_rolling", "year", "current_year") or pk_low.startswith("year_"):
        step_h, res_lbl = 24, "24h daily"
    elif pk_low in ("current_month", "last_month", "month", "last_90d", "quarter", "90d", "quarter_rolling") or pk_low.startswith(("month_", "quarter_")) or n_days <= 92:
        step_h, res_lbl = 1, "1h base slots"
    else:
        step_h, res_lbl = 24, "24h daily"
    labels, groups = [], []
    for d_iso in trimmed_days:
        if step_h == 24:
            if s_list := [f"{d_iso}T{h:02d}" for h in range(24) if d_iso < today_iso or h <= now_hour]:
                labels.append(d_iso); groups.append(s_list)
        else:
            for h0 in range(0, 24, step_h):
                if d_iso == today_iso and h0 > now_hour: continue
                if s_list := [f"{d_iso}T{h:02d}" for h in range(h0, min(24, h0 + step_h)) if d_iso < today_iso or h <= now_hour]:
                    labels.append(f"{d_iso} {h0:02d}:00"); groups.append(s_list)
    return labels, groups, step_h, res_lbl


def _sum_slots(slot_map: dict[str, int], groups: list[list[str]], slot_idx: dict[str, int] | None = None) -> list[int]:
    if not slot_map: return [0] * len(groups)
    if slot_idx is None: return [sum(slot_map.get(s, 0) for s in g) for g in groups]
    out = [0] * len(groups)
    for s, v in slot_map.items():
        if (idx := slot_idx.get(s)) is not None: out[idx] += v
    return out


def _sum_slots_usd(slot_micros: dict[str, int], groups: list[list[str]], slot_idx: dict[str, int] | None = None) -> list[float]:
    return [round(v / 1_000_000.0, 4) if v else 0.0 for v in _sum_slots(slot_micros, groups, slot_idx)] if slot_micros else [0.0] * len(groups)


def _sum_other_slots(nested_map: dict[str, dict[str, int]], keys: list[str], n_bins: int, slot_idx: dict[str, int]) -> list[int]:
    """Sum multiple layer slot maps into bin totals using a precomputed slot_idx."""
    out = [0] * n_bins
    for ok in keys:
        if sm := nested_map.get(ok):
            for s, v in sm.items():
                if (idx := slot_idx.get(s)) is not None: out[idx] += v
    return out


def _fold_bucket_rw(pb: dict[str, Any], st_info: dict[str, Any]) -> None:
    """Fold one root session's rework, survival, hash-set, per-session epf, and tool-count state into a project bucket."""
    merge_rework_fields(pb["_rw"], pb["_rw_hashes"], st_info.get("rework_counters"), st_info.get("_edited_file_hashes"))
    pb["_rw_surv"] += int(st_info.get("surviving_edited_lines") or 0)
    if st_info.get("has_survival_data"): pb["_rw_has_surv"] = True
    pb["_win_tools"] += int(st_info.get("win_tools") or 0)
    if (s_epf := session_epf_sample(st_info)) is not None:
        pb["_epf_sum"] += s_epf; pb["_epf_sessions"] += 1


def _pop_rw_state(bucket: dict[str, Any]) -> tuple[dict[str, int] | None, int, bool, set[str], int, float, int]:
    """Pop internal rework/tool/epf accumulators from a project bucket so no raw sets remain."""
    return (bucket.pop("_rw", None), int(bucket.pop("_rw_surv", 0) or 0), bool(bucket.pop("_rw_has_surv", False)), bucket.pop("_rw_hashes", None) or set(), int(bucket.pop("_win_tools", 0) or 0), float(bucket.pop("_epf_sum", 0.0) or 0.0), int(bucket.pop("_epf_sessions", 0) or 0))


def _pick_working_on_now(sessions: list[dict[str, Any]], working_map: dict[str, str], pid: str, pname: str, ws_paths: list[str]) -> str:
    """Resolve working_on_now from relay status board or most recent active session."""
    ws_slug, p_norm = (Path(ws_paths[0]).name.lower() if ws_paths else ""), re.sub(r"[^a-z0-9]+", "-", pname.lower()).strip("-")
    for key in (pid, pid.lower(), pid.removeprefix("ws:").lower(), ws_slug, p_norm):
        if key and (val := str(working_map.get(key) or "").strip()): return clean_truncated_backticks(val, 240)
    live = [s for s in sessions if not s.get("is_retired") and str(s.get("status") or "").upper() != "RETIRED"]
    if not live: return ""
    top = max(live, key=lambda s: (bool(s.get("is_running")), float(s.get("last_updated_ts") or 0.0), int(s.get("step_count") or 0)))
    title, preview = str(top.get("title") or "").strip(), str(top.get("_task_preview") or top.get("task_preview") or "").strip()
    if preview.lower() == "no active task checklist": preview = ""
    if title and title.lower() != "untitled conversation" and not (preview and title == str(top.get("conversation_id") or "")[:8]):
        return clean_truncated_backticks(title, 240)
    return clean_truncated_backticks(preview or title, 240)


def _cockpit_fields(pb: dict[str, Any], relay_signals: dict[str, Any], *, brain_dir: Path | None = None) -> dict[str, Any]:
    """Build cockpit metadata fields for a project bucket via RAM-cached git_remote helpers."""
    pid, pname = str(pb.get("project_id") or ""), str(pb.get("project_name") or pb.get("project_id") or "")
    ws_paths = [str(w) for w in (pb.get("workspaces") or ()) if w]
    ws_slug = Path(ws_paths[0]).name.lower() if ws_paths else ""
    sessions = [s for s in (pb.get("sessions") or ()) if isinstance(s, dict)]
    cids = [str(s["conversation_id"]) for s in sessions if s.get("conversation_id") and not (s.get("is_retired") or str(s.get("status") or "").upper() == "RETIRED")]
    unread_map, working_map = relay_signals.get("unread_by_project") or {}, relay_signals.get("working_by_project") or {}
    pslug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(pb.get("slug") or "").strip() or (Path(ws_paths[0]).parent.name if ws_paths and "/worktrees/" in ws_paths[0] else ws_slug) or pid.removeprefix("ws:")).strip("-")[:64]
    unread_val = next((int(unread_map[k]) for k in (pid, pid.lower(), pid.removeprefix("ws:").lower(), ws_slug) if k and k in unread_map), 0)
    active_git_sess = sum(1 for s in sessions if bool(s.get("is_running")) or bool(s.get("is_pinned")))
    return {
        "active_staged_handoffs": int(pb.get("staged_count") or 0) + int(pb.get("in_work_handoff_count") or 0),
        "unread_relays": unread_val, "capture_count": count_project_captures_fast(cids, brain_dir=brain_dir, project_slug=pslug),
        "working_on_now": _pick_working_on_now(sessions, working_map, pid, pname, ws_paths),
        "git_summary": summarize_project_git_cached(ws_paths, project_slug=pslug or pid, project_id=pid, active_sessions_count=active_git_sess),
        **read_project_git_remote(ws_paths, project_slug=pslug or pid, project_name=pname, demo_mode=False),
    }


def _make_session_summary(*, cid: str, pid: str, pname: str, wpath: str, ws_short: str, title: str, status: str, is_run: bool, is_pin: bool, is_ret: bool, has_job: bool, w_steps: int, w_toks: int, w_cost: int, tot_steps: int, sub_runs: int, last_iso: str, last_ts: float, rel_age: str, s1_st: dict[str, int], s1_tk: dict[str, int], s1_cs: dict[str, int], l24: set[str], has_l24: bool, index: str = "", mode: str = "", task_preview: str = "") -> dict[str, Any]:
    """Build a normalized session summary dict for project hierarchy buckets."""
    return {
        "index": index, "conversation_id": cid, "short_id": cid[:8], "title": title,
        "project_id": pid, "project_name": pname, "workspace_path": wpath, "workspace_short": ws_short,
        "status": status, "is_running": is_run, "is_pinned": is_pin, "is_retired": is_ret, "has_active_job": has_job,
        "mode": mode or ("WORKTREE" if "/worktrees/" in wpath else "MAIN TREE"),
        "window_steps": w_steps, "window_tokens": w_toks, "window_cost_micros": w_cost, "window_cost_usd": round(w_cost / 1_000_000.0, 4),
        "step_count": tot_steps, "subagent_runs": sub_runs, "has_last_24h": has_l24,
        "last_24h_steps": sum_slots_in_set(s1_st, l24) if has_l24 else None, "last_24h_tokens": sum_slots_in_set(s1_tk, l24) if has_l24 else None,
        "last_24h_cost_usd": round(sum_slots_in_set(s1_cs, l24) / 1_000_000.0, 4) if has_l24 else None,
        "last_updated": last_iso, "relative_age": rel_age, "last_updated_ts": last_ts,
        "_task_preview": task_preview, "_s1_steps": s1_st, "_s1_toks": s1_tk, "_s1_cost": s1_cs,
    }


def _fold_archived_projects(
    proj_buckets: dict[str, dict[str, Any]], archived_projects: dict[str, Any],
    projects_map: dict[str, dict[str, Any]], init_bucket: Any, *,
    added_cids: set[str], live_cids: set[str], l24: set[str], has_l24: bool,
) -> None:
    """Fold non-empty archived cost_ledger projects and session summaries into proj_buckets."""
    for ap_pid, ap in archived_projects.items():
        if not isinstance(ap, dict): continue
        a_steps, a_toks, a_cost = int(ap.get("win_steps") or 0), int(ap.get("win_tokens") or 0), int(ap.get("win_cost_micros") or 0)
        if not (a_steps > 0 or a_toks > 0 or a_cost > 0): continue
        raw_pid = str(ap.get("project_id") or ap_pid or "").strip()
        ap_ws = str(ap.get("workspace") or next(iter(ap.get("workspaces") or ()), "") or "").strip()
        c_pid, c_pname, _ = resolve_canonical_project({"project_id": raw_pid, "workspace": ap_ws}, projects_map)
        pid = c_pid if (not raw_pid or c_pid in projects_map or (raw_pid.startswith("ws:") and not c_pid.startswith("ws:"))) else raw_pid
        pm_info = projects_map.get(pid) or {}
        pm_name, ap_name = str(pm_info.get("name") or "").strip(), str(ap.get("project_name") or "").strip()
        pname = pm_name if (pm_name and not _is_raw_slug_or_path(pm_name, pid, pid.removeprefix("ws:"), ap_ws)) else (ap_name if (ap_name and not _is_raw_slug_or_path(ap_name, pid, pid.removeprefix("ws:"), ap_ws)) else (c_pname or friendly_project_title(pm_name or ap_name or pid)))
        pb = proj_buckets.setdefault(pid, init_bucket(pid, pname))
        if pname and (not pb.get("project_name") or _is_raw_slug_or_path(str(pb["project_name"]), pid, pid.removeprefix("ws:"), ap_ws)): pb["project_name"] = pname
        for aw in [*(ap.get("workspaces") or ()), ap_ws]:
            if (cw := str(aw or "").rstrip("/")) and cw not in pb["workspaces"]: pb["workspaces"].append(cw)
        pb["window_steps"] += a_steps; pb["window_tokens"] += a_toks; pb["window_cost_micros"] += a_cost
        pb["total_steps"] += max(a_steps, int(ap.get("total_steps") or 0))
        for dst_k, src_k in (("_s1_steps", "s1_steps"), ("_s1_toks", "s1_toks"), ("_s1_cost", "s1_cost")):
            for sk, sv in (ap.get(src_k) or {}).items(): pb[dst_k][sk] = pb[dst_k].get(sk, 0) + int(sv or 0)
        for asess in (ap.get("sessions") or ()):
            scid = str(asess.get("conversation_id") or "") if isinstance(asess, dict) else ""
            if not scid or scid in added_cids or scid in live_cids: continue
            added_cids.add(scid)
            sw_st, sw_tk, sw_cm = int(asess.get("window_steps") or 0), int(asess.get("window_tokens") or 0), int(asess.get("window_cost_micros") or 0)
            sts, swp = float(asess.get("last_updated_ts") or 0.0), str(asess.get("workspace_path") or ap_ws or "")
            pb["sessions"].append(_make_session_summary(
                cid=scid, pid=pid, pname=pname, wpath=swp, ws_short=str(asess.get("workspace_short") or (Path(swp).name if swp else "unassigned")),
                title=str(asess.get("title") or scid[:8]), status=str(asess.get("status") or "ARCHIVED"),
                is_run=False, is_pin=False, is_ret=True, has_job=False, w_steps=sw_st, w_toks=sw_tk, w_cost=sw_cm,
                tot_steps=max(sw_st, int(asess.get("step_count") or 0)), sub_runs=int(asess.get("subagent_runs") or 0),
                last_iso=str(asess.get("last_updated") or ""), last_ts=sts,
                rel_age=str(asess.get("relative_age") or "") or (format_relative_age("", sts) if sts > 0 else "archived"),
                s1_st=dict(asess.get("s1_steps") or asess.get("_s1_steps") or {}), s1_tk=dict(asess.get("s1_toks") or asess.get("_s1_toks") or {}),
                s1_cs=dict(asess.get("s1_cost") or asess.get("_s1_cost") or {}), l24=l24, has_l24=has_l24,
            ))


def _build_project_buckets(root_sess_stats: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]], tree_bundle: dict[str, Any], *, l24_slots: set[str] | None = None, has_l24: bool = False, retired_cids: set[str] | None = None, bg_dir: Path | None = None, now_ts: float | None = None, archived_projects: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Merge window telemetry, live session states, archived ledger projects, and handoff tickets into project buckets."""
    from .sessions import load_active_job_cids, normalize_session_run_state
    live_sess_map, live_proj_meta = {}, {}
    for tp in tree_bundle.get("projects") or []:
        if tp.get("project_id"): live_proj_meta[str(tp["project_id"])] = tp
        for ts in tp.get("sessions") or []:
            if ts.get("conversation_id"): live_sess_map[str(ts["conversation_id"])] = ts

    def _init_bucket(pid: str, pname: str) -> dict[str, Any]:
        tp_meta = live_proj_meta.get(pid) or {}
        ws_raw = [*(tp_meta.get("workspaces") or ()), *((projects_map.get(pid) or {}).get("workspace_paths") or ())]
        return {
            "project_id": pid, "project_name": pname, "workspaces": list(dict.fromkeys(str(w).rstrip("/") or str(w) for w in ws_raw if w)),
            "shared_repo": bool(tp_meta.get("shared_repo")), "running_count": 0, "pinned_count": 0,
            "staged_count": int(tp_meta.get("staged_count") or 0), "in_work_handoff_count": int(tp_meta.get("in_work_handoff_count") or 0),
            "superseded_count": int(tp_meta.get("superseded_count") or 0), "staged_handoffs": list(tp_meta.get("staged_handoffs") or []),
            "window_steps": 0, "window_tokens": 0, "window_cost_micros": 0, "total_steps": 0, "sessions": [],
            "_s1_steps": {}, "_s1_toks": {}, "_s1_cost": {}, "_rw": empty_rework_counters(),
            "_rw_surv": 0, "_rw_has_surv": False, "_rw_hashes": set(), "_win_tools": 0, "_epf_sum": 0.0, "_epf_sessions": 0,
        }

    l24, ret_set, now_ts = l24_slots or set(), retired_cids or set(), time.time() if now_ts is None else float(now_ts)
    active_jobs, proj_buckets, added_cids = load_active_job_cids(bg_dir), {}, set()
    for rcid in (set(root_sess_stats.keys()) | set(live_sess_map.keys())):
        st_info, live_s, meta = root_sess_stats.get(rcid, {}), live_sess_map.get(rcid, {}), db_convs.get(rcid, {})
        pid, pname, wpath = (str(live_s.get("project_id") or ""), str(live_s.get("project_name") or "Workspace"), str(live_s.get("workspace_path") or meta.get("workspace") or "")) if live_s else resolve_canonical_project(meta, projects_map)
        w_steps, w_toks, w_cost = int(st_info.get("win_steps") or 0), int(st_info.get("win_tokens") or 0), int(st_info.get("win_cost_micros") or 0)
        tot_steps = max(w_steps, int(live_s.get("step_count") or meta.get("step_count") or 0))
        if w_steps == 0 and w_toks == 0 and w_cost == 0 and not live_s: continue
        last_iso = str(live_s.get("last_updated") or meta.get("last_modified") or "")
        last_ts, status_s = float(live_s.get("last_updated_ts") or parse_iso_epoch(last_iso) or 0.0), str(live_s.get("status") or meta.get("status") or "IDLE")
        is_ret, has_job = bool(rcid in ret_set or live_s.get("is_retired") or status_s.upper() == "RETIRED"), bool(rcid in active_jobs or live_s.get("has_active_job"))
        status_s, is_run = normalize_session_run_state(status_s, is_retired=is_ret, last_ts=last_ts, has_active_job=has_job, now_ts=now_ts)
        is_pin = bool(live_s.get("is_pinned"))
        pb = proj_buckets.setdefault(pid, _init_bucket(pid, pname))
        if (clean_w := wpath.rstrip("/") or wpath) and clean_w not in pb["workspaces"]: pb["workspaces"].append(clean_w)
        pb["running_count"] += int(is_run); pb["pinned_count"] += int(is_pin)
        pb["window_steps"] += w_steps; pb["window_tokens"] += w_toks; pb["window_cost_micros"] += w_cost; pb["total_steps"] += tot_steps
        _fold_bucket_rw(pb, st_info)
        s1_st, s1_tk, s1_cs = st_info.get("s1_steps") or {}, st_info.get("s1_toks") or {}, st_info.get("s1_cost") or {}
        for sk, sv in s1_st.items(): pb["_s1_steps"][sk] = pb["_s1_steps"].get(sk, 0) + sv
        for sk, sv in s1_tk.items(): pb["_s1_toks"][sk] = pb["_s1_toks"].get(sk, 0) + sv
        for sk, sv in s1_cs.items(): pb["_s1_cost"][sk] = pb["_s1_cost"].get(sk, 0) + sv
        rel_age = str(live_s.get("relative_age") or "") or (format_relative_age(last_iso, last_ts) if last_ts > 0 else "recent")
        added_cids.add(rcid)
        pb["sessions"].append(_make_session_summary(
            cid=rcid, pid=pid, pname=pname, wpath=wpath, ws_short=str(live_s.get("workspace_short") or (Path(wpath).name if wpath else "unassigned")),
            title=str(live_s.get("title") or meta.get("title") or rcid[:8]), status=status_s, is_run=is_run, is_pin=is_pin, is_ret=is_ret,
            has_job=has_job, w_steps=w_steps, w_toks=w_toks, w_cost=w_cost, tot_steps=tot_steps, sub_runs=int(st_info.get("sub_runs") or 0),
            last_iso=last_iso, last_ts=last_ts, rel_age=rel_age, s1_st=s1_st, s1_tk=s1_tk, s1_cs=s1_cs, l24=l24, has_l24=has_l24,
            index=str(live_s.get("index") or ""), mode=str(live_s.get("mode") or ""), task_preview=str(live_s.get("task_preview") or meta.get("task_preview") or "").strip(),
        ))

    if archived_projects:
        _fold_archived_projects(proj_buckets, archived_projects, projects_map, _init_bucket, added_cids=added_cids, live_cids=set(live_sess_map.keys()), l24=l24, has_l24=has_l24)
    for pid, tp_meta in live_proj_meta.items():
        if pid not in proj_buckets and (tp_meta.get("staged_handoffs") or []): proj_buckets[pid] = _init_bucket(pid, str(tp_meta.get("project_name") or pid))
    return proj_buckets


def _pack_top_project(pb: dict[str, Any], p_idx: int, tot_win_steps: int, groups: list[list[str]], *, l24_slots: set[str] | None = None, has_l24: bool = False, slot_idx: dict[str, int] | None = None, relay_signals: dict[str, Any] | None = None, brain_dir: Path | None = None) -> dict[str, Any]:
    n_bins = len(groups)
    pb["color_slot"], pb["share_pct"], pb["window_cost_usd"] = p_idx, round((pb["window_steps"] / tot_win_steps) * 100.0, 1), round(pb["window_cost_micros"] / 1_000_000.0, 2)
    s1_st, s1_tk, s1_cs = pb.pop("_s1_steps"), pb.pop("_s1_toks"), pb.pop("_s1_cost")
    rw, rw_surv, rw_has_surv, rw_hashes, win_tools, epf_sum, epf_sessions = _pop_rw_state(pb)
    if rw is not None and rw_hashes: rw["unique_files_edited"] = len(rw_hashes)
    pb.update(extract_efficiency_fields(rw, steps=pb["window_steps"], tools=win_tools, surviving_lines=rw_surv, has_survival_data=rw_has_surv, epf_sum=epf_sum, epf_sessions=epf_sessions))
    pb.update(compute_daily_range_metrics(s1_st, s1_tk, s1_cs, l24_slots or set(), has_l24, fallback_steps=pb["window_steps"], fallback_tokens=pb["window_tokens"], fallback_cost_micros=pb["window_cost_micros"]))
    pb.update(_cockpit_fields(pb, relay_signals or {}, brain_dir=brain_dir))
    pb["steps_series"], pb["tokens_series"], pb["cost_series"] = _sum_slots(s1_st, groups, slot_idx), _sum_slots(s1_tk, groups, slot_idx), _sum_slots_usd(s1_cs, groups, slot_idx)
    pb["sessions"].sort(key=lambda s: (-s["window_steps"], not s["is_running"], not s["is_pinned"], -float(s.get("last_updated_ts") or 0.0), -s["step_count"]))
    act_cnt = sum(1 for s in pb["sessions"] if (s["window_steps"] > 0 or s["window_tokens"] > 0 or s["window_cost_micros"] > 0))
    shade_cap, ovf_steps, ovf_toks, ovf_cost, has_ovf, act_rank = min(12, max(1, act_cnt)), [0] * n_bins, [0] * n_bins, [0.0] * n_bins, False, 0
    for s in pb["sessions"]:
        s_st_map, s_tk_map, s_cs_map = s.pop("_s1_steps"), s.pop("_s1_toks"), s.pop("_s1_cost")
        s.pop("_task_preview", None); s["share_pct"] = round((s["window_steps"] / tot_win_steps) * 100.0, 1)
        if s["window_steps"] > 0 or s["window_tokens"] > 0 or s["window_cost_micros"] > 0:
            st_arr, tk_arr, cs_arr = _sum_slots(s_st_map, groups, slot_idx), _sum_slots(s_tk_map, groups, slot_idx), _sum_slots_usd(s_cs_map, groups, slot_idx)
            if act_rank < 11 or act_cnt <= 12:
                s["shade_idx"], s["shade_count"], s["steps_series"], s["tokens_series"], s["cost_series"] = act_rank, shade_cap, st_arr, tk_arr, cs_arr
            else:
                s["shade_idx"], s["shade_count"], has_ovf = 11, shade_cap, True
                ovf_steps, ovf_toks, ovf_cost = [a + b for a, b in zip(ovf_steps, st_arr)], [a + b for a, b in zip(ovf_toks, tk_arr)], [round(a + b, 4) for a, b in zip(ovf_cost, cs_arr)]
            act_rank += 1
        else: s["shade_idx"], s["shade_count"] = -1, shade_cap
    if has_ovf: pb["overflow_sessions_series"] = {"steps_series": ovf_steps, "tokens_series": ovf_toks, "cost_series": ovf_cost, "shade_idx": 11, "shade_count": shade_cap}
    max_ts = max((float(s.get("last_updated_ts") or 0.0) for s in pb["sessions"]), default=0.0)
    pb["last_updated_ts"], pb["relative_age"], pb["active_sessions_count"] = max_ts, (format_relative_age("", max_ts) if max_ts > 0 else ""), act_cnt
    return pb


def _pack_idle_project(ip: dict[str, Any], relay_signals: dict[str, Any], *, brain_dir: Path | None = None) -> None:
    """Finalize one zero-window-step project bucket with efficiency and cockpit metadata."""
    for k in ("_s1_steps", "_s1_toks", "_s1_cost"): ip.pop(k, None)
    _pop_rw_state(ip); ip.update(extract_efficiency_fields(None)); ip.update(_cockpit_fields(ip, relay_signals, brain_dir=brain_dir))
    ip["share_pct"], ip["window_cost_usd"] = 0.0, round(int(ip.get("window_cost_micros") or 0) / 1_000_000.0, 2)
    ip["sessions"].sort(key=lambda s: (-float(s.get("last_updated_ts") or 0.0), not s["is_running"], -s["step_count"]))
    for s in ip["sessions"]:
        for k in ("_s1_steps", "_s1_toks", "_s1_cost", "_task_preview"): s.pop(k, None)
        s["share_pct"] = 0.0
    max_ts = max((float(s.get("last_updated_ts") or 0.0) for s in ip["sessions"]), default=0.0)
    ip["last_updated_ts"], ip["relative_age"] = max_ts, (format_relative_age("", max_ts) if max_ts > 0 else "")


def _build_other_projects_rollup(
    ovf_projs: list[dict[str, Any]], tot_win_steps: int, groups: list[list[str]],
    *, slot_idx: dict[str, int] | None = None, relay_signals: dict[str, Any] | None = None, brain_dir: Path | None = None,
) -> dict[str, Any]:
    o_s1_st, o_s1_tk, o_s1_cs, o_sessions, o_handoffs, ovf_summaries = {}, {}, {}, [], [], []
    o_win_st = o_win_tk = o_win_cs = o_run = o_pin = o_stg = o_inw = o_sup = o_unread = o_caps = 0
    o_rw, o_hashes, o_surv, o_has_surv, o_tools, o_epf_sum, o_epf_sessions, r_sig = empty_rework_counters(), set(), 0, False, 0, 0.0, 0, (relay_signals or {})
    for ovf_idx, op in enumerate(ovf_projs):
        op_cockpit = _cockpit_fields(op, r_sig, brain_dir=brain_dir)
        o_unread, o_caps = o_unread + op_cockpit["unread_relays"], o_caps + op_cockpit["capture_count"]
        o_win_st, o_win_tk, o_win_cs = o_win_st + op["window_steps"], o_win_tk + op["window_tokens"], o_win_cs + op["window_cost_micros"]
        o_run, o_pin, o_stg, o_inw, o_sup = o_run + op["running_count"], o_pin + op["pinned_count"], o_stg + op["staged_count"], o_inw + op["in_work_handoff_count"], o_sup + op["superseded_count"]
        o_handoffs.extend(op.get("staged_handoffs") or [])
        op_rw, op_surv, op_has_surv, op_hashes, op_tools, op_epf_sum, op_epf_sessions = _pop_rw_state(op)
        merge_rework_fields(o_rw, o_hashes, op_rw, op_hashes)
        o_surv, o_has_surv, o_tools, o_epf_sum, o_epf_sessions = o_surv + op_surv, o_has_surv or op_has_surv, o_tools + op_tools, o_epf_sum + op_epf_sum, o_epf_sessions + op_epf_sessions
        for sk, sv in op.pop("_s1_steps").items(): o_s1_st[sk] = o_s1_st.get(sk, 0) + sv
        for sk, sv in op.pop("_s1_toks").items(): o_s1_tk[sk] = o_s1_tk.get(sk, 0) + sv
        for sk, sv in op.pop("_s1_cost").items(): o_s1_cs[sk] = o_s1_cs.get(sk, 0) + sv
        op_max_ts = max((float(s.get("last_updated_ts") or 0.0) for s in op["sessions"]), default=0.0)
        for s in op["sessions"]:
            for k in ("_s1_steps", "_s1_toks", "_s1_cost", "_task_preview"): s.pop(k, None)
            s["share_pct"] = round((s["window_steps"] / tot_win_steps) * 100.0, 1); o_sessions.append(s)
        ovf_summaries.append({
            "project_id": op["project_id"], "project_name": op["project_name"], "color_slot": 10 + ovf_idx, "shared_repo": bool(op.get("shared_repo")),
            "workspaces": list(op.get("workspaces") or []), "running_count": op["running_count"], "pinned_count": op["pinned_count"], "staged_count": op["staged_count"],
            "in_work_handoff_count": op["in_work_handoff_count"], "superseded_count": op["superseded_count"], "staged_handoffs": list(op.get("staged_handoffs") or []),
            "window_steps": op["window_steps"], "window_tokens": op["window_tokens"], "window_cost_usd": round(op["window_cost_micros"] / 1_000_000.0, 2),
            "share_pct": round((op["window_steps"] / tot_win_steps) * 100.0, 1),
            "active_sessions_count": sum(1 for s in op["sessions"] if (s["window_steps"] > 0 or s["window_tokens"] > 0 or s["window_cost_micros"] > 0)),
            "total_sessions": len(op["sessions"]), "last_updated_ts": op_max_ts, "relative_age": format_relative_age("", op_max_ts) if op_max_ts > 0 else "", **op_cockpit,
        })
    if o_hashes: o_rw["unique_files_edited"] = len(o_hashes)
    o_sessions.sort(key=lambda s: (-s["window_steps"], not s["is_running"], -float(s.get("last_updated_ts") or 0.0), -s["step_count"]))
    rollup = {
        "project_id": "__other_projects__", "project_name": "Other Projects", "is_rollup": True, "color_slot": 10, "projects_count": len(ovf_projs),
        "running_count": o_run, "pinned_count": o_pin, "staged_count": o_stg, "in_work_handoff_count": o_inw, "superseded_count": o_sup,
        "staged_handoffs": o_handoffs, "active_staged_handoffs": o_stg + o_inw, "unread_relays": o_unread, "capture_count": o_caps,
        "working_on_now": next((p["working_on_now"] for p in ovf_summaries if p["working_on_now"]), ""),
        "git_summary": merge_git_summaries([p.get("git_summary") for p in ovf_summaries]),
        "repo_provider": "", "repo_label": "", "repo_url": "", "window_steps": o_win_st, "window_tokens": o_win_tk, "window_cost_micros": o_win_cs,
        "window_cost_usd": round(o_win_cs / 1_000_000.0, 2), "share_pct": round((o_win_st / tot_win_steps) * 100.0, 1),
        "steps_series": _sum_slots(o_s1_st, groups, slot_idx), "tokens_series": _sum_slots(o_s1_tk, groups, slot_idx),
        "cost_series": _sum_slots_usd(o_s1_cs, groups, slot_idx), "projects": ovf_summaries, "sessions": o_sessions,
    }
    rollup.update(extract_efficiency_fields(o_rw, steps=o_win_st, tools=o_tools, surviving_lines=o_surv, has_survival_data=o_has_surv, epf_sum=o_epf_sum, epf_sessions=o_epf_sessions))
    return rollup


def collect_slot_keys_from_agg(flat: tuple[dict[str, Any] | None, ...], nested: tuple[dict[str, dict[str, Any]] | None, ...], records: tuple[dict[str, dict[str, Any]] | None, ...] = ()) -> set[str]:
    """Collect all 1h/T12 slot keys across flat, model/subagent/workspace nested, and session/project record maps."""
    slots: set[str] = set()
    for d in flat:
        if isinstance(d, dict): slots.update(d.keys())
    for nd in nested:
        for m in (nd.values() if isinstance(nd, dict) else ()):
            if isinstance(m, dict): slots.update(m.keys())
    for rd in records:
        for rec in (rd.values() if isinstance(rd, dict) else ()):
            if isinstance(rec, dict):
                for k in ("s1_steps", "s1_toks", "s1_cost", "_s1_steps", "_s1_toks", "_s1_cost"):
                    if isinstance(rec.get(k), dict): slots.update(rec[k].keys())
    return slots


def _compute_hierarchy_git_rollup(projects_map: dict[str, dict[str, Any]], proj_buckets: dict[str, dict[str, Any]], proj_summaries: list[Any], bg_dir: Path | None) -> dict[str, Any]:
    """Compute canonical registered-repo git_rollup enriched with active/in-work session counts."""
    reg_repos = [r for r in discover_registered_repos(projects_map=projects_map, include_summaries=True, include_pillars=False) if r.get("is_registered") is not False and not str(r.get("project_id") or "").startswith("ws:")]
    if not reg_repos:
        return merge_git_summaries(proj_summaries)
    by_pid, by_path = {}, {}
    for pid_k, pb in proj_buckets.items():
        act = int(pb.get("running_count") or 0) + int(pb.get("in_work_handoff_count") or 0)
        if pid_k: by_pid[str(pid_k)] = max(by_pid.get(str(pid_k), 0), act)
        for wp in dict.fromkeys(str(w).rstrip("/") or str(w) for w in (pb.get("workspaces") or ()) if w):
            by_path[wp] = by_path.get(wp, 0) + act
            if (w_exp := str(Path(wp).expanduser()).rstrip("/")) and w_exp != wp: by_path[w_exp] = by_path.get(w_exp, 0) + act
    for r in reg_repos:
        if isinstance(summ := r.get("summary"), dict):
            r_pid, dp_raw = str(r.get("project_id") or ""), str(r.get("display_path") or "").strip().rstrip("/")
            dp_exp = str(Path(dp_raw).expanduser()).rstrip("/") if dp_raw else ""
            summ["active_sessions_count"] = max(int(summ.get("active_sessions_count") or 0), by_pid.get(r_pid, 0), by_path.get(dp_raw, 0), by_path.get(dp_exp, 0))
    return compute_registered_git_rollup(reg_repos, bg_dir=bg_dir, write_cache=bool(bg_dir))


def build_series_and_project_hierarchy(*, period_key: str, trimmed_days: list[str], today_iso: str, now_hour: int, s1_tot_steps: dict[str, int], s1_tot_toks: dict[str, int], s1_mod_steps: dict[str, dict[str, int]], s1_mod_toks: dict[str, dict[str, int]], s1_sub_steps: dict[str, dict[str, int]], s1_sub_toks: dict[str, dict[str, int]], s1_ws_steps: dict[str, dict[str, int]], all_ws_list: list[dict[str, Any]], subagent_list: list[dict[str, Any]], root_sess_stats: dict[str, dict[str, Any]], db_convs: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]], tree_bundle: dict[str, Any], s1_tot_cost: dict[str, int] | None = None, s1_mod_cost: dict[str, dict[str, int]] | None = None, s1_sub_cost: dict[str, dict[str, int]] | None = None, l24_slots: set[str] | None = None, has_l24: bool = False, retired_cids: set[str] | None = None, bg_dir: Path | None = None, brain_dir: Path | None = None, archived_projects: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble velocity_series, model_series, subagent_series, workspace_series, and Top-10 project_hierarchy."""
    extra_slots = collect_slot_keys_from_agg((s1_tot_steps, s1_tot_toks, s1_tot_cost), (s1_mod_steps, s1_mod_toks, s1_mod_cost, s1_sub_steps, s1_sub_toks, s1_sub_cost, s1_ws_steps), (root_sess_stats, archived_projects))
    eff_days = sorted(set(trimmed_days) | {sk[:10] for sk in extra_slots if len(sk) >= 10 and sk[4] == "-" and sk[7] == "-" and (not today_iso or sk[:10] <= today_iso)})
    labels, groups, step_h, res_lbl = build_base_slot_grid(period_key, eff_days, today_iso, now_hour)
    slot_idx = {s: idx for idx, g in enumerate(groups) for s in g}
    for sk in sorted(extra_slots):
        if sk in slot_idx or len(sk) < 10 or (today_iso and sk[:10] > today_iso): continue
        if (day_idx := max((i for i, g in enumerate(groups) if g and g[0][:10] == sk[:10]), default=-1)) >= 0:
            groups[day_idx].append(sk); slot_idx[sk] = day_idx
    n_bins, m_keys = len(groups), get_canonical_model_keys()
    vel_steps, vel_toks, vel_cost = _sum_slots(s1_tot_steps, groups, slot_idx), _sum_slots(s1_tot_toks, groups, slot_idx), _sum_slots_usd(s1_tot_cost or {}, groups, slot_idx)
    mod_layers = {mk: _sum_slots(s1_mod_steps.get(mk, {}), groups, slot_idx) for mk in m_keys}
    mod_tok_layers = {mk: _sum_slots(s1_mod_toks.get(mk, {}), groups, slot_idx) for mk in m_keys}
    mod_cost_layers = {mk: _sum_slots_usd((s1_mod_cost or {}).get(mk, {}), groups, slot_idx) for mk in m_keys}
    sub_steps_r, sub_toks_r, sub_cost_r = rollup_slot_map_by_canonical_role(s1_sub_steps), rollup_slot_map_by_canonical_role(s1_sub_toks), rollup_slot_map_by_canonical_role(s1_sub_cost)
    canon_sub = list(dict.fromkeys(resolve_canonical_role(s["role"]) or s["role"] for s in subagent_list))
    sub_keys, other_sub = canon_sub[:SUBAGENT_TOP_CAP] + (["other-subagents"] if len(canon_sub) > SUBAGENT_TOP_CAP else []), canon_sub[SUBAGENT_TOP_CAP:]
    sub_layers = {k: (_sum_other_slots(sub_steps_r, other_sub, n_bins, slot_idx) if k == "other-subagents" else _sum_slots(sub_steps_r.get(k, {}), groups, slot_idx)) for k in sub_keys}
    sub_tok_layers = {k: (_sum_other_slots(sub_toks_r, other_sub, n_bins, slot_idx) if k == "other-subagents" else _sum_slots(sub_toks_r.get(k, {}), groups, slot_idx)) for k in sub_keys}
    sub_cost_layers = {k: ([round(v / 1_000_000.0, 4) if v else 0.0 for v in _sum_other_slots(sub_cost_r, other_sub, n_bins, slot_idx)] if k == "other-subagents" else _sum_slots_usd(sub_cost_r.get(k, {}), groups, slot_idx)) for k in sub_keys}
    ws_keys = [w["workspace"] for w in all_ws_list[:5]] + (["other-projects"] if len(all_ws_list) > 5 else [])
    other_ws = [w["workspace"] for w in all_ws_list[5:]]
    ws_layers = {k: (_sum_other_slots(s1_ws_steps, other_ws, n_bins, slot_idx) if k == "other-projects" else _sum_slots(s1_ws_steps.get(k, {}), groups, slot_idx)) for k in ws_keys}
    relay_signals = read_relay_cockpit_signals(bg_dir=bg_dir)
    proj_buckets = _build_project_buckets(root_sess_stats, db_convs, projects_map, tree_bundle, l24_slots=l24_slots, has_l24=has_l24, retired_cids=retired_cids, bg_dir=bg_dir, archived_projects=archived_projects)
    tot_win_steps = max(1, sum(p["window_steps"] for p in proj_buckets.values()))
    is_act = lambda p: p["window_steps"] > 0 or p["window_tokens"] > 0 or p["window_cost_micros"] > 0
    active_projs = sorted((p for p in proj_buckets.values() if is_act(p)), key=lambda p: (-p["window_steps"], -p["window_cost_micros"], -p["window_tokens"], -p["running_count"], -p["staged_count"], -p["total_steps"]))
    idle_projs = sorted((p for p in proj_buckets.values() if not is_act(p)), key=lambda p: (-p["staged_count"], -p["in_work_handoff_count"], -p["running_count"], -p["pinned_count"], -p["total_steps"]))
    top_projects = [_pack_top_project(pb, p_idx, tot_win_steps, groups, l24_slots=l24_slots, has_l24=has_l24, slot_idx=slot_idx, relay_signals=relay_signals, brain_dir=brain_dir) for p_idx, pb in enumerate(active_projs[:10])]
    other_projects = _build_other_projects_rollup(active_projs[10:], tot_win_steps, groups, slot_idx=slot_idx, relay_signals=relay_signals, brain_dir=brain_dir) if len(active_projs) > 10 else None
    for ip in idle_projs: _pack_idle_project(ip, relay_signals, brain_dir=brain_dir)
    proj_groups = [*top_projects, *([other_projects] if other_projects else []), *idle_projs]
    proj_summaries = [p.get("git_summary") for p in proj_groups]
    seen_cids, latest_cid, latest_ts = set(), "", -1.0
    for pg in proj_groups:
        for s in pg.get("sessions") or []:
            if scid := str(s.get("conversation_id") or ""):
                seen_cids.add(scid)
                if (ts := float(s.get("last_updated_ts") or 0.0)) > latest_ts: latest_ts, latest_cid = ts, scid
    return {
        "resolution": res_lbl, "step_hours": step_h, "groups": groups,
        "velocity_series": {"dates": labels, "step_hours": step_h, "values": vel_steps, "token_values": vel_toks, "cost_values": vel_cost, "resolution": res_lbl},
        "model_series": {"keys": list(m_keys), "dates": labels, "step_hours": step_h, "layers": mod_layers, "token_layers": mod_tok_layers, "cost_layers": mod_cost_layers, "resolution": res_lbl},
        "subagent_series": {"keys": sub_keys, "dates": labels, "step_hours": step_h, "layers": sub_layers, "token_layers": sub_tok_layers, "cost_layers": sub_cost_layers, "resolution": res_lbl},
        "workspace_series": {"keys": ws_keys, "dates": labels, "step_hours": step_h, "layers": ws_layers, "resolution": res_lbl},
        "project_hierarchy": {
            "dates": labels, "step_hours": step_h, "resolution": res_lbl, "active_projects_count": len(active_projs), "idle_projects_count": len(idle_projs),
            "total_sessions_count": len(seen_cids), "latest_session_id": latest_cid, "top_projects": top_projects, "other_projects": other_projects, "idle_projects": idle_projs,
            "git_rollup": _compute_hierarchy_git_rollup(projects_map, proj_buckets, proj_summaries, bg_dir),
        },
    }
