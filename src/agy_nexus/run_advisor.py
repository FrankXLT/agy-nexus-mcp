#!/usr/bin/env python3
"""agy_nexus.run_advisor — Proportional Launch Path, Dual-Pool Advisor & 4-Line Launch Card (WF-01/02/05)."""
from __future__ import annotations

import math
from pathlib import Path
import re
from typing import Any

from agy_nexus.role_aliases import PARTNER_CANONICAL_ROLES, resolve_canonical_role

COMMON_TERMS: tuple[str, ...] = (
    "Nexus Server",
    "Praxis IDE Tools",
    "Agy Launcher",
    "Gemini IDE Pool",
    "Partner IDE Pool",
    "Gemini API Budget",
    "API Code Review",
    "Staged IDE Build",
    "Background API Run",
)

_COMPACT_HINTS = frozenset({
    "small", "small_fix", "compact", "closeout", "fast",
    "release_closeout", "bug_or_visual_fix", "staged_locally",
})
_BIG_HINTS = frozenset({
    "big", "big_build", "large", "plan",
    "feature_update", "new_project", "staged_ide_build",
})
_PARTNER_SWITCH_THRESHOLD_PCT = 30.0
_UI_CHART_HINT_RE = re.compile(r"(?:\b(?:ui|chart|charts|echarts|svg|grid|canvas|visual|layout)\b|\.svg\b)", re.IGNORECASE)


def route_surgeon_role(
    role: str = "", *, task_kind: str = "", title: str = "", files: list[str] | tuple[str, ...] | None = None,
) -> str:
    """Route everyday coding to gemini-surgeon (Gemini 4 Hydrogen), UI/chart/layout to gemini-specialist (Gemini 4 Neon), and normalize legacy role aliases."""
    raw = (role or "").strip()
    lowered = raw.lower()
    blob = " ".join((str(task_kind or ""), str(title or ""), " ".join(str(f) for f in (files or ()))))
    if lowered in ("", "argon"):
        return "gemini-specialist" if _UI_CHART_HINT_RE.search(blob) else "gemini-surgeon"
    if lowered.replace("_", "-").removesuffix(".md") == "argon-surgeon" and blob.strip():
        return "gemini-specialist" if _UI_CHART_HINT_RE.search(blob) else "gemini-surgeon"
    return resolve_canonical_role(raw)


def _is_prototype_request(handoff_mode: str = "", target_agent_role: str = "", surgeon_role: str = "") -> bool:
    """Return True when a request targets rapid-prototyper or prototype handoff_mode."""
    if (handoff_mode or "").strip().lower() in ("prototype", "rapid_prototype"):
        return True
    return resolve_canonical_role(target_agent_role or surgeon_role) == "rapid-prototyper"


def is_compact_task(execution_mode: str = "plan", task_size_hint: str = "", handoff_mode: str = "") -> bool:
    """Return True when a task is a compact Small Fix or Closeout rather than a Big Build."""
    hint_n, exec_n, hm_n = (task_size_hint or "").strip().lower(), (execution_mode or "").strip().lower(), (handoff_mode or "").strip().lower()
    if hm_n in ("prototype", "rapid_prototype"):
        return False
    if hint_n in _COMPACT_HINTS:
        return True
    if hint_n in _BIG_HINTS:
        return False
    if exec_n == "fast":
        return True
    if exec_n == "plan":
        return False
    return hm_n in ("release_closeout", "bug_or_visual_fix")


def _safe_pct(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return max(0.0, min(100.0, round(f, 1))) if math.isfinite(f) else None


def _extract_bucket_remaining_pct(pool: Any) -> float | None:
    if not isinstance(pool, dict):
        return None
    for b_key in ("bucket_weekly", "bucket_7d"):
        bucket = pool.get(b_key)
        if not isinstance(bucket, dict):
            continue
        if (rem := _safe_pct(bucket.get("remaining_pct"))) is not None:
            return rem
        if (used := _safe_pct(bucket.get("used_pct"))) is not None:
            return max(0.0, min(100.0, round(100.0 - used, 1)))
        rf = bucket.get("remaining_fraction")
        if not isinstance(rf, bool) and isinstance(rf, (int, float)) and math.isfinite(float(rf)):
            return max(0.0, min(100.0, round(float(rf) * 100.0, 1)))
    return None


def _extract_pool_weekly_remaining(quota_info: dict[str, Any] | None) -> tuple[float | None, float | None]:
    """Defensively extract (gemini_weekly_pct, partner_weekly_pct) from quota_info or live_quota_snapshot."""
    if not isinstance(quota_info, dict):
        return None, None
    pools = quota_info.get("pools") if isinstance(quota_info.get("pools"), dict) else {}
    if not pools and isinstance(quota_info.get("live_quota"), dict):
        lq_pools = quota_info["live_quota"].get("pools")
        if isinstance(lq_pools, dict):
            pools = lq_pools
    google_pool = pools.get("google") if isinstance(pools, dict) else None
    partner_pool = (pools.get("claude") or pools.get("partner")) if isinstance(pools, dict) else None
    return _extract_bucket_remaining_pct(google_pool), _extract_bucket_remaining_pct(partner_pool)


def _probe_launch_context(workspace: str = "", conv_id: str = "") -> dict[str, Any]:
    """Best-effort inspect step count, clean working tree, branch, and parallel writers."""
    ctx: dict[str, Any] = {"branch": "develop", "has_uncommitted_work": False, "open_task_items": 0, "parallel_writer_active": False, "unmerged_side_branch": False}
    if conv_id:
        try:
            from agy_nexus.session_status import _get_selected_session_quick_status, count_open_task_items
            qs = _get_selected_session_quick_status(conv_id)
            if qs.get("step_count") is not None:
                ctx["session_steps"] = int(qs.get("step_count") or 0)
            ctx["parallel_writer_active"] = bool(qs.get("other_running_sessions"))
            ctx["open_task_items"] = count_open_task_items(conv_id)
        except Exception:
            pass
    if workspace and Path(workspace).is_dir():
        try:
            import subprocess
            from agy_nexus.session_status import check_uncommitted_work
            ctx["has_uncommitted_work"] = check_uncommitted_work(workspace)
            p = subprocess.run(["git", "-c", "safe.directory=*", "-C", workspace, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=2, check=False)
            br = (p.stdout or "").strip()
            if p.returncode == 0 and br and br != "HEAD":
                ctx["branch"] = br
                if br not in ("develop", "main"):
                    p2 = subprocess.run(["git", "-c", "safe.directory=*", "-C", workspace, "rev-list", "--count", "develop..HEAD"], capture_output=True, text=True, timeout=2, check=False)
                    if p2.returncode == 0 and (p2.stdout or "").strip().isdigit() and int(p2.stdout.strip()) > 0:
                        ctx["unmerged_side_branch"] = True
        except Exception:
            pass
    return ctx


def _select_session_and_worktree(
    *, compact: bool, session_steps: int | None, has_uncommitted_work: bool, open_task_items: int,
    create_new_session: bool, branch: str, parallel_writer_active: bool, unmerged_side_branch: bool,
    force_worktree: bool = False, is_prototype: bool = False,
) -> dict[str, Any]:
    clean = (not has_uncommitted_work) and (int(open_task_items or 0) == 0)
    st_cnt = int(session_steps or 0)
    open_new = bool(
        create_new_session
        or (session_steps is None and clean)
        or (clean and ((not compact and st_cnt >= 220) or st_cnt >= 300))
    )
    if open_new:
        sess_rec = "Open a New IDE Chat"
        sess_why = f"{st_cnt} steps, clean tree" if session_steps is not None and st_cnt >= 220 else "clean tree"
    else:
        sess_rec = "Stay in Current Tab"
        sess_why = f"{st_cnt} steps, uncommitted or open tasks" if not clean else f"{st_cnt} steps"
    br_clean = (branch or "develop").strip("` ") or "develop"
    if parallel_writer_active:
        wt_rec, wt_line, wt_why = "New Worktree ON", "New Worktree ON", f"parallel writer on `{br_clean}`"
    elif is_prototype and br_clean in ("main", "master"):
        wt_rec, wt_line, wt_why = "New Worktree ON", "New Worktree ON", f"isolated worktree required for prototype on `{br_clean}`"
    elif force_worktree:
        wt_rec, wt_line, wt_why = "New Worktree ON", "New Worktree ON", "isolated prototype worktree"
    elif unmerged_side_branch:
        wt_rec, wt_line, wt_why = "Existing Worktree", "Existing Worktree", f"unmerged commits on `{br_clean}`"
    else:
        wt_rec, wt_line = "Keep Worktree OFF", f"Keep Worktree OFF — `{br_clean}`"
        wt_why = (
            f"standalone scratch/new test files only on `{br_clean}` (worktree required for shared tracked edits)"
            if is_prototype
            else f"single writer on `{br_clean}`"
        )
    return {"sess_rec": sess_rec, "sess_why": sess_why, "wt_rec": wt_rec, "wt_line": wt_line, "wt_why": wt_why, "branch": br_clean}


def _choose_setup_with_sw(
    task_size_hint: str = "", handoff_id: str = "", quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool = False, launcher_api_capable: bool | None = None, *,
    execution_mode: str | None = None, handoff_mode: str = "", wave_label: str = "", title: str = "",
    session_steps: int | None = None, has_uncommitted_work: bool = False, open_task_items: int = 0,
    create_new_session: bool = False, branch: str = "develop",
    parallel_writer_active: bool = False, unmerged_side_branch: bool = False,
    surgeon_role: str = "", task_kind: str = "", schema_servers: Any = None, data_dir: Path | None = None,
    target_agent_role: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    is_proto = _is_prototype_request(handoff_mode, target_agent_role, surgeon_role)
    compact = False if is_proto else is_compact_task(execution_mode or "", task_size_hint, handoff_mode)
    hid_clean = (handoff_id or "").strip() or "<handoff_id>"
    g_wk, p_wk = _extract_pool_weekly_remaining(quota_info)
    use_partner_raw = bool(g_wk is not None and g_wk < _PARTNER_SWITCH_THRESHOLD_PCT and p_wk is not None and p_wk > g_wk)
    use_partner = use_partner_raw and not is_proto

    if use_partner:
        pool_name, model_label = "Partner IDE Pool", "Claude Sonnet 5.5"
        why_text = f"Google {g_wk:.0f}% wk (<30%), Partner {p_wk:.0f}% wk"
    else:
        pool_name = "Gemini IDE Pool"
        model_label = "Gemini Helium" if is_proto else ("Gemini 4 Hydrogen" if compact else "Gemini 4 Carbon")
        if is_proto and use_partner_raw:
            why_text = "Prototype pinned to Gemini Helium (override low Google wk)"
        elif g_wk is None:
            why_text = "Live pool telemetry unavailable; default Gemini IDE Pool"
        else:
            p_tag = f"{p_wk:.0f}% wk" if p_wk is not None else "n/a"
            why_text = f"Google {g_wk:.0f}% wk, Partner {p_tag}"

    ide_mode = "Fast" if compact else "Plan"
    task_size_label = "Small Fix or Closeout — Staged Locally" if compact else "Big Build — Staged IDE Build"
    path_label = "Staged Locally" if compact else "Staged IDE Build"
    bg_api_eligible = bool(compact and api_budget_ok and launcher_api_capable)
    paste_prompt = f"Run handoff {hid_clean}"
    sw = _select_session_and_worktree(
        compact=compact, session_steps=session_steps, has_uncommitted_work=has_uncommitted_work,
        open_task_items=open_task_items, create_new_session=create_new_session, branch=branch,
        parallel_writer_active=parallel_writer_active, unmerged_side_branch=unmerged_side_branch,
        force_worktree=False, is_prototype=is_proto,
    )
    role_in = (surgeon_role or "").strip() or (target_agent_role or "").strip()
    if is_proto:
        resolved_surgeon = "rapid-prototyper"
    elif use_partner:
        if not role_in or resolve_canonical_role(role_in) not in PARTNER_CANONICAL_ROLES:
            resolved_surgeon = "partner-specialist"
        else:
            resolved_surgeon = route_surgeon_role(role_in, task_kind=task_kind, title=title)
    else:
        resolved_surgeon = route_surgeon_role(role_in, task_kind=task_kind, title=title)
    recommended_setup: dict[str, Any] = {
        "task_size": "small_fix" if compact else "big_build", "path_label": path_label, "task_size_label": task_size_label,
        "pool": pool_name, "why": why_text, "model": model_label, "ide_mode": ide_mode, "surgeon_role": resolved_surgeon,
        "handoff_id": hid_clean, "paste_prompt": paste_prompt, "wave_label": (wave_label or "").strip(),
        "session_recommendation": sw["sess_rec"], "worktree_recommendation": sw["wt_rec"], "branch": sw["branch"],
        "gemini_weekly_remaining_pct": g_wk, "partner_weekly_remaining_pct": p_wk,
        "api_budget_ok": bool(api_budget_ok), "launcher_api_capable": bool(launcher_api_capable),
        "background_api_run_eligible": bg_api_eligible,
        "alternative_path": "Background API Run via Agy Launcher on Gemini API Budget" if bg_api_eligible else "",
    }
    if is_proto:
        req_wt = sw["wt_rec"] == "New Worktree ON"
        recommended_setup["is_prototype"] = True
        recommended_setup["guardrail_contract"] = "strong_spec_quiet_ui_connectivity"
        recommended_setup["requires_worktree"] = req_wt
        recommended_setup["worktree_optional"] = not req_wt
        recommended_setup["standalone_scratch_allowed"] = not req_wt
    return recommended_setup, sw


def choose_recommended_setup(
    task_size_hint: str = "", handoff_id: str = "", quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool = False, launcher_api_capable: bool | None = None, *,
    execution_mode: str | None = None, handoff_mode: str = "", wave_label: str = "", title: str = "",
    session_steps: int | None = None, has_uncommitted_work: bool = False, open_task_items: int = 0,
    create_new_session: bool = False, branch: str = "develop",
    parallel_writer_active: bool = False, unmerged_side_branch: bool = False,
    surgeon_role: str = "", task_kind: str = "", schema_servers: Any = None, data_dir: Path | None = None,
    target_agent_role: str = "",
) -> dict[str, Any]:
    """Compute recommended_setup with dual-pool selection and surgeon routing."""
    setup, _ = _choose_setup_with_sw(
        task_size_hint=task_size_hint, handoff_id=handoff_id, quota_info=quota_info,
        api_budget_ok=api_budget_ok, launcher_api_capable=launcher_api_capable,
        execution_mode=execution_mode, handoff_mode=handoff_mode, wave_label=wave_label, title=title,
        session_steps=session_steps, has_uncommitted_work=has_uncommitted_work, open_task_items=open_task_items,
        create_new_session=create_new_session, branch=branch, parallel_writer_active=parallel_writer_active,
        unmerged_side_branch=unmerged_side_branch, surgeon_role=surgeon_role, task_kind=task_kind,
        schema_servers=schema_servers, data_dir=data_dir, target_agent_role=target_agent_role,
    )
    return setup


def _fmt_pool_pct(val: Any) -> str:
    return f"{float(val):.0f}%" if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)) else "n/a"


def build_launch_card(
    recommended_setup: dict[str, Any], *, sw: dict[str, Any] | None = None, title: str = "",
    project_name: str = "", schema_servers: Any = None, task_kind: str = "", _schema_checked: bool = False,
) -> str:
    """Render the crisp 4-line Data-Only Launch Card."""
    hid_clean = str(recommended_setup.get("handoff_id") or "<handoff_id>")
    br = str((sw or {}).get("branch") or recommended_setup.get("branch") or "develop").strip("` ") or "develop"
    sess_rec = str((sw or {}).get("sess_rec") or recommended_setup.get("session_recommendation") or "Open a New IDE Chat").strip()
    wt_rec = str((sw or {}).get("wt_rec") or recommended_setup.get("worktree_recommendation") or "Keep Worktree OFF").strip()
    compact = recommended_setup.get("task_size") == "small_fix"
    default_model = "Gemini Helium" if recommended_setup.get("is_prototype") else ("Gemini 4 Hydrogen" if compact else "Gemini 4 Carbon")
    model_label = str(recommended_setup.get("model") or default_model).strip()
    ide_mode = str(recommended_setup.get("ide_mode") or ("Fast" if compact else "Plan")).strip()
    raw_role = str(recommended_setup.get("surgeon_role") or recommended_setup.get("agent_role") or "").strip()
    if raw_role:
        agent_role = route_surgeon_role(raw_role, task_kind=task_kind, title=title)
    elif recommended_setup.get("pool") == "Partner IDE Pool" or "claude" in model_label.lower():
        agent_role = "partner-specialist"
    else:
        agent_role = route_surgeon_role("", task_kind=task_kind, title=title)
    if "claude" in model_label.lower() and agent_role not in PARTNER_CANONICAL_ROLES:
        agent_role = "partner-specialist"
    g_pct = _fmt_pool_pct(recommended_setup.get("gemini_weekly_remaining_pct"))
    p_pct = _fmt_pool_pct(recommended_setup.get("partner_weekly_remaining_pct"))
    q_parts = [f"Google {g_pct} wk", f"Partner {p_pct} wk"]
    if recommended_setup.get("background_api_run_eligible"):
        q_parts.append("Bg API Eligible")
    elif recommended_setup.get("api_budget_ok"):
        q_parts.append("API Budget OK")
    if path_label := str(recommended_setup.get("path_label") or "").strip():
        q_parts.append(path_label)
    paste_prompt = str(recommended_setup.get("paste_prompt") or f"Run handoff {hid_clean}").strip()
    return "\n".join((
        f"**Session & Branch:** {sess_rec} · {wt_rec} · `{br}`",
        f"**Model & Mode:** {model_label} · {ide_mode} · {agent_role}",
        f"**Quota Pools:** {' · '.join(q_parts)}",
        f"**Prompt:** `{paste_prompt}`",
    ))


def build_recommended_setup(
    task_size_hint: str = "", handoff_id: str = "", quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool = False, launcher_api_capable: bool | None = None, *,
    execution_mode: str | None = None, handoff_mode: str = "", wave_label: str = "", title: str = "",
    session_steps: int | None = None, has_uncommitted_work: bool = False, open_task_items: int = 0,
    create_new_session: bool = False, branch: str = "develop",
    parallel_writer_active: bool = False, unmerged_side_branch: bool = False, project_name: str = "",
    surgeon_role: str = "", task_kind: str = "", schema_servers: Any = None, data_dir: Path | None = None,
    target_agent_role: str = "",
) -> dict[str, Any]:
    """Build recommended_setup metadata and 4-line Data-Only Launch Card."""
    recommended_setup, sw = _choose_setup_with_sw(
        task_size_hint=task_size_hint, handoff_id=handoff_id, quota_info=quota_info,
        api_budget_ok=api_budget_ok, launcher_api_capable=launcher_api_capable,
        execution_mode=execution_mode, handoff_mode=handoff_mode, wave_label=wave_label, title=title,
        session_steps=session_steps, has_uncommitted_work=has_uncommitted_work, open_task_items=open_task_items,
        create_new_session=create_new_session, branch=branch, parallel_writer_active=parallel_writer_active,
        unmerged_side_branch=unmerged_side_branch, surgeon_role=surgeon_role, task_kind=task_kind,
        schema_servers=schema_servers, data_dir=data_dir, target_agent_role=target_agent_role,
    )
    launch_card = build_launch_card(
        recommended_setup, sw=sw, title=title, project_name=project_name,
        schema_servers=schema_servers, task_kind=task_kind, _schema_checked=True,
    )
    return {"recommended_setup": recommended_setup, "launch_card": launch_card}


def _safe_live_quota(data_dir: Path | None = None, config_dir: Path | None = None, bg_dir: Path | None = None) -> dict[str, Any] | None:
    try:
        from agy_nexus import config as cfg
        from agy_nexus.telemetry_scanner import get_live_quota_and_pool_status
        return get_live_quota_and_pool_status(data_dir or cfg.AGY_DATA_DIR, config_dir or cfg.AGY_CONFIG_DIR, bg_dir=bg_dir or cfg.AGY_BG_DIR)
    except Exception:
        return None


def _safe_api_budget_ok() -> bool:
    try:
        from agy_nexus.gemini_budget import api_budget_ok
        return bool(api_budget_ok())
    except Exception:
        return False


def _safe_launcher_api_capable() -> bool:
    try:
        from agy_nexus.launcher_capability import launcher_api_capable
        return bool(launcher_api_capable())
    except Exception:
        return False


def build_handoff_launch_advice(
    handoff_id: str = "", *, execution_mode: str = "plan", task_size_hint: str = "", handoff_mode: str = "",
    quota_info: dict[str, Any] | None = None, api_budget_ok: bool | None = None, launcher_api_capable: bool | None = None,
    data_dir: Path | None = None, config_dir: Path | None = None, bg_dir: Path | None = None,
    workspace: str = "", conv_id: str = "", wave_label: str = "", title: str = "",
    create_new_session: bool = False, session_steps: int | None = None,
    has_uncommitted_work: bool | None = None, open_task_items: int | None = None,
    surgeon_role: str = "", task_kind: str = "", schema_servers: Any = None, target_agent_role: str = "",
) -> dict[str, Any]:
    """Resolve live quota/budget/launcher/workspace capability defensively and return {recommended_setup, launch_card}."""
    q_info = quota_info if quota_info is not None else _safe_live_quota(data_dir, config_dir, bg_dir)
    budget_ok = _safe_api_budget_ok() if api_budget_ok is None else bool(api_budget_ok)
    capable = _safe_launcher_api_capable() if launcher_api_capable is None else bool(launcher_api_capable)
    ctx = _probe_launch_context(workspace=workspace, conv_id=conv_id)
    eff_steps = session_steps if session_steps is not None else ctx.get("session_steps")
    eff_dirty = bool(ctx.get("has_uncommitted_work")) if has_uncommitted_work is None else bool(has_uncommitted_work)
    eff_tasks = int(ctx.get("open_task_items") or 0) if open_task_items is None else int(open_task_items)
    return build_recommended_setup(
        task_size_hint=task_size_hint, handoff_id=handoff_id, quota_info=q_info,
        api_budget_ok=budget_ok, launcher_api_capable=capable, execution_mode=execution_mode,
        handoff_mode=handoff_mode, wave_label=wave_label, title=title, session_steps=eff_steps,
        has_uncommitted_work=eff_dirty, open_task_items=eff_tasks, create_new_session=create_new_session,
        branch=str(ctx.get("branch") or "develop"),
        parallel_writer_active=bool(ctx.get("parallel_writer_active")),
        unmerged_side_branch=bool(ctx.get("unmerged_side_branch")),
        surgeon_role=surgeon_role, task_kind=task_kind, schema_servers=schema_servers, data_dir=data_dir,
        target_agent_role=target_agent_role,
    )


def attach_recommended_setup(
    payload: dict[str, Any], *, handoff_id: str = "", execution_mode: str = "plan", task_size_hint: str = "",
    handoff_mode: str = "", quota_info: dict[str, Any] | None = None, api_budget_ok: bool | None = None,
    launcher_api_capable: bool | None = None, workspace: str = "", conv_id: str = "", wave_label: str = "",
    title: str = "", create_new_session: bool = False,
    surgeon_role: str = "", task_kind: str = "", schema_servers: Any = None, target_agent_role: str = "",
) -> dict[str, Any]:
    """Attach recommended_setup and launch_card onto a handoff or session response dict."""
    advice = build_handoff_launch_advice(
        handoff_id=handoff_id, execution_mode=execution_mode, task_size_hint=task_size_hint,
        handoff_mode=handoff_mode, quota_info=quota_info, api_budget_ok=api_budget_ok,
        launcher_api_capable=launcher_api_capable, workspace=workspace, conv_id=conv_id,
        wave_label=wave_label, title=title, create_new_session=create_new_session,
        surgeon_role=surgeon_role, task_kind=task_kind, schema_servers=schema_servers,
        target_agent_role=target_agent_role,
    )
    payload["recommended_setup"], payload["launch_card"] = advice["recommended_setup"], advice["launch_card"]
    return payload


def format_launch_advice_for_ticket(
    ticket: dict[str, Any], quota_info: dict[str, Any] | None = None, *,
    api_budget_ok: bool | None = None, launcher_api_capable: bool | None = None,
    schema_servers: Any = None,
) -> dict[str, Any]:
    """Compute recommended_setup and launch_card for a staged handoff ticket."""
    if not isinstance(ticket, dict):
        return build_recommended_setup("", "", quota_info=quota_info, schema_servers=schema_servers)
    cid = str(ticket.get("claimed_by_conversation_id") or ticket.get("target_conversation_id") or "")
    s_role = str(ticket.get("surgeon_role") or ticket.get("recommended_role") or ticket.get("role") or "")
    t_kind = str(ticket.get("task_kind") or "")
    t_role = str(ticket.get("target_agent_role") or "")
    return build_handoff_launch_advice(
        handoff_id=str(ticket.get("handoff_id") or ""),
        execution_mode=str(ticket.get("execution_mode") or "plan"),
        handoff_mode=str(ticket.get("handoff_mode") or ""),
        quota_info=quota_info, api_budget_ok=api_budget_ok, launcher_api_capable=launcher_api_capable,
        workspace=str(ticket.get("workspace_path") or ""), conv_id=cid,
        wave_label=str(ticket.get("wave_label") or ""), title=str(ticket.get("title") or ""),
        create_new_session=not bool(cid), surgeon_role=s_role, task_kind=t_kind, schema_servers=schema_servers,
        target_agent_role=t_role,
    )


def clip_chip_label(val: Any, max_len: int = 36) -> str:
    """Clean and clamp an IDE chip label to <=36 characters."""
    clean = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f-\x9f\ufffe\uffff]+", " ", str(val or ""))).strip()
    return clean if len(clean) <= max_len else clean[: max_len - 3].rstrip() + "..."


def build_ready_to_run_chips(
    tgt: str, cid: str, hid: str, execution_mode: str, task_size_hint: str,
    api_budget_ok: bool, launcher_api_capable: bool,
) -> list[tuple[str, str]]:
    """Return 3 (label, query) tuples for ready_to_run phase with <=36-char Common Term labels."""
    ctx_run = f" (session {cid})" if cid else ""
    ref = hid or tgt
    q_check = f"@Agy Nexus Mcp Check in on Staged IDE Build {ref} for {tgt}{ctx_run} after running via Praxis IDE Tools."
    if is_compact_task(execution_mode, task_size_hint) and api_budget_ok and launcher_api_capable:
        q_launch = f"@Agy Nexus Mcp Start Background API Run via Agy Launcher on Gemini API Budget for {ref} on {tgt}{ctx_run}."
    else:
        staged_arg = f"RESUME_STAGED:{hid}" if hid else "RESUME_STAGED"
        q_launch = (
            f"@Agy Nexus Mcp Launch {ref} for {tgt}{ctx_run} now via send_handoff_and_resume "
            f"(research_markdown='{staged_arg}', resume_headless=True) using Agy Launcher."
        )
    q_lock = "@Agy Nexus Mcp Call lock_bridge to Lock Nexus Server Deadbolt now."
    launch_label = "Remote Launch (Uses Gemini API)" if launcher_api_capable else "Remote Launch (Uses Gemini Pool)"
    return [
        ("Check In After IDE Run", q_check),
        (launch_label, q_launch),
        ("Lock Nexus Server Deadbolt", q_lock),
    ]


def attach_checkin_advice(
    payload: dict[str, Any], workspace: str = "", *, schema_servers: Any = None,
) -> dict[str, Any]:
    """Attach recommended_setup and launch_card to check-in payloads."""
    ticket: dict[str, Any] = {}
    try:
        from agy_nexus import config as cfg
        from agy_nexus.handoff_queue import list_handoff_tickets
        from agy_nexus.run_advisor_scope import filter_launchable_tickets

        listing = list_handoff_tickets(cfg.AGY_BG_DIR, workspace=workspace, status_filter="ALL", include_superseded=True, limit=200)
        staged = filter_launchable_tickets(listing.get("tickets"), brain_dir=cfg.AGY_BRAIN_DIR)
        ticket = staged[0] if staged else {}
    except Exception:
        ticket = {}
    advice = format_launch_advice_for_ticket(ticket, schema_servers=schema_servers)
    payload["recommended_setup"], payload["launch_card"] = advice["recommended_setup"], advice["launch_card"]
    return payload
