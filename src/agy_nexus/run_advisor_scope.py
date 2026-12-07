#!/usr/bin/env python3
"""agy_nexus.run_advisor_scope — Retired/Superseded Ticket Filtering & Scope-Aware Launch Cards."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from agy_nexus import config as cfg
from agy_nexus import run_advisor
from agy_nexus.handoff_queue_store import slugify_token
from agy_nexus.media_discovery import parse_iso_epoch
from agy_nexus.retirement import is_session_retired


def collect_superseded_ids(tickets: Iterable[dict[str, Any]] | None) -> set[str]:
    """Gather all IDs referenced in any ticket's superseded_ids list or owning a non-empty superseded_by."""
    out: set[str] = set()
    for t in tickets or ():
        if not isinstance(t, dict):
            continue
        raw_list = t.get("superseded_ids")
        if isinstance(raw_list, (list, tuple, set)):
            out.update(s for sid in raw_list if (s := str(sid or "").strip()))
        if str(t.get("superseded_by") or "").strip():
            if hid := str(t.get("handoff_id") or t.get("ticket_id") or "").strip():
                out.add(hid)
    return out


def is_ticket_retired_or_superseded(
    ticket: dict[str, Any] | None, *, brain_dir: Path | None = None,
    superseded_ids: set[str] | tuple[str, ...] | list[str] | None = None,
) -> bool:
    """Return True if ticket is non-active, superseded, or tied to a retired session."""
    if not isinstance(ticket, dict):
        return True
    st = str(ticket.get("status") or "").strip().upper()
    if st in ("COMPLETED", "SUPERSEDED", "CANCELLED") or st not in ("STAGED", "IN_WORK"):
        return True
    if str(ticket.get("superseded_by") or "").strip():
        return True
    hid = str(ticket.get("handoff_id") or ticket.get("ticket_id") or "").strip()
    if hid and superseded_ids and hid in superseded_ids:
        return True
    eff_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    return any(
        is_session_retired(cid, brain_dir=eff_brain)
        for field in ("target_conversation_id", "claimed_by_conversation_id")
        if (cid := str(ticket.get(field) or "").strip())
    )


def _ticket_matches_project(ticket: dict[str, Any], project_id: str, project_name: str) -> bool:
    """Strictly match ticket to project_id (case-insensitive) or normalized name/slug without cross-project leaks."""
    pid_clean, pname_clean = str(project_id or "").strip().lower(), str(project_name or "").strip()
    if not pid_clean and not pname_clean:
        return True
    t_pid = str(ticket.get("project_id") or "").strip().lower()
    if pid_clean and t_pid:
        return t_pid == pid_clean
    pname_slug = slugify_token(pname_clean, "", 36) if pname_clean else ""
    ws_pid_slug = slugify_token(pid_clean[3:], "", 36) if pid_clean.startswith("ws:") else ""
    target_slug = pname_slug or ws_pid_slug
    t_pname = str(ticket.get("project_name") or "").strip()
    t_pname_slug = slugify_token(t_pname, "", 36) if t_pname else ""
    t_slug = slugify_token(str(ticket.get("repo_slug") or ""), "", 36)
    if pname_clean and t_pname and t_pname.lower() == pname_clean.lower():
        return True
    return bool(target_slug and target_slug != "general" and (t_pname_slug == target_slug or t_slug == target_slug))


def _ticket_sort_key(ticket: dict[str, Any]) -> tuple[float, int]:
    """Sort key ordering tickets newest-first by updated_at/created_at epoch then sequence."""
    ts = parse_iso_epoch(str(ticket.get("updated_at") or ticket.get("created_at") or ""))
    try:
        seq = int(ticket.get("sequence") or 0)
    except (TypeError, ValueError):
        seq = 0
    return (ts, seq)


def filter_launchable_tickets(
    tickets: Iterable[dict[str, Any]] | None, *, brain_dir: Path | None = None,
    project_id: str = "", project_name: str = "",
) -> list[dict[str, Any]]:
    """Return newest-first STAGED tickets excluding retired/superseded items, strictly scoped if project given."""
    t_list = [t for t in (tickets or ()) if isinstance(t, dict)]
    sup_ids = collect_superseded_ids(t_list)
    eff_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    out = [
        t for t in t_list
        if str(t.get("status") or "").strip().upper() == "STAGED"
        and not is_ticket_retired_or_superseded(t, brain_dir=eff_brain, superseded_ids=sup_ids)
        and (not (project_id or project_name) or _ticket_matches_project(t, project_id, project_name))
    ]
    out.sort(key=_ticket_sort_key, reverse=True)
    return out


def _resolve_budget_flag(api_budget: Any) -> bool:
    """Resolve explicit bool/dict api_budget or fall back safely to run_advisor."""
    if isinstance(api_budget, dict):
        return bool(api_budget.get("api_budget_ok", api_budget.get("ok", False)))
    return run_advisor._safe_api_budget_ok() if api_budget is None else bool(api_budget)


def _build_launch_candidate(
    ticket: dict[str, Any], *, quota_info: dict[str, Any] | None, api_budget_ok: bool,
    launcher_api_capable: bool, schema_servers: Any,
) -> dict[str, Any]:
    """Build compact launch candidate metadata and advice for a launchable ticket."""
    advice = run_advisor.format_launch_advice_for_ticket(
        ticket, quota_info=quota_info, api_budget_ok=api_budget_ok,
        launcher_api_capable=launcher_api_capable, schema_servers=schema_servers,
    )
    t_pid = str(ticket.get("project_id") or "").strip()
    t_pname = str(ticket.get("project_name") or ticket.get("repo_slug") or "").strip()
    setup = {**advice["recommended_setup"], "project_id": t_pid, "project_name": t_pname}
    return {
        "handoff_id": str(ticket.get("handoff_id") or ""), "project_id": t_pid, "project_name": t_pname,
        "title": str(ticket.get("title") or ""), "wave_label": str(ticket.get("wave_label") or ""),
        "repo_slug": str(ticket.get("repo_slug") or ""), "default_branch": str(ticket.get("default_branch") or ""),
        "updated_at": str(ticket.get("updated_at") or ticket.get("created_at") or ""),
        "recommended_setup": setup, "launch_card": advice["launch_card"],
    }


def _build_neutral_advice(
    *, project_id: str, project_name: str, paste_prompt: str, path_label: str, prepend_project: bool,
    quota_info: dict[str, Any] | None, api_budget_ok: bool, launcher_api_capable: bool,
    schema_servers: Any, data_dir: Path | None,
) -> tuple[dict[str, Any], str]:
    """Build neutral Home or project-scoped Launch Card without leaking unrelated tickets."""
    advice = run_advisor.build_recommended_setup(
        handoff_id="", quota_info=quota_info, api_budget_ok=api_budget_ok,
        launcher_api_capable=launcher_api_capable, execution_mode="plan", create_new_session=True,
        branch="develop", project_name=project_name, schema_servers=schema_servers, data_dir=data_dir,
    )
    setup = {
        **advice["recommended_setup"], "project_id": project_id, "project_name": project_name,
        "handoff_id": "", "path_label": path_label, "paste_prompt": paste_prompt,
    }
    card = run_advisor.build_launch_card(setup, project_name=project_name, schema_servers=schema_servers)
    if prepend_project and (project_name or project_id):
        card = f"**Project:** {project_name or project_id}\n{card}"
    return setup, card


def select_scoped_launch_context(
    quota_info: dict[str, Any] | None = None, *, project_id: str = "", project_name: str = "",
    bg_dir: Path | None = None, brain_dir: Path | None = None, api_budget: Any = None,
    schema_servers: Any = None, data_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve scope-aware Launch Card, recommended_setup, and up to 20 launch_candidates."""
    from agy_nexus.handoff_queue import list_handoff_tickets, reconcile_completed_tickets

    eff_bg = bg_dir if bg_dir is not None else cfg.AGY_BG_DIR
    eff_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    try:
        reconcile_completed_tickets(eff_bg, brain_dir=eff_brain)
    except Exception:
        pass
    try:
        all_tickets = list(list_handoff_tickets(eff_bg, status_filter="", auto_reconcile=False, limit=200).get("tickets") or [])
    except Exception:
        all_tickets = []

    eff_quota = quota_info if quota_info is not None else run_advisor._safe_live_quota(data_dir=data_dir, bg_dir=eff_bg)
    eff_api_budget, eff_launcher_ok = _resolve_budget_flag(api_budget), run_advisor._safe_launcher_api_capable()
    pid_clean, pname_clean = str(project_id or "").strip(), str(project_name or "").strip()

    if not pid_clean:
        launchable = filter_launchable_tickets(all_tickets, brain_dir=eff_brain)
        candidates = [
            _build_launch_candidate(
                t, quota_info=eff_quota, api_budget_ok=eff_api_budget,
                launcher_api_capable=eff_launcher_ok, schema_servers=schema_servers,
            )
            for t in launchable[:20]
        ]
        neutral_setup, neutral_card = _build_neutral_advice(
            project_id="", project_name="", paste_prompt="Open a New IDE Chat",
            path_label="General New IDE Session", prepend_project=False,
            quota_info=eff_quota, api_budget_ok=eff_api_budget,
            launcher_api_capable=eff_launcher_ok, schema_servers=schema_servers, data_dir=data_dir,
        )
        return {"scope_mode": "home", "recommended_setup": neutral_setup, "launch_card": neutral_card, "launch_candidates": candidates}

    proj_tickets = filter_launchable_tickets(all_tickets, brain_dir=eff_brain, project_id=pid_clean, project_name=pname_clean)
    proj_candidates = [
        _build_launch_candidate(
            t, quota_info=eff_quota, api_budget_ok=eff_api_budget,
            launcher_api_capable=eff_launcher_ok, schema_servers=schema_servers,
        )
        for t in proj_tickets[:20]
    ]
    if proj_candidates:
        top = proj_candidates[0]
        eff_pname = pname_clean or top["project_name"] or top["repo_slug"] or pid_clean
        setup = {**top["recommended_setup"], "project_id": top["recommended_setup"].get("project_id") or pid_clean, "project_name": eff_pname}
        card = f"**Project:** {eff_pname}\n{top['launch_card']}"
    else:
        eff_pname = pname_clean or pid_clean
        setup, card = _build_neutral_advice(
            project_id=pid_clean, project_name=eff_pname, paste_prompt=f"Continue {eff_pname} in a New IDE Chat",
            path_label="Project New IDE Session", prepend_project=True, quota_info=eff_quota,
            api_budget_ok=eff_api_budget, launcher_api_capable=eff_launcher_ok, schema_servers=schema_servers, data_dir=data_dir,
        )
    return {"scope_mode": "project", "recommended_setup": setup, "launch_card": card, "launch_candidates": proj_candidates}
