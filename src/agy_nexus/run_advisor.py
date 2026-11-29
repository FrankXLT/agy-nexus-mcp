#!/usr/bin/env python3
"""agy_nexus.run_advisor — Proportional Launch Path, Dual-Pool Advisor & 4-Line Launch Card (WF-01/02/05)."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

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


def is_compact_task(
    execution_mode: str = "plan",
    task_size_hint: str = "",
    handoff_mode: str = "",
) -> bool:
    """Return True when a task is a compact Small Fix or Closeout rather than a Big Build."""
    hint_n = (task_size_hint or "").strip().lower()
    exec_n = (execution_mode or "").strip().lower()
    hm_n = (handoff_mode or "").strip().lower()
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
    if not math.isfinite(f):
        return None
    return max(0.0, min(100.0, round(f, 1)))


def _extract_bucket_remaining_pct(pool: Any) -> float | None:
    if not isinstance(pool, dict):
        return None
    for b_key in ("bucket_weekly", "bucket_7d"):
        bucket = pool.get(b_key)
        if not isinstance(bucket, dict):
            continue
        rem = _safe_pct(bucket.get("remaining_pct"))
        if rem is not None:
            return rem
        used = _safe_pct(bucket.get("used_pct"))
        if used is not None:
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


def build_recommended_setup(
    task_size_hint: str = "",
    handoff_id: str = "",
    quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool = False,
    launcher_api_capable: bool | None = None,
    *,
    execution_mode: str | None = None,
    handoff_mode: str = "",
) -> dict[str, Any]:
    """Build recommended_setup metadata and a 4-line IDE launch_card using Common Terms."""
    compact = is_compact_task(execution_mode or "", task_size_hint, handoff_mode)
    hid_clean = (handoff_id or "").strip() or "<handoff_id>"
    g_wk, p_wk = _extract_pool_weekly_remaining(quota_info)

    use_partner = bool(
        g_wk is not None
        and g_wk < _PARTNER_SWITCH_THRESHOLD_PCT
        and p_wk is not None
        and p_wk > g_wk
    )
    if use_partner:
        pool_name = "Partner IDE Pool"
        model_label = "Claude Sonnet 5.5"
        why_text = (
            f"Partner IDE Pool with Claude Sonnet 5.5 — Gemini IDE Pool weekly remaining is "
            f"{g_wk:.0f}% (<30%) and Partner IDE Pool has higher headroom ({p_wk:.0f}%)."
        )
    else:
        pool_name = "Gemini IDE Pool"
        if g_wk is None:
            model_label = "Gemini 4 Carbon"
            why_text = (
                "Gemini IDE Pool — Live pool telemetry unavailable; "
                "defaulting to Gemini IDE Pool and Gemini 4 Carbon."
            )
        elif g_wk < _PARTNER_SWITCH_THRESHOLD_PCT:
            model_label = "Gemini 4 Hydrogen" if compact else "Gemini 4 Carbon"
            why_text = (
                f"Gemini IDE Pool — Gemini IDE Pool weekly remaining is {g_wk:.0f}%, "
                "and Partner IDE Pool does not have higher headroom."
            )
        else:
            model_label = "Gemini 4 Hydrogen" if compact else "Gemini 4 Carbon"
            why_text = (
                f"Gemini IDE Pool — Gemini IDE Pool weekly remaining is {g_wk:.0f}% "
                "with healthy headroom."
            )

    ide_mode = "Fast" if compact else "Plan"
    task_size_label = (
        "Small Fix or Closeout — Staged Locally"
        if compact
        else "Big Build — Staged IDE Build"
    )
    path_label = "Staged Locally" if compact else "Staged IDE Build"
    bg_api_eligible = bool(compact and api_budget_ok and launcher_api_capable)
    paste_prompt = f"Run handoff {hid_clean}"

    launch_card = "\n".join((
        f"Task Size & Path: {task_size_label}",
        f"Recommended Pool & Why: {why_text}",
        f"IDE Setup: Model {model_label} · Mode {ide_mode}",
        f"Prompt to Paste in IDE: {paste_prompt}",
    ))

    recommended_setup: dict[str, Any] = {
        "task_size": "small_fix" if compact else "big_build",
        "path_label": path_label,
        "task_size_label": task_size_label,
        "pool": pool_name,
        "why": why_text,
        "model": model_label,
        "ide_mode": ide_mode,
        "handoff_id": hid_clean,
        "paste_prompt": paste_prompt,
        "gemini_weekly_remaining_pct": g_wk,
        "partner_weekly_remaining_pct": p_wk,
        "api_budget_ok": bool(api_budget_ok),
        "launcher_api_capable": bool(launcher_api_capable),
        "background_api_run_eligible": bg_api_eligible,
        "alternative_path": (
            "Background API Run via Agy Launcher on Gemini API Budget"
            if bg_api_eligible
            else ""
        ),
    }
    return {
        "recommended_setup": recommended_setup,
        "launch_card": launch_card,
    }


def _safe_live_quota(
    data_dir: Path | None = None,
    config_dir: Path | None = None,
    bg_dir: Path | None = None,
) -> dict[str, Any] | None:
    try:
        from agy_nexus import config as cfg
        from agy_nexus.telemetry_scanner import get_live_quota_and_pool_status

        return get_live_quota_and_pool_status(
            data_dir or cfg.AGY_DATA_DIR,
            config_dir or cfg.AGY_CONFIG_DIR,
            bg_dir=bg_dir or cfg.AGY_BG_DIR,
        )
    except Exception:  # noqa: BLE001 - advisor must degrade cleanly to defaults
        return None


def _safe_api_budget_ok() -> bool:
    try:
        from agy_nexus.gemini_budget import api_budget_ok

        return bool(api_budget_ok())
    except Exception:  # noqa: BLE001 - missing key or ledger errors fail closed
        return False


def _safe_launcher_api_capable() -> bool:
    try:
        from agy_nexus.launcher_capability import launcher_api_capable

        return bool(launcher_api_capable())
    except Exception:  # noqa: BLE001 - unreachable launcher fails closed
        return False


def build_handoff_launch_advice(
    handoff_id: str = "",
    *,
    execution_mode: str = "plan",
    task_size_hint: str = "",
    handoff_mode: str = "",
    quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool | None = None,
    launcher_api_capable: bool | None = None,
    data_dir: Path | None = None,
    config_dir: Path | None = None,
    bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve live quota/budget/launcher capability defensively and return {recommended_setup, launch_card}."""
    q_info = quota_info if quota_info is not None else _safe_live_quota(data_dir, config_dir, bg_dir)
    budget_ok = _safe_api_budget_ok() if api_budget_ok is None else bool(api_budget_ok)
    capable = _safe_launcher_api_capable() if launcher_api_capable is None else bool(launcher_api_capable)
    return build_recommended_setup(
        task_size_hint=task_size_hint,
        handoff_id=handoff_id,
        quota_info=q_info,
        api_budget_ok=budget_ok,
        launcher_api_capable=capable,
        execution_mode=execution_mode,
        handoff_mode=handoff_mode,
    )


def attach_recommended_setup(
    payload: dict[str, Any],
    *,
    handoff_id: str = "",
    execution_mode: str = "plan",
    task_size_hint: str = "",
    handoff_mode: str = "",
    quota_info: dict[str, Any] | None = None,
    api_budget_ok: bool | None = None,
    launcher_api_capable: bool | None = None,
) -> dict[str, Any]:
    """Attach recommended_setup and launch_card onto a handoff or session response dict."""
    advice = build_handoff_launch_advice(
        handoff_id=handoff_id,
        execution_mode=execution_mode,
        task_size_hint=task_size_hint,
        handoff_mode=handoff_mode,
        quota_info=quota_info,
        api_budget_ok=api_budget_ok,
        launcher_api_capable=launcher_api_capable,
    )
    payload["recommended_setup"] = advice["recommended_setup"]
    payload["launch_card"] = advice["launch_card"]
    return payload


def format_launch_advice_for_ticket(
    ticket: dict[str, Any],
    quota_info: dict[str, Any] | None = None,
    *,
    api_budget_ok: bool | None = None,
    launcher_api_capable: bool | None = None,
) -> dict[str, Any]:
    """Compute recommended_setup and launch_card for a staged handoff ticket (e.g. session_tree)."""
    if not isinstance(ticket, dict):
        return build_recommended_setup("", "", quota_info=quota_info)
    return build_handoff_launch_advice(
        handoff_id=str(ticket.get("handoff_id") or ""),
        execution_mode=str(ticket.get("execution_mode") or "plan"),
        handoff_mode=str(ticket.get("handoff_mode") or ""),
        quota_info=quota_info,
        api_budget_ok=api_budget_ok,
        launcher_api_capable=launcher_api_capable,
    )


def clip_chip_label(val: Any, max_len: int = 36) -> str:
    """Clean and clamp an IDE chip label to <=36 characters."""
    import re
    clean = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f-\x9f\ufffe\uffff]+", " ", str(val or ""))).strip()
    return clean if len(clean) <= max_len else clean[: max_len - 3].rstrip() + "..."


def build_ready_to_run_chips(
    tgt: str, cid: str, hid: str, execution_mode: str, task_size_hint: str,
    api_budget_ok: bool, launcher_api_capable: bool,
) -> tuple[str, str, str, str]:
    """Return (lbl1, q1, lbl2, q2) for ready_to_run phase with <=36-char Common Term labels."""
    ctx_run = f" (session {cid})" if cid else ""
    ref = hid or tgt
    q_ide = f"@Agy Nexus Mcp Check in on Staged IDE Build {ref} for {tgt}{ctx_run} after running via Praxis IDE Tools."
    if is_compact_task(execution_mode, task_size_hint) and api_budget_ok and launcher_api_capable:
        return (
            "Start Background API Run",
            f"@Agy Nexus Mcp Start Background API Run via Agy Launcher on Gemini API Budget for {ref} on {tgt}{ctx_run}.",
            "Check After Staged IDE Build",
            q_ide,
        )
    return (
        "Check In After Staged IDE Build",
        q_ide,
        "View Nexus Server Tree",
        f"@Agy Nexus Mcp Show Nexus Server session tree for {ref} on {tgt}{ctx_run}.",
    )

def attach_checkin_advice(payload: dict[str, Any], workspace: str = "") -> dict[str, Any]:
    """Attach recommended_setup/launch_card to check-in and session-tree payloads using the newest STAGED ticket.

    Degrades to the advisor defaults (placeholder handoff id) when no ticket or queue is available.
    """
    ticket: dict[str, Any] = {}
    try:
        from agy_nexus import config as cfg
        from agy_nexus.handoff_queue import list_handoff_tickets

        listing = list_handoff_tickets(cfg.AGY_BG_DIR, workspace=workspace, status_filter="STAGED", limit=5)
        staged = [t for t in (listing.get("tickets") or []) if isinstance(t, dict)]
        ticket = staged[0] if staged else {}
    except Exception:  # noqa: BLE001 - advice is best-effort
        ticket = {}
    advice = format_launch_advice_for_ticket(ticket)
    payload["recommended_setup"] = advice["recommended_setup"]
    payload["launch_card"] = advice["launch_card"]
    return payload
