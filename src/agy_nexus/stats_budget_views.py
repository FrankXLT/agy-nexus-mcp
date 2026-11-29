#!/usr/bin/env python3
"""agy_nexus.stats_budget_views — /web/api/stats Budget, Run Advisor & Rolling Pool-Split Views."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agy_nexus.model_pricing import get_model_specs_map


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


def safe_gemini_api_budget() -> dict[str, Any]:
    """Return Gemini API Budget status without ever raising."""
    fallback = {"state": "Not Configured", "configured": False, "windows": {}}
    try:
        from agy_nexus.gemini_budget import get_budget_status

        res = get_budget_status()
        if isinstance(res, dict) and "state" in res and "configured" in res and isinstance(res.get("windows"), dict):
            return res
    except Exception:
        pass
    return fallback


def safe_run_advisor(
    quota_info: dict[str, Any] | None,
    *,
    bg_dir: Path | None = None,
    api_budget: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return {recommended_setup, launch_card} using already-computed quota_info and newest STAGED ticket."""
    ticket: dict[str, Any] = {}
    try:
        from agy_nexus import config as cfg
        from agy_nexus.handoff_queue import list_handoff_tickets

        eff_bg = bg_dir if bg_dir is not None else Path(cfg.AGY_BG_DIR)
        listing = list_handoff_tickets(eff_bg, status_filter="STAGED", auto_reconcile=False, limit=5)
        staged = [t for t in (listing.get("tickets") or []) if isinstance(t, dict)]
        ticket = staged[0] if staged else {}
    except Exception:
        ticket = {}

    q_info = quota_info if isinstance(quota_info, dict) else {}
    budget_ok: bool | None = None
    if isinstance(api_budget, dict):
        wins = api_budget.get("windows")
        budget_ok = (
            bool(api_budget.get("configured"))
            and isinstance(wins, dict)
            and bool(wins)
            and all(isinstance(w, dict) and bool(w.get("headroom_ok")) for w in wins.values())
        )
    try:
        from agy_nexus.run_advisor import build_handoff_launch_advice

        cid_tk = str(ticket.get("claimed_by_conversation_id") or ticket.get("target_conversation_id") or "")
        res = build_handoff_launch_advice(
            handoff_id=str(ticket.get("handoff_id") or ""),
            execution_mode=str(ticket.get("execution_mode") or "plan"),
            handoff_mode=str(ticket.get("handoff_mode") or ""),
            quota_info=q_info,
            api_budget_ok=budget_ok,
            workspace=str(ticket.get("workspace_path") or ""),
            conv_id=cid_tk,
            wave_label=str(ticket.get("wave_label") or ""),
            title=str(ticket.get("title") or ""),
            create_new_session=not bool(cid_tk),
        )
        if isinstance(res, dict) and isinstance(res.get("recommended_setup"), dict) and isinstance(res.get("launch_card"), str):
            return {"recommended_setup": res["recommended_setup"], "launch_card": res["launch_card"]}
    except Exception:
        pass
    try:
        from agy_nexus.run_advisor import build_recommended_setup

        fb = build_recommended_setup("", "", quota_info=q_info, api_budget_ok=bool(budget_ok))
        return {"recommended_setup": fb["recommended_setup"], "launch_card": fb["launch_card"]}
    except Exception:
        return {"recommended_setup": {}, "launch_card": ""}


def attach_budget_and_advisor_views(
    bundle: dict[str, Any],
    *,
    quota_info: dict[str, Any] | None = None,
    bg_dir: Path | None = None,
) -> dict[str, Any]:
    """Attach gemini_api_budget, run_advisor, and pool_split_recent onto a stats bundle."""
    budget = safe_gemini_api_budget()
    bundle["gemini_api_budget"] = budget
    bundle["run_advisor"] = safe_run_advisor(quota_info, bg_dir=bg_dir, api_budget=budget)
    if "pool_split_recent" not in bundle:
        bundle["pool_split_recent"] = _pool_split_from_model_rows(bundle)
    return bundle
