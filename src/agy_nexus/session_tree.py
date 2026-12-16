#!/usr/bin/env python3
"""
agy_nexus.session_tree — Project -> Chat -> Session ID Hierarchy, Parallel Context Slots & 76-Column ASCII Tree Renderer.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from agy_nexus import __version__
import agy_nexus.config as cfg
from agy_nexus.config import AGY_GITLAB_DIR, AGY_PROJECTS_DIR, SESSION_STATE
from agy_nexus.handoff_queue import list_handoff_tickets, reconcile_completed_tickets, slugify_token
from agy_nexus.hygiene import TTL_SECONDS
from agy_nexus.media_discovery import format_relative_age, parse_iso_epoch
from agy_nexus import project_groups
from agy_nexus.pulse_sync import read_pulse_version_notice
from agy_nexus.retirement import is_session_retired
from agy_nexus.run_advisor_scope import collect_superseded_ids, is_ticket_retired_or_superseded
from .sessions import _list_saved_sessions_internal, _load_projects_map, load_active_job_cids, normalize_session_run_state
from agy_nexus.stats_series import _is_raw_slug_or_path, friendly_project_title, resolve_canonical_project
from agy_nexus.telemetry_scanner import normalize_workspace_name


_format_relative_age = format_relative_age
_FILTER_NOISE_WORDS = frozenset({"the", "and", "for", "with", "from", "chat", "session", "project"})


def read_backup_321_manifest(bg_dir: Path | None = None) -> dict[str, Any]:
    """Read 3-2-1 Git backup manifest from ~/.local/share/ag-bridge-mcp/backups or AGY_BG_DIR."""
    eff_bg = bg_dir or cfg.AGY_BG_DIR
    candidates = [
        Path(os.getenv("AGY_BACKUP_DIR", str(Path.home() / ".local/share/ag-bridge-mcp/backups"))).expanduser() / "backup_manifest.json",
        eff_bg / "backup_manifest.json",
    ]
    for cand in candidates:
        try:
            if cand.is_file():
                data = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    head_sha = str(data.get("head_sha") or "")
                    shas_match = bool(data.get("shas_match", True))
                    size_b = int(data.get("bundle_size_bytes") or 0)
                    ts_utc = str(data.get("timestamp_utc") or "")
                    return {
                        "ok": bool(data.get("ok", True)), "short_sha": head_sha[:7] if head_sha else "unknown",
                        "head_sha": head_sha, "origin_sha": str(data.get("origin_sha") or ""), "gitlab_sha": str(data.get("gitlab_sha") or ""),
                        "shas_match": shas_match, "bundle_size_bytes": size_b, "bundle_size_kb": round(size_b / 1024.0, 1) if size_b else 0.0,
                        "timestamp_utc": ts_utc, "age": _format_relative_age(ts_utc),
                        "status_label": "SYNCED ✓" if shas_match and head_sha else "DRIFT !",
                    }
        except Exception:
            continue
    return {
        "ok": False, "short_sha": "none", "head_sha": "", "origin_sha": "", "gitlab_sha": "",
        "shas_match": False, "bundle_size_bytes": 0, "bundle_size_kb": 0.0, "timestamp_utc": "", "age": "never", "status_label": "UNVERIFIED",
    }


def get_routing_telemetry() -> dict[str, Any]:
    """Return parallel context slot counts, routing counters, and Deadbolt TTL telemetry."""
    cfg.prune_stale_context_slots()
    now = time.time()
    with cfg._STATE_LOCK:
        unlocked_at = float(SESSION_STATE.get("unlocked_at") or 0.0)
        ttl_rem = max(0, int(TTL_SECONDS - (now - unlocked_at))) if unlocked_at > 0 else 0
        raw_contexts = SESSION_STATE.get("active_contexts") or {}
        slots_list = sorted(
            (dict(v) for v in raw_contexts.values() if isinstance(v, dict) and v.get("conversation_id")),
            key=lambda x: float(x.get("last_used_at") or 0.0),
            reverse=True,
        )
    compact_slots = [
        {
            "conversation_id": str(s.get("conversation_id") or ""),
            "title": str(s.get("title") or ""),
            "project_id": str(s.get("project_id") or ""),
            "project_name": str(s.get("project_name") or ""),
            "workspace": str(s.get("workspace") or ""),
            "mode": str(s.get("mode") or ""),
            "last_tool": str(s.get("last_tool") or ""),
            "last_used_at": s.get("last_used_at", 0.0),
        }
        for s in slots_list[:8]
    ]
    return {
        "active_slots": len(slots_list),
        "pinned_calls": int(SESSION_STATE.get("pinned_calls") or 0),
        "auto_resolved_calls": int(SESSION_STATE.get("auto_resolved_calls") or 0),
        "selected_session": str(SESSION_STATE.get("selected_session") or ""),
        "selected_workspace": str(SESSION_STATE.get("selected_workspace") or ""),
        "ttl_remaining_seconds": ttl_rem,
        "ttl_remaining_min": round(ttl_rem / 60.0, 1),
        "slots": compact_slots,
    }


def _resolve_handoff_project(t: dict[str, Any], grouped: dict[str, dict[str, Any]], projects_map: dict[str, dict[str, Any]]) -> tuple[str, str, str, str]:
    """Resolve canonical (eff_pid, t_pname, t_ws, t_slug) for a handoff ticket."""
    t_pid, t_ws, t_slug = str(t.get("project_id") or "").strip(), str(t.get("workspace_path") or "").rstrip("/"), str(t.get("repo_slug") or "").strip()
    raw_pname = str(t.get("project_name") or "").strip()
    matched_pid = t_pid if t_pid in grouped else ""
    if not matched_pid:
        for cand_pid, pg in grouped.items():
            ws_list = pg.get("workspaces") or []
            if (t_ws and t_ws in ws_list) or cand_pid == f"ws:{t_slug}" or slugify_token(str(pg.get("project_name") or "")) == t_slug:
                matched_pid = cand_pid; break
            if t_slug and any(slugify_token(Path(w).name) == t_slug for w in ws_list if w):
                matched_pid = cand_pid; break
    if not matched_pid and (t_ws or t_slug or t_pid):
        c_pid, _, _ = resolve_canonical_project({"project_id": t_pid or (f"ws:{t_slug}" if t_slug else ""), "workspace": t_ws}, projects_map)
        if c_pid in projects_map:
            matched_pid = c_pid
        elif t_ws or t_slug:
            for cand_id, p_info in projects_map.items():
                p_paths = p_info.get("workspace_paths") or []
                if (t_ws and t_ws in p_paths) or any(slugify_token(Path(w).name) == t_slug for w in p_paths if w):
                    matched_pid = cand_id; break
    eff_pid = matched_pid or t_pid or f"ws:{t_slug or 'general'}"
    reg_name = str((projects_map.get(eff_pid) or {}).get("name") or "").strip()
    if reg_name and not _is_raw_slug_or_path(reg_name, t_slug, t_ws, eff_pid, eff_pid.removeprefix("ws:")):
        t_pname = reg_name
    elif raw_pname and not _is_raw_slug_or_path(raw_pname, t_slug, t_ws, t_pid, eff_pid, eff_pid.removeprefix("ws:")):
        t_pname = raw_pname
    else:
        cand_raw = (Path(raw_pname).name if raw_pname.startswith("/") else raw_pname) or t_slug or (Path(t_ws).name if t_ws else "") or (t_pid[3:] if t_pid.startswith("ws:") else "")
        t_pname = friendly_project_title(cand_raw) if cand_raw else "Workspace"
    return eff_pid, t_pname, t_ws, t_slug


def _matches_project_filter(
    pf_clean: str, *, pid: str, pname: str, wpaths: list[str], title: str = "", slug: str = "",
    project_overrides: dict[str, dict[str, Any]] | None = None,
) -> bool:
    """Match lowercase project_filter via direct substring or all-token search across project/session metadata."""
    if not pf_clean:
        return True
    canon = (project_overrides.get(str(pid or "").strip()) or {}) if project_overrides is not None else project_groups.get_project_override(pid)
    parts = [pname, pid, title, slug, str(canon.get("slug") or ""), str(canon.get("name") or "")]
    parts.extend(str(a) for a in (canon.get("aliases") or ()))
    for p in wpaths:
        if p:
            ps = str(p).rstrip("/")
            parts.extend((ps, Path(ps).name))
    lowered = [x.lower() for x in parts if x]
    if any(pf_clean in f for f in lowered):
        return True
    raw_tokens = re.findall(r"[a-z0-9_.-]{2,}", pf_clean)
    tokens = [t for t in raw_tokens if t not in _FILTER_NOISE_WORDS] or raw_tokens
    if not tokens:
        return False
    haystack = " ".join(lowered)
    return all(tok in haystack for tok in tokens)


def _attach_handoffs_to_groups(
    grouped: dict[str, dict[str, Any]],
    projects_map: dict[str, dict[str, Any]],
    eff_bg: Path,
    active_only: bool,
    pf_clean: str,
    eff_brain: Path | None = None,
    project_overrides: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Attach STAGED, IN_WORK, and recent SUPERSEDED handoffs onto matching project groups (creating groups for new repos)."""
    brain_dir_eff = eff_brain if eff_brain is not None else cfg.AGY_BRAIN_DIR
    if eff_brain is not None:
        try:
            reconcile_completed_tickets(eff_bg, brain_dir=brain_dir_eff)
        except Exception:
            pass
    if pf_clean and project_overrides is None:
        project_overrides = project_groups.load_project_groups().get("project_overrides") or {}
    inbox = list_handoff_tickets(eff_bg, include_superseded=True, auto_reconcile=(eff_brain is None), limit=200)
    tickets = list(inbox.get("tickets") or [])
    sup_ids = collect_superseded_ids(tickets)
    for t in tickets:
        st = str(t.get("status") or "STAGED").upper()
        if st not in ("STAGED", "IN_WORK", "SUPERSEDED", "COMPLETED"):
            continue
        if st in ("STAGED", "IN_WORK") and is_ticket_retired_or_superseded(t, brain_dir=brain_dir_eff, superseded_ids=sup_ids):
            is_sup = bool(str(t.get("superseded_by") or "").strip()) or (str(t.get("handoff_id") or "") in sup_ids)
            st = "SUPERSEDED" if is_sup else "COMPLETED"
        if active_only and st not in ("STAGED", "IN_WORK"):
            continue
        eff_pid, t_pname, t_ws, t_slug = _resolve_handoff_project(t, grouped, projects_map)
        p_wpaths = [*((projects_map.get(eff_pid) or {}).get("workspace_paths") or ()), t_ws]
        if pf_clean and not _matches_project_filter(pf_clean, pid=eff_pid, pname=t_pname, wpaths=p_wpaths, title=str(t.get("title") or ""), slug=t_slug, project_overrides=project_overrides):
            continue

        pg = grouped.setdefault(
            eff_pid,
            {
                "project_id": eff_pid, "project_name": t_pname,
                "workspaces": list(projects_map.get(eff_pid, {}).get("workspace_paths") or ([t_ws] if t_ws else [])),
                "shared_repo": False, "running_count": 0, "pinned_count": 0,
                "staged_count": 0, "in_work_handoff_count": 0, "completed_count": 0, "superseded_count": 0,
                "staged_handoffs": [], "sessions": [],
            },
        )
        if st == "STAGED":
            pg["staged_count"] = int(pg.get("staged_count") or 0) + 1
        elif st == "IN_WORK":
            pg["in_work_handoff_count"] = int(pg.get("in_work_handoff_count") or 0) + 1
        elif st == "COMPLETED":
            pg["completed_count"] = int(pg.get("completed_count") or 0) + 1
        else:
            pg["superseded_count"] = int(pg.get("superseded_count") or 0) + 1

        if st in ("COMPLETED", "SUPERSEDED"):
            closed_attached = sum(
                1 for h in pg.get("staged_handoffs", [])
                if h.get("status") in ("COMPLETED", "SUPERSEDED")
            )
            if closed_attached >= 4:
                continue
        pg.setdefault("staged_handoffs", []).append({
            "handoff_id": str(t.get("handoff_id") or ""), "sequence": int(t.get("sequence") or 0),
            "repo_slug": t_slug, "title": str(t.get("title") or "Gemini Research Handoff"),
            "wave_label": str(t.get("wave_label") or ""),
            "status": st, "status_label": st if st != str(t.get("status") or "").upper() else str(t.get("status_label") or st), "is_unclaimed": bool(st == "STAGED"),
            "workspace_path": t_ws, "target_conversation_id": str(t.get("target_conversation_id") or ""),
            "claimed_by_conversation_id": str(t.get("claimed_by_conversation_id") or ""),
            "rollover_from": str(t.get("rollover_from") or ""),
            "execution_mode": str(t.get("execution_mode") or "plan"), "handoff_mode": str(t.get("handoff_mode") or "intent"),
            "chars_written": int(t.get("chars_written") or 0), "superseded_by": str(t.get("superseded_by") or ""),
            "relative_age": str(t.get("relative_age") or ""), "updated_at": str(t.get("updated_at") or ""),
            "updated_ts": parse_iso_epoch(str(t.get("updated_at") or t.get("created_at") or "")),
        })


def _sort_and_index_tree_groups(grouped: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort sessions inside every project and project groups strictly by most recent activity descending."""
    projects_list = list(grouped.values())
    for pg in projects_list:
        pg["sessions"].sort(
            key=lambda s: (
                -float(s.get("last_updated_ts") or 0.0),
                not bool(s.get("is_running")),
                int(s.get("index") or 999),
            )
        )
        sess_max = max((float(s.get("last_updated_ts") or 0.0) for s in pg["sessions"]), default=0.0)
        active_handoff_ts = max(
            (float(h.get("updated_ts") or 0.0) for h in pg.get("staged_handoffs") or [] if h.get("status") in ("STAGED", "IN_WORK")),
            default=0.0,
        )
        pg["_closed_handoff_ts"] = max(
            (float(h.get("updated_ts") or 0.0) for h in pg.get("staged_handoffs") or [] if h.get("status") not in ("STAGED", "IN_WORK")),
            default=0.0,
        )
        pg["last_updated_ts"] = max(sess_max, active_handoff_ts)

    projects_list.sort(
        key=lambda p: (
            -float(p.get("last_updated_ts") or 0.0),
            -(int(p.get("staged_count") or 0) + int(p.get("in_work_handoff_count") or 0)),
            -int(p.get("running_count") or 0),
            -float(p.get("_closed_handoff_ts") or 0.0),
            str(p.get("project_name") or "").lower(),
        )
    )
    for idx_p, pg in enumerate(projects_list, 1):
        pg.pop("_closed_handoff_ts", None)
        pg["project_index"] = idx_p
    return projects_list


def _normalize_tree_sessions(sessions: list[dict[str, Any]], eff_bg: Path, eff_brain: Path) -> None:
    """Normalize session status and is_running in-place using active jobs, retirement, and activity age."""
    active_job_cids = load_active_job_cids(eff_bg)
    for s in sessions:
        cid = str(s.get("conversation_id") or "").strip()
        last_iso = str(s.get("last_updated") or "")
        last_ts = float(s.get("last_updated_ts") or 0.0) or parse_iso_epoch(last_iso)
        retired = bool(s.get("is_retired")) or (bool(cid) and is_session_retired(cid, eff_brain))
        st, is_running = normalize_session_run_state(
            str(s.get("status") or "IDLE"),
            is_retired=retired,
            last_ts=last_ts,
            has_active_job=(cid in active_job_cids),
        )
        s["status"], s["is_running"], s["is_retired"], s["last_updated_ts"] = st, is_running, retired, last_ts


def build_project_session_tree(
    active_only: bool = False, project_filter: str = "", limit: int = 25,
    bg_dir: Path | None = None, brain_dir: Path | None = None, include_details: bool = True,
) -> dict[str, Any]:
    """Build grouped Project -> Chat -> Session ID (+ Staged Handoff) hierarchy with 76-col ASCII tree."""
    eff_bg = bg_dir or cfg.AGY_BG_DIR
    eff_brain = brain_dir or cfg.AGY_BRAIN_DIR
    sessions = _list_saved_sessions_internal(
        limit=max(10, min(limit, 200)), status_filter="ALL", include_subagents=False, include_details=include_details,
    )
    _normalize_tree_sessions(sessions, eff_bg, eff_brain)
    projects_map = _load_projects_map()
    active_contexts = SESSION_STATE.get("active_contexts") or {}
    sel_conv = str(SESSION_STATE.get("selected_session") or "")

    ws_session_counts: dict[str, int] = {}
    ws_running_convs: dict[str, list[str]] = {}
    for s in sessions:
        wpath, cid = str(s.get("workspace_path") or "").rstrip("/"), str(s.get("conversation_id") or "")
        if wpath:
            ws_session_counts[wpath] = ws_session_counts.get(wpath, 0) + 1
            if bool(s.get("is_running")):
                ws_running_convs.setdefault(wpath, []).append(cid)

    pf_clean = (project_filter or "").strip().lower()
    project_overrides = (project_groups.load_project_groups().get("project_overrides") or {}) if pf_clean else None
    grouped: dict[str, dict[str, Any]] = {}
    for s in sessions:
        cid, title = str(s.get("conversation_id") or ""), str(s.get("title") or "Untitled Conversation")
        raw_pid, raw_ws = str(s.get("project_id") or "").strip(), str(s.get("workspace_path") or "").rstrip("/")
        c_pid, c_pname, c_ws = resolve_canonical_project({"project_id": raw_pid, "workspace": raw_ws}, projects_map)
        pid = c_pid
        wpath = (raw_ws or c_ws or str(AGY_PROJECTS_DIR if AGY_PROJECTS_DIR.is_dir() else AGY_GITLAB_DIR)).rstrip("/")
        norm_repo = normalize_workspace_name(wpath) if wpath else "unassigned"
        s_pname = str(s.get("project_name") or "").strip()
        pname = s_pname if (s_pname and not _is_raw_slug_or_path(s_pname, raw_pid, pid, wpath, norm_repo, pid.removeprefix("ws:"))) else c_pname
        st = str(s.get("status") or "IDLE")
        is_running = bool(s.get("is_running"))
        is_retired = bool(s.get("is_retired"))
        is_pinned = (cid in active_contexts) or (cid == sel_conv)
        if active_only and not (is_running or is_pinned):
            continue
        p_wpaths = [*((projects_map.get(pid) or {}).get("workspace_paths") or ()), wpath]
        if pf_clean and not _matches_project_filter(pf_clean, pid=pid, pname=pname, wpaths=p_wpaths, title=title, project_overrides=project_overrides):
            continue

        other_writers = [rc for rc in ws_running_convs.get(wpath, []) if rc != cid]
        slot_info = active_contexts.get(cid, {}) if isinstance(active_contexts, dict) else {}
        mode = "WORKTREE" if "/worktrees/" in wpath else ("MAIN WRITER" if is_running else ("SHARED (READ-ONLY)" if other_writers else (str(slot_info.get("mode") or "PINNED") if is_pinned else "MAIN TREE")))
        status_badge = "[● RUNNING]" if is_running else ("[◉ PINNED · IDLE]" if is_pinned else f"[○ {st}]")

        p_group = grouped.setdefault(pid, {
            "project_id": pid, "project_name": pname,
            "workspaces": list(projects_map.get(pid, {}).get("workspace_paths") or ([wpath] if wpath else [])),
            "shared_repo": False, "running_count": 0, "pinned_count": 0,
            "staged_count": 0, "in_work_handoff_count": 0, "completed_count": 0, "superseded_count": 0,
            "staged_handoffs": [], "sessions": [],
        })
        if wpath and wpath not in p_group["workspaces"]:
            p_group["workspaces"].append(wpath)
        if ws_session_counts.get(wpath, 0) >= 2:
            p_group["shared_repo"] = True
        p_group["running_count"] += int(is_running)
        p_group["pinned_count"] += int(is_pinned)
        last_iso = str(s.get("last_updated") or "")
        last_ts = float(s.get("last_updated_ts") or 0.0) or parse_iso_epoch(last_iso)
        sess_entry: dict[str, Any] = {
            "index": str(s.get("index") or ""), "conversation_id": cid, "title": title, "project_id": pid, "project_name": pname,
            "workspace_path": wpath, "workspace_short": Path(wpath).name if wpath else "unassigned",
            "status": st, "is_running": is_running, "is_retired": is_retired, "is_pinned": is_pinned, "status_badge": status_badge, "mode": mode,
            "shared_repo": ws_session_counts.get(wpath, 0) >= 2, "step_count": int(s.get("step_count") or 0),
            "last_updated": last_iso, "last_updated_ts": last_ts, "relative_age": _format_relative_age(last_iso, ts=last_ts),
        }
        if include_details:
            sess_entry["task_preview"] = str(s.get("task_preview") or "")
        p_group["sessions"].append(sess_entry)

    _attach_handoffs_to_groups(grouped, projects_map, eff_bg, active_only, pf_clean, eff_brain=brain_dir, project_overrides=project_overrides)
    projects_list = _sort_and_index_tree_groups(grouped)

    routing = get_routing_telemetry()
    backup_info = read_backup_321_manifest(eff_bg)
    try:
        pulse_notice = read_pulse_version_notice(eff_bg)
    except Exception:
        pulse_notice = {}
    ascii_tree = render_ascii_session_tree(projects_list, routing, backup_info, pulse_notice=pulse_notice)
    return {
        "projects_count": len(projects_list),
        "sessions_count": sum(len(p["sessions"]) for p in projects_list),
        "staged_handoffs_count": sum(int(p.get("staged_count") or 0) for p in projects_list),
        "in_work_handoffs_count": sum(int(p.get("in_work_handoff_count") or 0) for p in projects_list),
        "completed_handoffs_count": sum(int(p.get("completed_count") or 0) for p in projects_list),
        "active_only": active_only, "project_filter": project_filter,
        "projects": projects_list, "routing_telemetry": routing, "backup_321": backup_info,
        "pulse_notice": pulse_notice, "ascii_tree": ascii_tree,
    }


def render_ascii_session_tree(
    projects_list: list[dict[str, Any]],
    routing: dict[str, Any],
    backup_info: dict[str, Any],
    *,
    pulse_notice: dict[str, Any] | None = None,
) -> str:
    """Render a copy-ready 76-column ASCII Project -> Chat -> Session ID (+ Handoff) tree without UUID truncation."""
    w_box = 76
    top_border, mid_border, bot_border = "╔" + ("═" * (w_box - 2)) + "╗", "╠" + ("═" * (w_box - 2)) + "╣", "╚" + ("═" * (w_box - 2)) + "╝"

    def _box_line(txt: str) -> str:
        clipped = txt if len(txt) <= w_box - 4 else (txt[: w_box - 5].rstrip() + "…")
        return f"║ {clipped:<{w_box - 4}} ║"

    ttl_m, slots_n = routing.get("ttl_remaining_min", 0.0), routing.get("active_slots", 0)
    tot_stg = sum(int(p.get("staged_count") or 0) for p in projects_list)
    tot_inw = sum(int(p.get("in_work_handoff_count") or 0) for p in projects_list)
    lines = [
        top_border,
        _box_line(f"AGY-NEXUS v{__version__} // PROJECT -> CHAT -> SESSION ID HIERARCHY (COPY-READY)"),
    ]
    if isinstance(pulse_notice, dict):
        if pulse_notice.get("update_available") and pulse_notice.get("latest_version"):
            lines.append(_box_line(f"[Pulse] Update available: {pulse_notice['latest_version']} (installed {pulse_notice.get('current_version') or ''}) · {pulse_notice.get('changelog_url') or 'https://pulse.oaworkbench.org'}"))
        if pulse_notice.get("pricing_drift_detected") and int(pulse_notice.get("drifted_count") or 0) > 0:
            lines.append(_box_line(f"[Pulse] Pricing drift: {int(pulse_notice.get('drifted_count') or 0)} model(s) diverge from Pulse catalog -> Studio Settings"))
    lines.extend([
        mid_border,
        _box_line(f"SLOTS: {slots_n} | STAGED: {tot_stg} | IN-WORK: {tot_inw} | PINNED: {routing.get('pinned_calls', 0)} | TTL: {ttl_m}m"),
        _box_line(f"3-2-1 BACKUP: {backup_info.get('short_sha', 'none')} ({backup_info.get('status_label', 'UNVERIFIED')} · {backup_info.get('bundle_size_kb', 0)} KB · {backup_info.get('age', '')})"),
        bot_border,
    ])
    if not projects_list:
        lines.append("  (No matching sessions found for current filter)")
        return "\n".join(lines)

    for pg in projects_list:
        shared_tag = " [SHARED REPO]" if pg.get("shared_repo") else ""
        stg_tag = f" [◈ {pg['staged_count']} STAGED]" if pg.get("staged_count") else ""
        inw_tag = f" [▶ {pg['in_work_handoff_count']} IN-WORK]" if pg.get("in_work_handoff_count") else ""
        ws_joined = ", ".join(pg.get("workspaces") or [])
        lines.extend(["", f"[PROJECT {pg.get('project_index', 1)}] {pg.get('project_name', 'Workspace')}{shared_tag}{stg_tag}{inw_tag}", f"  project_id : {pg.get('project_id', '')}"])
        if ws_joined:
            lines.append(f"  workspaces : {ws_joined}")
        handoffs = pg.get("staged_handoffs") or []
        sess_arr = pg.get("sessions") or []
        older_comp = max(0, int(pg.get("completed_count") or 0) - sum(1 for h in handoffs if h.get("status") == "COMPLETED"))
        for h_i, h in enumerate(handoffs):
            is_last_h = (h_i == len(handoffs) - 1) and not sess_arr and older_comp <= 0
            branch, pipe = ("└─", "   ") if is_last_h else ("├─", "│  ")
            hst = h.get("status", "STAGED")
            if hst == "STAGED":
                st_str = "[◈ STAGED · UNCLAIMED]"
            elif hst == "IN_WORK":
                st_str = "[▶ IN-WORK]"
            elif hst == "COMPLETED":
                st_str = "[✓ COMPLETED]"
            else:
                st_str = f"[⊘ SUPERSEDED -> {h.get('superseded_by') or 'newer'}]"
            owner = h.get("claimed_by_conversation_id") or h.get("target_conversation_id") or "(unclaimed · new chat)"
            w_tag = f"[{h['wave_label']}] " if h.get("wave_label") else ""
            lines.append(f"  {branch} [HANDOFF {h.get('handoff_id', '?')}] {w_tag}{h.get('title', 'Handoff')}")
            lines.append(f"  {pipe} pass_off   : {st_str} · {h.get('execution_mode', 'plan')}/{h.get('handoff_mode', 'intent')} · {h.get('relative_age', '')}")
            lines.append(f"  {pipe} session_id : {owner}")
        if older_comp > 0:
            is_last_older = not sess_arr
            branch = "└─" if is_last_older else "├─"
            lines.append(f"  {branch} (+{older_comp} older completed)")
        for s_i, s in enumerate(sess_arr):
            is_last = s_i == len(sess_arr) - 1
            branch, pipe = ("└─", "   ") if is_last else ("├─", "│  ")
            lines.append(f"  {branch} [#{s.get('index', '?')}] {s.get('title', 'Untitled')}")
            lines.append(f"  {pipe} session_id : {s.get('conversation_id', '')}")
            lines.append(f"  {pipe} workspace  : {s.get('workspace_path', '')}")
            lines.append(f"  {pipe} status     : {s.get('status_badge', '[○ IDLE]')} · {s.get('mode', 'MAIN TREE')} · {int(s.get('step_count') or 0):,} steps · {s.get('relative_age', '')}")
    return "\n".join(lines)
