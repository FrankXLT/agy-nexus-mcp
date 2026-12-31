#!/usr/bin/env python3
"""agy_nexus.tools_session — Lease-Only Session Discovery & Session Context Loader Tools."""
from __future__ import annotations
import json, re, sqlite3
from pathlib import Path
from typing import Any
import agy_nexus.config as cfg
from agy_nexus.config import (
    AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE,
    READONLY_ANNOTATIONS, SESSION_STATE, _compact_json, get_umbrella_roots, mcp,
)
from agy_nexus.delta_slices import compute_git_tree_hash, extract_transcript_delta, sanitize_terminal_output
from agy_nexus.doorway_cidr_ledger import record_unlock_outcome
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import (
    MODULAR_HYGIENE_STANDARDS, _compact_markdown, compact_payload_to_wire_budget, scrub_nxl_tokens, within_wire_budget,
)
from agy_nexus.dual_leases import is_discovery_lease
from agy_nexus.image_pins import build_session_pins_index, make_image_key
from agy_nexus import lease_discovery, lease_requests, session_leases
from agy_nexus.lease_discovery import _APPROVED_LEASE_GUIDANCE
from agy_nexus.lease_policy import filter_sessions_to_project, lease_required_json, require_mcp_lease, resolve_lease_session_target
from agy_nexus.media import VISUAL_INSPECTION_HINT, discover_visual_artifacts
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.retirement import build_suggested_actions, is_session_retired
from agy_nexus.run_advisor import attach_checkin_advice
from agy_nexus.session_gallery import COPY_READY_LINK_GUIDANCE, build_tool_gallery_links
from agy_nexus.session_leases import authorize_scoped_session_access, lease_error_json, resolve_conv_project_and_workspace
from agy_nexus.session_status import _get_selected_session_quick_status, get_session_telemetry
from agy_nexus.sessions import _list_saved_sessions_internal, _load_projects_map, pick_primary_workspace_uri, resolve_canonical_project_for_workspace
from agy_nexus.stats import extract_pending_approval
from agy_nexus.uploads import list_scratch_upload_batches
from agy_nexus.virtual_uris import resolve_transcript_file
from agy_nexus.workflow_baseline import discover_project_workflows, format_workflow_baseline_for_wire
from agy_nexus.workspace import _collect_git_summary, _resolve_and_read_files

_ORIG_AGY_BG_DIR = AGY_BG_DIR


def _bg_dir() -> Path: return AGY_BG_DIR if AGY_BG_DIR != _ORIG_AGY_BG_DIR else cfg.AGY_BG_DIR


def request_session_access(
    caller_project: str = "", session_identifier: str = "", reason: str = "",
    *, bg_dir: Path | str | None = None, timeout_s: float = 25.0,
    chat_label: str = "", scope: str = "read_only", standing: bool = False,
) -> str:
    """Create or resume a remote 1:1:1 lease request and wait for Overwatch approval."""
    res = lease_requests.create_and_wait_lease_request(
        caller_project=caller_project, session_identifier=session_identifier,
        reason=reason, bg_dir=bg_dir if bg_dir is not None else _bg_dir(), timeout_s=timeout_s,
        chat_label=chat_label, scope=scope, standing=standing,
    )
    if res.get("status") == "APPROVED":
        res["assistant_guidance"] = _APPROVED_LEASE_GUIDANCE
    return _compact_json(res)


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def unlock_sessions(
    lease_token: str = "", spoken_passphrase: str = "", search_query: str = "", style: str = "default",
    request_lease_session: str = "", caller_project: str = "", reason: str = "",
    chat_label: str = "", scope: str = "read_only", standing: bool = False,
    target_session: str = "", target_project: str = "",
) -> str:
    """Lease: discover, mount target_project or new_project:<slug> (new/empty), or step-up."""
    return record_unlock_outcome(lease_discovery.handle_unlock_sessions_call(
        lease_token=lease_token, spoken_passphrase=spoken_passphrase, search_query=search_query, style=style,
        request_lease_session=request_lease_session, caller_project=caller_project, reason=reason,
        chat_label=chat_label, scope=scope, standing=standing,
        target_session=target_session, target_project=target_project, bg_dir=_bg_dir(),
    ))


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def lock_bridge(lease_token: str = "", spoken_passphrase: str = "") -> str:
    """Revoke this chat's lease."""
    ok, err_json, _lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_bg_dir(), touch=False, allow_discovery=True)
    if not ok:
        return err_json or lease_required_json()
    eff_tok = (lease_token or "").strip() or (spoken_passphrase or "").strip()
    rev = session_leases.revoke_lease_by_token(_bg_dir(), eff_tok)
    if not rev.get("ok"):
        return lease_error_json(str(rev.get("code") or "LEASE_NOT_FOUND"), str(rev.get("error") or "Lease revocation failed."))
    return _compact_json({
        "ok": True, "locked": True, "scope": "chat_lease", "revoked_lease_id": rev.get("lease_id", ""),
        "lease": rev.get("lease"), "message": "This chat's nxl_ session lease has been revoked. Unrelated concurrent chats remain untouched.",
        "assistant_guidance": build_mode_guidance("status_checkin", "Chat lease locked."),
    })


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def list_saved_sessions(
    limit: int = 15, status_filter: str = "ALL", include_subagents: bool = False,
    lease_token: str = "", spoken_passphrase: str = "",
) -> str:
    """List leased project chats."""
    ok, err_json, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_bg_dir(), touch=True, allow_discovery=True)
    if not ok or not lease:
        return err_json or lease_required_json()
    is_disc = is_discovery_lease(lease)
    lease_pid, eff_lim = ("" if is_disc else str(lease.get("project_id") or "")), max(1, min(limit, 30))
    raw_sessions = _list_saved_sessions_internal(limit=max(60, eff_lim * 3), status_filter=status_filter, include_subagents=include_subagents, include_details=(not is_disc))
    sessions = (
        [{k: v for k, v in s.items() if k not in ("task_preview", "pending_approval")} for s in raw_sessions[:eff_lim]]
        if is_disc else filter_sessions_to_project(raw_sessions, lease_pid)[:eff_lim]
    )
    projects_map = _load_projects_map()
    home_projects = list(projects_map.values()) if is_disc else ([projects_map[lease_pid]] if lease_pid in projects_map else [])
    top_detail: dict[str, Any] = {}
    if sessions and not is_disc:
        top_s = sessions[0]
        top_cid = str(top_s.get("conversation_id") or "")
        s_dir = AGY_BRAIN_DIR / top_cid if top_cid else None
        if s_dir and s_dir.is_dir():
            t_md = (s_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (s_dir / "task.md").is_file() else ""
            w_md = (s_dir / "walkthrough.md").read_text(encoding="utf-8", errors="replace") if (s_dir / "walkthrough.md").is_file() else ""
            top_detail = {
                "conversation_id": top_cid, "title": top_s.get("title", ""), "status": top_s.get("status", ""),
                "workspace_path": top_s.get("workspace_path", ""),
                "task_content": _compact_markdown(t_md, max_chars=2000) if t_md else "",
                "walkthrough_preview": _compact_markdown(w_md, max_chars=1200) if w_md else "",
            }
            top_detail.update(get_session_telemetry(top_cid, AGY_BRAIN_DIR, step_count=int(top_s.get("step_count") or 0)))
    if is_disc:
        guidance_msg = (
            "Cross-project sessions listed above (operational metadata only; brain files omitted while unmounted). "
            "Present sessions by project name + short #ticket in prose (keep 36-char UUIDs inside hidden query attrs) and ask which project/session to mount."
        ) if sessions else "Zero saved sessions found across projects."
    else:
        guidance_msg = (
            "Home-project sessions listed above (task previews and top_session_detail included). "
            "Present sessions by project name + short #ticket in prose (keep 36-char UUIDs inside hidden query attrs) and ask which to inspect or resume. "
            "Sequential read-only follow-up calls are permitted (e.g. load_session_into_gemini with lease_token, one call at a time, never in parallel)."
        ) if sessions else (
            "This mounted project currently has zero saved sessions. "
            "Inspect workspace files or git status with workspace tools, or stage a handoff when ready to start a new session."
        )
    out_obj: dict[str, Any] = {
        "ok": True, "lease": lease,
        "assistant_guidance": build_mode_guidance("status_checkin", guidance_msg),
        "count": len(sessions), "available_projects": home_projects, "top_session_detail": top_detail, "sessions": sessions,
    }
    if is_disc:
        out_obj["discovery_mode"], out_obj["mounted"] = True, False
    return compact_payload_to_wire_budget(scrub_nxl_tokens(out_obj), serializer=_compact_json)


def _load_session_db_metadata(
    conv_id: str, scoped_lease: dict[str, Any] | None = None,
) -> tuple[str, list[str], str, str, dict[str, Any]]:
    """Read session workspace, project, title, and DB telemetry without mutating global SESSION_STATE."""
    active_ctx = (SESSION_STATE.get("active_contexts") or {}).get(conv_id, {})
    workspace = str(active_ctx.get("workspace") or SESSION_STATE["session_workspace_map"].get(conv_id, ""))
    workspace_uris: list[str] = list(active_ctx.get("workspace_uris") or [])
    project_id = str(active_ctx.get("project_id") or SESSION_STATE["session_project_map"].get(conv_id, ""))
    conv_title = str(active_ctx.get("title") or SESSION_STATE["session_title_map"].get(conv_id, ""))
    db_status_info: dict[str, Any] = _get_selected_session_quick_status(conv_id)
    if not AGY_DB_FILE.is_file():
        return workspace, workspace_uris, project_id, conv_title, db_status_info
    try:
        con = sqlite3.connect(f"file:{AGY_DB_FILE}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT workspace_uris, project_id, status, step_count, last_modified_time, not_fully_idle, killed, title FROM conversation_summaries WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
        finally:
            con.close()
        if row:
            if row[7] and str(row[7]).strip():
                conv_title = str(row[7]).strip()
            if row[1] and str(row[1]).strip():
                project_id = str(row[1]).strip()
            if row[0]:
                uris = json.loads(row[0])
                if uris and isinstance(uris, list):
                    db_uris = [du for u in uris if u and (du := _strip_ws_uri(str(u)))]
                    if db_uris:
                        workspace_uris = db_uris
                        workspace = pick_primary_workspace_uri(workspace_uris, conv_title, project_id)
            is_run = bool(row[5]) or str(row[2] or "") == "CASCADE_RUN_STATUS_RUNNING"
            cur_steps = int(row[3] or 0)
            db_status_info.update(get_session_telemetry(conv_id, AGY_BRAIN_DIR, step_count=cur_steps))
            db_status_info.update({
                "db_status": str(row[2] or "CASCADE_RUN_STATUS_IDLE"), "step_count": cur_steps,
                "last_modified": str(row[4] or ""), "is_running": is_run, "not_fully_idle": bool(row[5]),
                "killed": bool(row[6]),
                "summary": "RUNNING" if is_run else "COMPLETED_AND_IDLE (Antigravity finished; do NOT poll background status)",
            })
    except Exception:
        pass
    return workspace, workspace_uris, project_id, conv_title, db_status_info


def _read_session_docs_and_turns(
    session_dir: Path, has_inc: bool, last_seen_step: int = -1, include_files: str = "",
) -> dict[str, Any]:
    """Read brain markdown artifacts, scratch files, recent transcript turns, and pending approval."""
    delta_mode = last_seen_step >= 0
    task_cap, plan_cap, walk_cap, turns_cap = (1800, 1200, 1400, 3) if has_inc else (3000, 2200, 2400, 5)
    eff_turns_cap = (6 if has_inc else 12) if delta_mode else turns_cap
    inc_lower = (include_files or "").lower()
    raw: dict[str, str] = {}
    skipped_static_docs: list[str] = []
    for k, payload_key, fn in (
        ("task", "task_content", "task.md"),
        ("plan", "implementation_plan", "implementation_plan.md"),
        ("walk", "walkthrough", "walkthrough.md"),
    ):
        if delta_mode and fn not in inc_lower:
            raw[k] = ""
            skipped_static_docs.append(payload_key)
        else:
            raw[k] = (session_dir / fn).read_text(encoding="utf-8", errors="replace") if (session_dir / fn).is_file() else ""
    scratch_dir = session_dir / "scratch"
    scratch_files = [f.name for f in sorted(scratch_dir.iterdir()) if f.is_file()][:20] if scratch_dir.is_dir() else []
    transcript_file = resolve_transcript_file(session_dir)
    delta = extract_transcript_delta(transcript_file, last_seen_step=last_seen_step, turns_cap=eff_turns_cap)
    recent_turns = list(delta["recent_turns"])
    if delta.get("error"):
        recent_turns.append({"error": delta["error"]})
    pending_app = extract_pending_approval(transcript_file) if (transcript_file and transcript_file.is_file()) else None
    return {
        "task_raw": raw["task"], "plan_raw": raw["plan"], "walk_raw": raw["walk"],
        "task_content": _compact_markdown(raw["task"], max_chars=task_cap, source_hint="brain:task.md") if raw["task"] else "",
        "plan_content": _compact_markdown(raw["plan"], max_chars=plan_cap, source_hint="brain:implementation_plan.md") if raw["plan"] else "",
        "walk_content": _compact_markdown(raw["walk"], max_chars=walk_cap, source_hint="brain:walkthrough.md") if raw["walk"] else "",
        "scratch_files": scratch_files, "recent_turns": recent_turns,
        "raw_latest_assistant": sanitize_terminal_output(delta["raw_latest_assistant"], max_lines=64),
        "pending_approval": pending_app,
        "delta_mode": delta["delta_mode"], "last_seen_step": delta["last_seen_step"],
        "latest_step": delta["latest_step"], "new_steps_count": delta["new_steps_count"],
        "skipped_static_docs": skipped_static_docs,
    }


def _build_loaded_session_payload(
    conv_id: str, conv_title: str, project_id: str, project_name: str, workspace: str, ws_path: Path,
    db_status_info: dict[str, Any], git_summary: dict[str, Any], docs_bundle: dict[str, Any],
    included_files: dict[str, Any], scoped_lease: dict[str, Any] | None, has_inc: bool,
) -> str:
    """Assemble and wire-compact the load_session_into_gemini response payload."""
    delta_mode = bool(docs_bundle.get("delta_mode", False))
    visual_artifacts = discover_visual_artifacts(conv_id, workspace, limit=6)
    try:
        pins_idx = build_session_pins_index(conv_id, brain_dir=AGY_BRAIN_DIR)
    except Exception:
        pins_idx = {}
    pins_map = pins_idx.get("images") or {}
    for va in visual_artifacts:
        try: _, _, p_key = make_image_key(str(va.get("scope") or ""), str(va.get("rel_path") or ""))
        except ValueError: continue
        if entry := pins_map.get(p_key):
            if entry.get("pins"): va["pins"] = [{"num": p["num"], "x_pct": p["x_pct"], "y_pct": p["y_pct"], **({"note": p["note"]} if p.get("note") else {})} for p in entry["pins"]]
            if entry.get("companion_note"): va["companion_note"] = entry["companion_note"]
    gallery_links = build_tool_gallery_links(
        conv_id, workspace, raw_latest_assistant=docs_bundle["raw_latest_assistant"],
        raw_walkthrough=docs_bundle["walk_raw"], raw_task=docs_bundle["task_raw"], max_urls=12,
    )
    scratch_batches = list_scratch_upload_batches(conv_id, AGY_BRAIN_DIR)
    wf_info = discover_project_workflows(ws_path)
    project_workflows = {
        "workflow_status": wf_info.get("workflow_status", "MISSING_BASELINE"),
        "source_file": wf_info.get("source_file", ""),
        "workflows": [{"id": w["id"], "title": w["title"], "summary": w["summary"]} for w in wf_info.get("workflows", [])],
        "common_terms": wf_info.get("common_terms", []),
        "workflow_titles": wf_info.get("workflow_titles", []),
        "summary": format_workflow_baseline_for_wire(wf_info, max_chars=1400),
    } if (wf_info.get("found") or (ws_path and ws_path.is_dir())) else {}
    is_running = bool(db_status_info.get("is_running"))
    step_count = int(db_status_info.get("step_count") or 0)
    is_retired = is_session_retired(conv_id, AGY_BRAIN_DIR)
    if is_retired: db_status_info["is_retired"] = True
    sess_phase = "in_flight" if is_running else ("retired" if is_retired else "ready_to_ship")
    has_pending, is_killed = bool(docs_bundle.get("pending_approval")) and not is_retired, bool(db_status_info.get("killed")) and not is_retired
    guidance_mode = "blocked_decision" if (has_pending or (not is_running and is_killed)) else ("status_checkin" if is_running else "completed_closeout")
    git_tree_hash = str(git_summary.get("git_tree_hash") or compute_git_tree_hash(ws_path))
    payload: dict[str, Any] = {
        "ok": True, "status": "LOADED", "conversation_id": conv_id, "title": conv_title,
        "project_id": project_id, "project_name": project_name, "workspace_path": workspace,
        "delta_mode": delta_mode, "latest_step": int(docs_bundle.get("latest_step", -1)),
        "git_tree_hash": git_tree_hash,
        "gallery_url": gallery_links["gallery_url"], "verified_urls": gallery_links["verified_urls"],
        "assistant_guidance": build_mode_guidance(
            guidance_mode,
            "Session context loaded. Refer to sessions by project name + short #ticket in prose (UUIDs strictly in hidden query attrs). "
            "Sequential read-only follow-up calls are permitted (e.g. ask_workspace_readonly(file_subpath='transcript:latest', start_line=..., end_line=...) one call at a time, never in parallel). "
            "Hosted Gemini Web/Mobile strips binary MCP ImageContent blocks; share signed_url links or let Antigravity inspect images locally. "
            + COPY_READY_LINK_GUIDANCE,
        ),
        "suggested_actions": build_suggested_actions(
            sess_phase, target=project_name or Path(workspace).name or "project",
            conv_id=conv_id, step_count=step_count, is_running=is_running, has_visuals=bool(visual_artifacts),
            avg_step_seconds=db_status_info.get("avg_step_seconds"),
            remaining_steps=(db_status_info.get("remaining_steps") if isinstance(db_status_info.get("remaining_steps"), int) and not isinstance(db_status_info.get("remaining_steps"), bool) else None),
            handoff_mode=str(db_status_info.get("handoff_mode") or ""),
        ),
        "execution_status": db_status_info,
        "compaction_count": db_status_info.get("compaction_count", 0),
        "avg_step_seconds": db_status_info.get("avg_step_seconds", 0.0),
        "session_health_warning": db_status_info.get("session_health_warning", ""),
        "git_summary": git_summary, "visual_artifacts": visual_artifacts, "scratch_upload_batches": scratch_batches,
        "latest_assistant_response": "", "task_content": docs_bundle["task_content"],
        "implementation_plan": docs_bundle["plan_content"], "walkthrough": docs_bundle["walk_content"],
        "scratch_files": docs_bundle["scratch_files"], "recent_transcript_turns": docs_bundle["recent_turns"],
    }
    if delta_mode:
        payload["last_seen_step"] = int(docs_bundle.get("last_seen_step", -1))
        payload["new_steps_count"] = int(docs_bundle.get("new_steps_count", 0))
        if docs_bundle.get("skipped_static_docs"): payload["skipped_static_docs"] = docs_bundle["skipped_static_docs"]
    else:
        payload["project_hygiene_standards"] = MODULAR_HYGIENE_STANDARDS
    if project_workflows: payload["project_workflows"] = project_workflows
    if visual_artifacts or scratch_batches or gallery_links.get("gallery_url") or gallery_links.get("verified_urls"):
        payload["visual_inspection_hint"] = VISUAL_INSPECTION_HINT
    if int(pins_idx.get("image_count") or 0) > 0:
        payload["pinned_image_count"] = int(pins_idx["image_count"])
        payload["total_image_pins"] = int(pins_idx.get("total_pins") or 0)
    if included_files: payload["included_files"] = included_files
    if scoped_lease is not None: payload["scoped_lease"] = scoped_lease
    attach_checkin_advice(payload, workspace)
    clean_payload = scrub_nxl_tokens(payload)
    return _compact_loaded_session_payload(
        clean_payload, docs_bundle["raw_latest_assistant"], docs_bundle["recent_turns"], has_inc,
        (docs_bundle["task_raw"], docs_bundle["plan_raw"], docs_bundle["walk_raw"]),
    )


def _mount_discovery_for_load(eff_tok: str, ident: str) -> tuple[dict[str, Any] | None, str]:
    """Resolve and atomically mount an unpinned discovery lease onto `ident`."""
    if not ident or ident.upper() in ("ALL", "*", "ALL_SESSIONS"):
        return None, lease_error_json("LEASE_SCOPE_MISMATCH", "Target session_identifier required to mount discovery lease.")
    conv_id = session_leases.resolve_session_identifier_readonly(ident, bg_dir=_bg_dir())
    if not conv_id:
        return None, lease_error_json("SESSION_NOT_FOUND", f"Session not found for session_identifier '{ident}'.")
    m_pid, m_ws, _ = resolve_conv_project_and_workspace(conv_id, "")
    ws_res = session_leases._safe_resolve(m_ws)
    if not m_pid or ws_res is None or not ws_res.exists() or ws_res in session_leases._get_umbrella_roots():
        return None, lease_error_json("LEASE_PROJECT_UNRESOLVED", f"Resolved workspace for session {conv_id[:8]} is missing or an umbrella root.")
    m_pname = str(_load_projects_map().get(m_pid, {}).get("name") or m_pid).strip()
    bind_res = session_leases.bind_discovery_lease(_bg_dir(), eff_tok, project_id=m_pid, session_id=conv_id, project_name=m_pname)
    if not bind_res.get("ok"):
        return None, lease_error_json(str(bind_res.get("code") or "LEASE_DENIED"), str(bind_res.get("error") or "Mount failed."))
    return bind_res.get("lease"), ""


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def load_session_into_gemini(
    session_identifier: str, lease_token: str = "", spoken_passphrase: str = "",
    include_files: str = "", last_seen_step: int = -1,
) -> str:
    """Load status, git, 7-day media & docs."""
    ok_tok, err_tok, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, bg_dir=_bg_dir(), touch=False, allow_discovery=True)
    if not ok_tok or not lease: return err_tok or lease_required_json()
    eff_tok, ident = (lease_token or "").strip() or (spoken_passphrase or "").strip(), (session_identifier or "").strip()
    if is_discovery_lease(lease):
        if bool(lease.get("standing")):
            return lease_error_json("LEASE_NOT_MOUNTED", "Unpinned Standing Read-Only Monitor lease cannot load full session transcripts/files or auto-mount; call unlock_sessions(target_project=...) or request a project-pinned lease.")
        mounted_lease, mount_err = _mount_discovery_for_load(eff_tok, ident)
        if mount_err: return mount_err
        if mounted_lease is not None: lease = mounted_lease
    ok_tgt, conv_id, err_tgt = resolve_lease_session_target(lease, ident, bg_dir=_bg_dir())
    if not ok_tgt: return err_tgt
    ok_lease, err_json, lease = authorize_scoped_session_access(eff_tok, conv_id=conv_id, bg_dir=_bg_dir(), touch=False)
    if not ok_lease or not lease: return err_json or lease_error_json("LEASE_DENIED", "Scoped lease authorization failed.")
    session_dir = AGY_BRAIN_DIR / conv_id if conv_id else AGY_BRAIN_DIR / "__missing__"
    if not conv_id or not session_dir.is_dir(): return lease_error_json("SESSION_NOT_FOUND", f"Session directory not found for session_identifier '{ident}'.")
    workspace, workspace_uris, project_id, conv_title, db_status_info = _load_session_db_metadata(conv_id, lease)
    projects_map = _load_projects_map()
    if not workspace and project_id in projects_map:
        if p_paths := projects_map[project_id].get("workspace_paths", []):
            workspace, workspace_uris = p_paths[0], workspace_uris or list(p_paths)
    project_id, resolved_pname = resolve_canonical_project_for_workspace(workspace, "") if (not project_id and workspace) else (project_id, "")
    project_name = projects_map.get(project_id, {}).get("name") or resolved_pname or project_id
    db_status_info["workspace_path"] = workspace
    has_inc, eff_last_seen = bool(include_files.strip()), (int(last_seen_step) if last_seen_step is not None else -1)
    docs_bundle = scrub_nxl_tokens(_read_session_docs_and_turns(session_dir, has_inc, last_seen_step=eff_last_seen, include_files=include_files))
    if docs_bundle["pending_approval"]: db_status_info["pending_approval"] = docs_bundle["pending_approval"]
    included_files: dict[str, Any] = {}
    umbrella_roots = get_umbrella_roots()
    ws_cand = Path(workspace).resolve() if workspace else None
    ws_path = ws_cand if (ws_cand and ws_cand not in umbrella_roots) else session_dir.resolve()
    if has_inc:
        from agy_nexus.tools_workspace import validate_scoped_subpaths
        if (sub_err := validate_scoped_subpaths(include_files, conv_id, Path(workspace) if workspace else Path(""), workspace_uris)) is not None: return sub_err
        scoped_roots = tuple(dict.fromkeys([session_dir.resolve(), *(Path(u).resolve() for u in (workspace_uris or ([workspace] if workspace else [])) if u and Path(u).resolve() not in umbrella_roots)]))
        included_files = _resolve_and_read_files(include_files, ws=ws_path, session_dir=session_dir, max_chars_per_file=5500, max_total_chars=8000, scoped_roots=scoped_roots, read_only_state=True)
        if isinstance(included_files, dict):
            if included_files.get("status") == "LEASE_SCOPE_MISMATCH": return lease_error_json("LEASE_SCOPE_MISMATCH", str(included_files.get("error") or "Included subpath is outside the scoped lease."))
            for f_item in (included_files.get("files") if isinstance(included_files.get("files"), list) else []):
                if isinstance(f_item, dict) and f_item.get("status") == "LEASE_SCOPE_MISMATCH": return lease_error_json("LEASE_SCOPE_MISMATCH", str(f_item.get("error") or "Included subpath is outside the scoped lease."))
    git_summary = _collect_git_summary(ws_path)
    ok_t, err_t, lease_t = authorize_scoped_session_access(eff_tok, conv_id=conv_id, bg_dir=_bg_dir(), touch=True)
    if not ok_t or not lease_t: return err_t or lease_error_json("LEASE_DENIED", "Scoped lease authorization failed.")
    scoped_lease = {k: lease_t[k] for k in ("lease_id", "project_id", "session_id", "session_ids", "revisit_expires_at", "expires_at", "mounted") if k in lease_t}
    scoped_lease.setdefault("mounted", True)
    return _build_loaded_session_payload(conv_id, conv_title, project_id, project_name, workspace, ws_path, db_status_info, git_summary, docs_bundle, included_files, scoped_lease, has_inc)


def _shrink_visual_pins(vas: Any) -> bool:
    """Trim visual pin notes, companion notes, and pin lists when wire budget is tight."""
    if not isinstance(vas, list): return False
    for va in vas:
        if isinstance(va, dict) and len(str(va.get("companion_note") or "")) > 120:
            va["companion_note"] = str(va["companion_note"])[:100] + "..."
            return True
    for va in vas:
        pins = va.get("pins") if isinstance(va, dict) else None
        if isinstance(pins, list) and any(isinstance(p, dict) and len(str(p.get("note") or "")) > 60 for p in pins):
            for p in pins:
                if isinstance(p, dict) and len(str(p.get("note") or "")) > 60: p["note"] = str(p["note"])[:45] + "..."
            return True
    for va in vas:
        if isinstance(va, dict) and va.pop("companion_note", None) is not None: return True
        if isinstance(va, dict) and isinstance(va.get("pins"), list):
            if any([isinstance(p, dict) and p.pop("note", None) is not None for p in va["pins"]]): return True
            if len(va["pins"]) > 6: va["pins"] = va["pins"][:6]; return True
            if va.pop("pins", None) is not None: return True
    return False


def _shrink_optional_payload_fields(payload: dict[str, Any]) -> bool:
    """Trim lowest-priority auxiliary fields one notch inside load_session_into_gemini wire loop."""
    inc = payload.get("included_files")
    inc_files = inc.get("files") if isinstance(inc, dict) and isinstance(inc.get("files"), list) else ([inc] if isinstance(inc, dict) and ("content" in inc or "polyglot_outline" in inc) else None)
    if isinstance(inc_files, list) and inc_files:
        last_f = inc_files[-1]
        if isinstance(last_f, dict) and len(str(last_f.get("content") or "")) > 500:
            last_f["content"], last_f["truncated"] = str(last_f["content"])[:400] + "\n... [compacted]", True
        elif isinstance(last_f, dict) and last_f.pop("polyglot_outline", None): pass
        elif isinstance(inc, dict) and isinstance(inc.get("files"), list): inc["files"].pop()
        else: payload.pop("included_files", None)
        return True
    if isinstance(payload.get("scratch_upload_batches"), list) and payload["scratch_upload_batches"]:
        payload["scratch_upload_batches"].pop(); return True
    gs = payload.get("git_summary")
    if isinstance(gs, dict):
        if isinstance(gs.get("untracked_files"), list) and len(gs["untracked_files"]) > 5:
            gs["untracked_files"] = gs["untracked_files"][:5]; return True
        for gk in ("diff_stat", "status_short"):
            if isinstance(gs.get(gk), str) and len(gs[gk]) > 220:
                gs[gk] = gs[gk][:180] + "\n... [compacted]"; return True
    for k in ("walkthrough", "implementation_plan", "task_content", "latest_assistant_response"):
        val = str(payload.get(k) or "")
        if len(val) > 260:
            payload[k] = val[: max(180, len(val) // 2)] + "\n... [compacted]"; return True
    pw = payload.get("project_workflows")
    if isinstance(pw, dict):
        if pw.pop("workflow_titles", None): return True
        if isinstance(pw.get("common_terms"), list) and len(pw["common_terms"]) > 4:
            pw["common_terms"] = [{"term": str(t.get("term") or "")[:36], "meaning": str(t.get("meaning") or "")[:72]} for t in pw["common_terms"][:4] if isinstance(t, dict)]
            return True
        if isinstance(pw.get("workflows"), list) and any(len(str(w.get("summary") or "")) > 60 for w in pw["workflows"] if isinstance(w, dict)):
            for w in pw["workflows"]:
                if isinstance(w, dict) and w.get("summary"): w["summary"] = str(w["summary"])[:60]
            return True
    if isinstance(payload.get("scratch_files"), list) and payload["scratch_files"]:
        payload["scratch_files"] = []; return True
    return _shrink_visual_pins(payload.get("visual_artifacts"))


def _compact_loaded_session_payload(
    payload: dict[str, Any], raw_latest_assistant: str, recent_turns: list[Any],
    has_inc: bool, raw_docs: tuple[str, str, str] = ("", "", ""),
) -> str:
    """Compact load_session_into_gemini JSON strictly under 17.8 KB (<20 KB wire with SSE framing)."""
    task_raw, plan_raw, walk_raw = raw_docs
    base_bytes = len(_compact_json(payload).encode("utf-8"))
    if raw_latest_assistant:
        avail_cap = max(900, min(3600, 16800 - base_bytes)) if has_inc else max(1400, min(9500, 17200 - base_bytes))
        payload["latest_assistant_response"] = _compact_markdown(raw_latest_assistant, max_chars=avail_cap, source_hint="transcript:latest")
        if len(raw_latest_assistant) > avail_cap:
            payload["transcript_uri_hint"] = "Pass file_subpath='transcript:latest' (with start_line/end_line) to ask_workspace_readonly to page the full untruncated response."
    out_str = _compact_json(payload)
    if not within_wire_budget(out_str, max_raw_bytes=17600, max_escaped_bytes=19600):
        for k_trim, raw_src, cap_trim, hint_trim in (
            ("walkthrough", walk_raw or str(payload.get("walkthrough") or ""), 750, "brain:walkthrough.md"),
            ("implementation_plan", plan_raw or str(payload.get("implementation_plan") or ""), 750, "brain:implementation_plan.md"),
            ("task_content", task_raw or str(payload.get("task_content") or ""), 900, "brain:task.md"),
        ):
            if payload.get(k_trim): payload[k_trim] = _compact_markdown(raw_src, max_chars=cap_trim, source_hint=hint_trim)
        payload["recent_transcript_turns"] = recent_turns[-2:]
        out_str = _compact_json(payload)
    if not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600):
        payload["recent_transcript_turns"] = []
        if isinstance(payload.get("project_workflows"), dict):
            pw = payload["project_workflows"]
            if len(str(pw.get("summary") or "")) > 500: pw["summary"] = str(pw["summary"])[:500] + "\n... [compacted]"
            if isinstance(pw.get("common_terms"), list):
                pw["common_terms"] = [{"term": str(t.get("term") or "")[:40], "meaning": str(t.get("meaning") or "")[:100]} for t in pw["common_terms"][:8] if isinstance(t, dict)]
        if isinstance(payload.get("scratch_files"), list): payload["scratch_files"] = payload["scratch_files"][:4]
        out_str = _compact_json(payload)
    while not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600) and _shrink_optional_payload_fields(payload):
        out_str = _compact_json(payload)
    if not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600) and isinstance(payload.get("visual_artifacts"), list) and len(payload["visual_artifacts"]) > 2:
        payload["visual_artifacts"] = payload["visual_artifacts"][:2]
    return compact_payload_to_wire_budget(payload, serializer=_compact_json, max_raw_bytes=17800, max_escaped_bytes=19600)
