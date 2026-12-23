#!/usr/bin/env python3
"""agy_nexus.handoff — Research Handoff Synthesis, Repo-Slugged Queueing & Headless Wakeup Tool."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib, json, re, time
from pathlib import Path
from typing import Any

import agy_nexus.config as cfg
from agy_nexus.bg_api_runner import MAX_TARGET_FILES, _validate_target_path, dispatch_background_api_run
from agy_nexus.config import AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_GITLAB_DIR, HANDOFF_ANNOTATIONS, SESSION_STATE, mcp, pin_session_context
from agy_nexus.dual_leases import _extract_session_ids
from agy_nexus.handoff_queue import canonicalize_handoff_id, mark_ticket_status, record_handoff_ticket, resolve_staged_ticket_for_resume
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.handoff_templates import build_execution_lifecycle_footer, build_existing_session_lifecycle_text, is_prototype_dispatch, resolve_effective_execution_mode, resolve_execution_mode_with_reason, resolve_partner_mode
from agy_nexus.hygiene import ENFORCE_MODULAR_HYGIENE, MODULAR_HYGIENE_MARKDOWN_BLOCK, is_sensitive_filename, scrub_nxl_text, scrub_nxl_tokens
from agy_nexus.inventory import _resolve_skill_directives, build_interjection_directive, evaluate_session_customization_scope  # noqa: F401
from agy_nexus.lane_guard import enforce_home_lane_handoff_guard
from agy_nexus.lease_policy import canonical_project_matches, require_mcp_lease
from agy_nexus.praxis_guards import maybe_retire_prior_clean_session
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.routing import _resolve_session_identifier, _resolve_target_session_for_handoff, _session_matches_repo_hint, conv_matches_lease, resolve_lease_fallback_ws, resolve_lease_workspace, ticket_matches_lease, validate_lease_scope_targets
from agy_nexus.retirement import build_suggested_actions, get_closeout_directives, is_closeout_intent, is_session_retired, record_session_retirement
from agy_nexus.run_advisor import attach_recommended_setup
from agy_nexus.session_leases import append_handoff_session_id, lease_error_json
from agy_nexus.session_status import _get_selected_session_quick_status, check_context_exceeded, check_inflight_handoff_mutex, evaluate_rollover_posture, extract_prior_session_baton
from agy_nexus.target_resolver import _USER_BODY_END, _USER_BODY_START, apply_global_scope_isolation, extract_markdown_heading as _extract_markdown_heading, extract_markdown_target_path, infer_workspace_and_project as _infer_workspace_and_project, post_host_bridge as _post_bridge, resolve_handoff_target, unwrap_staged_handoff_markdown as _unwrap_staged_handoff_markdown
from agy_nexus.telemetry_scanner import get_active_mainchat_model, get_live_quota_and_pool_status
from agy_nexus.workflow_baseline import evaluate_handoff_quality  # noqa: F401
from agy_nexus.workflow_gate import validate_handoff_workflow_gates

MODE_MAPPING = {"feature_update": "feature_update", "new_project": "new_project", "bug_or_visual_fix": "bug_or_visual_fix", "release_closeout": "release_closeout", "prototype": "prototype", "rapid_prototype": "prototype", "intent": "feature_update", "visual_critique": "bug_or_visual_fix", "surgical_audit": "bug_or_visual_fix", "closeout": "release_closeout"}


def _handoff_guidance(mode: str, body: str, include_card: bool = True, card_omit_reason: str = "") -> str:
    """Build STOP-AND-REPLY mode-aware guidance preserving launch_card and followup_xml invariants."""
    prose = "Refer to project name + short #ticket in prose rather than raw 36-char UUIDs"
    tail = ("render `launch_card` verbatim (preserving U+2003 em-spaces, indented sub-bullets, and the fenced Copy box), and end with `suggested_actions.followup_xml`."
            if include_card else f"omit the manual 4-line Launch Card ({card_omit_reason or ('not staged for manual IDE launch' if mode == 'blocked_decision' else 'already launched in background or active')}), and end with `suggested_actions.followup_xml`.")
    return f"STOP AND REPLY TO USER NOW: {build_mode_guidance(mode, f'{body} {prose}; {tail}')}"


def _compose_handoff_document(
    *, ts_now: str, eff_exec_mode: str, eff_handoff_mode: str, allow_chained_publish: bool, model: str, effort: str,
    apply_hygiene: bool, body_clean: str, baton_block: str, activate_skills: str, target_agent_role: str,
    edit_scope_clean: str, active_ws: str, retire_session: bool = False, is_closeout: bool = False, conv_id: str = "", retire_after_closeout: bool = False, workflow_block: str = "",
) -> dict[str, Any]:
    """Assemble full wrapped handoff markdown plus proportional lifecycle prompt blocks."""
    body_clean, baton_block, workflow_block = scrub_nxl_text(body_clean), scrub_nxl_text(baton_block), scrub_nxl_text(workflow_block)
    interjection_block, cust_scope_info = build_interjection_directive(activate_skills=activate_skills, target_agent_role=target_agent_role, customization_edit_scope=edit_scope_clean, research_markdown=body_clean, workspace_str=active_ws, config_dir=AGY_CONFIG_DIR, data_dir=AGY_DATA_DIR, gitlab_dir=AGY_GITLAB_DIR, handoff_mode=eff_handoff_mode)
    main_model_info = get_active_mainchat_model(AGY_DATA_DIR)
    header = f"<!-- Handshake Gemini Research Handoff -->\n<!-- Generated: {ts_now} -->\n<!-- Execution Mode: {eff_exec_mode} | Handoff Mode: {eff_handoff_mode} | Chained Publish: {allow_chained_publish} | Model: {model} | MainChat: {main_model_info.get('model_label', 'Gemini 4 Carbon')} | Effort: {effort} | Modular Hygiene: {apply_hygiene} -->\n\n"
    stage_gate_block = "> [!IMPORTANT]\n> **STAGE & PREVIEW ONLY (`allow_chained_publish=False`)**: Do NOT run `git push`, `publish_to_github.py`, or remote production stack redeployments in this turn.\n> Stage all changes locally, capture verification screenshots and diffs, and halt execution so Gemini and the user can inspect via `inspect_git_diff` / `/web/media/` links. **You MUST still restart the local `ag-bridge-mcp` service/container** whenever Python/web files change so fixes take effect in memory immediately.\n\n" if not allow_chained_publish else ""
    closeout_block = get_closeout_directives(active_ws, conv_id=conv_id, retire_after_closeout=retire_after_closeout) if (retire_session or is_closeout) else ""
    try: quota_snapshot = get_live_quota_and_pool_status(AGY_DATA_DIR, AGY_CONFIG_DIR, bg_dir=cfg.AGY_BG_DIR)
    except Exception: quota_snapshot = None  # noqa: BLE001 - telemetry must not block handoff staging
    partner_mode = resolve_partner_mode(target_agent_role, quota_snapshot)
    subagent_footer = build_execution_lifecycle_footer(eff_exec_mode, eff_handoff_mode, body_clean, partner_mode=partner_mode, target_agent_role=target_agent_role)
    hygiene_suffix = f"\n{MODULAR_HYGIENE_MARKDOWN_BLOCK.strip()}\n" if (apply_hygiene and "Mandatory Modular Architecture" not in body_clean) else ""
    full_content = scrub_nxl_text(header + stage_gate_block + workflow_block + baton_block + closeout_block + f"{_USER_BODY_START}\n{body_clean}\n{_USER_BODY_END}" + interjection_block + hygiene_suffix + subagent_footer + "\n")
    return {"full_content": full_content, "workflow_block": workflow_block, "stage_gate_block": stage_gate_block, "interjection_block": scrub_nxl_text(interjection_block), "closeout_block": scrub_nxl_text(closeout_block), "hygiene_suffix": hygiene_suffix, "subagent_footer": subagent_footer, "partner_mode": partner_mode, "cust_scope_info": cust_scope_info, "main_model_info": main_model_info, "quota_snapshot": quota_snapshot}


def _write_or_append_scratch(
    target: Path, full_content: str, body_clean: str, baton_block: str,
    interjection_block: str, ts_now: str, is_resume_staged: bool, append_to_existing: bool,
) -> str:
    """Write or append scrubbed handoff markdown to a session scratch file."""
    safe_full, safe_body = scrub_nxl_text(full_content), scrub_nxl_text(body_clean)
    if is_resume_staged:
        if not target.is_file():
            target.write_text(safe_full, encoding="utf-8")
        return "read_staged"
    if append_to_existing and target.is_file():
        existing_raw = scrub_nxl_text(target.read_text(encoding="utf-8", errors="replace").rstrip())
        if _USER_BODY_END in existing_raw:
            idx_end = existing_raw.rindex(_USER_BODY_END)
            updated = f"{existing_raw[:idx_end].rstrip()}\n\n---\n<!-- Appended: {ts_now} -->\n\n{safe_body}\n{existing_raw[idx_end:]}\n"
        else:
            updated = f"{existing_raw}\n\n---\n<!-- Appended: {ts_now} -->\n\n{baton_block}{safe_body}{interjection_block}\n"
        target.write_text(scrub_nxl_text(updated), encoding="utf-8")
        return "appended"
    target.write_text(safe_full, encoding="utf-8")
    return "written"


def _run_headless_new_session(ctx: dict[str, Any]) -> str:
    """Spawn a brand-new headless Antigravity conversation and bind its handoff ticket."""
    title_clean, body_clean = scrub_nxl_text(ctx["title_clean"]), scrub_nxl_text(ctx["body_clean"])
    eff_ws, eff_pid, eff_pname, repo_slug = ctx["eff_ws"], ctx["eff_pid"], ctx["eff_pname"], ctx["repo_slug"]
    doc, ts_now, model, effort = ctx["doc"], ctx["ts_now"], ctx["model"], ctx["effort"]
    eff_exec_mode, eff_handoff_mode = ctx["eff_exec_mode"], ctx["eff_handoff_mode"]
    allow_chained_publish, apply_hygiene, use_worktree = ctx["allow_chained_publish"], ctx["apply_hygiene"], ctx["use_worktree"]
    create_new_proj, eff_branch = bool(ctx.get("create_new_project")), str(ctx.get("default_branch") or "main")

    prompt_body = body_clean if len(body_clean) <= 4200 else f"{body_clean[:4200]}\n\n... [Full {len(body_clean)}-char specification written to session brain `scratch/gemini_research_handoff.md` — read that file first]"
    spawn_prompt = scrub_nxl_text(f"# {title_clean}\n\nThe user initiated this project from Google Gemini via `agy-nexus-mcp` (Handoff Mode: {eff_handoff_mode}, Execution Mode: {eff_exec_mode}).\n\n{doc['stage_gate_block']}{doc.get('workflow_block', '')}{ctx['baton_block']}{prompt_body}{doc['interjection_block']}{doc['hygiene_suffix']}{doc['subagent_footer']}\n\nPlease review session brain `scratch/gemini_research_handoff.md` and modular hygiene requirements above, create `task.md`, and execute in `{eff_exec_mode}` mode.")
    bridge_response = _post_bridge({"action": "new-conversation", "model": model if model in ("flash_lite", "flash", "pro") else "pro", "title": title_clean, "prompt": spawn_prompt, "project_id": eff_pid, "project_name": eff_pname, "workspace_path": eff_ws, "create_new_project": create_new_proj, "default_branch": eff_branch})
    new_conv_id, bridge_ok = str(bridge_response.get("conversation_id") or "").strip(), bool(bridge_response.get("ok"))
    pinned_ws, pinned_pid, pinned_pname = str(bridge_response.get("workspace_path") or eff_ws), str(bridge_response.get("project_id") or eff_pid), str(bridge_response.get("project_name") or eff_pname)
    job_id = f"job-{hashlib.sha256(f'{new_conv_id or title_clean}-{time.time()}'.encode()).hexdigest()[:8]}"
    resumed_tid, defer_retire = (ctx.get("resumed_ticket_id") or ""), bool(ctx.get("retire_after_closeout"))
    if resumed_tid:
        ticket = mark_ticket_status(cfg.AGY_BG_DIR, resumed_tid, "IN_WORK" if bridge_ok else "STAGED", conversation_id=new_conv_id, job_id=job_id, claim_method="headless_wakeup", retire_after_closeout=defer_retire) or {}
    else:
        ticket = record_handoff_ticket(cfg.AGY_BG_DIR, full_markdown=doc["full_content"], chars_written=len(body_clean), repo_slug=repo_slug, title=title_clean, project_id=pinned_pid, project_name=pinned_pname, workspace_path=pinned_ws, target_conversation_id=new_conv_id, rollover_from=ctx["auto_rollover_from"], execution_mode=eff_exec_mode, handoff_mode=eff_handoff_mode, allow_chained_publish=allow_chained_publish, initial_status="IN_WORK" if bridge_ok else "STAGED", claimed_by_conversation_id=new_conv_id if bridge_ok else "", job_id=job_id, supersede_handoff_id=ctx["supersede_handoff_id"], append_to_existing=ctx["append_to_existing"], create_new_project=create_new_proj, default_branch=eff_branch, retire_after_closeout=defer_retire, workflow_ids=ctx.get("workflow_ids", []), workflow_delta=ctx.get("workflow_delta", ""), wave_label=ctx.get("wave_label", ""), target_agent_role=str(ctx.get("target_agent_role") or ""))

    if new_conv_id:
        pin_session_context(new_conv_id, title=title_clean, project_id=pinned_pid, project_name=pinned_pname, workspace=pinned_ws, mode="WORKTREE" if use_worktree else "MAIN WRITER", last_tool="send_handoff_and_resume", set_default=False)
        scratch_dir = cfg.AGY_BRAIN_DIR / new_conv_id / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        handoff_file = scratch_dir / "gemini_research_handoff.md"
        write_mode = _write_or_append_scratch(handoff_file, doc["full_content"], body_clean, ctx["baton_block"], doc["interjection_block"], ts_now, ctx["is_resume_staged"], ctx["append_to_existing"])
    else:
        handoff_file = Path(str(ticket.get("handoff_file") or (cfg.AGY_BG_DIR / "latest_gemini_handoff.md")))
        write_mode = "read_staged" if ctx["is_resume_staged"] else "written"

    cfg.AGY_BG_DIR.mkdir(parents=True, exist_ok=True)
    hid = str(ticket.get("handoff_id") or "")
    job_meta: dict[str, Any] = {"job_id": job_id, "handoff_id": hid, "conversation_id": new_conv_id, "project_id": pinned_pid, "project_name": pinned_pname, "workspace_path": pinned_ws, "create_new_project": create_new_proj, "default_branch": eff_branch, "started_at": ts_now, "execution_mode": eff_exec_mode, "handoff_mode": eff_handoff_mode, "workflow_ids": ctx.get("workflow_ids", []), "workflow_delta": ctx.get("workflow_delta", ""), "wave_label": ctx.get("wave_label", ""), "allow_chained_publish": allow_chained_publish, "model": model, "active_mainchat_model": doc["main_model_info"], "effort": effort, "created_new_session": bool(new_conv_id and bridge_ok), "modular_hygiene_enforced": apply_hygiene, "customization_scope_info": doc["cust_scope_info"], "bridge_response": bridge_response}
    if defer_retire: job_meta["retire_after_closeout"] = True
    if ctx["auto_rollover_from"]: job_meta["auto_rollover_from"] = ctx["auto_rollover_from"]
    (cfg.AGY_BG_DIR / f"{job_id}.json").write_text(json.dumps(scrub_nxl_tokens(job_meta), indent=2) + "\n", encoding="utf-8")
    guidance = _handoff_guidance("handoff_launch" if bridge_ok else "blocked_decision", f"Handoff {hid} delivered for {pinned_pname or repo_slug} and session resumed in background. Do NOT chain a second MCP tool after a successful response." if bridge_ok else f"Host bridge failed to spawn headless session ({bridge_response.get('error', 'bridge error')}); handoff {hid} remains staged at {handoff_file} (say 'Run handoff {hid}' in Antigravity IDE).", include_card=not bridge_ok)
    t_stat = str(ticket.get("status", "IN_WORK"))
    out: dict[str, Any] = {"ok": bridge_ok, "status": "RESUMED" if bridge_ok else "FAILED", "handoff_id": hid, "handoff_status": t_stat, "ticket_status": t_stat, "created_new_session": bool(new_conv_id and bridge_ok), "create_new_project": create_new_proj, "default_branch": eff_branch, "resumed": bridge_ok, "write_mode": write_mode, "chars_written": len(body_clean), "execution_mode": eff_exec_mode, "modular_hygiene_enforced": apply_hygiene, "customization_scope_info": doc["cust_scope_info"], "active_mainchat_model": doc["main_model_info"], "job_id": job_id, "conversation_id": new_conv_id, "handoff_mode": eff_handoff_mode, "workflow_ids": ctx.get("workflow_ids", []), "workflow_delta": ctx.get("workflow_delta", ""), "allow_chained_publish": allow_chained_publish, "workspace_path": pinned_ws, "project_id": pinned_pid, "project_name": pinned_pname, "handoff_file": str(handoff_file), "launch_card_required": not bridge_ok, "assistant_guidance": guidance, "bridge_response": bridge_response}
    attach_recommended_setup(out, handoff_id=hid, execution_mode=eff_exec_mode, handoff_mode=eff_handoff_mode, quota_info=doc.get("quota_snapshot"), workspace=pinned_ws, conv_id=new_conv_id, wave_label=ctx.get("wave_label", ""), title=title_clean, create_new_session=True, target_agent_role=str(ctx.get("target_agent_role") or ""))
    out["suggested_actions"] = build_suggested_actions("in_flight" if bridge_ok else "ready_to_run", target=repo_slug, conv_id=new_conv_id, is_running=bridge_ok, handoff_id=hid, execution_mode=eff_exec_mode, task_size_hint=eff_handoff_mode, handoff_mode=(eff_handoff_mode if bridge_ok else ""), api_budget_ok=out["recommended_setup"]["api_budget_ok"], launcher_api_capable=out["recommended_setup"]["launcher_api_capable"])
    if ctx["auto_rollover_from"]: out["auto_rollover_from"], out["auto_promoted_rollover"] = ctx["auto_rollover_from"], True
    out.update({k: v for k, v in (("wave_label", ctx.get("wave_label")), ("retired_prior_session", ctx.get("retired_prior_session")), ("retire_skipped_reason", ctx.get("retire_skipped_reason")), ("retire_after_closeout", defer_retire), ("coerced_from_fast", bool(ctx.get("coerced_from_fast"))), ("execution_mode_advisory", ctx["execution_mode_advisory"]), ("size_warning", ctx["size_warning"]), ("handoff_advisory", ctx.get("handoff_advisory"))) if v})
    lease_id, lease_pid, lease_pname = str(ctx.get("lease_id") or ""), str(ctx.get("lease_project_id") or ""), str(ctx.get("lease_project_name") or "")
    match_pid = str(pinned_pid or ctx.get("eff_pid") or "").strip()
    if lease_id and new_conv_id and (match_pid == lease_pid or canonical_project_matches(str(ctx.get("eff_ws") or pinned_ws or ctx.get("eff_pname") or match_pid), lease_pid, lease_pname)):
        if append_handoff_session_id(None, lease_id, new_conv_id).get("ok"):
            out["lease_attached_session_id"] = new_conv_id
    return json.dumps(scrub_nxl_tokens(out), indent=2)


def _stage_new_chat_handoff(ctx: dict[str, Any]) -> str:
    """Stage an unclaimed `<repo-slug>-NN` ticket when no conversation_id is active (and pre-provision IDE project if greenfield)."""
    eff_ws, eff_pid, eff_pname, repo_slug = ctx["eff_ws"], ctx["eff_pid"], ctx["eff_pname"], ctx["repo_slug"]
    create_new_proj, eff_branch = bool(ctx.get("create_new_project")), str(ctx.get("default_branch") or "main")
    project_provisioned, ensure_warn = False, ""
    if create_new_proj and not ctx.get("target_exists"):
        ens = _post_bridge({"action": "ensure-project", "project_id": eff_pid, "project_name": eff_pname, "workspace_path": eff_ws, "create_new_project": True, "default_branch": eff_branch})
        if ens.get("ok"):
            eff_pid, eff_pname, eff_ws, project_provisioned = str(ens.get("project_id") or eff_pid), str(ens.get("project_name") or eff_pname), str(ens.get("workspace_path") or eff_ws), True
        else:
            err_s = str(ens.get("error") or "")
            if "outside allowed roots" in err_s.lower() or "direct child" in err_s.lower():
                return json.dumps(scrub_nxl_tokens({"ok": False, "status": "OUTSIDE_ALLOWED_ROOTS", "error": err_s}), indent=2)
            ensure_warn = err_s

    doc, title_clean, body_clean = ctx["doc"], scrub_nxl_text(ctx["title_clean"]), scrub_nxl_text(ctx["body_clean"])
    defer_retire = bool(ctx.get("retire_after_closeout"))
    ticket = record_handoff_ticket(cfg.AGY_BG_DIR, full_markdown=doc["full_content"], chars_written=len(body_clean), repo_slug=repo_slug, title=title_clean, project_id=eff_pid, project_name=eff_pname, workspace_path=eff_ws, target_conversation_id="", rollover_from=ctx["auto_rollover_from"], execution_mode=ctx["eff_exec_mode"], handoff_mode=ctx["eff_handoff_mode"], allow_chained_publish=ctx["allow_chained_publish"], initial_status="STAGED", supersede_handoff_id=ctx["supersede_handoff_id"], append_to_existing=ctx["append_to_existing"], create_new_project=create_new_proj, default_branch=eff_branch, retire_after_closeout=defer_retire, workflow_ids=ctx.get("workflow_ids", []), workflow_delta=ctx.get("workflow_delta", ""), wave_label=ctx.get("wave_label", ""), target_agent_role=str(ctx.get("target_agent_role") or ""))
    hid, tfile = str(ticket["handoff_id"]), str(ticket["handoff_file"])
    sup_note = f" (superseded {', '.join(ticket['superseded_ids'])})" if ticket.get("superseded_ids") else ""
    out_staged: dict[str, Any] = {
        "ok": True, "status": "STAGED_ONLY", "handoff_id": hid, "handoff_status": "STAGED", "ticket_status": "STAGED",
        "superseded_ids": ticket.get("superseded_ids", []), "repo_slug": repo_slug, "project_id": eff_pid, "project_name": eff_pname or repo_slug, "workspace_path": eff_ws, "create_new_project": create_new_proj,
        "default_branch": eff_branch, "project_provisioned": project_provisioned, "resumed": False, "write_mode": "appended" if ctx["append_to_existing"] else "written", "chars_written": len(body_clean),
        "execution_mode": ctx["eff_exec_mode"], "handoff_mode": ctx["eff_handoff_mode"], "workflow_ids": ctx.get("workflow_ids", []), "workflow_delta": ctx.get("workflow_delta", ""), "allow_chained_publish": ctx["allow_chained_publish"], "modular_hygiene_enforced": ctx["apply_hygiene"],
        "customization_scope_info": doc["cust_scope_info"], "active_mainchat_model": doc["main_model_info"], "conversation_id": "", "handoff_file": tfile, "launch_card_required": True,
        "assistant_guidance": _handoff_guidance("handoff_launch", f"Handoff `{hid}`{sup_note} is staged (UNCLAIMED) for {eff_pname or repo_slug} ({title_clean}). Keep your opening sentence short."),
        "message": f"Research handoff staged as {hid}{sup_note} at {tfile} without headless wakeup.",
    }
    attach_recommended_setup(out_staged, handoff_id=hid, execution_mode=ctx["eff_exec_mode"], handoff_mode=ctx["eff_handoff_mode"], quota_info=doc.get("quota_snapshot"), workspace=eff_ws, wave_label=ctx.get("wave_label", ""), title=title_clean, create_new_session=True, target_agent_role=str(ctx.get("target_agent_role") or ""))
    out_staged["suggested_actions"] = build_suggested_actions("ready_to_run", target=repo_slug, conv_id="", handoff_id=hid, execution_mode=ctx["eff_exec_mode"], task_size_hint=ctx["eff_handoff_mode"], api_budget_ok=out_staged["recommended_setup"]["api_budget_ok"], launcher_api_capable=out_staged["recommended_setup"]["launcher_api_capable"])
    out_staged.update({k: v for k, v in (("wave_label", ctx.get("wave_label")), ("retired_prior_session", ctx.get("retired_prior_session")), ("retire_skipped_reason", ctx.get("retire_skipped_reason")), ("retire_after_closeout", defer_retire), ("coerced_from_fast", bool(ctx.get("coerced_from_fast"))), ("execution_mode_advisory", ctx["execution_mode_advisory"]), ("ensure_project_warning", ensure_warn), ("auto_rollover_from", ctx["auto_rollover_from"]), ("size_warning", ctx["size_warning"]), ("handoff_advisory", ctx.get("handoff_advisory"))) if v})
    if ctx.get("cross_lane_staged"): out_staged["cross_lane_staged"], out_staged["caller_project"] = True, ctx.get("caller_project", "")
    return json.dumps(scrub_nxl_tokens(out_staged), indent=2)


def _run_headless_existing_session(ctx: dict[str, Any]) -> str:
    """Wake up an existing Antigravity conversation and mark its handoff ticket IN_WORK."""
    conv_id, conv_title, body_clean = ctx["conv_id"], ctx["conv_title"], scrub_nxl_text(ctx["body_clean"])
    eff_ws, eff_pid, eff_pname = ctx["eff_ws"], ctx["eff_pid"], ctx["eff_pname"]
    doc, ts_now, model, effort = ctx["doc"], ctx["ts_now"], ctx["model"], ctx["effort"]
    eff_exec_mode, eff_handoff_mode = ctx["eff_exec_mode"], ctx["eff_handoff_mode"]
    allow_chained_publish, apply_hygiene, use_worktree = ctx["allow_chained_publish"], ctx["apply_hygiene"], ctx["use_worktree"]
    handoff_file, other_writers, sess_mode = ctx["handoff_file"], ctx["other_writers"], ctx["sess_mode"]

    cfg.AGY_BG_DIR.mkdir(parents=True, exist_ok=True)
    job_id = f"job-{hashlib.sha256(f'{conv_id}-{time.time()}'.encode()).hexdigest()[:8]}"
    gate_directive = "STAGE & PREVIEW ONLY (allow_chained_publish=False): Stage changes locally, run visual checks/diffs, and do NOT push to GitHub or redeploy remote production stacks in this turn. You MUST still restart the local ag-bridge-mcp service/container whenever Python/web files change so fixes take effect in memory immediately. " if not allow_chained_publish else "CHAINED PUBLISH PERMITTED (allow_chained_publish=True): Ensure all verification and audit checks pass before publishing. "
    send_prompt_body = body_clean if len(body_clean) <= 2500 else f"{body_clean[:2500]}\n\n... [Full {len(body_clean)}-char specification written to `{handoff_file}` — read that file first]"
    lifecycle_text = build_existing_session_lifecycle_text(eff_exec_mode, eff_handoff_mode, body_clean, gate_directive, partner_mode=bool(doc.get("partner_mode")), target_agent_role=str(ctx.get("target_agent_role") or ""))
    defer_retire = bool(ctx.get("retire_after_closeout"))
    defer_note = f"\n\n> **Deferred Session Retirement (`retire_after_closeout=True`)**: Do NOT retire mid-run. Only **AFTER** `git commit` and `git push` succeed, run `record_session_retirement('{conv_id}', final_commit_sha=<HEAD_SHA>)` (or write `brain/{conv_id}/RETIRED.json` with `retired_at` and `final_commit_sha=<HEAD_SHA>`)." if defer_retire else ""
    bridge_payload = scrub_nxl_tokens({
        "action": "send-message", "conversation_id": conv_id, "project_id": eff_pid, "title": ctx["title_clean"] or conv_title or "Gemini Research Handoff",
        "prompt": f"{doc['stage_gate_block']}# Gemini Follow-Up Handoff ({eff_handoff_mode.upper()} Mode | Execution Mode: {eff_exec_mode})\n\nThe user provided a new follow-up request via Google Gemini (`agy-nexus-mcp`).\n\n{doc.get('workflow_block', '')}{ctx['baton_block']}{send_prompt_body}\n\n---\n{doc['interjection_block']}\n{lifecycle_text}{defer_note}\n\nPlease review `{handoff_file}`, update `task.md`, and execute the next phase in `{eff_exec_mode}` mode.",
    })
    bridge_response = _post_bridge(bridge_payload)
    bridge_ok = bool(bridge_response.get("ok"))
    hid = str(ctx["ticket"].get("handoff_id") or "")
    if hid: mark_ticket_status(cfg.AGY_BG_DIR, hid, "IN_WORK" if bridge_ok else "STAGED", conversation_id=conv_id, job_id=job_id, claim_method="headless_wakeup", retire_after_closeout=defer_retire)

    job_meta: dict[str, Any] = {"job_id": job_id, "handoff_id": hid, "conversation_id": conv_id, "conversation_title": conv_title, "project_id": eff_pid, "project_name": eff_pname, "workspace_path": eff_ws, "routing_reason": ctx["routing_reason"], "started_at": ts_now, "execution_mode": eff_exec_mode, "handoff_mode": eff_handoff_mode, "workflow_ids": ctx.get("workflow_ids", []), "workflow_delta": ctx.get("workflow_delta", ""), "allow_chained_publish": allow_chained_publish, "model": model, "active_mainchat_model": doc["main_model_info"], "effort": effort, "use_worktree": use_worktree, "mode": sess_mode, "other_running_sessions": other_writers, "modular_hygiene_enforced": apply_hygiene, "customization_scope_info": doc["cust_scope_info"], "bridge_response": bridge_response}
    if defer_retire: job_meta["retire_after_closeout"] = True
    (cfg.AGY_BG_DIR / f"{job_id}.json").write_text(json.dumps(scrub_nxl_tokens(job_meta), indent=2) + "\n", encoding="utf-8")
    guidance = _handoff_guidance("handoff_launch" if bridge_ok else "blocked_decision", f"Handoff {hid} delivered for {eff_pname or ctx.get('repo_slug', '')} and session resumed in background. Do NOT chain a second MCP tool after a successful response." if bridge_ok else f"Host bridge wakeup failed ({bridge_response.get('error', 'bridge error')}); handoff {hid} remains staged at {handoff_file} for manual pickup.", include_card=not bridge_ok)
    t_stat2 = "IN_WORK" if bridge_ok else "STAGED"
    out: dict[str, Any] = {"ok": bridge_ok, "status": "RESUMED" if bridge_ok else "FAILED", "handoff_id": hid, "handoff_status": t_stat2, "ticket_status": t_stat2, "resumed": bridge_ok, "write_mode": ctx["write_mode"], "chars_written": len(body_clean), "execution_mode": eff_exec_mode, "modular_hygiene_enforced": apply_hygiene, "customization_scope_info": doc["cust_scope_info"], "active_mainchat_model": doc["main_model_info"], "job_id": job_id, "conversation_id": conv_id, "conversation_title": conv_title, "project_id": eff_pid, "project_name": eff_pname, "workspace_path": eff_ws, "routing_reason": ctx["routing_reason"], "mode": sess_mode, "other_running_sessions": other_writers, "handoff_mode": eff_handoff_mode, "workflow_ids": ctx.get("workflow_ids", []), "workflow_delta": ctx.get("workflow_delta", ""), "allow_chained_publish": allow_chained_publish, "handoff_file": str(handoff_file), "launch_card_required": not bridge_ok, "assistant_guidance": guidance, "bridge_response": bridge_response}
    attach_recommended_setup(out, handoff_id=hid, execution_mode=eff_exec_mode, handoff_mode=eff_handoff_mode, quota_info=doc.get("quota_snapshot"), workspace=eff_ws, conv_id=conv_id, wave_label=ctx.get("wave_label", ""), title=ctx["title_clean"], create_new_session=False, target_agent_role=str(ctx.get("target_agent_role") or ""))
    out["suggested_actions"] = build_suggested_actions("in_flight" if bridge_ok else "ready_to_run", target=eff_pname or ctx.get("repo_slug", "task"), conv_id=conv_id, is_running=bridge_ok, handoff_id=hid, execution_mode=eff_exec_mode, task_size_hint=eff_handoff_mode, handoff_mode=(eff_handoff_mode if bridge_ok else ""), api_budget_ok=out["recommended_setup"]["api_budget_ok"], launcher_api_capable=out["recommended_setup"]["launcher_api_capable"])
    warn_multi = f"Note: {len(other_writers)} other conversation(s) targeting this workspace are currently running; consider use_worktree=True for parallel edits." if (other_writers and not use_worktree) else ""
    out.update({k: v for k, v in (("wave_label", ctx.get("wave_label")), ("retire_after_closeout", defer_retire), ("coerced_from_fast", bool(ctx.get("coerced_from_fast"))), ("execution_mode_advisory", ctx["execution_mode_advisory"]), ("concurrent_writer_warning", warn_multi), ("size_warning", ctx["size_warning"]), ("handoff_advisory", ctx.get("handoff_advisory"))) if v})
    return json.dumps(scrub_nxl_tokens(out), indent=2)


def _stage_or_run_existing_session(conv_id: str, routing_reason: str, base_ctx: dict[str, Any], force_interrupt: bool, resume_headless: bool, active_ws: str) -> str:
    """Stage or headlessly resume an existing Antigravity conversation."""
    scratch_dir = cfg.AGY_BRAIN_DIR / conv_id / "scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    conv_title, quick_st = cfg.SESSION_STATE.get("session_title_map", {}).get(conv_id, ""), _get_selected_session_quick_status(conv_id)
    other_writers = quick_st.get("other_running_sessions", [])
    eff_handoff_mode, allow_chained_publish, defer_retire = base_ctx["eff_handoff_mode"], base_ctx["allow_chained_publish"], bool(base_ctx.get("retire_after_closeout"))
    if resume_headless and not force_interrupt:
        mutex_check = check_inflight_handoff_mutex(conv_id, cfg.AGY_BG_DIR, quick_st, max_age_seconds=300)
        if mutex_check:
            return json.dumps(scrub_nxl_tokens({"ok": False, "status": "ALREADY_RUNNING", "conversation_id": conv_id, "conversation_title": conv_title, "active_job_id": mutex_check["active_job_id"], "elapsed_seconds": mutex_check["elapsed_seconds"], "started_at": mutex_check["started_at"], "handoff_mode": eff_handoff_mode, "allow_chained_publish": allow_chained_publish, "launch_card_required": False, "assistant_guidance": _handoff_guidance("status_checkin", f"Target session for {base_ctx.get('eff_pname') or base_ctx.get('repo_slug', '')} is currently RUNNING with an active background job (< 300s). Call load_session_into_gemini to inspect progress, or pass force_interrupt=True to override.", include_card=False), "suggested_actions": build_suggested_actions("in_flight", target=base_ctx.get("repo_slug", ""), conv_id=conv_id, is_running=True, handoff_mode=eff_handoff_mode, avg_step_seconds=quick_st.get("avg_step_seconds")), "message": mutex_check["message"]}), indent=2)

    if base_ctx.get("retire_session") and not defer_retire: record_session_retirement(conv_id, cfg.AGY_BRAIN_DIR)
    doc, body_clean, title_clean, repo_slug = base_ctx["doc"], scrub_nxl_text(base_ctx["body_clean"]), scrub_nxl_text(base_ctx["title_clean"]), base_ctx["repo_slug"]
    eff_ws, eff_pid, eff_pname = base_ctx["eff_ws"], base_ctx["eff_pid"], base_ctx["eff_pname"]
    handoff_file = scratch_dir / "gemini_research_handoff.md"
    write_mode = _write_or_append_scratch(handoff_file, doc["full_content"], body_clean, base_ctx["baton_block"], doc["interjection_block"], base_ctx["ts_now"], base_ctx["is_resume_staged"], base_ctx["append_to_existing"])
    resumed_tid = base_ctx["resumed_ticket_id"]
    ticket = {"handoff_id": resumed_tid, "status": "STAGED", "superseded_ids": []} if resumed_tid else record_handoff_ticket(cfg.AGY_BG_DIR, full_markdown=doc["full_content"], chars_written=len(body_clean), repo_slug=repo_slug, title=title_clean, project_id=eff_pid, project_name=eff_pname, workspace_path=eff_ws or active_ws, target_conversation_id=conv_id, execution_mode=base_ctx["eff_exec_mode"], handoff_mode=eff_handoff_mode, allow_chained_publish=allow_chained_publish, initial_status="STAGED", supersede_handoff_id=base_ctx["supersede_handoff_id"], append_to_existing=base_ctx["append_to_existing"], retire_after_closeout=defer_retire, workflow_ids=base_ctx.get("workflow_ids", []), workflow_delta=base_ctx.get("workflow_delta", ""), wave_label=base_ctx.get("wave_label", ""), target_agent_role=str(base_ctx.get("target_agent_role") or ""))
    sess_mode, eff_conv_ws = ("WORKTREE" if base_ctx["use_worktree"] else ("MAIN WRITER" if resume_headless else str(quick_st.get("mode") or "MAIN TREE"))), (eff_ws or active_ws)
    pin_session_context(conv_id, title=conv_title, project_id=eff_pid, project_name=eff_pname, workspace=eff_conv_ws, mode=sess_mode, last_tool="send_handoff_and_resume", set_default=False)
    lease_id, lease_pid = str(base_ctx.get("lease_id") or ""), str(base_ctx.get("lease_project_id") or "")
    if lease_id and conv_id and eff_pid and eff_pid == lease_pid: append_handoff_session_id(None, lease_id, conv_id)
    if not resume_headless:
        hid, sup_note = str(ticket["handoff_id"]), (f" (superseded {', '.join(ticket['superseded_ids'])})" if ticket.get("superseded_ids") else "")
        out_local: dict[str, Any] = {"ok": True, "status": "STAGED_ONLY", "handoff_id": hid, "handoff_status": "STAGED", "ticket_status": "STAGED", "superseded_ids": ticket.get("superseded_ids", []), "repo_slug": repo_slug, "resumed": False, "write_mode": write_mode, "chars_written": len(body_clean), "execution_mode": base_ctx["eff_exec_mode"], "modular_hygiene_enforced": base_ctx["apply_hygiene"], "handoff_mode": eff_handoff_mode, "workflow_ids": base_ctx.get("workflow_ids", []), "workflow_delta": base_ctx.get("workflow_delta", ""), "allow_chained_publish": allow_chained_publish, "customization_scope_info": doc["cust_scope_info"], "active_mainchat_model": doc["main_model_info"], "conversation_id": conv_id, "conversation_title": conv_title, "project_id": eff_pid, "project_name": eff_pname or repo_slug, "workspace_path": eff_conv_ws, "routing_reason": routing_reason, "mode": sess_mode, "other_running_sessions": other_writers, "handoff_file": str(handoff_file), "ticket_file": str(ticket.get("handoff_file") or ""), "launch_card_required": True, "assistant_guidance": _handoff_guidance("handoff_launch", f"Handoff `{hid}`{sup_note} is staged (UNCLAIMED) for {eff_pname or repo_slug} ({title_clean}). Keep your opening sentence short."), "message": f"Research handoff staged as {hid}{sup_note} ({len(body_clean)} chars) without headless wakeup."}
        attach_recommended_setup(out_local, handoff_id=hid, execution_mode=base_ctx["eff_exec_mode"], handoff_mode=eff_handoff_mode, quota_info=doc.get("quota_snapshot"), workspace=eff_conv_ws, conv_id=conv_id, wave_label=base_ctx.get("wave_label", ""), title=title_clean, create_new_session=False, target_agent_role=str(base_ctx.get("target_agent_role") or ""))
        out_local["suggested_actions"] = build_suggested_actions("ready_to_run", target=repo_slug, conv_id=conv_id, handoff_id=hid, execution_mode=base_ctx["eff_exec_mode"], task_size_hint=eff_handoff_mode, api_budget_ok=out_local["recommended_setup"]["api_budget_ok"], launcher_api_capable=out_local["recommended_setup"]["launcher_api_capable"])
        out_local.update({k: v for k, v in (("wave_label", base_ctx.get("wave_label")), ("retire_after_closeout", defer_retire), ("coerced_from_fast", bool(base_ctx.get("coerced_from_fast"))), ("execution_mode_advisory", base_ctx["execution_mode_advisory"]), ("size_warning", base_ctx["size_warning"]), ("handoff_advisory", base_ctx.get("handoff_advisory"))) if v})
        if base_ctx.get("cross_lane_staged"): out_local["cross_lane_staged"], out_local["caller_project"] = True, base_ctx.get("caller_project", "")
        return json.dumps(scrub_nxl_tokens(out_local), indent=2)
    return _run_headless_existing_session({**base_ctx, "conv_id": conv_id, "conv_title": conv_title, "eff_ws": eff_conv_ws, "handoff_file": handoff_file, "write_mode": write_mode, "other_writers": other_writers, "sess_mode": sess_mode, "routing_reason": routing_reason, "ticket": ticket})


def _evaluate_target_session(
    conv_id: str, *, is_close: bool, workspace_path: str, raw_caller_body: str,
    session_continuity: str, allow_chained_publish: bool, retire_session: bool, is_resume_staged: bool,
) -> tuple[str, str, bool, str]:
    """Check retirement and rollover posture for an existing conversation."""
    if is_session_retired(conv_id, cfg.AGY_BRAIN_DIR) and not is_close:
        return "", f"retired_session_reset_from_{conv_id[:8]}", True, conv_id
    tgt_st = _get_selected_session_quick_status(conv_id)
    tgt_ws = str(tgt_st.get("workspace_path") or workspace_path or "")
    posture_info = evaluate_rollover_posture(
        conv_id, ws_path=tgt_ws, brain_dir=cfg.AGY_BRAIN_DIR,
        step_count=int(tgt_st.get("step_count") or 0), compaction_count=int(tgt_st.get("compaction_count") or 0),
        context_exceeded=bool(tgt_st.get("context_exceeded") or check_context_exceeded(conv_id, cfg.AGY_BRAIN_DIR)),
        continuity=session_continuity, research_markdown="" if is_resume_staged else raw_caller_body,
        allow_chained_publish=allow_chained_publish, retire_session=retire_session,
    )
    if posture_info.get("should_rollover"):
        return "", f"auto_promoted_rollover_from_{conv_id[:8]} ({posture_info['posture']}, steps={posture_info['step_count']}, continuity={posture_info.get('continuity')})", True, conv_id
    return conv_id, "", False, ""


def _hydrate_resume_staged(
    *, explicit_hid: str, rollover_ref_cid: str, pre_slug: str, pre_ws: str, workspace_path: str, eff_project_arg: str, implicit_hid_repo: str,
    session_title: str, project_name: str, repo_hint: str, create_new_project: bool, default_branch: str, session_identifier: str,
    raw_hm: str = "feature_update", raw_exec_mode: str = "auto", lease_project_id: str = "", lease_project_name: str = "", lease: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve staged handoff ticket content (preserving staged lifecycle modes) or brain scratch fallback."""
    staged_tk = resolve_staged_ticket_for_resume(cfg.AGY_BG_DIR, handoff_id=explicit_hid, conv_id=rollover_ref_cid, repo_slug=pre_slug if (workspace_path or eff_project_arg or implicit_hid_repo or session_title or rollover_ref_cid) else "", workspace_path=pre_ws if (workspace_path or rollover_ref_cid) else "")
    if staged_tk:
        if lease is not None:
            if (err_tk := validate_lease_scope_targets(lease, ticket=staged_tk, session_identifier=session_identifier)): return {"mismatch_error": err_tk}
        elif not ticket_matches_lease(staged_tk, lease_project_id, lease_project_name):
            return {"mismatch_error": {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Staged handoff {staged_tk.get('handoff_id', '')!r} does not match lease project {lease_project_name or lease_project_id!r}."}}
        resumed_tid, body_clean = str(staged_tk["handoff_id"]), scrub_nxl_text(_unwrap_staged_handoff_markdown(Path(str(staged_tk["handoff_file"])).read_text(encoding="utf-8", errors="replace")))
        ws, title = workspace_path or str(staged_tk.get("workspace_path") or ""), session_title or str(staged_tk.get("title") or "")
        pid, pname, slug = str(staged_tk.get("project_id") or ""), str(staged_tk.get("project_name") or ""), str(staged_tk.get("repo_slug") or "")
        if not project_name and pname and pname != "general" and not staged_tk.get("target_conversation_id"):
            project_name = pname
        if not repo_hint and slug and slug != "general" and not staged_tk.get("target_conversation_id"):
            repo_hint = slug
        staged_hm, staged_em = str(staged_tk.get("handoff_mode") or "").strip().lower(), str(staged_tk.get("execution_mode") or "").strip().lower()
        return {
            "resumed_tid": resumed_tid, "body_clean": body_clean, "ws": ws, "title": title, "pid": pid, "project_name": project_name, "repo_hint": repo_hint,
            "cnp": bool(create_new_project or staged_tk.get("create_new_project")), "branch": default_branch or str(staged_tk.get("default_branch") or ""),
            "force_new": bool(not staged_tk.get("target_conversation_id") and not session_identifier),
            "handoff_mode": MODE_MAPPING.get(staged_hm, staged_hm) if (raw_hm in ("", "feature_update") and staged_hm) else MODE_MAPPING.get(raw_hm, "feature_update"),
            "exec_mode": "fast" if (raw_exec_mode in ("", "auto") and staged_em == "fast") else (raw_exec_mode or "auto"),
            "retire_after_closeout": bool(staged_tk.get("retire_after_closeout")), "workflow_ids": staged_tk.get("workflow_ids", []), "workflow_delta": staged_tk.get("workflow_delta", ""), "target_agent_role": str(staged_tk.get("target_agent_role") or ""),
        }
    body_fallback = ""
    if rollover_ref_cid:
        if not conv_matches_lease(rollover_ref_cid, lease_project_id, lease_project_name, lease=lease):
            return {"mismatch_error": {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": f"Session {rollover_ref_cid[:8]!r} does not match lease project {lease_project_name or lease_project_id!r}."}}
        scratch_md = cfg.AGY_BRAIN_DIR / rollover_ref_cid / "scratch" / "gemini_research_handoff.md"
        if scratch_md.is_file():
            body_fallback = scrub_nxl_text(_unwrap_staged_handoff_markdown(scratch_md.read_text(encoding="utf-8", errors="replace")))
    return {"resumed_tid": "", "body_clean": body_fallback, "ws": workspace_path, "title": session_title, "pid": "", "project_name": project_name, "repo_hint": repo_hint, "cnp": create_new_project, "branch": default_branch, "force_new": False, "handoff_mode": MODE_MAPPING.get(raw_hm, "feature_update"), "exec_mode": raw_exec_mode, "retire_after_closeout": False, "workflow_ids": [], "workflow_delta": "", "target_agent_role": ""}


def _snapshot_session_state() -> tuple[str, str, list[str], str]:
    return (str(cfg.SESSION_STATE.get("selected_session") or ""), str(cfg.SESSION_STATE.get("selected_workspace") or ""), list(cfg.SESSION_STATE.get("selected_workspace_uris") or []), str(cfg.SESSION_STATE.get("selected_project") or ""))


def _restore_session_selection(snap: tuple[str, str, list[str], str]) -> None:
    cfg.SESSION_STATE["selected_session"], cfg.SESSION_STATE["selected_workspace"], cfg.SESSION_STATE["selected_workspace_uris"], cfg.SESSION_STATE["selected_project"] = snap


def _abort_handoff(snap: tuple[str, str, list[str], str], payload: dict[str, Any]) -> str:
    _restore_session_selection(snap)
    return json.dumps(scrub_nxl_tokens(payload), indent=2)


def _resolve_handoff_baton(conv_id: str, rollover_ref_cid: str, create_new_session: bool, create_new_project: bool, edit_scope_clean: str, active_ws: str) -> str:
    """Extract prior-session baton only on validated rollover or context-heavy continuation."""
    if create_new_session and rollover_ref_cid and not create_new_project and edit_scope_clean != "global":
        return extract_prior_session_baton(rollover_ref_cid, cfg.AGY_BRAIN_DIR, ws_path=active_ws)
    if conv_id:
        tgt_st2 = _get_selected_session_quick_status(conv_id)
        if int(tgt_st2.get("step_count") or 0) >= 350 or bool(tgt_st2.get("context_exceeded") or check_context_exceeded(conv_id, cfg.AGY_BRAIN_DIR)):
            return extract_prior_session_baton(conv_id, cfg.AGY_BRAIN_DIR, ws_path=active_ws)
    return ""


_API_TARGET_RE = re.compile(r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.(?:py|js|ts|tsx|jsx|html|css|json|ya?ml|toml|md|txt|sql|sh|ini|cfg|csv))(?::\d+(?:-\d+)?|#L\d+(?:-L?\d+)?)?(?=$|[\s`'\"\),;:>\]])", re.I)


def _extract_api_target_files(body_clean: str, ws_path: str, explicit_targets: Any = None) -> list[str]:
    """Extract bounded, non-sensitive workspace-relative target files from context or handoff markdown."""
    cands: list[str] = list(explicit_targets) if isinstance(explicit_targets, (list, tuple)) else ([x.strip() for x in str(explicit_targets).split(",") if x.strip()] if explicit_targets else [])
    cands.extend(m.group(1) for m in _API_TARGET_RE.finditer(body_clean or ""))
    ws_cand = Path(ws_path).expanduser() if ws_path else None
    ws_root = ws_cand.resolve() if (ws_cand and not ws_cand.is_symlink() and ws_cand.is_dir()) else None
    out: list[str] = []
    for raw in cands:
        if ws_root is not None:
            rel, res, err = _validate_target_path(ws_root, str(raw or ""))
            if err or not rel or not res or not res.is_file():
                continue
        else:
            rel_s = str(raw or "").strip().replace("\\", "/")
            p = Path(rel_s)
            parts = [pt for pt in p.parts if pt not in ("", ".")]
            if not rel_s or "\x00" in rel_s or rel_s.startswith("/") or p.is_absolute() or ".." in p.parts or not parts or ".git" in parts or any(is_sensitive_filename(pt) for pt in parts):
                continue
            rel = "/".join(parts)
        if rel not in out:
            out.append(rel)
        if len(out) >= MAX_TARGET_FILES:
            break
    return out

def _ws_matches_lease_ws(target_ws: str, lease_ws: str) -> bool:
    tc, lc = _strip_ws_uri(target_ws), _strip_ws_uri(lease_ws)
    if not tc or not lc: return False
    try: return (t := Path(tc).expanduser().resolve()) == (l := Path(lc).expanduser().resolve()) or t.is_relative_to(l)
    except OSError: return False

def _check_handoff_scope_and_lane(state_snap: tuple[str, str, list[str], str], caller_project: str, eff_pid: str, eff_pname: str, repo_slug: str, lease_pid: str, lease_pname: str, resume_headless: bool, allow_chained_publish: bool, use_api_run: bool, target_ws: str, err_msg: str, lease_ws: str = "") -> tuple[dict[str, Any] | None, bool, str]:
    """Verify lease project match and home-lane guard before dispatch."""
    pid_ok = bool(eff_pid and (eff_pid == lease_pid or canonical_project_matches(eff_pid, lease_pid, lease_pname)))
    ws_ok = canonical_project_matches(target_ws or eff_pname or repo_slug, lease_pid, lease_pname) or _ws_matches_lease_ws(target_ws, lease_ws)
    if not ((pid_ok and (not target_ws or ws_ok)) if eff_pid else ws_ok):
        return None, allow_chained_publish, _abort_handoff(state_snap, {"ok": False, "status": "LEASE_SCOPE_MISMATCH", "error": err_msg})
    guard = enforce_home_lane_handoff_guard(caller_project, eff_pid, eff_pname, repo_slug, resume_headless, allow_chained_publish, target_ws=target_ws)
    if not guard["ok"]:
        return None, allow_chained_publish, _abort_handoff(state_snap, guard)
    return guard, (False if use_api_run else bool(guard["allow_chained_publish"])), ""


def _run_background_api_handoff(ctx: dict[str, Any], conv_id: str) -> str:
    """Dispatch a bounded handoff on the Gemini API Budget without waking Antigravity IDE."""
    api_model = "carbon" if str(ctx["model"]).strip().lower() in ("carbon", "gemini-4-carbon") else "hydrogen"
    target_files = _extract_api_target_files(ctx["body_clean"], ctx["eff_ws"], ctx.get("target_files"))
    task_kind = "verify" if (ctx["eff_handoff_mode"] == "release_closeout" or not target_files) else "surgical"
    api_res = dispatch_background_api_run({
        "task_kind": task_kind, "model": api_model, "prompt": scrub_nxl_text(ctx["body_clean"]),
        "workspace_path": ctx["eff_ws"], "project_id": ctx["eff_pid"], "project_name": ctx["eff_pname"],
        "target_files": target_files, "wave_label": ctx.get("wave_label", ""), "handoff_id": ctx.get("resumed_ticket_id") or "", "async": True,
    }, bg_dir=cfg.AGY_BG_DIR)
    api_ok = bool(api_res.get("ok"))
    is_queued = api_ok and (str(api_res.get("status") or "").upper() == "QUEUED" or bool(api_res.get("async")))
    out_status = ("QUEUED_API_BUDGET" if is_queued else "RESUMED_API_BUDGET") if api_ok else str(api_res.get("status") or "FAILED_API_BUDGET")
    job_id, tk_status = str(api_res.get("job_id") or ""), (("IN_WORK" if is_queued else "COMPLETED") if api_ok else "STAGED")
    resumed_tid, defer_retire = str(ctx.get("resumed_ticket_id") or ""), bool(ctx.get("retire_after_closeout"))
    if resumed_tid:
        ticket = mark_ticket_status(cfg.AGY_BG_DIR, resumed_tid, tk_status, conversation_id=conv_id, job_id=job_id, claim_method="background_api_run", retire_after_closeout=defer_retire) or {"handoff_id": resumed_tid, "status": tk_status}
    else:
        ticket = record_handoff_ticket(cfg.AGY_BG_DIR, full_markdown=ctx["doc"]["full_content"], chars_written=len(ctx["body_clean"]), repo_slug=ctx["repo_slug"], title=ctx["title_clean"], project_id=ctx["eff_pid"], project_name=ctx["eff_pname"], workspace_path=ctx["eff_ws"], target_conversation_id=conv_id, rollover_from=ctx["auto_rollover_from"], execution_mode=ctx["eff_exec_mode"], handoff_mode=ctx["eff_handoff_mode"], allow_chained_publish=False, initial_status=tk_status, claimed_by_conversation_id="background_api_run" if api_ok else "", job_id=job_id, supersede_handoff_id=ctx["supersede_handoff_id"], append_to_existing=ctx["append_to_existing"], create_new_project=bool(ctx.get("create_new_project")), default_branch=str(ctx.get("default_branch") or "main"), retire_after_closeout=defer_retire, workflow_ids=ctx.get("workflow_ids", []), workflow_delta=ctx.get("workflow_delta", ""), wave_label=ctx.get("wave_label", ""), target_agent_role=str(ctx.get("target_agent_role") or ""))
    out: dict[str, Any] = {
        "ok": api_ok, "status": out_status, "execution_target": "background_api_run", "handoff_id": str(ticket.get("handoff_id") or resumed_tid),
        "handoff_status": tk_status, "ticket_status": tk_status, "resumed": api_ok, "job_id": job_id, "conversation_id": conv_id,
        "project_id": ctx["eff_pid"], "project_name": ctx["eff_pname"], "workspace_path": ctx["eff_ws"], "allow_chained_publish": False,
        "execution_mode": ctx["eff_exec_mode"], "handoff_mode": ctx["eff_handoff_mode"], "handoff_file": str(ticket.get("handoff_file") or ""),
        "api_run": api_res, "launch_card_required": False, "assistant_guidance": _handoff_guidance("handoff_launch" if api_ok else "blocked_decision", f"Background API run {out_status} for {ctx['eff_pname'] or ctx['repo_slug']} ({ticket.get('handoff_id') or resumed_tid}).", include_card=False),
    }
    if not api_ok and api_res.get("error"): out["error"] = api_res["error"]
    return json.dumps(scrub_nxl_tokens(out), indent=2)


@mcp.tool(annotations=HANDOFF_ANNOTATIONS, output_schema=None)
def send_handoff_and_resume(
    research_markdown: str, resume_headless: bool = False, execution_mode: str = "auto", handoff_mode: str = "feature_update",
    allow_chained_publish: bool = False, force_interrupt: bool = False, model: str = "pro", effort: str = "high",
    use_worktree: bool = False, create_new_session: bool = False, create_new_project: bool = False, default_branch: str = "",
    session_identifier: str = "", session_title: str = "", project_name: str = "", repo_hint: str = "",
    workspace_path: str = "", handoff_id: str = "", supersede_handoff_id: str = "", append_to_existing: bool = False,
    enforce_modular_hygiene: bool = True, activate_skills: str = "", target_agent_role: str = "",
    customization_edit_scope: str = "none", session_continuity: str = "auto", retire_session: bool = False,
    workflow_ids: str = "", workflow_delta: str = "auto", user_terms: str = "", caller_project: str = "", wave_label: str = "",
    execution_target: str = "ide", spoken_passphrase: str = "", lease_token: str = "", lease_hours: int = 0,
) -> str:
    """Stage or resume handoff."""
    ok_l, err_l, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, caller_project=caller_project, required_scope="read_handoff", touch=True)
    if not ok_l or not lease: return err_l or lease_error_json("LEASE_DENIED", "Lease denied.")
    if isinstance(lease_hours, bool) or lease_hours not in (0, 1, 2, 4, 8, 12): return lease_error_json("INVALID_LEASE_DURATION", "lease_hours must be 0, 1, 2, 4, 8, or 12.")
    caller_gave_ws, eff_project_arg, lease_pid, lease_pname = bool((workspace_path or "").strip()), (project_name or repo_hint).strip(), str(lease.get("project_id") or ""), str(lease.get("project_name") or "")
    ts_now, apply_hygiene = datetime.now(timezone.utc).isoformat(), bool(ENFORCE_MODULAR_HYGIENE and enforce_modular_hygiene)
    raw_hm, raw_exec_mode = (handoff_mode or "feature_update").strip().lower(), (execution_mode or "auto").strip().lower()
    use_api_run = bool(resume_headless and (execution_target or "ide").strip().lower().replace("-", "_") == "background_api_run")
    if use_api_run: allow_chained_publish = False
    eff_handoff_mode = MODE_MAPPING.get(raw_hm, "feature_update")
    execution_mode_advisory = "execution_mode='plan' was explicitly requested with allow_chained_publish=True and resume_headless=True; headless runs in 'plan' mode pause after planning." if (raw_exec_mode == "plan" and allow_chained_publish and resume_headless) else ""
    raw_caller_body = scrub_nxl_text((research_markdown or "").strip())
    explicit_hid = canonicalize_handoff_id(handoff_id or (raw_caller_body if raw_caller_body.upper().startswith("RESUME_STAGED:") else ""))
    is_resume_staged = bool(raw_caller_body.upper().startswith("RESUME_STAGED") or (resume_headless and not raw_caller_body))
    size_warning = f"research_markdown was {len(raw_caller_body)} chars (recommended <= 24,000 chars per call)." if (not is_resume_staged and len(raw_caller_body) > 24000) else ""
    state_snap, pre_staged = _snapshot_session_state(), (resolve_staged_ticket_for_resume(cfg.AGY_BG_DIR, handoff_id=explicit_hid) if (is_resume_staged and explicit_hid) else None)
    if pre_staged and (err_pre := validate_lease_scope_targets(lease, ticket=pre_staged, session_identifier=session_identifier)): return _abort_handoff(state_snap, err_pre)
    is_pure_closeout = bool((eff_handoff_mode == "release_closeout" or (pre_staged and pre_staged.get("handoff_mode") == "release_closeout")) and not create_new_project)
    retire_in_place = bool(retire_session and not create_new_session)
    is_close = bool(is_pure_closeout or retire_in_place or is_closeout_intent(raw_caller_body, retire_in_place, session_continuity) or (pre_staged and pre_staged.get("retire_after_closeout")))
    implicit_hid_repo = explicit_hid.rsplit("-", 1)[0] if (explicit_hid and not session_identifier and not workspace_path and not eff_project_arg) else ""
    if (caller_project or "").strip() and any(((workspace_path or "").strip(), eff_project_arg, implicit_hid_repo, pre_staged)):
        pre_guard = enforce_home_lane_handoff_guard(caller_project, str((pre_staged or {}).get("project_id") or ""), str((pre_staged or {}).get("project_name") or eff_project_arg or ""), str((pre_staged or {}).get("repo_slug") or eff_project_arg or implicit_hid_repo or ""), resume_headless, allow_chained_publish, target_ws=str((workspace_path or "").strip() or (pre_staged or {}).get("workspace_path") or ""))
        if not pre_guard["ok"]: return json.dumps(scrub_nxl_tokens(pre_guard), indent=2)
    resolved_conv_id, routing_reason, auto_rollover_from = "", "create_new_session", ""
    if not create_new_session and (resume_headless or session_identifier):
        resolved_conv_id, routing_reason = _resolve_target_session_for_handoff(session_identifier=session_identifier, workspace_path=workspace_path, project_name=eff_project_arg or implicit_hid_repo, session_title=session_title, activate_skills=activate_skills, research_markdown="" if is_resume_staged else raw_caller_body, persist=False, update_selection=False, lease_conv_id=str(lease.get("session_id") or ""), lease_project_id=lease_pid, lease_project_name=lease_pname, lease_zero_session=(not _extract_session_ids(lease) and not bool(lease.get("standing"))))
        if (resolved_conv_id or session_identifier.strip()) and (err_cid := validate_lease_scope_targets(lease, conv_id=resolved_conv_id, session_identifier=session_identifier)): return _abort_handoff(state_snap, err_cid)
        if resolved_conv_id:
            resolved_conv_id, extra_reason, create_new_session, auto_rollover_from = _evaluate_target_session(resolved_conv_id, is_close=is_close, workspace_path=workspace_path, raw_caller_body=raw_caller_body, session_continuity=session_continuity, allow_chained_publish=allow_chained_publish, retire_session=retire_in_place, is_resume_staged=is_resume_staged)
            routing_reason = extra_reason or routing_reason
    conv_id, body_clean, resumed_ticket_id, tk_pid, staged_defer_retire = ("" if create_new_session else resolved_conv_id), raw_caller_body, "", "", False
    rollover_ref_cid = conv_id or auto_rollover_from or (_resolve_session_identifier(session_identifier.strip()) if (create_new_session and session_identifier.strip() and not create_new_project) else "")
    if (rollover_ref_cid or session_identifier.strip()) and (err_ref := validate_lease_scope_targets(lease, conv_id=rollover_ref_cid, session_identifier=session_identifier)): return _abort_handoff(state_snap, err_ref)
    lease_sid, no_caller_target = str(lease.get("session_id") or "").strip(), not (workspace_path or eff_project_arg or implicit_hid_repo)
    lease_seed_ws = resolve_lease_workspace(lease) if (lease_pid and not lease_sid and no_caller_target) else ""
    pre_body = "" if is_resume_staged else raw_caller_body
    pre_ws_seed = workspace_path or (resolve_lease_fallback_ws(workspace_path, eff_project_arg, implicit_hid_repo, rollover_ref_cid, session_title, activate_skills, pre_body, bool(extract_markdown_target_path(pre_body)), lease) if lease_seed_ws else "")
    pre_ws, _, _, pre_slug = _infer_workspace_and_project(pre_ws_seed, eff_project_arg or implicit_hid_repo, session_title, activate_skills, pre_body, rollover_ref_cid or (lease_sid if (no_caller_target and not create_new_project) else ""))
    caller_cnp = bool(create_new_project)
    if is_resume_staged:
        hyd = _hydrate_resume_staged(explicit_hid=explicit_hid, rollover_ref_cid=rollover_ref_cid, pre_slug=pre_slug, pre_ws=pre_ws, workspace_path=workspace_path, eff_project_arg=eff_project_arg, implicit_hid_repo=implicit_hid_repo, session_title=session_title, project_name=project_name, repo_hint=repo_hint, create_new_project=create_new_project, default_branch=default_branch, session_identifier=session_identifier, raw_hm=raw_hm, raw_exec_mode=raw_exec_mode, lease_project_id=lease_pid, lease_project_name=lease_pname, lease=lease)
        if hyd.get("mismatch_error"): return _abort_handoff(state_snap, hyd["mismatch_error"])
        if not hyd["body_clean"]: return _abort_handoff(state_snap, {"ok": False, "status": "NO_STAGED_HANDOFF_FOR_REPO", "error": f"No matching STAGED handoff found for '{explicit_hid or pre_slug}'. Pass handoff_id='<repo>-01' or provide research_markdown."})
        resumed_ticket_id, body_clean, workspace_path, session_title, tk_pid, project_name, repo_hint, create_new_project, default_branch, eff_handoff_mode, raw_exec_mode, staged_defer_retire = hyd["resumed_tid"], hyd["body_clean"], hyd["ws"], hyd["title"], hyd["pid"], hyd["project_name"], hyd["repo_hint"], hyd["cnp"], hyd["branch"], hyd["handoff_mode"], hyd["exec_mode"], bool(hyd.get("retire_after_closeout"))
        workflow_ids, workflow_delta = (workflow_ids or ",".join(hyd.get("workflow_ids") or [])), (workflow_delta if workflow_delta != "auto" else (hyd.get("workflow_delta") or "auto"))
        wave_label, target_agent_role = wave_label or str((pre_staged or {}).get("wave_label") or ""), target_agent_role or str(hyd.get("target_agent_role") or "")
        is_pure_closeout, is_close = bool((eff_handoff_mode == "release_closeout") and not create_new_project), bool(is_close or eff_handoff_mode == "release_closeout" or staged_defer_retire)
        if hyd["force_new"]: create_new_session, conv_id = True, ""
    if use_api_run and is_prototype_dispatch(eff_handoff_mode, target_agent_role): return _abort_handoff(state_snap, {"ok": False, "status": "PROTOTYPE_API_RUN_UNSUPPORTED", "error": "Prototype dispatches require IDE worktree execution, not background_api_run."})
    eff_exec_mode, coerced_from_fast, coerced_reason = resolve_execution_mode_with_reason(raw_exec_mode, eff_handoff_mode, body_clean, allow_chained_publish, resume_headless, target_agent_role=target_agent_role)
    if coerced_reason: execution_mode_advisory = f"{execution_mode_advisory} {coerced_reason}".strip()
    ws_for_tgt = workspace_path or resolve_lease_fallback_ws(workspace_path, (project_name or repo_hint).strip(), implicit_hid_repo, rollover_ref_cid, session_title, activate_skills, body_clean, bool(extract_markdown_target_path(body_clean)), lease)
    tgt = resolve_handoff_target(workspace_path=ws_for_tgt, project_name=project_name, repo_hint=repo_hint, session_title=session_title, activate_skills=activate_skills, body_clean=body_clean, conv_id=rollover_ref_cid, create_new_project=create_new_project, default_branch=default_branch, resume_headless=resume_headless, customization_edit_scope=customization_edit_scope, explicit_caller_ws=caller_gave_ws)
    if tgt["guard_error"]: return _abort_handoff(state_snap, tgt["guard_error"])
    eff_ws, eff_pid, eff_pname, repo_slug, eff_branch = tgt["eff_ws"], (tgt["eff_pid"] or tk_pid), tgt["eff_pname"], tgt["repo_slug"], tgt["default_branch"]
    guard, allow_chained_publish, chk_err = _check_handoff_scope_and_lane(state_snap, caller_project, eff_pid, eff_pname, repo_slug, lease_pid, lease_pname, resume_headless, allow_chained_publish, use_api_run, eff_ws, f"Target project {eff_pname or eff_pid or repo_slug or 'unknown'!r} does not match lease project {lease_pname or lease_pid!r}.", lease_ws=resolve_lease_workspace(lease))
    if chk_err or not guard: return chk_err
    if tgt.get("force_new_session"): create_new_session, conv_id, routing_reason = True, "", str(tgt.get("routing_reason") or routing_reason)
    active_ws, edit_scope_clean, pre_iso_cid = (eff_ws or ("" if tgt["has_target_spec"] else resolve_lease_workspace(lease))), (customization_edit_scope or "none").strip().lower(), conv_id
    conv_id, create_new_session, create_new_project, routing_reason, eff_ws, active_ws, eff_pid, eff_pname, repo_slug = apply_global_scope_isolation(edit_scope_clean=edit_scope_clean, active_ws=active_ws, conv_id=conv_id, create_new_session=create_new_session, create_new_project=create_new_project, routing_reason=routing_reason, eff_ws=eff_ws, eff_pid=eff_pid, eff_pname=eff_pname, repo_slug=repo_slug, session_title=session_title, activate_skills=activate_skills, body_clean=body_clean, persist=False)
    if edit_scope_clean == "global":
        _restore_session_selection(state_snap)
        guard, allow_chained_publish, chk_err = _check_handoff_scope_and_lane(state_snap, caller_project, eff_pid, eff_pname, repo_slug, lease_pid, lease_pname, resume_headless, allow_chained_publish, use_api_run, eff_ws or active_ws, "Global scope target does not match lease project.", lease_ws=resolve_lease_workspace(lease))
        if chk_err or not guard: return chk_err
    closeout_escalated = bool(resumed_ticket_id and not is_pure_closeout and (caller_cnp or (pre_staged and pre_staged.get("handoff_mode") == "release_closeout")))
    wf_gate = validate_handoff_workflow_gates(raw_body=body_clean, workspace_path=active_ws, eff_handoff_mode=eff_handoff_mode, create_new_project=create_new_project, workflow_ids=workflow_ids, workflow_delta=workflow_delta, user_terms=user_terms, is_pure_closeout=is_pure_closeout, is_resume_staged=bool(resumed_ticket_id), conv_id=conv_id, project_name=eff_pname or repo_slug, strict_workflow_gate=closeout_escalated)
    if wf_gate["guard_error"]: return _abort_handoff(state_snap, wf_gate["guard_error"])
    handoff_advisory = wf_gate["quality"].get("advisory", "")
    if conv_id and conv_id != pre_iso_cid and not create_new_session:
        if (err_iso := validate_lease_scope_targets(lease, conv_id=conv_id, session_identifier=session_identifier)): return _abort_handoff(state_snap, err_iso)
        conv_id, extra_iso, create_new_session, auto_rollover_from = _evaluate_target_session(conv_id, is_close=is_close, workspace_path=eff_ws, raw_caller_body=raw_caller_body, session_continuity=session_continuity, allow_chained_publish=allow_chained_publish, retire_session=bool(retire_session and not create_new_session), is_resume_staged=is_resume_staged)
        routing_reason = extra_iso or routing_reason
    baton_block = _resolve_handoff_baton(conv_id, rollover_ref_cid, create_new_session, create_new_project, edit_scope_clean, active_ws)
    eff_retire_in_place, retire_after_closeout = bool(retire_session and not create_new_session), bool(staged_defer_retire or (retire_session and not create_new_session and resume_headless and is_close))
    ret_prior_cid, ret_skip_note = maybe_retire_prior_clean_session(rollover_ref_cid, active_ws, cfg.AGY_BRAIN_DIR, retire_session=retire_session, create_new_session=create_new_session, defer_retire=retire_after_closeout)
    title_clean, wave_clean = scrub_nxl_text(session_title.strip() or _extract_markdown_heading(body_clean) or "Gemini Research Handoff"), scrub_nxl_text(str(wave_label or "").strip()[:80])
    doc = _compose_handoff_document(ts_now=ts_now, eff_exec_mode=eff_exec_mode, eff_handoff_mode=eff_handoff_mode, allow_chained_publish=allow_chained_publish, model=model, effort=effort, apply_hygiene=apply_hygiene, body_clean=body_clean, baton_block=baton_block, activate_skills=activate_skills, target_agent_role=target_agent_role, edit_scope_clean=edit_scope_clean, active_ws=active_ws, retire_session=eff_retire_in_place, is_closeout=is_close, conv_id=conv_id, retire_after_closeout=retire_after_closeout, workflow_block=wf_gate["workflow_block"])
    base_ctx = {"title_clean": title_clean, "wave_label": wave_clean, "retired_prior_session": ret_prior_cid, "retire_skipped_reason": ret_skip_note, "body_clean": body_clean, "eff_ws": eff_ws, "eff_pid": eff_pid, "eff_pname": eff_pname, "repo_slug": repo_slug, "target_exists": tgt["target_exists"], "create_new_project": create_new_project, "default_branch": eff_branch, "doc": doc, "ts_now": ts_now, "model": model, "effort": effort, "eff_exec_mode": eff_exec_mode, "eff_handoff_mode": eff_handoff_mode, "target_agent_role": target_agent_role, "workflow_ids": wf_gate["workflow_ids"], "workflow_delta": wf_gate["eff_delta"], "allow_chained_publish": allow_chained_publish, "apply_hygiene": apply_hygiene, "use_worktree": bool(use_worktree or is_prototype_dispatch(eff_handoff_mode, target_agent_role)), "baton_block": baton_block, "resumed_ticket_id": resumed_ticket_id, "auto_rollover_from": auto_rollover_from, "supersede_handoff_id": supersede_handoff_id, "append_to_existing": append_to_existing, "is_resume_staged": is_resume_staged, "execution_mode_advisory": execution_mode_advisory, "size_warning": size_warning, "handoff_advisory": handoff_advisory, "retire_session": eff_retire_in_place, "retire_after_closeout": retire_after_closeout, "coerced_from_fast": coerced_from_fast, "cross_lane_staged": bool(guard.get("cross_lane")), "caller_project": str(guard.get("caller_project") or caller_project), "lease_id": str(lease.get("lease_id") or ""), "lease_project_id": lease_pid, "lease_project_name": lease_pname}
    if use_api_run: return _run_background_api_handoff(base_ctx, conv_id)
    return (_run_headless_new_session(base_ctx) if resume_headless else _stage_new_chat_handoff(base_ctx)) if not conv_id else _stage_or_run_existing_session(conv_id, routing_reason, base_ctx, force_interrupt, resume_headless, active_ws)
