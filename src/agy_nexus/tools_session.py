#!/usr/bin/env python3
"""agy_nexus.tools_session — Deadbolt, Session Discovery & Session Context Loader Tools."""
from __future__ import annotations
import json, re, sqlite3, time
from pathlib import Path
from typing import Any
from agy_nexus.config import (
    AGY_BG_DIR, AGY_BRAIN_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_DB_FILE, AGY_GITLAB_DIR, AGY_PROJECTS_DIR,
    LOCKED_RESPONSE, READONLY_ANNOTATIONS, REPLY_PROMPT_GUIDANCE, SESSION_STATE, TTL_SECONDS,
    _clear_selected_session_state, _compact_json, _save_session_state, get_umbrella_roots,
    is_unlocked, mcp, pin_session_context, verify_passphrase,
)
from agy_nexus.hygiene import (
    MAX_FILE_CHARS, MAX_TASK_DOC_CHARS, MAX_TOTAL_FILE_CHARS, MAX_TRANSCRIPT_TURNS,
    MODULAR_HYGIENE_STANDARDS, _compact_markdown, compact_payload_to_wire_budget, within_wire_budget,
)
from agy_nexus import lease_requests
from agy_nexus.media import VISUAL_INSPECTION_HINT, discover_visual_artifacts
from agy_nexus.passkey_auth import revoke_all_web_sessions
from agy_nexus.retirement import build_suggested_actions, is_session_retired
from agy_nexus.run_advisor import attach_checkin_advice
from agy_nexus.routing import _resolve_session_identifier
from agy_nexus.search import _search_workspaces_and_history
from agy_nexus.session_gallery import COPY_READY_LINK_GUIDANCE, build_tool_gallery_links
from agy_nexus.session_leases import authorize_scoped_session_access, is_lease_token, lease_error_json, lock_all_leases, resolve_session_identifier_readonly
from agy_nexus.session_status import _get_selected_session_quick_status, generate_session_health_warning, get_session_telemetry
from agy_nexus.sessions import _list_saved_sessions_internal, _load_projects_map, pick_primary_workspace_uri, resolve_canonical_project_for_workspace
from agy_nexus.stats import build_nexus_stats_bundle, extract_pending_approval
from agy_nexus.uploads import list_scratch_upload_batches
from agy_nexus.virtual_uris import resolve_transcript_file
from agy_nexus.workflow_baseline import discover_project_workflows, format_workflow_baseline_for_wire
from agy_nexus.workspace import _collect_git_summary, _resolve_and_read_files


def request_session_access(
    caller_project: str = "", session_identifier: str = "", reason: str = "",
    *, bg_dir: Path | str | None = None, timeout_s: float = 25.0,
) -> str:
    """Create or resume a remote 1:1:1 lease request and wait for Overwatch approval."""
    res = lease_requests.create_and_wait_lease_request(
        caller_project=caller_project, session_identifier=session_identifier,
        reason=reason, bg_dir=bg_dir, timeout_s=timeout_s,
    )
    return _compact_json(res)


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def unlock_sessions(
    spoken_passphrase: str = "", search_query: str = "", style: str = "default",
    request_lease_session: str = "", caller_project: str = "", reason: str = "",
) -> str:
    """Unlock deadbolt or request scoped lease; return chats & stats."""
    if is_lease_token(spoken_passphrase):
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped nxl_ session leases cannot unlock the global deadbolt.")
    if not (spoken_passphrase or "").strip() and (request_lease_session or "").strip():
        return request_session_access(caller_project=caller_project, session_identifier=request_lease_session, reason=reason)
    if not verify_passphrase(spoken_passphrase):
        return _compact_json({"ok": False, "locked": True, "error": "Passphrase verification failed. Deadbolt remains locked."})
    now = time.time()
    if (now - float(SESSION_STATE.get("unlocked_at") or 0.0)) >= TTL_SECONDS:
        _clear_selected_session_state()
    SESSION_STATE["unlocked_at"] = now
    sessions = _list_saved_sessions_internal(limit=12, status_filter="ALL")
    if sessions and not SESSION_STATE.get("selected_session"):
        top = sessions[0]
        top_id = str(top.get("conversation_id") or "")
        pin_session_context(
            top_id, title=str(top.get("title") or ""), project_id=str(top.get("project_id") or ""),
            project_name=str(top.get("project_name") or ""), workspace=str(top.get("workspace_path") or ""),
            workspace_uris=SESSION_STATE["session_workspace_uris_map"].get(top_id, []), mode="MAIN TREE", last_tool="unlock_sessions", set_default=True,
        )
    else:
        _save_session_state()
    projects_map = _load_projects_map()
    stats_bundle = build_nexus_stats_bundle(
        data_dir=AGY_DATA_DIR, brain_dir=AGY_BRAIN_DIR, db_file=AGY_DB_FILE, config_dir=AGY_CONFIG_DIR, bg_dir=AGY_BG_DIR, period="last_90d", style=style,
    )
    sel_id = SESSION_STATE.get("selected_session", "")
    payload: dict[str, Any] = {
        "ok": True, "locked": False,
        "message": "Deadbolt unlocked. Session list and live telemetry stats retrieved successfully.",
        "assistant_guidance": (
            "Deadbolt unlocked and live telemetry stats retrieved successfully. "
            "If the user asked for stats, display ascii_mobile_report inside a ```text block now; otherwise present the active sessions. "
            "Sequential read-only follow-up calls (e.g. load_session_into_gemini or ask_workspace_readonly) are permitted (one call at a time, up to 4 hops/turn—never in parallel). "
            + REPLY_PROMPT_GUIDANCE
        ),
        "ttl_seconds": TTL_SECONDS, "selected_session": sel_id, "selected_session_title": SESSION_STATE["session_title_map"].get(sel_id, ""),
        "ascii_mobile_report": stats_bundle.get("ascii_mobile_report", ""), "quota_and_pools": stats_bundle.get("quota_and_pools", {}),
        "available_projects": list(projects_map.values()), "active_sessions_count": len(sessions), "sessions": sessions,
    }
    if search_query.strip():
        payload["search_results"] = _search_workspaces_and_history(search_query.strip())
    return compact_payload_to_wire_budget(payload, serializer=_compact_json)

@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def lock_bridge() -> str:
    """Lock deadbolt and clear active session selections."""
    SESSION_STATE["unlocked_at"] = 0.0
    _clear_selected_session_state()
    _save_session_state()
    leases_revoked = int(lock_all_leases().get("revoked_count") or 0)
    web_revoked = int(revoke_all_web_sessions().get("revoked_count") or 0)
    return _compact_json({
        "ok": True, "locked": True, "revoked_leases_count": leases_revoked, "revoked_web_sessions_count": web_revoked,
        "message": "Security Deadbolt engaged. Bridge locked. All scoped leases and web sessions revoked; passphrase required to re-authenticate.",
    })

@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def list_saved_sessions(
    limit: int = 15, status_filter: str = "ALL", include_subagents: bool = False, spoken_passphrase: str = ""
) -> str:
    """List recent chats (prefer load_session_into_gemini for check-ins)."""
    if is_lease_token(spoken_passphrase):
        return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped nxl_ session leases cannot list all saved sessions.")
    if not is_unlocked(spoken_passphrase):
        return LOCKED_RESPONSE
    sessions = _list_saved_sessions_internal(limit=max(1, min(limit, 30)), status_filter=status_filter, include_subagents=include_subagents)
    projects_map = _load_projects_map()
    top_detail: dict[str, Any] = {}
    if sessions:
        top_s = sessions[0]
        top_cid = str(top_s.get("conversation_id") or "")
        if top_cid and not SESSION_STATE.get("selected_session"):
            pin_session_context(top_cid, title=str(top_s.get("title") or ""), workspace=str(top_s.get("workspace_path") or ""), last_tool="list_saved_sessions", set_default=True)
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
    out_obj: dict[str, Any] = {
        "ok": True,
        "assistant_guidance": (
            "Sessions listed above (task previews and top_session_detail included below). "
            "Present the conversations and ask the user which session to inspect or resume, or issue a sequential read-only follow-up call (e.g. load_session_into_gemini, one call at a time, never in parallel) if further inspection is needed. "
            + REPLY_PROMPT_GUIDANCE
        ),
        "count": len(sessions), "available_projects": list(projects_map.values()),
        "top_session_detail": top_detail, "sessions": sessions,
    }
    return compact_payload_to_wire_budget(out_obj, serializer=_compact_json)

def _load_session_db_metadata(
    conv_id: str, scoped_lease: dict[str, Any] | None,
) -> tuple[str, list[str], str, str, dict[str, Any]]:
    """Read session workspace, project, title, and DB telemetry; mutate SESSION_STATE only without scoped_lease."""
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
                    db_uris = [re.sub(r"^file://", "", str(u)).rstrip("/") for u in uris if u]
                    if db_uris:
                        workspace_uris = db_uris
                        workspace = pick_primary_workspace_uri(workspace_uris, conv_title, project_id)
            if scoped_lease is None:
                SESSION_STATE["session_workspace_map"][conv_id] = workspace
                SESSION_STATE["session_workspace_uris_map"][conv_id] = workspace_uris or ([workspace] if workspace else [])
                SESSION_STATE["session_project_map"][conv_id] = project_id
                SESSION_STATE["session_title_map"][conv_id] = conv_title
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


def _read_session_docs_and_turns(session_dir: Path, has_inc: bool) -> dict[str, Any]:
    """Read brain markdown artifacts, scratch files, recent transcript turns, and pending approval."""
    task_cap, plan_cap, walk_cap, turns_cap = (1800, 1200, 1400, 3) if has_inc else (3000, 2200, 2400, 5)
    raw = {
        k: ((session_dir / fn).read_text(encoding="utf-8", errors="replace") if (session_dir / fn).is_file() else "")
        for k, fn in (("task", "task.md"), ("plan", "implementation_plan.md"), ("walk", "walkthrough.md"))
    }
    scratch_dir = session_dir / "scratch"
    scratch_files = [f.name for f in sorted(scratch_dir.iterdir()) if f.is_file()][:20] if scratch_dir.is_dir() else []
    transcript_file = resolve_transcript_file(session_dir)
    recent_turns: list[dict[str, Any]] = []
    raw_latest_assistant = ""
    if transcript_file and transcript_file.is_file():
        try:
            for line in transcript_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    etype = entry.get("type") or entry.get("role") or ""
                    if etype in ("USER_INPUT", "user"):
                        recent_turns.append({"type": "USER_INPUT", "created_at": entry.get("created_at", ""), "content": str(entry.get("content") or entry.get("text") or "")[:500]})
                    elif etype in ("PLANNER_RESPONSE", "assistant", "model"):
                        content = str(entry.get("content") or entry.get("text") or "").strip()
                        thinking = str(entry.get("thinking") or "").strip()
                        tc_raw = entry.get("tool_calls", [])
                        tool_summary = [tc.get("name") or tc.get("toolAction") or "call" for tc in (tc_raw if isinstance(tc_raw, list) else [])[:6] if isinstance(tc, dict)]
                        if content:
                            raw_latest_assistant = content
                        if content or thinking or tool_summary:
                            turn_obj: dict[str, Any] = {"type": "PLANNER_RESPONSE", "created_at": entry.get("created_at", "")}
                            if content:
                                turn_obj["content"] = content[:650]
                            elif thinking:
                                turn_obj["thinking_preview"] = thinking[:250]
                            if tool_summary:
                                turn_obj["tool_calls"] = tool_summary
                            recent_turns.append(turn_obj)
                except Exception:
                    continue
            recent_turns = recent_turns[-turns_cap:]
        except Exception as e:
            recent_turns.append({"error": f"Failed reading transcript: {e}"})
    pending_app = extract_pending_approval(transcript_file) if (transcript_file and transcript_file.is_file()) else None
    return {
        "task_raw": raw["task"], "plan_raw": raw["plan"], "walk_raw": raw["walk"],
        "task_content": _compact_markdown(raw["task"], max_chars=task_cap, source_hint="brain:task.md") if raw["task"] else "",
        "plan_content": _compact_markdown(raw["plan"], max_chars=plan_cap, source_hint="brain:implementation_plan.md") if raw["plan"] else "",
        "walk_content": _compact_markdown(raw["walk"], max_chars=walk_cap, source_hint="brain:walkthrough.md") if raw["walk"] else "",
        "scratch_files": scratch_files, "recent_turns": recent_turns,
        "raw_latest_assistant": raw_latest_assistant, "pending_approval": pending_app,
    }


def _build_loaded_session_payload(
    conv_id: str, conv_title: str, project_id: str, project_name: str, workspace: str, ws_path: Path,
    db_status_info: dict[str, Any], git_summary: dict[str, Any], docs_bundle: dict[str, Any],
    included_files: dict[str, Any], scoped_lease: dict[str, Any] | None, has_inc: bool,
) -> str:
    """Assemble and wire-compact the load_session_into_gemini response payload."""
    visual_artifacts = discover_visual_artifacts(conv_id, workspace, limit=6)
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
    if is_retired:
        db_status_info["is_retired"] = True
    sess_phase = "in_flight" if is_running else ("retired" if is_retired else "ready_to_ship")
    payload: dict[str, Any] = {
        "ok": True, "status": "LOADED", "conversation_id": conv_id, "title": conv_title,
        "project_id": project_id, "project_name": project_name, "workspace_path": workspace,
        "gallery_url": gallery_links["gallery_url"], "verified_urls": gallery_links["verified_urls"],
        "assistant_guidance": (
            "Session context loaded successfully. "
            "Synthesize your analysis or proceed with sequential read-only follow-up calls (e.g. paging a truncated transcript via ask_workspace_readonly(file_subpath='transcript:latest', start_line=..., end_line=...) or exploring code, one call at a time, never in parallel). "
            "Note: Hosted Gemini Web/Mobile strips binary MCP ImageContent blocks; share signed_url links with the user or let Antigravity inspect images locally. "
            + COPY_READY_LINK_GUIDANCE + " " + REPLY_PROMPT_GUIDANCE
        ),
        "suggested_actions": build_suggested_actions(
            sess_phase, target=project_name or Path(workspace).name or "project",
            conv_id=conv_id, step_count=step_count, is_running=is_running, has_visuals=bool(visual_artifacts),
        ),
        "project_hygiene_standards": MODULAR_HYGIENE_STANDARDS, "execution_status": db_status_info,
        "compaction_count": db_status_info.get("compaction_count", 0),
        "avg_step_seconds": db_status_info.get("avg_step_seconds", 0.0),
        "session_health_warning": db_status_info.get("session_health_warning", ""),
        "git_summary": git_summary, "visual_artifacts": visual_artifacts, "scratch_upload_batches": scratch_batches,
        "latest_assistant_response": "", "task_content": docs_bundle["task_content"],
        "implementation_plan": docs_bundle["plan_content"], "walkthrough": docs_bundle["walk_content"],
        "scratch_files": docs_bundle["scratch_files"], "recent_transcript_turns": docs_bundle["recent_turns"],
    }
    if project_workflows:
        payload["project_workflows"] = project_workflows
    if visual_artifacts or scratch_batches or gallery_links.get("gallery_url") or gallery_links.get("verified_urls"):
        payload["visual_inspection_hint"] = VISUAL_INSPECTION_HINT
    if included_files:
        payload["included_files"] = included_files
    if scoped_lease is not None:
        payload["scoped_lease"] = scoped_lease
    attach_checkin_advice(payload, workspace)
    return _compact_loaded_session_payload(
        payload, docs_bundle["raw_latest_assistant"], docs_bundle["recent_turns"], has_inc,
        (docs_bundle["task_raw"], docs_bundle["plan_raw"], docs_bundle["walk_raw"]),
    )


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def load_session_into_gemini(session_identifier: str, spoken_passphrase: str = "", include_files: str = "") -> str:
    """1-call check-in: status, git, 7-day media links, docs, workflows & turns."""
    ident = session_identifier.strip()
    scoped_lease: dict[str, Any] | None = None
    if is_lease_token(spoken_passphrase):
        if not ident or ident.upper() == "ALL":
            return lease_error_json("LEASE_SCOPE_MISMATCH", "Scoped nxl_ lease requires an explicit single session_identifier.")
        conv_id = resolve_session_identifier_readonly(ident)
        if not conv_id:
            return lease_error_json("LEASE_SCOPE_MISMATCH", f"Unresolved session_identifier '{ident}' for scoped lease.")
        ok_lease, err_json, lease = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, touch=False)
        if not ok_lease or not lease:
            return err_json or lease_error_json("LEASE_DENIED", "Scoped lease authorization failed.")
        scoped_lease = {k: lease[k] for k in ("lease_id", "project_id", "session_id", "revisit_expires_at", "expires_at")}
    else:
        if not is_unlocked(spoken_passphrase):
            return LOCKED_RESPONSE
        conv_id = _resolve_session_identifier(ident)
    session_dir = AGY_BRAIN_DIR / conv_id if conv_id else AGY_BRAIN_DIR / "__missing__"
    if not conv_id or not session_dir.is_dir():
        return json.dumps({"ok": False, "error": f"Session directory not found for session_identifier '{ident}'."}, indent=2)
    workspace, workspace_uris, project_id, conv_title, db_status_info = _load_session_db_metadata(conv_id, scoped_lease)
    projects_map = _load_projects_map()
    if not workspace and project_id in projects_map:
        p_paths = projects_map[project_id].get("workspace_paths", [])
        if p_paths:
            workspace = p_paths[0]
            if not workspace_uris:
                workspace_uris = list(p_paths)
    if not project_id and workspace:
        project_id, resolved_pname = resolve_canonical_project_for_workspace(workspace, "")
    else:
        resolved_pname = ""
    project_name = projects_map.get(project_id, {}).get("name") or resolved_pname or project_id
    if not workspace and scoped_lease is None:
        workspace = str(AGY_PROJECTS_DIR if AGY_PROJECTS_DIR.is_dir() else AGY_GITLAB_DIR)
    db_status_info["workspace_path"] = workspace
    if scoped_lease is None:
        SESSION_STATE["pinned_calls"] = int(SESSION_STATE.get("pinned_calls") or 0) + 1
        pin_session_context(
            conv_id, title=conv_title, project_id=project_id, project_name=project_name,
            workspace=workspace, workspace_uris=workspace_uris,
            mode=str(db_status_info.get("mode") or "MAIN TREE"), last_tool="load_session_into_gemini", set_default=True,
        )
    has_inc = bool(include_files.strip())
    docs_bundle = _read_session_docs_and_turns(session_dir, has_inc)
    if docs_bundle["pending_approval"]:
        db_status_info["pending_approval"] = docs_bundle["pending_approval"]
    included_files: dict[str, Any] = {}
    if scoped_lease is not None:
        umbrella_roots = get_umbrella_roots()
        ws_cand = Path(workspace).resolve() if workspace else None
        ws_for_read = ws_cand if (ws_cand and ws_cand not in umbrella_roots) else session_dir.resolve()
        ws_path = ws_for_read
        if has_inc:
            from agy_nexus.tools_workspace import validate_scoped_subpaths
            sub_err = validate_scoped_subpaths(include_files, conv_id, Path(workspace) if workspace else Path(""), workspace_uris)
            if sub_err is not None:
                return sub_err
            scoped_roots = tuple(dict.fromkeys([
                session_dir.resolve(),
                *(Path(u).resolve() for u in (workspace_uris or ([workspace] if workspace else [])) if u and Path(u).resolve() not in umbrella_roots),
            ]))
            included_files = _resolve_and_read_files(
                include_files, ws=ws_for_read, session_dir=session_dir, max_chars_per_file=5500,
                max_total_chars=8000, scoped_roots=scoped_roots, read_only_state=True,
            )
            if isinstance(included_files, dict):
                if included_files.get("status") == "LEASE_SCOPE_MISMATCH":
                    return lease_error_json("LEASE_SCOPE_MISMATCH", str(included_files.get("error") or "Included subpath is outside the scoped lease."))
                for f_item in (included_files.get("files") if isinstance(included_files.get("files"), list) else []):
                    if isinstance(f_item, dict) and f_item.get("status") == "LEASE_SCOPE_MISMATCH":
                        return lease_error_json("LEASE_SCOPE_MISMATCH", str(f_item.get("error") or "Included subpath is outside the scoped lease."))
    else:
        ws_path = Path(workspace) if workspace else (AGY_PROJECTS_DIR if AGY_PROJECTS_DIR.is_dir() else AGY_GITLAB_DIR)
        if has_inc:
            included_files = _resolve_and_read_files(include_files, ws=ws_path, session_dir=session_dir, max_chars_per_file=5500, max_total_chars=8000)
    git_summary = _collect_git_summary(ws_path)
    if scoped_lease is not None:
        ok_t, err_t, lease_t = authorize_scoped_session_access(spoken_passphrase, conv_id=conv_id, touch=True)
        if not ok_t or not lease_t:
            return err_t or lease_error_json("LEASE_DENIED", "Scoped lease authorization failed.")
        scoped_lease = {k: lease_t[k] for k in ("lease_id", "project_id", "session_id", "revisit_expires_at", "expires_at")}
    return _build_loaded_session_payload(conv_id, conv_title, project_id, project_name, workspace, ws_path, db_status_info, git_summary, docs_bundle, included_files, scoped_lease, has_inc)


def _shrink_optional_payload_fields(payload: dict[str, Any]) -> bool:
    """Trim lowest-priority auxiliary fields one notch inside load_session_into_gemini wire loop."""
    inc = payload.get("included_files")
    inc_files = inc.get("files") if isinstance(inc, dict) and isinstance(inc.get("files"), list) else ([inc] if isinstance(inc, dict) and ("content" in inc or "polyglot_outline" in inc) else None)
    if isinstance(inc_files, list) and inc_files:
        last_f = inc_files[-1]
        if isinstance(last_f, dict) and len(str(last_f.get("content") or "")) > 500:
            last_f["content"] = str(last_f["content"])[:400] + "\n... [compacted]"
            last_f["truncated"] = True
        elif isinstance(last_f, dict) and last_f.pop("polyglot_outline", None):
            pass
        elif isinstance(inc, dict) and isinstance(inc.get("files"), list):
            inc["files"].pop()
        else:
            payload.pop("included_files", None)
        return True
    if isinstance(payload.get("scratch_upload_batches"), list) and payload["scratch_upload_batches"]:
        payload["scratch_upload_batches"].pop()
        return True
    gs = payload.get("git_summary")
    if isinstance(gs, dict):
        if isinstance(gs.get("untracked_files"), list) and len(gs["untracked_files"]) > 5:
            gs["untracked_files"] = gs["untracked_files"][:5]
            return True
        for gk in ("diff_stat", "status_short"):
            if isinstance(gs.get(gk), str) and len(gs[gk]) > 220:
                gs[gk] = gs[gk][:180] + "\n... [compacted]"
                return True
    for k in ("walkthrough", "implementation_plan", "task_content", "latest_assistant_response"):
        val = str(payload.get(k) or "")
        if len(val) > 260:
            payload[k] = val[: max(180, len(val) // 2)] + "\n... [compacted]"
            return True
    pw = payload.get("project_workflows")
    if isinstance(pw, dict):
        if pw.pop("workflow_titles", None):
            return True
        if isinstance(pw.get("common_terms"), list) and len(pw["common_terms"]) > 4:
            pw["common_terms"] = [{"term": str(t.get("term") or "")[:36], "meaning": str(t.get("meaning") or "")[:72]} for t in pw["common_terms"][:4] if isinstance(t, dict)]
            return True
        if isinstance(pw.get("workflows"), list) and any(len(str(w.get("summary") or "")) > 60 for w in pw["workflows"] if isinstance(w, dict)):
            for w in pw["workflows"]:
                if isinstance(w, dict) and w.get("summary"):
                    w["summary"] = str(w["summary"])[:60]
            return True
    if isinstance(payload.get("scratch_files"), list) and payload["scratch_files"]:
        payload["scratch_files"] = []
        return True
    return False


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
            if payload.get(k_trim):
                payload[k_trim] = _compact_markdown(raw_src, max_chars=cap_trim, source_hint=hint_trim)
        payload["recent_transcript_turns"] = recent_turns[-2:]
        out_str = _compact_json(payload)
    if not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600):
        payload["recent_transcript_turns"] = []
        if isinstance(payload.get("project_workflows"), dict):
            pw = payload["project_workflows"]
            if len(str(pw.get("summary") or "")) > 500:
                pw["summary"] = str(pw["summary"])[:500] + "\n... [compacted]"
            if isinstance(pw.get("common_terms"), list):
                pw["common_terms"] = [{"term": str(t.get("term") or "")[:40], "meaning": str(t.get("meaning") or "")[:100]} for t in pw["common_terms"][:8] if isinstance(t, dict)]
        if isinstance(payload.get("scratch_files"), list):
            payload["scratch_files"] = payload["scratch_files"][:4]
        out_str = _compact_json(payload)
    while not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600) and _shrink_optional_payload_fields(payload):
        out_str = _compact_json(payload)
    if not within_wire_budget(out_str, max_raw_bytes=17800, max_escaped_bytes=19600) and isinstance(payload.get("visual_artifacts"), list) and len(payload["visual_artifacts"]) > 2:
        payload["visual_artifacts"] = payload["visual_artifacts"][:2]
    return compact_payload_to_wire_budget(payload, serializer=_compact_json, max_raw_bytes=17800, max_escaped_bytes=19600)
